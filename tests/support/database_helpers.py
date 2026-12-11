"""Shared helpers for the database-backend test files.

The per-module suites under ``tests/storage/database/`` all build the
same sqlite URL, and several of them need the same doubles: a driver
error the retry classifier recognizes, and a session whose UPDATEs
answer with canned RETURNING rows (the VALUES-join arm sqlite cannot
execute). Helpers used by a single file stay in that file.
"""

from __future__ import annotations

import asyncio
import functools
import pathlib
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from sqlalchemy import Select, event, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql.asyncpg import AsyncAdapt_asyncpg_dbapi
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.paths import Path, trash_path_of
from vfs.results.kinds import ENGINE_ERROR_KEY
from vfs.storage.backends.database import DatabaseStorage, schemas
from vfs.storage.backends.database.staging import PreImage, StagedEntry

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

    import pytest
    from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession
    from sqlalchemy.pool import QueuePool

    from vfs.authority import Authority
    from vfs.models import Change
    from vfs.results import Rows
    from vfs.storage.backends.database.staging import PersistenceState


# ---------------------------------------------------------------------------
# Mount URLs
# ---------------------------------------------------------------------------


def _url(tmp_path: pathlib.Path) -> str:
    """A mount URL under *tmp_path*, already provisioned: first touch adopts instead of creating.

    The file is a copy of one template provisioned once per process, so a
    test pays a 0.2 ms copy rather than the 94-statement schema build.
    Two calls on one *tmp_path* name the same file, as before. A test that
    proves provisioning itself takes :func:`_fresh_url`.
    """
    target = tmp_path / "vfs.sqlite"
    if not target.exists():
        shutil.copy(_template(), target)
    return f"sqlite+aiosqlite:///{target}"


def _fresh_url(tmp_path: pathlib.Path) -> str:
    """A mount URL under *tmp_path* with no file behind it: first touch provisions from nothing."""
    return f"sqlite+aiosqlite:///{tmp_path}/vfs.sqlite"


# ---------------------------------------------------------------------------
# Removing for good
# ---------------------------------------------------------------------------


async def purge(storage: DatabaseStorage, path: str, *, authority: Authority | None = None) -> Rows[Change]:
    """Delete the live row at *path* and destroy its trash path: the two calls that remove a live tree for good."""
    deleted = await storage.delete(path=Path(path), authority=authority)
    assert deleted.success is True, deleted.errors
    return await storage.destroy(path=Path(trash_path_of(path)), authority=authority)


@functools.cache
def _template() -> pathlib.Path:
    """The provisioned sqlite file every `_url` copies, built once per process on a private thread.

    A private thread because the first caller is usually inside a running
    loop, where ``asyncio.run`` is refused; the template's own loop lives
    and dies on that thread.
    """
    target = pathlib.Path(tempfile.mkdtemp(prefix="vfs-template-")) / "vfs.sqlite"

    async def provision() -> None:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{target}")
        assert (await storage.first_touch()).success, "the template must provision cleanly"
        await storage.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, provision()).result()
    return target


# ---------------------------------------------------------------------------
# A test's own writing transaction
# ---------------------------------------------------------------------------


async def begin_as_writer(session: AsyncSession) -> AsyncConnection:
    """Begin *session*'s transaction as a verb's writer does, ``BEGIN IMMEDIATE`` on SQLite; its first statement.

    A plain ``BEGIN`` takes SQLite's write lock only at its first write. A
    transaction that has read by then is refused at once with ``database
    is locked`` if another connection committed after that read, such as
    the host's background statistics pass, and no busy wait runs. A
    writer's ``BEGIN IMMEDIATE`` takes the lock first and waits for it.
    Every session a test opens by hand and writes through begins here;
    ``tests/conftest.py`` fails a test whose plain transaction reads and
    then writes. Off SQLite the option changes nothing.
    """
    return await session.connection(execution_options={"vfs_writer": True})


def writer_engine(engine: AsyncEngine) -> AsyncEngine:
    """*engine*, every transaction of which begins as a verb's writer does: ``writer_engine(e).begin()``.

    The connection-level counterpart of :func:`begin_as_writer`, for a test
    that writes through ``engine.begin()`` rather than a session.
    """
    return engine.execution_options(vfs_writer=True)


async def backend_pid(session: AsyncSession) -> int:
    """The Postgres backend that serves *session*'s connection."""
    return int((await session.execute(text("SELECT pg_backend_pid()"))).scalar_one())


async def end_backend(url: str, pid: int) -> bool:
    """End the Postgres backend *pid* from a short-lived engine on *url*, waiting until it has exited.

    The role that owns a backend may end it with no other privilege, so
    the leg's own role ends its own writer. Returns what the server says.
    """
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            ended = await conn.execute(text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid})
            return bool(ended.scalar_one())
    finally:
        await engine.dispose()


async def end_connection(session: AsyncSession, url: str | None) -> None:
    """Lose *session*'s connection as its engine can be made to: close SQLite's driver connection when *url* is
    ``None``, else end its Postgres backend from the server at *url*."""
    if url is None:
        raw = await (await session.connection()).get_raw_connection()
        driver = raw.driver_connection
        assert driver is not None
        await driver.close()
        return
    assert await end_backend(url, await backend_pid(session))


UNBOUNDED_BUSY_MILLISECONDS = 2**31 - 1
"""The largest ``busy_timeout`` SQLite takes, about 24 days: a wait no test reaches before its own deadline."""


def _waits_out_every_lock(storage: DatabaseStorage) -> None:
    """Make each connection *storage* checks out wait on a rival's write lock for as long as the rival holds it.

    A write of thousands of files holds the file's lock for seconds, and
    for longer on a loaded machine, past the shipped five-second
    ``busy_timeout`` and its retries. A test of two crossing writers waits
    on the rival's commit, and the run's own deadline bounds that wait.
    """

    @event.listens_for(storage._host.engine.sync_engine, "checkout")
    def patient(dbapi_connection, record, proxy) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute(f"PRAGMA busy_timeout = {UNBOUNDED_BUSY_MILLISECONDS}")
        cursor.close()


# ---------------------------------------------------------------------------
# The allow-list seam, as a verb module calls it
# ---------------------------------------------------------------------------


class AllowListSpy:
    """Stands in for a verb module's ``allow_list_ids``: records each list's size, and voids the list on demand.

    ``sizes`` holds one entry a call, ``None`` where the seam built no
    list. With ``void`` set the verb is handed ``None`` whatever the seam
    built, the call the allow-list must answer the same as.
    """

    def __init__(self, module: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
        self._real = module.allow_list_ids
        self.sizes: list[int | None] = []
        self.void = False
        monkeypatch.setattr(module, "allow_list_ids", self)

    async def __call__(self, *args: Any, **kwargs: Any) -> list[int] | None:
        allow = await self._real(*args, **kwargs)
        self.sizes.append(None if allow is None else len(allow))
        return None if self.void else allow


# ---------------------------------------------------------------------------
# Driver-error doubles
# ---------------------------------------------------------------------------


class _SqliteError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__("locked")
        self.sqlite_errorcode = code


class UnwrappedDriverError(Exception):
    """A driver's own exception carrying a SQLSTATE, as one raised at connect reaches vfs: never wrapped."""

    def __init__(self, code: str) -> None:
        super().__init__(f"error {code}")
        self.sqlstate = code


def engine_code(dialect: str, sqlstate: str) -> dict[str, object]:
    """The engine's code as a classified failure carries it in ``data``, for a driver error naming *sqlstate*."""
    return {ENGINE_ERROR_KEY: {"dialect": dialect, "sqlstate": sqlstate}}


def asyncpg_error(code: str, statement: str = "SELECT 1") -> DBAPIError:
    """A driver error for SQLSTATE *code* in the class the asyncpg adapter raises for it, wrapped by SQLAlchemy.

    Class 42 is a ``ProgrammingError``, class 23 an ``IntegrityError``,
    and any other code the adapter's plain ``Error`` under ``DBAPIError``.
    """
    origin: Exception
    wrapper: type[DBAPIError]
    if code.startswith("42"):
        origin, wrapper = AsyncAdapt_asyncpg_dbapi.ProgrammingError(f"error {code}"), ProgrammingError
    elif code.startswith("23"):
        origin, wrapper = AsyncAdapt_asyncpg_dbapi.IntegrityError(f"error {code}"), IntegrityError
    else:
        origin, wrapper = AsyncAdapt_asyncpg_dbapi.Error(f"error {code}"), DBAPIError
    origin.pgcode = origin.sqlstate = code  # ty: ignore[unresolved-attribute]
    return wrapper(statement, None, origin)


# ---------------------------------------------------------------------------
# The schema step of first touch, traced
# ---------------------------------------------------------------------------

COMMIT = "<COMMIT>"
ROLLBACK = "<ROLLBACK>"
STEP = "<SCHEMA STEP>"
"""The marks a trace holds beside the statements: a commit, a rollback, and a call of the schema step."""


def trace_of(engine: AsyncEngine) -> list[str]:
    """Every statement *engine* sends from now on, upper-cased, with a mark where each commit and rollback falls."""
    trace: list[str] = []
    sync = engine.sync_engine

    @event.listens_for(sync, "before_cursor_execute")
    def statement(_conn: Any, _cursor: Any, sql: str, *_rest: Any) -> None:
        trace.append(sql.lstrip().upper())

    @event.listens_for(sync, "commit")
    def commit(_conn: Any) -> None:
        trace.append(COMMIT)

    @event.listens_for(sync, "rollback")
    def rollback(_conn: Any) -> None:
        trace.append(ROLLBACK)

    return trace


def spy_on_the_schema_step(
    monkeypatch: pytest.MonkeyPatch, module: ModuleType, engine: AsyncEngine, trace: list[str]
) -> list[tuple[int, list[str]]]:
    """Each call of *module*'s ``ensure_schema``, as the connections *engine*'s pool had out and *trace* so far.

    The spy marks the call in *trace* and runs the real step.
    """
    calls: list[tuple[int, list[str]]] = []

    async def spy(*args: Any) -> Any:
        calls.append((cast("QueuePool", engine.sync_engine.pool).checkedout(), list(trace)))
        trace.append(STEP)
        return await schemas.ensure_schema(*args)

    monkeypatch.setattr(module, "ensure_schema", spy)
    return calls


def ended_after(trace: list[str], opening: str) -> bool:
    """Whether a rollback is in *trace* after the first statement that begins with *opening*."""
    start = next(index for index, sql in enumerate(trace) if sql.startswith(opening))
    return ROLLBACK in trace[start:]


def starting(trace: list[str], prefix: str) -> list[str]:
    """The statements of *trace* that begin with *prefix*."""
    return [sql for sql in trace if sql.startswith(prefix)]


# ---------------------------------------------------------------------------
# Session doubles for the arms sqlite cannot execute
# ---------------------------------------------------------------------------


class _CannedReturning:
    """Result double: canned RETURNING mappings, iterable as row objects."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows

    def mappings(self) -> list[dict[str, object]]:
        return self._rows

    def all(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(**row) for row in self._rows]

    def __iter__(self) -> Iterator[SimpleNamespace]:
        return iter(SimpleNamespace(**row) for row in self._rows)

    @property
    def rowcount(self) -> int:
        return len(self._rows)


class _ReturningSession:
    """Session double for the VALUES-join arm SQLite cannot execute.

    UPDATE statements answer with the canned RETURNING rows; the guard
    miss re-probe (a SELECT) answers with *probed*.
    """

    def __init__(self, returned: list[dict[str, object]], probed: list[dict[str, object]] | None = None) -> None:
        self.returned = returned
        self.probed = probed if probed is not None else []
        self.statements: list[Any] = []

    def get_bind(self) -> SimpleNamespace:
        # A real dialect so probe statements compile; flags declared as
        # the double intends, independent of the driver's own defaults.
        dialect = postgresql.dialect()
        dialect.update_returning = True
        dialect.update_returning_multifrom = True
        dialect.supports_sane_rowcount = True
        dialect.supports_sane_multi_rowcount = False
        return SimpleNamespace(dialect=dialect)

    async def execute(self, stmt: Any, params: Any = None) -> _CannedReturning:
        self.statements.append(stmt)
        if isinstance(stmt, Select):
            return _CannedReturning(self.probed)
        return _CannedReturning(self.returned)


# ---------------------------------------------------------------------------
# Staged material
# ---------------------------------------------------------------------------


def _staged_material(path: str, entry_id: str, *, persistence: PersistenceState = "update") -> StagedEntry:
    return StagedEntry(
        path=Path(path),
        parent=Path("/"),
        kind="file",
        persistence=persistence,
        entry_id=entry_id,
        content="mine",
        base=PreImage(version=1),
        version=2,
    )
