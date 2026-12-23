"""Whether either block choice loses a result: both against a ranking that reads every block of every term.

    uv run --no-sync python exp8_exhaustive.py

SQLite, a 20,000-file base, then three segments of 5,000 files. For live sets of 1, 2 and 4 and top 60: how many of the
exhaustive answer's chunks each choice returns, how many ranks hold a lower score than the truth (ties apart), and the largest gap between a chunk's returned and true score. The
tree's search asks its lexical leg for more than the caller's limit, so ``k`` is also tried at 10 and 300.
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from common import Store, save
from exp2_live_segments import PART, QUERIES
from exp3_threshold import Feed
from exp7_block_choice import by_segment
from tiers import segment_of_parts
from vfs.models.lexical import ScoreBlock, decode_summary, score_blocks, tokenize
from vfs.storage.backends.database.lexical import chunk_ranking, lexical_stats, posting_columns


async def every_block(session, tables, live, stats, present, k):  # noqa: ANN001, ANN201
    postings = tables.lex_postings
    slots = [(epoch, row, term) for term in present for epoch, row in stats.slots[term]]
    index = {(epoch, term): at for at, (epoch, _row, term) in enumerate(slots)}
    maxima = {(epoch, term): decode_summary(row.blocks).max_weights for epoch, row, term in slots}
    rows = await session.execute(select(*posting_columns(postings)).where(postings.c.epoch.in_(live), postings.c.term.in_(present)))
    blocks = [ScoreBlock(index[(r.epoch, r.term)], maxima[(r.epoch, r.term)][r.block_no], bytes(r.doc_ids), bytes(r.tfs), bytes(r.dls)) for r in rows]
    return score_blocks(blocks, [row.idf for _e, row, _t in slots], stats.avg_dl, 10**9)[:k], len(blocks)


async def main() -> None:
    store = await Store("sqlite", "exp8").open()
    host, t, feed, out = store.host, store.tables, Feed(), []
    for epoch, files in enumerate([20_000, 5000, 5000, 5000], 1):
        parts = (feed.take(min(PART, files - at)) for at in range(0, files, PART))
        async with store.begin() as session:
            await segment_of_parts(store, session, epoch, None if epoch == 1 else 1, parts, {})
    await store.run("ANALYZE")
    for held in (1, 2, 4):
        live = tuple(range(1, held + 1))
        for k in (10, 60, 300):
            for query in QUERIES:
                async with store.begin() as session:
                    terms = tokenize(query)
                    stats = await lexical_stats(session, t, host.profile, live, terms, host.membership_budget)
                    present = [term for term in dict.fromkeys(terms) if term in stats.terms]
                    truth, blocks = await every_block(session, t, live, stats, present, k)
                    row = {"segments": held, "k": k, "query": query, "blocks": blocks}
                    exact = dict(truth)
                    for label, got in (
                        ("tree", await chunk_ranking(session, t, live, stats, present, k, None, host.profile, host.membership_budget)),
                        ("by_segment", await by_segment(session, t, live, stats, present, k, host.profile, host.membership_budget)),
                    ):
                        shared = [(i, s) for i, s in got if i in exact]
                        lower = sum(true - given > 1e-9 for (_i, true), (_j, given) in zip(truth, got, strict=True))
                        row[label] = {"found": len(shared), "of": len(truth), "ranks_scored_lower": lower, "score_gap": round(max((abs(s - exact[i]) for i, s in shared), default=0), 4)}
                    out.append(row)
                    print(row, file=sys.stderr)
    save("exp8-sqlite", out)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main())
