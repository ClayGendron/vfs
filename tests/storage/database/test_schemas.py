"""The schema step of first touch and the refusals it names, on a recording stand-in for the session factory.

The stand-in records each session it opens, each ``run_sync`` and
``execute`` on its connection and each ``commit``; ``run_sync`` runs the
step's existence test on a real SQLite connection, where ``main`` is
present and any other name is absent. Driver errors are built in the
class SQLAlchemy's asyncpg adapter raises for each code.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, ProgrammingError
from ulid import ULID

from tests.support.database_helpers import UnwrappedDriverError, asyncpg_error, begin_as_writer, engine_code
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import trash_history as trash_history_module
from vfs.storage.backends.database.dialects import GENERIC, POSTGRESQL, SQLITE
from vfs.storage.backends.database.schemas import (
    ensure_schema,
    first_touch_refusal,
    is_missing_schema,
    is_unwrapped_privilege_refusal,
    named_schema,
    schema_step_due,
    table_refusal,
)

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable, Iterator

    from sqlalchemy import Connection
    from sqlalchemy.engine import Dialect
    from sqlalchemy.ext.asyncio import AsyncSession


# Postgres as SQLAlchemy models it before a connection, its identifier limit 63 bytes.
_POSTGRES = postgresql.dialect()


class _Connection:
    """A connection that records the step's statements and runs its existence test on SQLite."""

    def __init__(self, sync: Connection, raises: BaseException | None) -> None:
        self.sync = sync
        self.raises = raises
        self.run_syncs: list[Callable[..., Any]] = []
        self.executed: list[Any] = []
        self.nested = 0

    async def run_sync(self, fn: Callable[..., Any], *args: Any) -> Any:
        self.run_syncs.append(fn)
        return fn(self.sync, *args)

    async def execute(self, statement: Any) -> None:
        self.executed.append(statement)
        if self.raises is not None:
            raise self.raises

    def begin_nested(self) -> None:
        self.nested += 1


class _Session:
    def __init__(self, connection: _Connection) -> None:
        self.conn = connection
        self.options: list[dict[str, Any]] = []
        self.commits = 0

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def connection(self, **options: Any) -> _Connection:
        self.options.append(options)
        return self.conn

    async def commit(self) -> None:
        self.commits += 1


class _Sessions:
    """A session factory that records each session it opens."""

    def __init__(self, sync: Connection, raises: BaseException | None = None) -> None:
        self.sync = sync
        self.raises = raises
        self.opened: list[_Session] = []

    def __call__(self) -> AsyncSession:
        session = _Session(_Connection(self.sync, self.raises))
        self.opened.append(session)
        return cast("AsyncSession", session)


@pytest.fixture
def sync() -> Iterator[Connection]:
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _pg_dialect(default_schema_name: str | None) -> Dialect:
    dialect = postgresql.dialect()
    dialect.default_schema_name = default_schema_name
    return dialect


# ---------------------------------------------------------------------------
# The step
# ---------------------------------------------------------------------------


async def test_no_schema_or_no_declaration_opens_nothing(sync: Connection) -> None:
    """Guards: a schema statement or a session on SQLite, the floor, or a mount that names no schema."""
    cases = [(POSTGRESQL, None), (SQLITE, "vfs"), (GENERIC, "vfs")]
    for profile, schema in cases:
        sessions = _Sessions(sync)
        assert await ensure_schema(sessions, profile, _POSTGRES, schema) is None
        assert sessions.opened == []
    assert [schema_step_due(profile, _POSTGRES, schema) for profile, schema in cases] == [False] * 3
    assert schema_step_due(POSTGRESQL, _POSTGRES, "vfs") is True


async def test_a_name_longer_than_the_engines_identifier_limit_is_never_made(sync: Connection) -> None:
    """Guards: a schema made under the engine's truncation of its name, which the tables never reach."""
    limit = _POSTGRES.max_identifier_length
    assert schema_step_due(POSTGRESQL, _POSTGRES, "x" * limit) is True
    assert schema_step_due(POSTGRESQL, _POSTGRES, "x" * (limit + 1)) is False
    assert schema_step_due(POSTGRESQL, _POSTGRES, "é" * (limit // 2 + 1)) is False
    sessions = _Sessions(sync)
    assert await ensure_schema(sessions, POSTGRESQL, _POSTGRES, "x" * (limit + 1)) is None
    assert sessions.opened == []


async def test_a_present_schema_is_tested_and_never_made(sync: Connection) -> None:
    """Guards: an unconditional ``CREATE SCHEMA``, which Postgres refuses a role without database ``CREATE``."""
    sessions = _Sessions(sync)
    assert await ensure_schema(sessions, POSTGRESQL, _POSTGRES, "main") is None
    (session,) = sessions.opened
    assert (len(session.conn.run_syncs), session.conn.executed, session.commits) == (1, [], 0)


async def test_an_absent_schema_gets_one_quoted_statement_and_one_commit(sync: Connection) -> None:
    """Guards: a schema statement vfs formats itself, a step that never commits, or one inside a savepoint."""
    sessions = _Sessions(sync)
    assert await ensure_schema(sessions, POSTGRESQL, _POSTGRES, "Mixed Case") is None
    (session,) = sessions.opened
    (statement,) = session.conn.executed
    assert str(statement.compile(dialect=postgresql.dialect())) == 'CREATE SCHEMA IF NOT EXISTS "Mixed Case"'
    assert (session.options, session.commits, session.conn.nested) == ([{}], 1, 0)


async def test_a_rival_that_made_the_schema_first_is_benign(sync: Connection) -> None:
    """Guards: a rival's committed schema failing this first touch, or any integrity failure swallowed with it."""
    sessions = _Sessions(sync, raises=asyncpg_error("23505", "CREATE SCHEMA"))
    assert await ensure_schema(sessions, POSTGRESQL, _POSTGRES, "Mixed Case") is None
    assert sessions.opened[0].commits == 0
    with pytest.raises(IntegrityError):
        await ensure_schema(
            _Sessions(sync, raises=asyncpg_error("23503", "CREATE SCHEMA")), POSTGRESQL, _POSTGRES, "Mixed Case"
        )


async def test_a_role_that_may_not_make_the_schema_is_refused_naming_it_and_create(sync: Connection) -> None:
    """Guards: a refused ``CREATE SCHEMA`` read as an internal defect, as retryable, or naming no schema."""
    sessions = _Sessions(sync, raises=asyncpg_error("42501", "CREATE SCHEMA"))
    refusal = await ensure_schema(sessions, POSTGRESQL, _POSTGRES, "Mixed Case")
    assert refusal is not None
    assert (refusal.kind, refusal.retryable) == (ErrorKind.unavailable, False)
    assert refusal.data == {"schema": "Mixed Case", "privilege": "CREATE", **engine_code("postgresql", "42501")}
    assert "grant this role CREATE on the database" in refusal.message
    assert sessions.opened[0].commits == 0


async def test_any_other_failure_of_the_statement_propagates(sync: Connection) -> None:
    """Guards: a statement defect swallowed by the step instead of reaching the classifier."""
    with pytest.raises(ProgrammingError):
        await ensure_schema(
            _Sessions(sync, raises=asyncpg_error("42601", "CREATE SCHEMA")), POSTGRESQL, _POSTGRES, "Mixed Case"
        )


# ---------------------------------------------------------------------------
# The refusals
# ---------------------------------------------------------------------------


def test_a_privilege_refused_at_connect_is_read_off_the_drivers_own_error() -> None:
    """Guards: a wrapped error read twice, another code read as a refusal, or the code read off a class."""
    assert is_unwrapped_privilege_refusal(UnwrappedDriverError("42501")) is True
    psycopg2_shaped = Exception("permission denied")
    psycopg2_shaped.pgcode = "42501"  # ty: ignore[missing-attribute]
    assert is_unwrapped_privilege_refusal(psycopg2_shaped) is True
    others = [asyncpg_error("42501"), UnwrappedDriverError("53300"), Exception("42501")]
    assert [is_unwrapped_privilege_refusal(exc) for exc in others] == [False] * 3


def test_a_missing_schema_is_read_from_its_sqlstate() -> None:
    """Guards: a missing schema told from a missing table, a refused privilege, or SQLite's generic code."""
    assert is_missing_schema(UnwrappedDriverError("3F000")) is True
    assert is_missing_schema(asyncpg_error("3F000")) is True
    refused = [UnwrappedDriverError("42P01"), UnwrappedDriverError("42501"), sqlite3.OperationalError("no such table")]
    assert [is_missing_schema(exc) for exc in refused] == [False] * 3


def test_first_touch_refusal_reads_privilege_and_missing_schema_only() -> None:
    """Guards: a privilege or missing-schema refusal read as internal or retryable, a guessed privilege, or an
    empty mapping where no key is written."""
    denied = first_touch_refusal(asyncpg_error("42501", "SELECT"), "vfs", POSTGRESQL)
    assert denied is not None
    carried = {"schema": "vfs", **engine_code("postgresql", "42501")}
    assert (denied.kind, denied.retryable, denied.data) == (ErrorKind.unavailable, False, carried)
    missing = first_touch_refusal(asyncpg_error("3F000", "SELECT"), "vfs", POSTGRESQL)
    assert missing is not None
    carried = {"schema": "vfs", **engine_code("postgresql", "3F000")}
    assert (missing.kind, missing.retryable, missing.data) == (ErrorKind.unavailable, False, carried)
    unnamed = first_touch_refusal(asyncpg_error("3F000", "CREATE TABLE"), None, POSTGRESQL)
    assert unnamed is not None
    assert (unnamed.kind, unnamed.retryable) == (ErrorKind.unavailable, False)
    assert unnamed.data == engine_code("postgresql", "3F000")
    # A code read off a driver's first argument names no schema and carries no engine field: no key is written.
    bare = first_touch_refusal(Exception("42501", "permission denied"), None, GENERIC)
    assert bare is not None
    assert bare.data is None
    refused = [first_touch_refusal(asyncpg_error(code, "SELECT"), "vfs", POSTGRESQL) for code in ("42601", "40001")]
    assert refused == [None] * 2
    create = asyncpg_error("42501", "CREATE TABLE")
    tables = table_refusal(create, "vfs", POSTGRESQL)
    assert (tables.kind, tables.retryable) == (ErrorKind.unavailable, False)
    assert tables.data == {"schema": "vfs", "privilege": "CREATE", **engine_code("postgresql", "42501")}
    assert "grant it CREATE on that schema" in tables.message
    assert table_refusal(create, None, POSTGRESQL).data == {"privilege": "CREATE", **engine_code("postgresql", "42501")}


async def test_a_schema_refusal_carries_the_engines_code_after_its_own_keys(sync: Connection) -> None:
    """Guards: a schema refusal with no engine code, or the code ahead of the refusal's own keys."""
    sessions = _Sessions(sync, raises=asyncpg_error("42501", "CREATE SCHEMA"))
    step = await ensure_schema(sessions, POSTGRESQL, _POSTGRES, "Mixed Case")
    tables = table_refusal(asyncpg_error("42501", "CREATE TABLE"), "vfs", POSTGRESQL)
    missing = first_touch_refusal(asyncpg_error("3F000", "SELECT"), "vfs", POSTGRESQL)
    assert step is not None and missing is not None
    assert step.data is not None and tables.data is not None and missing.data is not None
    for refusal in (step.data, tables.data):
        assert list(refusal) == ["schema", "privilege", "vfs.engine_error"]
        assert refusal["vfs.engine_error"] == {"dialect": "postgresql", "sqlstate": "42501"}
    assert list(missing.data) == ["schema", "vfs.engine_error"]
    assert missing.data["vfs.engine_error"] == {"dialect": "postgresql", "sqlstate": "3F000"}


def test_every_refusal_reads_as_a_sentence_with_and_without_a_schema_name() -> None:
    """Guards: a detail that begins with its parenthesis, or one that reads wrong where no schema is known."""
    refusals = {
        (code, schema): first_touch_refusal(asyncpg_error(code, "SELECT"), schema, POSTGRESQL)
        for code in ("42501", "3F000")
        for schema in ("vfs_demo", None)
    }
    for schema in ("vfs_demo", None):
        refusals["tables", schema] = table_refusal(asyncpg_error("42501", "CREATE TABLE"), schema, POSTGRESQL)
    for (_kind, schema), refusal in refusals.items():
        assert refusal is not None
        detail = refusal.message.removeprefix("Unavailable: ")
        assert detail[:1].isalpha(), detail
        assert ("vfs_demo" in detail) is (schema is not None), detail
    unnamed = refusals["3F000", None]
    assert unnamed is not None
    assert (
        unnamed.message
        == "Unavailable: no schema on this role's search path exists; create one, or name one with schema="
    )


def test_the_schema_named_is_the_argument_else_the_dialects_default() -> None:
    """Guards: a refusal naming a constant of vfs's in place of the schema the tables were headed for."""
    assert named_schema("vfs", _pg_dialect("public")) == "vfs"
    assert named_schema(None, _pg_dialect("public")) == "public"
    assert named_schema(None, _pg_dialect(None)) is None


async def test_each_history_lookup_reads_its_index(tmp_path: pathlib.Path) -> None:
    """Every trash-history lookup and every remove_expired statement uses its index with no scans or temp sorts."""
    db_file = tmp_path / "trash_history_plans.db"
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{db_file}")
    assert (await storage.first_touch()).success is True
    tables = storage._host.tables
    base = datetime(2025, 1, 1, tzinfo=UTC)
    sample_entry_id: str | None = None
    sample_path = "/reports/doc_00.md"

    # Seed 30 changes across distinct actors, subjects, paths, and entries so SQLite's planner uses statistics.
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        for i in range(30):
            who = Authority.on_behalf_of(
                {Principal(f"user{i % 6}@example.com"), Principal("shared@example.com")},
                actor=Principal(f"actor{i % 5}@example.com", kind="service"),
            )
            ts = base + timedelta(seconds=i)
            change = trash_history_module.change_row("delete", who, ts)
            cid = str(change["change_id"])
            eid = str(ULID())
            path = f"/reports/doc_{i:02d}.md"
            if i == 0:
                sample_entry_id = eid
            await trash_history_module.record(
                session,
                tables,
                change,
                trash_history_module.subject_rows(cid, who),
                trash_history_module.file_rows(cid, [{"entry_id": eid, "kind": "file", "path": path}]),
            )
        await session.commit()
    assert sample_entry_id is not None

    # Also exercise a real delete to confirm the live write path lands rows with the same schema.
    assert (await storage.write(entries=[Entry(path=Path("/live/a.txt"), content="a")], parents=True)).success is True
    assert (await storage.delete(path=Path("/live/a.txt"))).success is True

    storage._host.request_analysis()
    await storage._host.settle_statistics()

    h, s, e = tables.trash_history, tables.trash_history_subjects, tables.trash_history_entries
    lookups: list[tuple[str, Any, str]] = [
        (
            "actor",
            select(h.c.change_id, h.c.verb).where(h.c.actor == "actor0@example.com").order_by(h.c.change_id),
            "ix_vfs_trash_history_actor",
        ),
        (
            "subject",
            select(s.c.change_id).where(s.c.principal_id == "user0@example.com").order_by(s.c.change_id),
            "ix_vfs_trash_history_subjects_principal",
        ),
        (
            "entry_id",
            select(e.c.change_id, e.c.path).where(e.c.entry_id == sample_entry_id).order_by(e.c.change_id),
            "ix_vfs_trash_history_entries_entry",
        ),
        (
            "path_eq",
            select(e.c.change_id, e.c.entry_id).where(e.c.path == sample_path).order_by(e.c.change_id),
            "ix_vfs_trash_history_entries_path",
        ),
        (
            "path_prefix",
            select(e.c.change_id, e.c.path)
            .where(e.c.path >= "/reports/", e.c.path < "/reports0")
            .order_by(e.c.path, e.c.change_id),
            "ix_vfs_trash_history_entries_path",
        ),
    ]

    captured: list[tuple[str, Any]] = []

    def spy(_conn: Any, _cur: Any, sql: str, params: Any, *_rest: Any) -> None:
        if "vfs_trash_history" in sql:
            captured.append((sql, params))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", spy)
    try:
        # Run each trash-history lookup so SQLAlchemy binds real ULIDKey bytes, then run two remove_expired slices
        # (len(peek) == 2 and len(peek) < 2) inside a rolled-back transaction so table stats hold.
        async with storage._host.session_factory() as session:
            for _label, stmt, _idx in lookups:
                await session.execute(stmt)
        lookup_captured = list(captured)
        captured.clear()

        cutoff = base + timedelta(seconds=12)
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            first = await trash_history_module.remove_expired(session, tables, cutoff, limit=5)
            assert first[:2] == (5, True) and first.resume is not None
            second = await trash_history_module.remove_expired(session, tables, cutoff, limit=10, resume=first.resume)
            assert second == trash_history_module.ExpiredHistory(7, False)
            await session.rollback()
        expiry_captured = list(captured)
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", spy)

    assert len(lookup_captured) == len(lookups)
    # 5 statements (probe, peek, 3 deletes) per slice x 2 slices, and the resumed last slice's probe from the start.
    assert len(expiry_captured) == 11

    raw = sqlite3.connect(db_file)
    try:
        for (label, _stmt, expected_index), (sql, params) in zip(lookups, lookup_captured, strict=True):
            details = [row[3] for row in raw.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()]
            assert not any("USE TEMP B-TREE" in d for d in details), (label, sql, details)
            assert not any(d.startswith("SCAN ") for d in details), (label, sql, details)
            assert any(expected_index in d for d in details), (label, expected_index, sql, details)

        for sql, params in expiry_captured:
            details = [row[3] for row in raw.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()]
            assert not any("USE TEMP B-TREE" in d for d in details), (sql, details)
            assert not any(d.startswith("SCAN ") for d in details), (sql, details)
            assert any("SEARCH " in d and ("INDEX" in d or "PRIMARY KEY" in d) for d in details), (sql, details)
    finally:
        raw.close()
    await storage.close()
