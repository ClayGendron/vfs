"""Why search slows with live segments: the block choice adds up maxima across segments, where a chunk lives in one.

    uv run --no-sync python exp7_block_choice.py sqlite

The store is exp2's. ``tree`` is ``chunk_ranking`` as it stands: every (term, segment) slot is a term of its own to
``select_blocks``, so a block's bound is lifted by the maxima of slots no chunk of it can be in. ``by_segment`` calls
the same kernel once a segment over that segment's slots, with the one shared k-th score. The two answers are
compared, and each query's time is split between the statements and the rest.
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import time

from sqlalchemy import select

from common import Store, save
from exp2_live_segments import BATCHES, KS, PART, QUERIES, SMALL, SMALL_FILES, Counting
from exp3_threshold import Feed
from tiers import segment_of_parts
from vfs.models.lexical import ScoreBlock, decode_summary, score_blocks, select_blocks, tokenize
from vfs.storage.backends.database.lexical import HEAD_BLOCKS, chunk_ranking, lexical_stats, posting_columns, tail_block_statements
from vfs.storage.backends.database.membership import live_chunks, membership

LIMIT = 60


class Timed(Counting):
    """A counting session that also keeps the time its statements took."""

    seconds = 0.0

    async def execute(self, statement):  # noqa: ANN001, ANN201
        mark = time.perf_counter()
        rows = await super().execute(statement)
        self.seconds += time.perf_counter() - mark
        return rows


async def by_segment(session, tables, live, stats, present, k, profile, budget):  # noqa: ANN001, ANN201
    postings = tables.lex_postings
    rows = {(epoch, term): row for term in present for epoch, row in stats.slots[term]}
    slots = list(rows)
    summaries = {slot: decode_summary(rows[slot].blocks) for slot in slots}
    index, idfs = {slot: at for at, slot in enumerate(slots)}, [rows[slot].idf for slot in slots]

    def as_blocks(fetched):  # noqa: ANN001, ANN202
        return [ScoreBlock(index[(r.epoch, r.term)], summaries[(r.epoch, r.term)].max_weights[r.block_no],
                           bytes(r.doc_ids), bytes(r.tfs), bytes(r.dls)) for r in fetched]

    blocks: list[ScoreBlock] = []
    for epochs, probe in live_chunks(live, list(present), budget):
        in_slots = (membership(postings.c.epoch, epochs, profile), postings.c.term.in_(list(probe)))
        head = select(*posting_columns(postings)).where(*in_slots, postings.c.block_no < HEAD_BLOCKS)
        blocks += as_blocks((await session.execute(head)).all())
    scored = score_blocks(blocks, idfs, stats.avg_dl, 10**9)
    theta = scored[k - 1][1] if len(scored) >= k else 0.0
    score_of = dict(scored)
    ids = sorted(score_of)
    tail = [score_of[i] for i in ids]
    wanted: dict[tuple[int, str], list[int]] = {}
    for epoch in {epoch for epoch, _term in slots}:
        mine = [slot for slot in slots if slot[0] == epoch and len(summaries[slot].first_ids) > HEAD_BLOCKS]
        if not mine:
            continue
        chosen = select_blocks([summaries[slot] for slot in mine], ids, tail, theta)
        wanted |= {slot: [no for no in nos if no >= HEAD_BLOCKS] for slot, nos in zip(mine, chosen, strict=True)}
    for statement in tail_block_statements(postings, wanted, profile, budget):
        blocks += as_blocks((await session.execute(statement)).all())
    return score_blocks(blocks, idfs, stats.avg_dl, k)


async def main(engine: str) -> None:
    store = await Store(engine, "exp7").open()
    host, t, feed = store.host, store.tables, Feed()
    for epoch, files in enumerate([20_000, *[10_000] * BATCHES, *[SMALL_FILES] * SMALL], 1):
        parts = (feed.take(min(PART, files - at)) for at in range(0, files, PART))
        async with store.begin() as session:
            await segment_of_parts(store, session, epoch, None if epoch == 1 else 1, parts, {})
    await store.run("VACUUM ANALYZE" if engine == "postgresql" else "ANALYZE")
    out = []
    for k in KS:
        live, cells = tuple(range(1, k + 1)), {"tree": [], "by_segment": []}
        same = 0
        for query in QUERIES:
            terms, answers = tokenize(query), {}
            for label, held in cells.items():
                spent = []
                for _ in range(5):
                    async with store.begin() as session:
                        timed = Timed(session)
                        mark = time.perf_counter()
                        stats = await lexical_stats(timed, t, host.profile, live, terms, host.membership_budget)
                        present = [term for term in dict.fromkeys(terms) if term in stats.terms]
                        if label == "tree":
                            got = await chunk_ranking(timed, t, live, stats, present, LIMIT, None, host.profile, host.membership_budget)
                        else:
                            got = await by_segment(timed, t, live, stats, present, LIMIT, host.profile, host.membership_budget)
                        spent.append((time.perf_counter() - mark, timed.seconds))
                answers[label] = got
                held.append((statistics.median(s[0] for s in spent) * 1000, statistics.median(s[1] for s in spent) * 1000, timed.rows, timed.bytes))
            same += answers["tree"] == answers["by_segment"]
        row = {"segments": k, "same_answers": f"{same}/{len(QUERIES)}"}
        for label, held in cells.items():
            row[label] = dict(zip(("ms", "statement_ms", "rows", "bytes"), (round(statistics.mean(c), 1) for c in zip(*held, strict=True)), strict=True))
        out.append(row)
        print(row, file=sys.stderr)
    save(f"exp7-{engine}", out)
    await store.close()


if __name__ == "__main__":
    asyncio.run(main("postgresql" if sys.argv[1].startswith("p") else "sqlite"))
