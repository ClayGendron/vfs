"""A real mount's lexical top against the top of every block, on SQLite and Postgres 16; and a window old text fills.

4,000 files of random common words, then 1,500 more in one refresh, so two live segments hold overflowing terms.
`chunk_ranking` runs as shipped, then with the rule of this part put in place of `select_blocks` in memory only.
Counts answers that differ, block rows fetched past the head, and statements; no clock.
"""

from __future__ import annotations

import asyncio
import random
import tempfile

from what_a_partial_caller_counts_today import Entry, Path, SYSTEM, lex, select, shipped, store, with_term, write

from round_two_against_every_block import named
from vfs.models.lexical import ScoreBlock, decode_summary, score_blocks
from vfs.storage.backends.database import indexing, search


async def top(storage, session, live, words, k, rule):
    host = storage._host
    tables, budget = host.tables, host.membership_budget
    stats = await lex.lexical_stats(session, tables, host.profile, live, words, budget)
    present = [w for w in words if w in stats.terms]
    order = [epoch for t in present for epoch, row in stats.slots[t] if len(decode_summary(row.blocks).first_ids) > lex.HEAD_BLOCKS]
    real, tails = lex.select_blocks, []
    lex.select_blocks = lambda held, c, s, theta: named(rule, held, c, s, theta, order)
    real_tail = lex.tail_block_statements

    def counting(postings, wanted, profile, membership_budget):
        made = real_tail(postings, wanted, profile, membership_budget)
        tails.append((sum(map(len, wanted.values())), len(made)))
        return made

    lex.tail_block_statements = counting
    try:
        got = await lex.chunk_ranking(session, tables, live, stats, present, k, None, host.profile, budget)
    finally:
        lex.select_blocks, lex.tail_block_statements = real, real_tail
    postings = tables.lex_postings
    slots = {(e, t): (i, row.idf, decode_summary(row.blocks).max_weights) for i, (e, t, row) in enumerate((e, t, r) for t in present for e, r in stats.slots[t])}
    rows = (await session.execute(select(postings).where(postings.c.term.in_(present)))).all()
    every = [ScoreBlock(slots[r.epoch, r.term][0], slots[r.epoch, r.term][2][r.block_no], bytes(r.doc_ids), bytes(r.tfs), bytes(r.dls)) for r in rows if r.epoch in live]
    exact = score_blocks(every, [v[1] for v in slots.values()], stats.avg_dl, 10**9)[:k]
    return [i for i, _ in got] != [i for i, _ in exact], tails[0]


async def ranking(kind, tmp):
    storage, drop = await store(kind, tmp)
    try:
        rng = random.Random(3)
        words = [f"w{i}" for i in range(24)]
        weights = [1 / (i + 1) ** 0.4 for i in range(24)]

        def body():
            return " ".join(rng.choices(words, weights, k=rng.randint(8, 40))) + (" rareword" if rng.random() < 0.01 else "") + "\n"

        await write(storage, {f"/a/{n % 40}/{n}.txt": body() for n in range(4000)})
        assert (await storage.rebuild()).success
        await write(storage, {f"/b/{n % 40}/{n}.txt": body() for n in range(1500)})
        assert (await storage.refresh()).success
        queries = [tuple(rng.sample(words[:10], 3)) for _ in range(20)] + [("rareword", *rng.sample(words[:10], 2)) for _ in range(20)]
        async with storage._host.session_factory() as session:
            live = await indexing.live_set(session, storage._host.tables, 1)
            for k in (10, 1000):
                for rule in ("shipped", "every other", "every other of the segment, margin"):
                    differ, blocks, sent = 0, 0, 0
                    for query in queries:
                        wrong, (fetched, statements) = await top(storage, session, live, list(query), k, rule)
                        differ, blocks, sent = differ + wrong, blocks + fetched, sent + statements
                    print(f"  {len(live)} segments, k={k}, {rule}: differs on {differ} of {len(queries)}, later blocks {blocks}, statements {sent}")
    finally:
        await storage.close()
        await drop()


async def small(tmp):
    """The corpus the store test uses: one head block, 900 files in the base and 500 in a delta, four words."""
    storage, _ = await store("sqlite", tmp)
    rng = random.Random(5)
    words = ["amber", "birch", "cedar", "delta"]

    def body():
        return " ".join(rng.choices([*words, "x1", "x2", "x3"], k=rng.randint(4, 30))) + "\n"

    await write(storage, {f"/a/{n:04}.txt": body() for n in range(900)})
    assert (await storage.rebuild()).success
    await write(storage, {f"/b/{n:04}.txt": body() for n in range(500)})
    assert (await storage.refresh()).success
    kept, lex.HEAD_BLOCKS = lex.HEAD_BLOCKS, 1
    async with storage._host.session_factory() as session:
        live = await indexing.live_set(session, storage._host.tables, 1)
        for rule in ("shipped", "every other of the segment, margin"):
            for k in (1, 10, 100):
                found = [await top(storage, session, live, q, k, rule) for q in (words[:2], words[:3], words)]
                print(f"  k={k}, {rule}: differs {[w for w, _ in found]}, later blocks {[t[0] for _, t in found]}")
    lex.HEAD_BLOCKS = kept
    await storage.close()


async def window(tmp):
    storage, _ = await store("sqlite", tmp)
    await write(storage, {f"/s/old{n}.txt": "falcon falcon falcon\n" for n in range(6)} | {"/s/live.txt": "falcon among many other words here\n"})
    assert (await storage.rebuild()).success
    await write(storage, {f"/s/old{n}.txt": "nothing\n" for n in range(6)})
    kept, search.FUSION_K = search.FUSION_K, 3
    for label, turn in (("today", shipped), ("with the term", with_term)):
        turn()
        result = await storage.search(query="falcon", globs=("/s/*.txt",), authority=SYSTEM)
        found = [str(r.path) for r in result.rows], [e.data for e in result.errors if e.data]
        print(f"  a window of 3 and six rewritten files that held the word, {label}:", *found)
    shipped()
    search.FUSION_K = kept
    await storage.close()


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("sqlite", "postgres"):
            print(kind)
            await ranking(kind, tmp)
        print("the store test's corpus, sqlite, one head block")
        await small(tmp)
        print("a scoped search by a whole caller, sqlite")
        await window(tmp)


asyncio.run(main())
