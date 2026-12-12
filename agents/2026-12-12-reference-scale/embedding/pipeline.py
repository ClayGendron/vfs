"""Time the real VFS ingestion and embedding path in a fresh, disposable mount.

Run once per process for independent peak RSS. See README.md for controls.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import resource
import struct
import sys
import tempfile
from collections import Counter
from contextlib import ExitStack, asynccontextmanager, contextmanager
from importlib.metadata import version
from pathlib import Path as LocalPath
from time import perf_counter as clock
from time import process_time
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from uuid import uuid4

import asyncpg
from model2vec import StaticModel
from probe import probe
from sqlalchemy import func, select, text
from waits import Watch

from vfs.authority import Authority
from vfs.embedding import Model2VecEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import maintenance as m

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator, Sequence

    from vfs.embedding import Embedded, EmbeddingProvider
    from vfs.models.rows import VFSTables
    from vfs.results import Maintenance
    from vfs.storage.backends.database.embed import Embedding, EmbedRow


CELLS = 10
WORDS = [
    "contract",
    "records",
    "meeting",
    "storage",
    "warranty",
    "context",
    "field",
    "value",
    "draft",
    "minute",
    "approved",
    "shipping",
    "water",
    "spring",
    "client",
    "account",
    "property",
    "receipt",
    "parcel",
    "address",
    "transit",
    "warehouse",
    "label",
    "barcode",
    "insurance",
    "signature",
    "settlement",
    "audit",
    "revenue",
    "maintenance",
    "work",
    "delivery",
    "deadline",
    "notice",
    "revised",
    "repair",
    "available",
    "options",
    "reconciliation",
    "credit",
    "account",
    "period",
    "ending",
    "remaining",
    "annual",
    "operations",
]


def notebook(n: int, revision: int, twins: bool = False) -> str:
    cells = []
    for cell in range(CELLS):
        k = 0 if twins and cell == 0 else n
        start = (k * 11 + cell * 7) % len(WORDS)
        paragraph = " ".join(WORDS[start:] + WORDS[:start])
        source = f"Report {k:07} section {cell} revision {revision} {paragraph}"
        cells.append({"cell_type": "markdown", "source": source})
    return json.dumps({"cells": cells}, separators=(",", ":"))


class Meter(Model2VecEmbeddingProvider):
    """A real local provider with a deterministic outage after one successful page."""

    def __init__(self, model: StaticModel) -> None:
        super().__init__(model)
        self.failing = False
        self.attempted = self.failed = self.source_bytes = 0
        self.calls = []
        self.durations = []

    async def embed_documents(self, texts: Sequence[str]) -> Embedded:
        self.attempted += len(texts)
        if self.failing and self.attempted > m.EMBED_PAGE_ROWS:
            self.failed += len(texts)
            raise ConnectionError("injected outage")
        self.source_bytes += sum(len(t.encode()) for t in texts)
        start = clock()
        answers = await super().embed_documents(texts)
        self.durations.append(clock() - start)
        self.calls.append(len(texts))
        return answers


@asynccontextmanager
async def mount(
    args: argparse.Namespace, meter: Meter
) -> AsyncIterator[tuple[DatabaseStorage, Any, str | None, list[Watch]]]:
    """Restrict all DDL to a new, random schema or temporary SQLite file."""
    with tempfile.TemporaryDirectory() as tmp:
        conn = schema = None
        url = f"sqlite+aiosqlite:///{tmp}/night.db"
        if args.engine == "pg":
            conn = await asyncpg.connect(database=args.database)
            schema = "night_" + uuid4().hex
            await conn.execute(f"CREATE SCHEMA {schema}")
            url = f"postgresql+asyncpg:///{args.database}"
        watches = [Watch(url, schema, meter, role) for role in (0, 1)] if args.locks else []
        db = watches[0].db if watches else DatabaseStorage(url=url, schema=schema, embedder=meter)
        try:
            first = await db.first_touch()
            assert first.success, first.errors
            if args.deferred:
                assert conn is not None
                await conn.execute(f"DROP INDEX {schema}.ix_vfs_chunks_embedding")
            if args.pending:
                tbl = db._host.tables.chunks.fullname
                async with db._host.engine.execution_options(vfs_writer=True).begin() as tx:
                    await tx.execute(text(f"CREATE INDEX missing ON {tbl} (id) WHERE embedding IS NULL"))
            if watches:
                assert (await watches[1].db.first_touch()).success
            yield db, conn, schema, watches
        finally:
            if watches:
                await watches[1].db.close()
            await db.close()
            if conn:
                await conn.execute(f"DROP SCHEMA {schema} CASCADE")
                await conn.close()


@contextmanager
def instrument(args: argparse.Namespace, embedding: asyncio.Event, stats: Counter) -> Iterator[None]:
    """Observe existing primitives. The optional prototype is process-local."""

    async def step(
        context: m.MaintenanceContext,
        tables: VFSTables,
        lost: asyncio.Event,
        token: str,
        entries: list[str] | None = None,
    ) -> Maintenance:
        embedding.set()
        if args.pending and entries is not None:
            # Only exercise the rebuild selector on a pre-stamped, unchanged space.
            identity = context.host.embedding_identity
            provider = context.host.embedder
            assert provider is not None and identity == (provider.model_id, provider.dimension)
            entries = None
        return await original_step(context, tables, lost, token, entries)

    async def page(
        rows: Sequence[EmbedRow], provider: EmbeddingProvider, known: dict[str, list[float]], *a: Any, **kw: Any
    ) -> Embedding:
        result = await original_page(rows, provider, known, *a, **kw)
        stats["peak_known"] = max(stats["peak_known"], len(known))
        stats["pages"] += 1
        if args.pending:
            known.clear()
        return result

    def timed(name: str, fn: Any) -> Any:
        async def measured(*a: Any, **kw: Any) -> Any:
            start = clock()
            result = await fn(*a, **kw)
            stats[name] += clock() - start
            return result

        return measured

    original_page, original_step = m.embed_page, m._embed_step
    with ExitStack() as stack:
        for name, fn in [
            ("_embed_step", step),
            ("embed_page", page),
            ("write_vectors", m.write_vectors),
            ("cached_vectors", m.cached_vectors),
            ("pass_unembedded", m.pass_unembedded),
        ]:
            stack.enter_context(patch.object(m, name, timed(name, fn)))
        yield


async def write(db: DatabaseStorage, first: int, count: int, revision: int, twins: bool = False) -> float:
    start = clock()
    batch = [
        Entry(path=Path(f"/night/{n:07}.ipynb"), content=notebook(n, revision, twins))
        for n in range(first, first + count)
    ]
    result = await db.write(entries=batch, authority=Authority.system(), parents=True)
    assert result.success and len(result.rows) == count, result.errors
    return clock() - start


async def verify(db: DatabaseStorage, expected: int) -> int:
    chunks = db._host.tables.chunks
    stmt = select(func.count(), func.count(chunks.c.embedding)).select_from(chunks)
    async with db._host.engine.connect() as con:
        total, landed = (await con.execute(stmt)).one()
    assert total == expected, (total, expected)
    return total - landed


async def digest(db: DatabaseStorage) -> str:
    chunks = db._host.tables.chunks
    stmt = select(chunks.c.content_hash, chunks.c.embedding).order_by(chunks.c.content_hash)
    result = hashlib.sha256()
    async with db._host.engine.connect() as con, con.stream(stmt.execution_options(yield_per=256)) as rows:
        async for key, vector in rows:
            result.update(key.encode("ascii"))
            result.update(struct.pack("<256f", *vector))
    return result.hexdigest()


async def pg_totals(conn: Any, schema: str | None) -> dict[str, Any]:
    row = await conn.fetchrow(
        "SELECT calls,rows,wal_bytes::bigint AS wal_bytes,total_exec_time AS update_ms "
        "FROM pg_stat_statements WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database()) "
        "AND starts_with(query,$1)",
        f"UPDATE {schema}.vfs_chunks SET embedding=",
    )
    return dict(row) if row else {}


async def run(args: argparse.Namespace) -> dict[str, Any]:
    opening = clock()
    meter = Meter(StaticModel.from_pretrained(args.model))
    model_s = clock() - opening
    async with mount(args, meter) as (db, conn, schema, watches):
        after_mount = clock()
        total = args.batches * args.files
        if args.progress:
            sys.stderr.write(f"pid={os.getpid()} schema={schema}\n")
        await write(db, total, 1, 0)
        if args.overwrite:
            for i in range(args.batches):
                await write(db, i * args.files, args.files, 0)
        after_seed = clock()
        base = await db.rebuild()
        after_index = clock()
        assert base.success and base.embedding and base.embedding.unembedded == 0, base
        meter.attempted = meter.source_bytes = 0
        meter.calls.clear()
        meter.durations.clear()
        meter.failing = args.outage
        embedding, stats = asyncio.Event(), Counter()
        reports, refreshes, writes, overlaps = [], [], [], []
        for watch in watches:
            watch.start()
        producer = watches[1].db if watches else db
        pg_before = await pg_totals(conn, schema) if conn and args.profile else {}
        cpu_start = process_time()
        start = clock()
        writes.append(await write(producer, 0, args.files, 1, args.twins))
        with instrument(args, embedding, stats):
            for i in range(args.batches):
                embedding.clear()
                before = clock()
                refresh = asyncio.create_task(db.refresh())
                concurrent = i + 1 < args.batches
                if concurrent:
                    await asyncio.wait_for(embedding.wait(), timeout=600)
                    feeder = asyncio.create_task(write(producer, (i + 1) * args.files, args.files, 1, args.twins))
                result = await refresh
                assert result.success and result.embedding is not None, result
                assert args.outage or not result.errors, result.errors
                reports.append(result.embedding.model_dump(exclude={"model"}))
                refreshes.append(clock() - before)
                if args.progress:
                    progress = {
                        "pass": i + 1,
                        "refresh_s": refreshes[-1],
                        "report": reports[-1],
                        "stages": stats,
                        "cpu_s": process_time() - cpu_start,
                        "elapsed_s": clock() - start,
                        "rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    }
                    sys.stderr.write(json.dumps(progress, sort_keys=True) + "\n")
                if concurrent:
                    overlaps.append(feeder.done())
                    writes.append(await feeder)
        elapsed = clock() - start
        cpu = process_time() - cpu_start
        extra = {"maintenance": watches[0].report(), "producer": watches[1].report()} if watches else {}
        pg_after = await pg_totals(conn, schema) if pg_before else {}
        chunks = CELLS * (total + 1)
        missing = await verify(db, chunks)
        answers = sum(meter.calls)
        assert sum(r["embedded"] for r in reports) == answers
        assert sum(r["cached"] for r in reports) + answers + missing == total * CELLS
        assert sum(r["tokens"] for r in reports) == answers * meter.estimate_tokens(
            json.loads(notebook(1, 1))["cells"][0]["source"]
        )
        record: dict[str, Any] = {
            "setup_s": {
                "model": model_s,
                "mount": after_mount - opening - model_s,
                "seed": after_seed - after_mount,
                "base": after_index - after_seed,
            },
            "engine": args.engine,
            "trial": args.trial,
            "files": total,
            "batch": args.files,
            "overwrite": args.overwrite,
            "pending": args.pending,
            "outage": args.outage,
            "deferred": args.deferred,
            "twins": args.twins,
            "body_bytes": len(notebook(1, 1).encode()),
            "source_bytes": meter.source_bytes,
            "answered": answers,
            "failed": meter.failed,
            "null_rows": missing,
            "batches_by_size": dict(Counter(meter.calls)),
            "write_s": writes,
            "refresh_s": refreshes,
            "next_write_finished_inside_refresh": overlaps,
            "elapsed_s": elapsed,
            "python_cpu_s": cpu,
            "files_per_s": total / elapsed,
            "provider_max_s": max(meter.durations),
            "stages_s_and_counts": dict(stats),
            "reports": reports,
            "model": meter.model_id,
            "model2vec": version("model2vec"),
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
        if pg_after:
            delta = {k: pg_after[k] - v for k, v in pg_before.items()}
            assert delta["rows"] == delta["calls"] == total * CELLS - missing
            record["update_totals"] = delta
        if extra:
            record["waits"] = extra
            assert extra["maintenance"]["landing_parameters"] == total * CELLS - missing
        if args.outage:
            assert len(result.errors) == 1 and missing == meter.failed > 0, result
            meter.failing = False
            for method in ["refresh", "rebuild"]:
                with instrument(args, embedding, Counter()):
                    result = await getattr(db, method)()
                assert result.success and result.embedding and not result.errors, result
                left = await verify(db, chunks)
                repaired = result.embedding.embedded
                record[method + "_recovery"] = {"filled": repaired, "left": left}
                expected = missing if (method == "refresh") == args.pending else 0
                assert repaired == expected
                assert left == (missing if method == "refresh" and not args.pending else 0)
        else:
            assert missing == 0
        if conn:
            if args.deferred:
                started = clock()
                await conn.execute(
                    f"CREATE INDEX ix_vfs_chunks_embedding ON {schema}.vfs_chunks "
                    "USING hnsw (embedding vector_cosine_ops)"
                )
                record["hnsw_build_s"] = clock() - started
            record["hnsw_bytes"] = await conn.fetchval(f"SELECT pg_relation_size('{schema}.ix_vfs_chunks_embedding')")
            record["schema_bytes"] = await conn.fetchval(
                "SELECT sum(pg_total_relation_size(oid)) FROM pg_class "
                "WHERE relnamespace=$1::regnamespace AND relkind='r'",
                schema,
            )
            record["schema_bytes"] = int(record["schema_bytes"])
        else:
            async with db._host.engine.connect() as con:
                record["db_bytes"] = (
                    await con.execute(text("select page_count*page_size from pragma_page_count, pragma_page_size"))
                ).scalar_one()
        record["empty_repair"] = await probe(db, meter)
        if args.locks:
            record["hash_vector_sha256"] = await digest(db)
            if conn:
                await conn.execute(f"VACUUM (ANALYZE) {schema}.vfs_chunks")
                record["empty_after_vacuum"] = await probe(db, meter)
        return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["sqlite", "pg"])
    parser.add_argument("--model", type=LocalPath, required=True)
    parser.add_argument("--database", default="embed")
    parser.add_argument("--trial", default="direct")
    parser.add_argument("--files", type=int, default=500)
    parser.add_argument("--batches", type=int, default=1)
    for flag in ["pending", "outage", "overwrite", "twins", "deferred", "locks", "progress", "profile"]:
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    if args.deferred and args.engine != "pg":
        parser.error("deferred HNSW requires pg")
    if args.outage and (args.batches != 1 or args.files != 500 or args.twins):
        parser.error("use the 500 file default for the second-page outage")
    if args.files < 1 or args.batches < 1:
        parser.error("positive batch and file counts required")
    sys.stdout.write(json.dumps(asyncio.run(run(args)), sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
