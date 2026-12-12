"""Repeated real VFS overwrites on a pre-embedded, two-cohort fixture. No clock is an assertion."""

from __future__ import annotations

import argparse
import asyncio
import json
import resource
from collections import Counter
from pathlib import Path
from time import monotonic

import pipeline
from model2vec import StaticModel
from sqlalchemy import func, select, text


def record(engine, kind, **facts):
    print(json.dumps(dict(engine=engine, kind=kind, **facts)), flush=True)


async def shape(db, conn, schema):
    t = db._host.tables
    async with db._host.engine.connect() as c:
        out = {}
        for key, query in [
            ("dirty", select(func.count()).select_from(t.entry).where(t.entry.c.encoded.is_(False))),
            ("chunks", select(func.count()).select_from(t.chunks)),
            ("nulls", select(func.count()).select_from(t.chunks).where(t.chunks.c.embedding.is_(None))),
            ("docs", select(func.count()).select_from(t.lex_docs)),
            ("index_docs", select(func.sum(t.lex_stats.c.n_docs))),
        ]:
            out[key] = int(await c.scalar(query))
        if not conn:
            out["db_bytes"] = int(
                await c.scalar(text("select page_count*page_size from pragma_page_count,pragma_page_size"))
            )
        else:
            out["db_bytes"] = int(
                await conn.fetchval(
                    "select sum(pg_total_relation_size(oid)) from pg_class where relnamespace=$1::regnamespace and relkind='r'",
                    schema,
                )
            )
            out["graph_bytes"] = await conn.fetchval(
                f"select coalesce(pg_relation_size(to_regclass('{schema}.ix_vfs_chunks_embedding')),0)"
            )
        return out


async def measure(options):
    engine, n, cycles = options.engine, options.files, options.cycles
    meter = pipeline.Meter(StaticModel.from_pretrained(options.model))
    async with pipeline.mount(options, meter) as (db, conn, schema, watches):
        start = monotonic()
        await pipeline.write(db, n * 2, 1, 0)
        for first in (0, n):
            await pipeline.write(db, first, n, 0)
        # Seed via ordinary rebuild with the same model. Keep provider memory bounded after seeding.
        with pipeline.instrument(options, asyncio.Event(), Counter()):
            seed = await db.rebuild()
        assert seed.success and seed.embedding and not seed.errors, seed
        assert seed.embedding.embedded == 10 * (n * 2 + 1)
        snapshot = await shape(db, conn, schema)
        assert snapshot["chunks"] == snapshot["docs"] == snapshot["index_docs"] == seed.embedding.embedded
        record(
            engine,
            "seed",
            seconds=monotonic() - start,
            files=n,
            cycles=cycles,
            interval=options.interval,
            state=snapshot,
        )
        meter.calls.clear()
        for w in watches:
            w.start()
        q = asyncio.Queue()
        start = monotonic()
        totals = Counter()
        commits = []
        completions = []

        async def produce():
            for i in range(cycles):
                due = i * options.interval
                await asyncio.sleep(max(0, start + due - monotonic()))
                begin = monotonic() - start
                rev = 1 if i >= cycles - 2 else 2 + i // 2
                await pipeline.write(watches[1].db, n * (i % 2), n, rev)
                commits.append(monotonic() - start)
                record(
                    engine,
                    "write",
                    batch=i + 1,
                    scheduled_s=due,
                    start_s=begin,
                    finish_s=commits[-1],
                    cohort=i % 2,
                    revision=rev,
                )
                q.put_nowait(i)

        async def consume():
            for i in range(cycles):
                assert await q.get() == i
                begin = monotonic() - start
                stats = Counter()
                with pipeline.instrument(options, asyncio.Event(), stats):
                    result = await db.refresh()
                completions.append(monotonic() - start)
                assert result.success and result.embedding is not None, result
                report = result.embedding.model_dump(exclude={"model"})
                totals.update({k: report[k] for k in ("embedded", "cached", "requests", "truncated")})
                record(
                    engine,
                    "pass",
                    batch=i + 1,
                    start_s=begin,
                    finish_s=completions[-1],
                    queued=q.qsize(),
                    stages=stats,
                    warnings=[str(e.kind) for e in result.errors],
                    result=report,
                    peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                )

        async with asyncio.TaskGroup() as group:
            group.create_task(produce())
            group.create_task(consume())
        elapsed = monotonic() - start
        waits = [w.report() for w in watches]
        final = await shape(db, conn, schema)
        assert final["chunks"] == final["docs"] == snapshot["chunks"] and final["nulls"] == 0
        assert totals["embedded"] == sum(meter.calls)
        digest = await pipeline.digest(db)
        after = {}
        if options.deferred:
            assert final["graph_bytes"] == snapshot["graph_bytes"] == 0
            assert schema and conn
            await conn.execute("set maintenance_work_mem='768MB'")
            await conn.execute("set max_parallel_maintenance_workers=0")
            build_start = monotonic()
            await conn.execute(
                f"CREATE INDEX ix_vfs_chunks_embedding ON {schema}.vfs_chunks USING hnsw (embedding vector_cosine_ops)"
            )
            after["graph_s"] = monotonic() - build_start
            after["rebuilt"] = await shape(db, conn, schema)
            assert await pipeline.digest(db) == digest and after["rebuilt"]["graph_bytes"] > 0
        record(
            engine,
            "drain",
            **after,
            elapsed_s=elapsed,
            files=n * cycles,
            totals=totals,
            waits=waits,
            state=final,
            hash_vector_sha256=digest,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=("pg", "sqlite"))
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--database", default="embed")
    p.add_argument("--files", type=int, default=10000)
    p.add_argument("--cycles", type=int, default=12)
    p.add_argument("--interval", type=float, default=200)
    p.add_argument("--deferred", action="store_true")
    p.set_defaults(locks=True, pending=True)
    args = p.parse_args()
    assert not args.deferred or args.engine == "pg"
    assert args.cycles % 2 == 0 and args.cycles >= 2
    asyncio.run(measure(args))
