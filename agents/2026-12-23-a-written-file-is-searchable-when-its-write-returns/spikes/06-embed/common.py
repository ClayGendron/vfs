"""Shared by every spike of study 06: databases, the corpus, counters, and the on-write prototype.

The prototype patches the write door of the live tree in this process only. It splits a write's text bodies
before the transaction, with the chunk pass's own CPU half, and writes the chunk rows and the entry's stamps
inside the write's own transaction. Nothing under ``src/`` is edited.
"""

from __future__ import annotations

import json
import os
import pathlib
import statistics
import sys
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import asyncpg
from sqlalchemy import delete, event, select, text, update

from vfs.batching import byte_chunked
from vfs.models.chunking import chunk_generation
from vfs.models.links import link_generation
from vfs.models import Entry
from vfs.storage.backends.database import DatabaseStorage, indexing, writes
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.links import publish_links
from vfs.storage.backends.database.membership import membership

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE / "results"
SCRATCH = pathlib.Path(os.environ.get("SPIKE_SCRATCH", "/tmp/claude-0/s/006390282487/scratchpad/06"))
PG = "vfs:vfs@localhost:15419"
sys.path.insert(0, str(HERE.parent / "02-baseline"))
from corpus import corpus, document, sources  # noqa: E402, F401


def save(name: str, data: object) -> None:
    folder = next((RESULTS / engine for engine in ("sqlite", "postgres") if f"_{engine}" in name), RESULTS)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(data, indent=1, default=str) + "\n")
    print(json.dumps(data, indent=1, default=str))


def summary(samples: list[float]) -> dict[str, float]:
    """Milliseconds: the median, the p90 and the worst."""
    ordered = sorted(samples)
    return {
        "p50_ms": round(statistics.median(ordered) * 1e3, 3),
        "p90_ms": round(ordered[int(len(ordered) * 0.9)] * 1e3, 3) if len(ordered) > 1 else round(ordered[0] * 1e3, 3),
        "max_ms": round(ordered[-1] * 1e3, 3),
        "n": len(ordered),
    }


def body_of(size: int, ext: str = ".md", at: int = 0) -> str:
    """Exactly *size* ASCII characters of this repository's own text of one extension."""
    parts, held = [], 0
    rows = sources()[ext]
    while held < size:
        joined = "".join(rows[at % len(rows)][1]).encode("ascii", "ignore").decode()
        parts.append(joined)
        held += len(joined)
        at += 1
    return "".join(parts)[:size]


# ---------------------------------------------------------------------------
# Databases
# ---------------------------------------------------------------------------


async def pg_admin(sql: str) -> None:
    conn = await asyncpg.connect(f"postgresql://{PG}/vfs")
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


async def fresh_pg() -> str:
    """The database spike_06, dropped and made again with pgvector."""
    await pg_admin("DROP DATABASE IF EXISTS spike_06 WITH (FORCE)")
    await pg_admin("CREATE DATABASE spike_06")
    conn = await asyncpg.connect(f"postgresql://{PG}/spike_06")
    await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    await conn.close()
    return f"postgresql+asyncpg://{PG}/spike_06"


@asynccontextmanager
async def storage_on(engine: str, **options):
    """A provisioned storage on a new SQLite file or a new spike_06, removed when the block ends."""
    if engine == "postgres":
        url = await fresh_pg()
    else:
        SCRATCH.mkdir(parents=True, exist_ok=True)
        path = SCRATCH / f"s-{os.getpid()}-{time.time_ns()}.db"
        url = f"sqlite+aiosqlite:///{path}"
    storage = DatabaseStorage(url=url, **options)
    try:
        yield storage
    finally:
        await storage.close()
        if engine == "postgres":
            await pg_admin("DROP DATABASE IF EXISTS spike_06 WITH (FORCE)")
        else:
            for file in SCRATCH.glob(path.name + "*"):
                file.unlink()


class Meter:
    """Statements, rows bound by a multi-row send, COPYs, and WAL bytes of one storage."""

    def __init__(self, storage: DatabaseStorage) -> None:
        self.storage = storage
        self.statements: list[str] = []
        self.copies: list[tuple[str, int]] = []
        event.listen(storage.engine.sync_engine, "before_cursor_execute", self._saw)
        self._copy = asyncpg.Connection.copy_records_to_table
        meter = self

        async def copy(conn, table_name, *, records, **kw):
            records = list(records)
            meter.copies.append((table_name, len(records)))
            return await meter._copy(conn, table_name, records=records, **kw)

        asyncpg.Connection.copy_records_to_table = copy

    def _saw(self, conn, cursor, statement, parameters, context, executemany) -> None:
        self.statements.append(("MANY " if executemany else "") + " ".join(statement.split())[:110])

    def reset(self) -> None:
        self.statements.clear()
        self.copies.clear()

    def counts(self) -> dict[str, int]:
        return {"statements": len(self.statements), "copies": len(self.copies)}


async def wal_bytes(url_db: str = "spike_06") -> int:
    """WAL written so far by every backend of one database."""
    conn = await asyncpg.connect(f"postgresql://{PG}/{url_db}")
    try:
        return int(
            await conn.fetchval(
                "SELECT coalesce(sum(w.wal_bytes), 0) FROM pg_stat_activity a, "
                "LATERAL pg_stat_get_backend_wal(a.pid) w WHERE a.datname = $1 AND a.pid <> pg_backend_pid()",
                url_db,
            )
        )
    finally:
        await conn.close()


async def flush_stats(storage: DatabaseStorage) -> None:
    async with storage.engine.connect() as conn:
        await conn.execute(text("SELECT pg_stat_force_next_flush()"))


# ---------------------------------------------------------------------------
# The prototype: chunk rows in the write's own transaction
# ---------------------------------------------------------------------------

STAMPS = ("chunk_source_hash", "chunk_generation", "link_source_hash", "link_generation", "indexed_epoch")


class ChunkOnWrite:
    """While active, every text write splits first and lands its chunk rows with the file."""

    def __init__(self, storage: DatabaseStorage, *, carry: bool = True, links: bool = True) -> None:
        self.host, self.carry, self.links = storage._host, carry, links
        self.work: dict[str, tuple[bool, list[dict], object]] = {}
        self.split_seconds = 0.0
        self.saved = {}

    def prepare(self, entries: list[Entry]) -> None:
        """The CPU half, before any transaction: eligibility, chunks and links by path, through the chunk pass's code."""
        began = time.perf_counter()
        rows = [
            SimpleNamespace(
                entry_id=str(e.path), version=0, path=str(e.path), ext=e.ext, content=e.content, content_hash="new",
                chunk_source_hash=None, chunk_generation=None, link_source_hash=None, link_generation=None,
            )
            for e in entries
            if e.content is not None
        ]  # fmt: skip
        if not self.links:
            for row in rows:
                row.link_source_hash, row.link_generation = row.content_hash, link_generation()
        work = indexing._assess_and_split(rows, chunk_generation(), link_generation())
        eligible = {entry_id for entry_id, _ in work.eligible}
        self.work = {row.path: (row.path in eligible, [], None) for row in rows}
        for row in work.chunk_rows:
            self.work[row["entry_id"]][1].append(row)
        self.link_work = {item.entry_id: item for item in work.links}
        self.split_seconds = time.perf_counter() - began

    def __enter__(self) -> ChunkOnWrite:
        self.saved = {name: getattr(writes, name) for name in ("_apply", "_material_values", "_CLOBBER_COLUMNS")}
        apply, material = self.saved["_apply"], self.saved["_material_values"]

        def stamped(staged, now):
            values = material(staged, now)
            held = self.work.get(str(staged.path))
            extra = dict.fromkeys(STAMPS)
            if held is not None:
                values |= {"chunked": True, "indexable": held[0]}
                extra |= {"chunk_source_hash": staged.content_hash, "chunk_generation": chunk_generation()}
                if self.links:
                    extra |= {"link_source_hash": staged.content_hash, "link_generation": link_generation()}
            return values | extra

        async def applied(session, tables, profile, parameter_budget, membership_budget, plan, *, overwrite):
            errors, notes = await apply(
                session, tables, profile, parameter_budget, membership_budget, plan, overwrite=overwrite
            )
            if not errors:
                await self.land(session, tables, profile, membership_budget, plan)
            return errors, notes

        writes._apply, writes._material_values = applied, stamped
        writes._CLOBBER_COLUMNS = (*self.saved["_CLOBBER_COLUMNS"], *STAMPS)
        return self

    def __exit__(self, *exc: object) -> None:
        for name, value in self.saved.items():
            setattr(writes, name, value)

    async def land(self, session, tables, profile, budget, plan) -> None:
        chunks = tables.chunks
        staged = [s for s in plan.staged.values() if str(s.path) in self.work]
        kept = [s.entry_id for s in staged if s.persistence == "update"]
        carried: dict[tuple[str, str], object] = {}
        for ids in chunked(sorted(kept), budget):
            if self.carry:
                old = select(chunks.c.entry_id, chunks.c.content_hash, chunks.c.embedding).where(
                    membership(chunks.c.entry_id, ids, profile), chunks.c.embedding.isnot(None)
                )
                for row in await session.execute(old):
                    carried[row.entry_id, row.content_hash] = list(row.embedding)
            await session.execute(delete(chunks).where(membership(chunks.c.entry_id, ids, profile)))
        rows = [row | {"entry_id": s.entry_id} for s in staged for row in self.work[str(s.path)][1]]
        for page in byte_chunked(rows, lambda row: len(row["content"]), 32 << 20):
            await bulk_insert(session, chunks, page)
        targets = sorted({(r["entry_id"], r["content_hash"]) for r in rows} & carried.keys())
        if targets:
            from sqlalchemy import bindparam

            stmt = (
                update(chunks)
                .where(chunks.c.entry_id == bindparam("b_entry"), chunks.c.content_hash == bindparam("b_hash"))
                .values(embedding=bindparam("b_vec"))
            )
            await session.execute(stmt, [{"b_entry": e, "b_hash": h, "b_vec": carried[e, h]} for e, h in targets])
        if self.links:
            work = [
                self.link_work[str(s.path)]._replace(entry_id=s.entry_id)
                for s in staged
                if str(s.path) in self.link_work
            ]
            await publish_links(session, tables, profile, budget, work)


def entries_of(files) -> list[Entry]:
    return [Entry.model_validate({"path": path, "content": body}) for path, body in files]
