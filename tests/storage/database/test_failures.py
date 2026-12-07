"""The engine's own code on a classified failure: ``data["vfs.engine_error"]``, read from driver attributes.

Each driver error a test needs is made by the real driver where it can be:
two raw ``sqlite3`` connections collide for ``SQLITE_BUSY``, a read-only
connection writes for ``SQLITE_READONLY``, and a statement rewritten to a
missing table makes SQLite say ``SQLITE_ERROR`` and Postgres ``42P01``. A
stand-in is used only for a code the leg's engine cannot raise.
"""

from __future__ import annotations

import enum
import json
import sqlite3
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event
from sqlalchemy.exc import DataError, DBAPIError, OperationalError, ProgrammingError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.support.database_helpers import _url
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.kernel_store.store import KernelStore
from vfs.models import Entry, Observation
from vfs.paths import Path
from vfs.results import ErrorKind, Rows
from vfs.results.kinds import ENGINE_ERROR_KEY
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE, StaleSnapshot, retryable_link
from vfs.storage.backends.database.failures import EngineError, engine_error, engine_error_data
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import RecordPlace

if TYPE_CHECKING:
    import pathlib

    from sqlalchemy.ext.asyncio import AsyncEngine

_MISSING = 'SELECT * FROM "vfs_no_such_table_for_this_pin"'
_SQLITE_ERROR = {"dialect": "sqlite", "code": 1, "name": "SQLITE_ERROR"}
_SQLITE_BUSY = {"dialect": "sqlite", "code": 5, "name": "SQLITE_BUSY"}
_SECRET = "sk_live_51HxQ9fakeSecretValue"
_TABLE = "vfs_payroll_ledger"
_LEAKY_PATH = "/home/alice/notes.txt"


class _PgError(Exception):
    """A stand-in for a Postgres driver error: the SQLSTATE on the attributes asyncpg's adapter sets."""

    def __init__(self, sqlstate: str | None = None, *, pgcode: str | None = None) -> None:
        super().__init__("a message no reader may look at")
        if sqlstate is not None:
            self.sqlstate = sqlstate
        if pgcode is not None:
            self.pgcode = pgcode


class _FloorError(Exception):
    """A driver error on the generic floor that sets whatever attributes it is given."""

    def __init__(self, **attributes: object) -> None:
        super().__init__("no such table: users")
        for name, value in attributes.items():
            setattr(self, name, value)


class _Loud(str):
    """A driver's own string type: it prints as a message and cannot be compared."""

    __slots__ = ()
    __hash__ = str.__hash__

    def __repr__(self) -> str:
        return "connection to db.internal refused for users"

    def __eq__(self, other: object) -> bool:
        raise RuntimeError("a driver's comparison")


class _Code(enum.IntEnum):
    """A driver's own code type, which prints as its member name."""

    BUSY = 5


class _RaisingError(Exception):
    """A driver error whose name and SQLSTATE properties raise when read."""

    sqlite_errorcode = 5

    @property
    def sqlite_errorname(self) -> str:
        raise RuntimeError("a driver's property")

    @property
    def sqlstate(self) -> str:
        raise RuntimeError("a driver's property")


# ---------------------------------------------------------------------------
# Real driver errors
# ---------------------------------------------------------------------------


def _busy(tmp_path: pathlib.Path, name: str = "busy.db") -> sqlite3.OperationalError:
    """The driver's own ``SQLITE_BUSY``: a second writer on a file another connection holds, with no wait."""
    holder = sqlite3.connect(tmp_path / name, isolation_level=None)
    rival = sqlite3.connect(tmp_path / name, timeout=0, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        rival.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        return exc
    finally:
        holder.rollback()
        holder.close()
        rival.close()
    raise AssertionError("the rival was not refused")


def _readonly(tmp_path: pathlib.Path) -> sqlite3.OperationalError:
    """The driver's own ``SQLITE_READONLY``: a write on a connection opened read-only."""
    sqlite3.connect(tmp_path / "ro.db").execute("CREATE TABLE t (k TEXT)").connection.close()
    reader = sqlite3.connect(f"file:{tmp_path / 'ro.db'}?mode=ro", uri=True)
    try:
        reader.execute("INSERT INTO t VALUES ('a')")
    except sqlite3.OperationalError as exc:
        return exc
    finally:
        reader.close()
    raise AssertionError("the read-only write was not refused")


def _unique(tmp_path: pathlib.Path) -> sqlite3.IntegrityError:
    """The driver's own ``SQLITE_CONSTRAINT_UNIQUE``: a repeated key of a ``UNIQUE`` column."""
    connection = sqlite3.connect(tmp_path / "unique.db")
    connection.execute("CREATE TABLE t (k TEXT UNIQUE)")
    connection.execute("INSERT INTO t VALUES ('a')")
    try:
        connection.execute("INSERT INTO t VALUES ('a')")
    except sqlite3.IntegrityError as exc:
        return exc
    finally:
        connection.close()
    raise AssertionError("the repeated key was not refused")


def _missing_table(tmp_path: pathlib.Path) -> sqlite3.OperationalError:
    """The driver's own ``SQLITE_ERROR``: a read of a table that does not exist."""
    connection = sqlite3.connect(tmp_path / "missing.db")
    try:
        connection.execute(_MISSING)
    except sqlite3.OperationalError as exc:
        return exc
    finally:
        connection.close()
    raise AssertionError("the missing table was read")


def _stale_from(exc: BaseException) -> StaleSnapshot:
    """A ``StaleSnapshot`` raised from *exc*, as ``with_retry`` raises one when it gives up."""
    try:
        raise StaleSnapshot("a retryable engine conflict outlived 4 attempts") from exc
    except StaleSnapshot as stale:
        return stale


def _rewrite(engine: AsyncEngine, to: str) -> dict[str, Any]:
    """While ``armed``, send *to* in place of every statement a call issues, with no parameters; count each."""
    state: dict[str, Any] = {"armed": True, "seen": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute", retval=True)
    def rewritten(conn, cursor, statement, parameters, context, executemany) -> tuple[str, Any]:
        if state["armed"] and not executemany and statement.lstrip().upper().startswith(("SELECT", "WITH", "INSERT")):
            state["seen"] += 1
            return to, type(parameters)() if parameters is not None else parameters
        return statement, parameters

    return state


def _raising(engine: AsyncEngine, origin: BaseException) -> dict[str, Any]:
    """While ``armed``, fail every statement a call issues with *origin* wrapped as SQLAlchemy wraps it; count each."""
    state: dict[str, Any] = {"armed": True, "seen": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def failing(conn, cursor, statement, parameters, context, executemany) -> None:
        if state["armed"] and statement.lstrip().upper().startswith(("SELECT", "WITH", "INSERT")):
            state["seen"] += 1
            raise OperationalError(statement, None, origin)

    return state


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------


class TestTheReader:
    def test_a_sqlite_error_gives_its_extended_code_and_name(self, tmp_path: pathlib.Path) -> None:
        cases = [
            (_busy(tmp_path), EngineError("sqlite", None, 5, "SQLITE_BUSY")),
            (_readonly(tmp_path), EngineError("sqlite", None, 8, "SQLITE_READONLY")),
            (_unique(tmp_path), EngineError("sqlite", None, 2067, "SQLITE_CONSTRAINT_UNIQUE")),
        ]
        for origin, expected in cases:
            assert engine_error("sqlite", origin) == expected
            assert engine_error("sqlite", DBAPIError("SELECT 1", None, origin)) == expected

    def test_a_postgres_error_gives_its_sqlstate(self) -> None:
        assert engine_error("postgresql", _PgError("40P01")) == EngineError("postgresql", "40P01", None, None)
        assert engine_error("postgresql", _PgError(pgcode="40001")) == EngineError("postgresql", "40001", None, None)
        wrapped = DBAPIError("SELECT 1", None, _PgError("42P01"))
        assert engine_error("postgresql", wrapped) == EngineError("postgresql", "42P01", None, None)

    def test_message_text_and_args_are_never_read(self) -> None:
        assert engine_error("postgresql", Exception("SQLSTATE 40001 deadlock")) is None
        assert engine_error("postgresql", Exception("40001", "deadlock victim")) is None
        assert engine_error("sqlite", sqlite3.OperationalError("database is locked")) is None
        for bad in ("4000", "4000a", "users", "40 01"):
            assert engine_error("postgresql", _PgError(bad)) is None
        assert engine_error("sqlite", _FloorError(sqlite_errorcode=True)) is None
        assert engine_error("sqlite", _FloorError(sqlite_errorname=5)) is None
        assert engine_error("sqlite", _FloorError(sqlite_errorname="no such table: users")) is None
        kept = engine_error("sqlite", _FloorError(sqlite_errorcode=1, sqlite_errorname="no such table: users"))
        assert kept == EngineError("sqlite", None, 1, None)

    def test_a_value_of_a_drivers_own_type_is_kept_as_the_plain_builtin(self) -> None:
        floor = engine_error("sqlite", _FloorError(sqlite_errorcode=_Code.BUSY, sqlite_errorname=_Loud("SQLITE_BUSY")))
        assert floor is not None
        assert (type(floor.code), type(floor.name)) == (int, str)
        assert repr(floor.as_data()) == "{'dialect': 'sqlite', 'code': 5, 'name': 'SQLITE_BUSY'}"
        assert floor.as_data() == _SQLITE_BUSY
        state = engine_error("postgresql", _PgError(_Loud("40P01")))
        assert state is not None
        assert type(state.sqlstate) is str
        assert repr(state.as_data()) == "{'dialect': 'postgresql', 'sqlstate': '40P01'}"

    def test_an_attribute_whose_read_raises_is_left_out_and_nothing_is_raised(self) -> None:
        assert engine_error("sqlite", _RaisingError("no such table: users")) == EngineError("sqlite", None, 5, None)
        assert engine_error_data(SQLITE, _RaisingError()) == {ENGINE_ERROR_KEY: {"dialect": "sqlite", "code": 5}}

    def test_a_failure_with_no_code_carries_no_field(self) -> None:
        assert engine_error("sqlite", OSError("disk")) is None
        assert engine_error("sqlite", PoolTimeout("QueuePool limit reached")) is None
        assert engine_error("sqlite", sqlite3.ProgrammingError("Incorrect number of bindings supplied")) is None
        assert engine_error_data(SQLITE, OSError("disk")) is None

    def test_equal_codes_give_equal_data_in_one_member_order(self, tmp_path: pathlib.Path) -> None:
        first = engine_error("sqlite", _busy(tmp_path, "one.db"))
        second = engine_error("sqlite", _busy(tmp_path, "two.db"))
        assert first is not None and second is not None
        assert first.as_data() == second.as_data() == _SQLITE_BUSY
        assert repr(first.as_data()) == repr(second.as_data())
        assert list(first.as_data()) == ["dialect", "code", "name"]
        postgres = engine_error("postgresql", _PgError("40P01"))
        assert postgres is not None
        assert list(postgres.as_data()) == ["dialect", "sqlstate"]
        for data in (first.as_data(), postgres.as_data()):
            assert list(json.loads(json.dumps(data))) == list(data)
            assert json.loads(json.dumps(data)) == data

    def test_an_exhausted_conflict_names_the_link_that_was_retryable(self, tmp_path: pathlib.Path) -> None:
        deadlock = DBAPIError("SELECT 1", None, _PgError("40P01"))
        aborted = DBAPIError("RELEASE SAVEPOINT", None, _PgError("25P02"))
        aborted.__context__ = deadlock
        assert retryable_link(POSTGRESQL, aborted) is deadlock
        assert engine_error_data(POSTGRESQL, _stale_from(aborted)) == {
            ENGINE_ERROR_KEY: {"dialect": "postgresql", "sqlstate": "40P01"}
        }
        deepest: BaseException = deadlock
        for _ in range(4):
            outer = DBAPIError("RELEASE SAVEPOINT", None, _PgError("25P02"))
            outer.__context__ = deepest
            deepest = outer
        assert retryable_link(POSTGRESQL, deepest) is None
        assert engine_error_data(POSTGRESQL, StaleSnapshot("a guard saw a rival")) is None
        guard = _stale_from(DBAPIError("INSERT", None, _unique(tmp_path)))
        assert engine_error_data(SQLITE, guard) is None


# ---------------------------------------------------------------------------
# Classified failures on a SQLite store
# ---------------------------------------------------------------------------


class TestClassifiedFailures:
    async def test_every_branch_of_the_classifier_carries_the_field(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        host = storage._host
        busy = DBAPIError("SELECT 1", None, _busy(tmp_path))
        monkeypatch.setattr(host._dialect, "is_disconnect", lambda *_: True)
        lost = host.classify_failure(busy, context="read")
        assert (lost.kind, lost.retryable) == (ErrorKind.backend_unavailable, True)
        assert lost.data == {ENGINE_ERROR_KEY: _SQLITE_BUSY}
        monkeypatch.undo()
        too_big = sqlite3.DataError("string or blob too big")
        too_big.sqlite_errorcode = 18
        too_big.sqlite_errorname = "SQLITE_TOOBIG"
        large = host.classify_failure(DataError("INSERT", None, too_big), context="write")
        assert (large.kind, large.retryable) == (ErrorKind.unsupported, False)
        assert large.data == {ENGINE_ERROR_KEY: {"dialect": "sqlite", "code": 18, "name": "SQLITE_TOOBIG"}}
        defect = host.classify_failure(ProgrammingError("SELEC", None, _PgError("42601")), context="read")
        assert (defect.kind, defect.retryable) == (ErrorKind.internal, False)
        assert defect.data == {ENGINE_ERROR_KEY: {"dialect": "sqlite", "sqlstate": "42601"}}
        missing = host.classify_failure(OperationalError(_MISSING, None, _missing_table(tmp_path)), context="read")
        assert (missing.kind, missing.retryable) == (ErrorKind.unavailable, True)
        assert missing.data == {ENGINE_ERROR_KEY: _SQLITE_ERROR}
        assert host.classify_failure(OSError("disk"), context="read").data is None
        await storage.close()

    async def test_a_read_the_engine_refuses_carries_its_code(self, tmp_path: pathlib.Path) -> None:
        for storage in (DatabaseStorage(url=_url(tmp_path)), InMemoryStorage()):
            await storage.first_touch()
            rewrite = _rewrite(storage._host.engine, _MISSING)
            result = await storage.read(path=Path("/a.txt"))
            [error] = result.errors
            assert (error.kind, error.retryable) == (ErrorKind.unavailable, True)
            assert error.data == {ENGINE_ERROR_KEY: _SQLITE_ERROR}
            assert rewrite["seen"] == 1
            fs = AsyncVirtualFileSystem(storage=storage)
            mounted = await fs.read("/a.txt")
            [error] = mounted.errors
            assert error.data == {ENGINE_ERROR_KEY: _SQLITE_ERROR}
            assert Rows[Observation].from_payload(mounted.to_payload()) == mounted
            rewrite["armed"] = False
            await fs.close()

    async def test_a_write_that_outlives_its_retries_on_busy_carries_sqlite_busy(self, tmp_path: pathlib.Path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        storage._host._retry_base_delay = 0
        failing = _raising(storage._host.engine, _busy(tmp_path))
        result = await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        [error] = result.errors
        assert (error.kind, error.retryable) == (ErrorKind.conflict, True)
        assert "write kept losing to concurrent changes" in error.message
        assert error.data == {ENGINE_ERROR_KEY: _SQLITE_BUSY}
        assert failing["seen"] == 4
        failing["armed"] = False
        assert (await storage.stat(path=Path("/a.txt"))).errors[0].kind == ErrorKind.not_found
        await storage.close()

    async def test_a_read_and_first_touch_that_outlive_their_retries_carry_the_field(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        busy = OperationalError("BEGIN IMMEDIATE", None, _busy(tmp_path))

        async def exhausted(fn: object) -> Rows[Observation]:
            raise StaleSnapshot("a retryable engine conflict outlived 4 attempts") from busy

        touched = DatabaseStorage(url=_url(tmp_path))
        await touched.first_touch()
        monkeypatch.setattr(touched._host, "with_retry", exhausted)
        [error] = (await touched.stat(path=Path("/"))).errors
        assert (error.kind, error.data) == (ErrorKind.conflict, {ENGINE_ERROR_KEY: _SQLITE_BUSY})
        await touched.close()
        untouched = DatabaseStorage(url=_url(tmp_path))
        monkeypatch.setattr(untouched._host, "with_retry", exhausted)
        [error] = (await untouched.stat(path=Path("/"))).errors
        assert (error.kind, error.data) == (ErrorKind.conflict, {ENGINE_ERROR_KEY: _SQLITE_BUSY})
        assert "first touch kept losing to concurrent changes" in error.message
        await untouched.close()

    async def test_a_refused_batch_carries_the_field_once(self, tmp_path: pathlib.Path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        rewrite = _rewrite(storage._host.engine, _MISSING)
        entries = [Entry(path=Path(f"/d/{index}.txt"), content="x") for index in range(100)]
        result = await storage.write(entries=entries)
        [error] = result.errors
        assert error.data == {ENGINE_ERROR_KEY: _SQLITE_ERROR}
        assert result.rows == ()
        rewrite["armed"] = False
        assert (await storage.stat(path=Path("/d/0.txt"))).errors[0].kind == ErrorKind.not_found
        await storage.close()

    async def test_the_other_classified_sites_carry_the_field(self, tmp_path: pathlib.Path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        busy = OperationalError("BEGIN IMMEDIATE", None, _busy(tmp_path))
        store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{tmp_path}/k.db", label="k.db"))
        denied = ProgrammingError("CREATE TABLE", None, _PgError("42501"))
        refusal = store._classify(denied)
        assert refusal.data == {ENGINE_ERROR_KEY: {"dialect": "sqlite", "sqlstate": "42501"}}
        held = store._unavailable(_stale_from(busy)).error
        assert (held.kind, held.retryable) == (ErrorKind.unavailable, True)
        assert held.data == {ENGINE_ERROR_KEY: _SQLITE_BUSY}
        await store.close()
        assert host.classify_failure(_stale_from(StaleSnapshot("a guard")), context="read").data is None
        await storage.close()


# ---------------------------------------------------------------------------
# No message text reaches the field
# ---------------------------------------------------------------------------


_AUTHORITIES = [
    pytest.param(Authority.system(), id="system"),
    pytest.param(Authority.of(Principal("alice")), id="named"),
    pytest.param(Authority.anonymous(), id="anonymous"),
]


class TestTheFieldHoldsNoMessageText:
    @pytest.mark.parametrize("authority", _AUTHORITIES)
    async def test_no_message_text_reaches_the_field(self, tmp_path: pathlib.Path, authority: Authority) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        leaky = f'SELECT * FROM "{_TABLE}_{_SECRET}{_LEAKY_PATH}"'
        _rewrite(storage._host.engine, leaky)
        result = await storage.read(path=Path("/a.txt"), authority=authority)
        [error] = result.errors
        assert error.data == {ENGINE_ERROR_KEY: _SQLITE_ERROR}
        shown = repr(error.data) + json.dumps(result.to_payload()["errors"][0].get("data"))
        for secret in (_SECRET, _TABLE, _LEAKY_PATH):
            assert secret not in shown
        floor = engine_error_data(
            SQLITE, _FloorError(sqlstate=_SECRET[:5], sqlite_errorname=f"no such table: {_TABLE}{_LEAKY_PATH}")
        )
        assert floor is None
        await storage.close()


# ---------------------------------------------------------------------------
# The Postgres leg
# ---------------------------------------------------------------------------


def _raise_code(code: str) -> str:
    return f"DO $$BEGIN RAISE EXCEPTION 'forced by a test' USING ERRCODE = '{code}'; END$$"


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
class TestOnPostgres:
    async def test_a_statement_the_engine_refuses_carries_its_sqlstate(self, env_var: str) -> None:
        async with server_storage(env_var) as storage:
            await storage.first_touch()
            _rewrite(storage._host.engine, _MISSING)
            [error] = (await storage.read(path=Path("/a.txt"))).errors
            assert (error.kind, error.retryable) == (ErrorKind.internal, False)
            assert error.data == {ENGINE_ERROR_KEY: {"dialect": "postgresql", "sqlstate": "42P01"}}

    async def test_a_fatal_engine_code_is_unavailable_with_its_sqlstate(self, env_var: str) -> None:
        async with server_storage(env_var) as storage:
            await storage.first_touch()
            _rewrite(storage._host.engine, _raise_code("58030"))
            [error] = (await storage.read(path=Path("/a.txt"))).errors
            assert (error.kind, error.retryable) == (ErrorKind.unavailable, True)
            assert error.data == {ENGINE_ERROR_KEY: {"dialect": "postgresql", "sqlstate": "58030"}}

    @pytest.mark.parametrize("verb", ["stat", "write"])
    async def test_a_forced_deadlock_code_that_outlives_the_retries_is_a_conflict_with_40p01(
        self, env_var: str, verb: str
    ) -> None:
        async with server_storage(env_var) as storage:
            await storage.first_touch()
            storage._host._retry_base_delay = 0
            rewrite = _rewrite(storage._host.engine, _raise_code("40P01"))
            if verb == "stat":
                result = await storage.stat(path=Path("/"))
            else:
                result = await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
            [error] = result.errors
            assert (error.kind, error.retryable) == (ErrorKind.conflict, True)
            assert error.data == {ENGINE_ERROR_KEY: {"dialect": "postgresql", "sqlstate": "40P01"}}
            assert rewrite["seen"] == 4
