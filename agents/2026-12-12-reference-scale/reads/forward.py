"""Select authorized chunks first and recompute lexical statistics. Disposable, clean, one-scope test only."""

from __future__ import annotations

import argparse
import asyncio
import time
from unittest.mock import patch

from fixture import BANDS, Population
from matrix import OBSERVE, VERBS, Meter, compare
from plans import nodes
from seeks import scoped
from sqlalchemy import event, text
from stores import TARGET, emit, must, store

from vfs.authority import Authority, Principal
from vfs.models.lexical import BM25_B, BM25_K1, ScoreBlock, SummaryRow, lexical_builder
from vfs.paths import Path
from vfs.storage.backends.database import search
from vfs.storage.backends.database.lexical import Lexicon, TermStatistics


async def rebuild_visible(session, tables, view, terms, meter):
    """One text per live chunk. Tiny bind sets only. No pending labels, deleted rows, vectors or overlays."""
    e, c = tables.entry.fullname, tables.chunks.fullname
    pg = session.get_bind().dialect.name == "postgresql"
    probes, binds = [], {}

    def add(test, idx, *values):
        params = []
        for value in values:
            name = f"p{len(binds)}"
            binds[name] = value
            params.append(":" + name)
        hints = "" if pg else " indexed by ix_vfs_entries_" + idx
        pred = test.format(*params)
        probes.append(f"select entry_id from {e}{hints} where deleted_at is null and kind='file' and {pred}")

    rights = view.rights
    add("everyone_level>={}", "everyone_path", int(rights.need))
    for arm in rights.owner_arms:
        add("owner_id={}", "owner_id", arm.owner)
    grant = rights.ranges().arms
    for point in grant.points:
        add("path={}", "live_path", point)
    for lo, hi in grant.opens:
        add("path>{} and path<{}", "live_path", lo, hi)
    visible = " union ".join(probes)
    if pg:
        query = f"select k.id,k.content from ({visible}) v cross join lateral (select id,content from {c} where entry_id=v.entry_id offset 0) k"
    else:
        query = f"select k.id,k.content from ({visible}) v cross join {c} k indexed by ix_vfs_chunks_entry_id where k.entry_id=v.entry_id"
    items = sorted((int(r.id), r.content) for r in await session.execute(text(query), binds))
    meter.counts["source_bytes"] = sum(len(t.encode()) for _, t in items)
    b = lexical_builder()
    for start in range(0, len(items), 4096):
        b.add_docs(items[start : start + 4096])
    count, avg = b.finish()
    assert count == len(items)
    summaries = {}
    while batch := b.next_df_batch(1024):
        for rec in batch:
            if rec[0] in terms:
                summaries[rec[0]] = SummaryRow(*rec)
    keys = [t for t in terms if t in summaries]
    weights = [summaries[t].idf for t in keys]
    blocks = []
    while batch := b.next_batch(1024):
        for term, _block, _count, ids, tfs, dls in batch:
            if term in keys:
                pos = keys.index(term)
                blocks.append(ScoreBlock(pos, weights[pos] * (1 + BM25_K1), ids, tfs, dls))
    return Lexicon(TermStatistics(summaries, count, avg, BM25_K1, BM25_B, {}), blocks, weights, [i for i, _ in items])


async def profile(s, engine, caller):
    """Count the sizes of unmodified lexical joins. Explain one of each shape outside the timed read."""
    sample = {}
    driver = s._host.engine.sync_engine

    def count(conn, cursor, sql, params, *args):
        if sql.startswith("EXPLAIN") or "vfs_lex_docs" not in sql or "vfs_entries" not in sql or "sum(" in sql:
            return
        key = (len(params), tuple(len(p) for p in params if isinstance(p, (list, tuple))))
        if key in sample:
            sample[key]["executions"] += 1
            return
        pg = engine == "postgres"
        prefix = "EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " if pg else "EXPLAIN QUERY PLAN "
        result = conn.exec_driver_sql(prefix + sql, params).all()
        plan = nodes(result[0][0][0]["Plan"]) if pg else [r[3] for r in result]
        sample[key] = dict(params=key[0], arrays=key[1], executions=1, plan=plan)

    event.listen(driver, "after_cursor_execute", count)
    try:
        await must(s.search(**VERBS["search"], authority=caller))
    finally:
        event.remove(driver, "after_cursor_execute", count)
    return list(sample.values())


async def run(engine, steps):
    async with store(engine) as s:
        pop = Population(s)
        await pop.seed()
        meter = Meter(engine == "postgres", OBSERVE.format(s._host.tables.entry.schema))
        meter.install(s)
        controls = {}

        async def dummy(*args, **kwargs):
            return TermStatistics({}, 0, 0.0, BM25_K1, BM25_B, {})

        async def replace(session, tables, profile, budget, live, stats, terms, view):
            assert len(live) == 1
            return await rebuild_visible(session, tables, view, terms, meter)

        for size, maximum in steps:
            await pop.grow(size, maximum)
            for n in BANDS:
                if n > maximum:
                    break
                caller = Authority.of(Principal(f"v{n}"))
                await must(s.read(path=Path(TARGET), authority=caller))
                if n not in controls:
                    direct = VERBS["search"].copy()
                    direct["globs"] = (TARGET,)
                    original = await must(s.search(**direct, authority=caller))
                    assert len(original.rows) == 1 and original.lexical_stats["n_docs"] == n
                    controls[n] = original.model_dump()
                with (
                    scoped(s, "search", engine == "sqlite") as trace,
                    patch.object(search, "lexical_stats", dummy),
                    patch.object(search, "visible_lexicon", replace),
                ):
                    meter.start()
                    t = time.monotonic()
                    result = await must(s.search(**VERBS["search"], authority=caller))
                    seconds = time.monotonic() - t
                    work = meter.stop()
                changed = compare(controls[n], result.model_dump())
                assert trace == [1] and result.lexical_stats["n_docs"] == n
                assert not changed and not work["bytes"] and not work["summary"], changed
                if n == 100 and size == steps[-1][0]:
                    work["standard_join_profiles"] = await profile(s, engine, caller)
                emit(dict(engine=engine, size=size, visible=n, equal=not changed, seconds=round(seconds, 4), **work))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["postgres", "sqlite"])
    parser.add_argument("--tiny", action="store_true")
    args = parser.parse_args()
    steps = [(1000, 1000), (6000, 1000)] if args.tiny else [(50_000, 50_000), (100_000, 50_000), (1_000_000, 500_000)]
    asyncio.run(run(args.engine, steps))
