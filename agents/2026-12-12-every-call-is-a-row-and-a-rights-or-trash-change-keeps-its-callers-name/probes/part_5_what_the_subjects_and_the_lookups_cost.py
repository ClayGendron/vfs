"""What a child table of subjects and two lookup indexes add to the call log, on SQLite and on Postgres.

Run from the repository root, with a Postgres server at the URL below:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_5_what_the_subjects_and_the_lookups_cost.py``

Each layout is one way to keep a call's row, with its text columns declared and left null. On each engine the
probe fills a layout with ``STANDING`` calls spread over seven days, then writes ``FLUSHES`` more flushes of
1,024 calls each, one transaction a flush, each row a single-row ``INSERT ... ON CONFLICT DO NOTHING`` sent by
the driver's executemany. It prints the median time of a flush, the statements a flush sends, the bytes each
table and index takes for each call, and the time and the plan of four lookups: one day of one ordinary
caller's calls and of one heavy caller's, found by actor and found by subject.

The clock is read here because this is a probe, and no test asserts on it.
"""

import asyncio
import os
import random
import statistics
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

sys.path.insert(0, ".")

from sqlalchemy import BigInteger, Boolean, Column, DateTime, Index, Integer, MetaData, String, Table, Text, event, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine
from ulid import ULID

from vfs.models.rows import MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey
from vfs.storage.backends.database.bulk import bulk_insert

STANDING = int(os.environ.get("PROBE_STANDING", "1000000"))
FLUSH_ROWS = 1_024
FLUSHES = 15
DAYS = 7
USERS = 1_000
HEAVY = 10
HEAVY_SHARE = 0.15
SERVICE_SHARE = 0.30
POSTGRES_URL = os.environ.get("VFS_TEST_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:15419/vfs")
START = datetime(2026, 12, 1, tzinfo=UTC)
STATEMENTS: list[str] = []


@event.listens_for(Engine, "before_cursor_execute")
def _count(_conn: object, _cursor: object, statement: str, *_rest: object) -> None:
    STATEMENTS.append(statement)


@dataclass(frozen=True)
class Layout:
    """One way to keep a call: the id's type, where its subjects go, and which lookups have an index."""

    name: str
    binary_id: bool
    child: bool
    lookups: bool
    time_on_subject: bool = False


LAYOUTS = (
    Layout("text id, subjects as JSON, key and time", binary_id=False, child=False, lookups=False),
    Layout("text id, child table, key and time", binary_id=False, child=True, lookups=False),
    Layout("text id, child table, actor and subject by id", binary_id=False, child=True, lookups=True),
    Layout(
        "text id, child table, actor and subject by time",
        binary_id=False,
        child=True,
        lookups=True,
        time_on_subject=True,
    ),
    Layout("binary id, subjects as JSON, key and time", binary_id=True, child=False, lookups=False),
    Layout(
        "binary id, child table, actor and subject by time",
        binary_id=True,
        child=True,
        lookups=True,
        time_on_subject=True,
    ),
)


def tables(metadata: MetaData, layout: Layout) -> tuple[Table, Table | None]:
    """The call table and, where the layout has one, the table of its subjects."""

    def id_type() -> ULIDKey | BytewiseString:
        return ULIDKey() if layout.binary_id else BytewiseString(26)

    calls = Table(
        "probe_calls",
        metadata,
        Column("call_id", id_type(), primary_key=True),
        Column("parent_call_id", id_type()),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("elapsed_ns", BigInteger),
        Column("verb", String(32), nullable=False),
        Column("status", String(16), nullable=False),
        Column("error_kind", String(64)),
        Column("exit_code", Integer),
        Column("rows", Integer),
        Column("rows_changed", Integer),
        Column("actor", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("actor_kind", String(16), nullable=False),
        Column("provenance", String(16), nullable=False),
        Column("owner_key", BytewiseString(64)),
        Column("source_identity", String(255)),
        Column("mount", BytewiseString(1024)),
        Column("mounts", Integer, nullable=False),
        Column("path", BytewiseString(1024)),
        Column("target", BytewiseString(1024)),
        Column("path_count", Integer, nullable=False),
        Column("paths", Text),
        Column("session_id", BytewiseString(255)),
        Column("job_id", BytewiseString(32)),
        Column("request_key", BytewiseString(255)),
        Column("arguments", Text),
        Column("line", Text),
        Column("stdout", Text),
        Column("stderr", Text),
        Column("stdout_chars", Integer),
        Column("stderr_chars", Integer),
        Column("error_message", Text),
        Column("clipped", Boolean, nullable=False),
        Column("version", Integer),
        Column("vid", BytewiseString(20)),
        Column("entry_id", ULIDKey()),
        Index("ix_probe_calls_started_at", "started_at"),
    )
    if not layout.child:
        calls.append_column(Column("subjects", Text))
    if layout.lookups:
        Index("ix_probe_calls_actor", calls.c.actor, calls.c.started_at)
    if not layout.child:
        return calls, None
    subjects = Table(
        "probe_call_subjects",
        metadata,
        Column("call_id", id_type(), primary_key=True),
        Column("principal_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), primary_key=True),
    )
    if layout.time_on_subject:
        subjects.append_column(Column("started_at", DateTime(timezone=True), nullable=False))
    if layout.lookups:
        second = subjects.c.started_at if layout.time_on_subject else subjects.c.call_id
        Index("ix_probe_call_subjects_principal", subjects.c.principal_id, second)
    return calls, subjects


def user(n: int) -> str:
    return f"user-{n:04d}@example.com"


def make_rows(count: int, first: datetime, span: timedelta, rng: random.Random, layout: Layout) -> tuple[list, list]:
    """*count* calls spread evenly over *span* from *first*, and one subject row for each."""
    calls: list[Mapping[str, object]] = []
    subjects: list[Mapping[str, object]] = []
    step = span / count
    for n in range(count):
        started = first + step * n
        who = user(rng.randrange(HEAVY) if rng.random() < HEAVY_SHARE else rng.randrange(HEAVY, USERS))
        service = rng.random() < SERVICE_SHARE
        actor = f"svc-agent-{rng.randrange(20):02d}" if service else who
        call_id = str(ULID.from_datetime(started))
        row: dict[str, object] = {
            "call_id": call_id,
            "parent_call_id": None,
            "started_at": started,
            "elapsed_ns": 18_000_000 + n % 1000,
            "verb": ("read", "ls", "grep", "write")[n % 4],
            "status": "ok",
            "error_kind": None,
            "exit_code": None,
            "rows": 1,
            "rows_changed": 1 if n % 4 == 3 else None,
            "actor": actor,
            "actor_kind": "service" if service else "user",
            "provenance": "edge",
            "owner_key": f"u:{who}",
            "source_identity": None,
            "mount": "/work",
            "mounts": 1,
            "path": f"/work/projects/alpha/notes/2026/file-{n % 5000:05d}.md",
            "target": None,
            "path_count": 1,
            "paths": None,
            "session_id": f"ses_{n % 400:026d}",
            "job_id": None,
            "request_key": None,
            "arguments": None,
            "line": None,
            "stdout": None,
            "stderr": None,
            "stdout_chars": None,
            "stderr_chars": None,
            "error_message": None,
            "clipped": False,
            "version": None,
            "vid": None,
            "entry_id": None,
        }
        if not layout.child:
            row["subjects"] = f'["{who}"]'
        calls.append(row)
        if layout.child:
            subject: dict[str, object] = {"call_id": call_id, "principal_id": who}
            if layout.time_on_subject:
                subject["started_at"] = started
            subjects.append(subject)
    return calls, subjects


def insert_one(engine: AsyncEngine, table: Table) -> object:
    """The flush's statement: one row, and nothing done when the key is taken."""
    constructor = postgresql.insert if engine.dialect.name == "postgresql" else sqlite.insert
    return constructor(table).on_conflict_do_nothing(index_elements=[c.name for c in table.primary_key])


async def flush(engine: AsyncEngine, calls: Table, subjects: Table | None, rows: Sequence, subject_rows: Sequence) -> float:
    began = time.perf_counter()
    async with engine.begin() as conn:
        await conn.execute(insert_one(engine, calls), rows)  # ty: ignore[no-matching-overload]
        if subjects is not None:
            await conn.execute(insert_one(engine, subjects), subject_rows)  # ty: ignore[no-matching-overload]
    return (time.perf_counter() - began) * 1000


async def sizes(conn: AsyncConnection, names: Sequence[str], schema: str | None) -> dict[str, int]:
    found: dict[str, int] = {}
    for name in names:
        if schema is not None:
            found[name] = (await conn.execute(text(f"SELECT pg_relation_size('{schema}.{name}')"))).scalar_one()
        else:
            found[name] = (
                await conn.execute(text("SELECT coalesce(sum(pgsize), 0) FROM dbstat WHERE name = :n"), {"n": name})
            ).scalar_one()
    return found


async def lookup(conn: AsyncConnection, sql: str, params: Mapping[str, object], postgres: bool) -> tuple[float, int, str]:
    """The median time of *sql* over five runs, the rows it returned, and the first lines of its plan."""
    times = []
    count = 0
    for _ in range(5):
        began = time.perf_counter()
        count = len((await conn.execute(text(sql), params)).all())
        times.append((time.perf_counter() - began) * 1000)
    explain = "EXPLAIN " if postgres else "EXPLAIN QUERY PLAN "
    plan = [str(row[-1]).strip() for row in (await conn.execute(text(explain + sql), params)).all()]
    return statistics.median(times), count, " / ".join(line[:150] for line in plan[:3])


async def run_layout(engine: AsyncEngine, layout: Layout, schema: str | None) -> None:
    postgres = schema is not None
    metadata = MetaData(schema=schema)
    calls, subjects = tables(metadata, layout)
    rng = random.Random(5)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    step = 50_000
    span = timedelta(days=DAYS) / (STANDING // step)
    for part in range(STANDING // step):
        rows, subject_rows = make_rows(step, START + span * part, span, rng, layout)
        async with AsyncSession(engine) as session, session.begin():
            await bulk_insert(session, calls, rows)
            if subjects is not None:
                await bulk_insert(session, subjects, subject_rows)
    async with engine.connect() as conn:
        await conn.execute(text("ANALYZE"))
        await conn.commit()
    end = START + timedelta(days=DAYS)
    times = []
    sent = 0
    for n in range(FLUSHES):
        rows, subject_rows = make_rows(FLUSH_ROWS, end + timedelta(seconds=51 * n), timedelta(seconds=51), rng, layout)
        STATEMENTS.clear()
        times.append(await flush(engine, calls, subjects, rows, subject_rows))
        sent = len(STATEMENTS)
    if postgres:
        names = ["probe_calls", "probe_calls_pkey", *(str(i.name) for i in calls.indexes)]
    else:
        names = ["probe_calls", "sqlite_autoindex_probe_calls_1", *(str(i.name) for i in calls.indexes)]
    if subjects is not None:
        names.append("probe_call_subjects")
        names.append("probe_call_subjects_pkey" if postgres else "sqlite_autoindex_probe_call_subjects_1")
        names.extend(str(i.name) for i in subjects.indexes)
    total = STANDING + FLUSHES * FLUSH_ROWS
    print(f"\n### {layout.name}\n")
    print(f"- A flush of {FLUSH_ROWS:,} calls into {STANDING:,} standing: median {statistics.median(times):.0f} ms, {sent} statements.")
    async with engine.connect() as conn:
        found = await sizes(conn, names, schema)
        print(f"- Bytes for each call: {sum(found.values()) / total:.0f} in all. " + ", ".join(f"`{n}` {b / total:.0f}" for n, b in found.items()) + ".")
        if schema is not None:
            await conn.execute(text(f"SET search_path TO {schema}"))
        day = {"a": START + timedelta(days=3), "b": START + timedelta(days=4)}
        by_actor = "SELECT call_id, verb, path FROM probe_calls WHERE actor = :who AND started_at >= :a AND started_at < :b"
        if not layout.child:
            by_subject = "SELECT call_id, verb, path FROM probe_calls WHERE subjects = :json AND started_at >= :a AND started_at < :b"
        elif layout.time_on_subject:
            by_subject = (
                "SELECT c.call_id, c.verb, c.path FROM probe_call_subjects s JOIN probe_calls c ON c.call_id = s.call_id "
                "WHERE s.principal_id = :who AND s.started_at >= :a AND s.started_at < :b"
            )
        else:
            by_subject = (
                "SELECT c.call_id, c.verb, c.path FROM probe_call_subjects s JOIN probe_calls c ON c.call_id = s.call_id "
                "WHERE s.principal_id = :who AND c.started_at >= :a AND c.started_at < :b"
            )
        for label, who in (("an ordinary caller", user(500)), ("a heavy caller", user(3))):
            ms, count, plan = await lookup(conn, by_actor, {"who": who, **day}, postgres)
            print(f"- One day of {label}, by actor: {count:,} rows, {ms:.1f} ms. Plan: {plan}")
            params: dict[str, object] = {"who": who, "json": f'["{who}"]', **day}
            ms, count, plan = await lookup(conn, by_subject, params, postgres)
            print(f"- One day of {label}, by subject: {count:,} rows, {ms:.1f} ms. Plan: {plan}")
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)


async def main() -> None:
    print(f"Standing calls: {STANDING:,} over {DAYS} days; {USERS:,} callers, {HEAVY} of them making {HEAVY_SHARE:.0%} of the calls.")
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
        engine = create_async_engine(f"sqlite+aiosqlite:///{scratch}/calls.sqlite")
        async with engine.begin() as conn:
            await conn.execute(text("PRAGMA journal_mode=WAL"))
        print("\n## SQLite")
        for layout in LAYOUTS:
            await run_layout(engine, layout, None)
            async with engine.connect() as conn:
                await conn.exec_driver_sql("VACUUM")
        await engine.dispose()
    schema = f"probe_{ULID()!s}".lower()
    engine = create_async_engine(POSTGRES_URL)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    print("\n## Postgres")
    try:
        for layout in LAYOUTS:
            await run_layout(engine, layout, schema)
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
