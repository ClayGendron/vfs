"""What each layout of the trash history adds to a 10,000-file delete, on SQLite and on Postgres.

Run from the repository root, with a Postgres server that has pgvector at the URL below:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_4_what_each_layout_costs_a_batch.py``

On each engine the probe writes 10,000 files in one call, deletes them in one call, and times both. It then
makes the tables of each candidate layout beside the mount's, on the mount's own engine, and inserts the rows a
10,000-file delete by one caller would write, through the tree's ``bulk_insert``, in one transaction. Each
layout is run with and without its lookup indexes, five times on fresh tables, and the median is printed with
the number of statements sent and the bytes the tables and their indexes take.

The clock is read here because this is a probe, and no test asserts on it.
"""

import asyncio
import os
import statistics
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path as FilePath

sys.path.insert(0, ".")

from sqlalchemy import Column, DateTime, Index, MetaData, String, Table, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from ulid import ULID

from tests.support.database_helpers import _fresh_url
from vfs import AsyncVirtualFileSystem, Entry
from vfs.authority import Authority, Principal
from vfs.models.rows import MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.bulk import bulk_insert

FILES = 10_000
RUNS = 5
POSTGRES_URL = os.environ.get("VFS_TEST_POSTGRES_URL", "postgresql+asyncpg://vfs:vfs@localhost:15419/vfs")
ALICE = Authority.of(Principal("alice"))
DORA = Authority.of(Principal("dora-the-deleter"))
STATEMENTS: list[str] = []


@event.listens_for(Engine, "before_cursor_execute")
def _count(_conn: object, _cursor: object, statement: str, *_rest: object) -> None:
    STATEMENTS.append(statement)


def paths() -> list[str]:
    return [f"/etl/2026-12-12/batch-0001/part-{n // 100:03d}/file-{n:05d}.md" for n in range(FILES)]


def wide(metadata: MetaData, *, indexed: bool) -> list[Table]:
    """One row a file, each repeating the caller; one subject row a file."""
    history = Table(
        "probe_wide",
        metadata,
        Column("id", ULIDKey(), primary_key=True),
        Column("verb", String(16), nullable=False),
        Column("changed_at", DateTime(timezone=True), nullable=False),
        Column("entry_id", ULIDKey(), nullable=False),
        Column("path", BytewiseString(1024), nullable=False),
        Column("actor", String(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("actor_kind", String(16), nullable=False),
        Column("provenance", String(16), nullable=False),
        Column("source_identity", String(MAX_PRINCIPAL_ID_LENGTH)),
    )
    subjects = Table(
        "probe_wide_subjects",
        metadata,
        Column("id", ULIDKey(), primary_key=True),
        Column("principal_id", String(MAX_PRINCIPAL_ID_LENGTH), primary_key=True),
    )
    if indexed:
        Index("ix_probe_wide_entry", history.c.entry_id)
        Index("ix_probe_wide_path", history.c.path)
        Index("ix_probe_wide_actor", history.c.actor)
        Index("ix_probe_wide_subjects_principal", subjects.c.principal_id)
    return [history, subjects]


def header_and_lines(metadata: MetaData, *, indexed: bool) -> list[Table]:
    """One row a change saying who; one subject row a change; one short row a file."""
    changes = Table(
        "probe_changes",
        metadata,
        Column("change_id", ULIDKey(), primary_key=True),
        Column("verb", String(16), nullable=False),
        Column("changed_at", DateTime(timezone=True), nullable=False),
        Column("actor", String(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("actor_kind", String(16), nullable=False),
        Column("provenance", String(16), nullable=False),
        Column("source_identity", String(MAX_PRINCIPAL_ID_LENGTH)),
    )
    subjects = Table(
        "probe_change_subjects",
        metadata,
        Column("change_id", ULIDKey(), primary_key=True),
        Column("principal_id", String(MAX_PRINCIPAL_ID_LENGTH), primary_key=True),
    )
    entries = Table(
        "probe_change_entries",
        metadata,
        Column("change_id", ULIDKey(), primary_key=True),
        Column("entry_id", ULIDKey(), primary_key=True),
        Column("path", BytewiseString(1024), nullable=False),
    )
    if indexed:
        Index("ix_probe_changes_actor", changes.c.actor)
        Index("ix_probe_change_subjects_principal", subjects.c.principal_id)
        Index("ix_probe_change_entries_entry", entries.c.entry_id)
        Index("ix_probe_change_entries_path", entries.c.path)
    return [changes, subjects, entries]


def wide_rows(now: datetime, entry_ids: list[str]) -> list[list[dict[str, object]]]:
    ids = [str(ULID()) for _ in entry_ids]
    history = [
        {
            "id": row_id,
            "verb": "delete",
            "changed_at": now,
            "entry_id": entry_id,
            "path": path,
            "actor": "dora-the-deleter",
            "actor_kind": "user",
            "provenance": "constructed",
            "source_identity": None,
        }
        for row_id, entry_id, path in zip(ids, entry_ids, paths(), strict=True)
    ]
    subjects = [{"id": row_id, "principal_id": "dora-the-deleter"} for row_id in ids]
    return [history, subjects]


def header_rows(now: datetime, entry_ids: list[str]) -> list[list[dict[str, object]]]:
    change_id = str(ULID())
    change = {
        "change_id": change_id,
        "verb": "delete",
        "changed_at": now,
        "actor": "dora-the-deleter",
        "actor_kind": "user",
        "provenance": "constructed",
        "source_identity": None,
    }
    subjects = [{"change_id": change_id, "principal_id": "dora-the-deleter"}]
    entries = [
        {"change_id": change_id, "entry_id": entry_id, "path": path}
        for entry_id, path in zip(entry_ids, paths(), strict=True)
    ]
    return [[change], subjects, entries]


async def size_of(session: AsyncSession, names: list[str]) -> int:
    if session.get_bind().dialect.name == "postgresql":
        total = 0
        for name in names:
            total += (await session.execute(text(f"SELECT pg_total_relation_size('{name}')"))).scalar_one()
        return total
    quoted = ", ".join(f"'{name}'" for name in names)
    owned = f"SELECT name FROM sqlite_master WHERE tbl_name IN ({quoted})"
    return (await session.execute(text(f"SELECT sum(pgsize) FROM dbstat WHERE name IN ({owned})"))).scalar_one()


async def layout_cost(
    engine: AsyncEngine,
    build: Callable[..., list[Table]],
    rows_for: Callable[[datetime, list[str]], list[list[dict[str, object]]]],
    entry_ids: list[str],
    *,
    indexed: bool,
) -> str:
    seconds: list[float] = []
    statements = size = written = 0
    for _ in range(RUNS):
        metadata = MetaData()
        tables = build(metadata, indexed=indexed)
        async with engine.begin() as connection:
            await connection.run_sync(metadata.create_all)
        rows = rows_for(datetime.now(UTC), entry_ids)
        written = sum(len(batch) for batch in rows)
        STATEMENTS.clear()
        started = time.perf_counter()
        async with AsyncSession(engine) as session, session.begin():
            for table, batch in zip(tables, rows, strict=True):
                await bulk_insert(session, table, batch)
        seconds.append(time.perf_counter() - started)
        statements = len([s for s in STATEMENTS if s.lstrip().upper().startswith(("INSERT", "COPY"))])
        async with AsyncSession(engine) as session:
            size = await size_of(session, [table.name for table in tables])
        async with engine.begin() as connection:
            await connection.run_sync(metadata.drop_all)
    median = statistics.median(seconds)
    return f"{written:>6} rows  {statements:>2} insert statements  {median * 1000:>7.1f} ms  {size / 1024:>7.0f} KiB"


async def timed(label: str, call: Awaitable[object]) -> float:
    STATEMENTS.clear()
    started = time.perf_counter()
    answer = await call
    elapsed = time.perf_counter() - started
    assert answer.success, answer.errors  # type: ignore[attr-defined]
    print(f"  {label}: {elapsed * 1000:.0f} ms, {len(STATEMENTS)} statements")
    return elapsed


async def run(engine_name: str, storage: DatabaseStorage, schema: str | None = None) -> None:
    print(f"\n== {engine_name} ==")
    fs = AsyncVirtualFileSystem(storage=storage)
    entries = [Entry(path=path, content=f"body of {path}\n" * 8) for path in paths()]
    await timed(f"write {FILES} files in one call (alice)", fs.write(entries=entries, parents=True, authority=ALICE))
    engine = storage.engine
    async with AsyncSession(engine) as session:
        entries_table = f"{schema}.vfs_entries" if schema else "vfs_entries"
        found = await session.execute(text(f"SELECT entry_id FROM {entries_table} WHERE kind = 'file' ORDER BY path"))
        raw = [row[0] for row in found]
    entry_ids = [str(ULID.from_bytes(value) if isinstance(value, bytes) else ULID.from_uuid(value)) for value in raw]
    assert len(entry_ids) == FILES, len(entry_ids)
    delete = await timed(f"delete {FILES} files in one call (dora)", fs.delete(paths=paths(), authority=DORA))
    for label, build, rows_for in (
        ("one wide row a file", wide, wide_rows),
        ("one row a change, one row a file", header_and_lines, header_rows),
    ):
        for indexed in (False, True):
            cost = await layout_cost(engine, build, rows_for, entry_ids, indexed=indexed)
            kind = "with its lookup indexes" if indexed else "keys only"
            print(f"  {label}, {kind}: {cost}")
    print(f"  (the delete itself took {delete * 1000:.0f} ms)")
    await fs.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        await run("SQLite", DatabaseStorage(url=_fresh_url(FilePath(scratch))))
    schema = f"probe_{ULID()!s}".lower()
    await run("Postgres", DatabaseStorage(url=POSTGRES_URL, schema=schema), schema)


asyncio.run(main())
