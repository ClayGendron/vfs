"""Whether round two stays exact and bounded when statistics move under stored block bounds and a fresh tier joins.

    uv run python pruning.py

A base of 12,000 files is built by vfs's ``LexicalBuilder`` (stored idf, maxima and summaries). 2,500 fresh files make
the tier. For each query the two rounds of ``chunk_ranking`` are replayed over the base in four ways and compared
with scoring every block. ``round_two.py`` shows the shipped choice misses blocks on the live tree, so each way runs
twice: with the shipped ``select_blocks``, and with every other overflowing term's maximum counted as still to come.

- ``today``      stored idf, stored bounds, fresh apart;
- ``rescaled``   summed idf, bounds scaled by idf ratio and by mean length where it grew, fresh apart;
- ``unscaled``   summed idf over the stored bounds as they are (the mistake to rule out);
- ``joined``     as ``rescaled``, the fresh blocks scored in round one, so the k-th score starts from both tiers.
"""

from __future__ import annotations

import random
import statistics
from bisect import bisect_right
from collections import Counter

from common import corpus, counted, save, split

from vfs.models.lexical import (
    BM25_K1,
    ScoreBlock,
    decode_summary,
    idf,
    lexical_builder,
    score_blocks,
    select_blocks,
)

HEAD = 8
FRESH_FROM = 5_000_000
WAYS = [f"{way}, {how}" for way in ("today", "rescaled", "unscaled", "joined") for how in ("shipped", "whole rest")]


def built(files, first: int):
    builder, doc_id, held = lexical_builder(), first, []
    for pieces in split(files):
        docs = []
        for piece in pieces:
            docs.append((doc_id, piece))
            doc_id += 1
        if docs:
            builder.add_docs(docs)
            held += docs
    n, avg = builder.finish()
    rows, blocks = {}, {}
    while (batch := builder.next_df_batch(20_000)) is not None:
        rows.update({r[0]: r for r in batch})
    while (batch := builder.next_batch(20_000)) is not None:
        for term, no, _count, ids, tfs, dls in batch:
            blocks.setdefault(term, {})[no] = (ids, tfs, dls)
    return n, avg, rows, blocks, held


def whole_rest(summaries, candidates, scores, theta) -> list[list[int]]:
    """The blocks able to lift any chunk, seen or not, past *theta*, whichever terms' blocks are fetched beside them."""
    maxima, out = [max(s.max_weights) for s in summaries], []
    for at, s in enumerate(summaries):
        rest, best = sum(maxima) - maxima[at], [0.0] * len(s.first_ids)
        for chunk, score in zip(candidates, scores, strict=True):
            if (no := bisect_right(s.first_ids, chunk) - 1) >= 0:
                best[no] = max(best[no], score)
        out.append([no for no, top in enumerate(s.max_weights) if top + rest + best[no] >= theta])
    return out


def two_rounds(terms, idfs, avg, k, base, scale, extra, choose):
    """Round one, the choice, round two: the ranking and the blocks fetched in each round."""
    _n, _avg, rows, blocks, _held = base
    summaries = {}
    for i, t in enumerate(terms):
        if t in rows:
            s = decode_summary(rows[t][4])
            for at in range(len(s.max_weights)):
                s.max_weights[at] *= scale[i]
            summaries[i] = s
    made = lambda i, no: ScoreBlock(i, summaries[i].max_weights[no], *blocks[terms[i]][no])  # noqa: E731
    head = [made(i, no) for i in summaries for no in blocks[terms[i]] if no < HEAD]
    seen = score_blocks([*head, *extra], idfs, avg, 10**9)
    theta = seen[k - 1][1] if len(seen) >= k else 0.0
    held = dict(seen)
    ids = sorted(held)
    over = [i for i in summaries if len(summaries[i].first_ids) > HEAD]
    chosen = choose([summaries[i] for i in over], ids, [held[c] for c in ids], theta)
    tail = [made(i, no) for i, nos in zip(over, chosen, strict=True) for no in nos if no >= HEAD]
    return score_blocks([*head, *tail, *extra], idfs, avg, k), len(head), len(tail)


def same(a, b) -> bool:
    return [(i, round(s, 9)) for i, s in a] == [(i, round(s, 9)) for i, s in b]


def main() -> None:
    rng = random.Random(4)
    files = corpus(14_500)
    base, fresh = built(files[:12_000], 1), built(files[12_000:], FRESH_FROM)
    n, avg, rows, blocks, held = base
    fn, favg, frows, fblocks, _ = fresh
    total_n, joint_avg = n + fn, (n * avg + fn * favg) / (n + fn)
    common = [t for t, r in rows.items() if r[1] > HEAD * 128]
    queries = []
    for _ in range(150):
        _id, text = rng.choice(held)
        words = [t for t in counted(text).tfs if len(t) > 2]
        if len(words) > 6:
            queries.append(rng.sample(words, rng.choice((2, 3, 4))))
    queries += [rng.sample(common, size) for size in (1, 3, 8) for _ in range(40)]
    out = {"base_chunks": n, "fresh_chunks": fn, "avg_dl": [avg, joint_avg], "queries": len(queries), "k": {}}
    for k in (10, 1_000):
        cells = {w: Counter() for w in WAYS}
        tails = {w: [] for w in WAYS}
        every = []
        for terms in queries:
            stored = [rows[t][2] if t in rows else idf(frows[t][1], total_n) if t in frows else 0.0 for t in terms]
            summed = [
                idf((rows[t][1] if t in rows else 0) + (frows[t][1] if t in frows else 0), total_n) for t in terms
            ]
            lift = max(1.0, joint_avg / avg)
            ratio = [s / b * lift if t in rows else 1.0 for s, b, t in zip(summed, stored, terms, strict=True)]
            tier = lambda idfs: [
                ScoreBlock(i, idfs[i] * (BM25_K1 + 1), *b)
                for i, t in enumerate(terms)
                for b in fblocks.get(t, {}).values()
            ]  # noqa: E731
            whole = [ScoreBlock(i, 1e9, *b) for i, t in enumerate(terms) for b in blocks.get(t, {}).values()]
            every.append(sum(len(blocks.get(t, {})) for t in terms))
            plans = {
                "today": (stored, avg, [1.0] * len(terms), []),
                "rescaled": (summed, joint_avg, ratio, []),
                "unscaled": (summed, joint_avg, [1.0] * len(terms), []),
                "joined": (summed, joint_avg, ratio, tier(summed)),
            }
            for way, (idfs, mean, scale, extra) in plans.items():
                right = score_blocks([*whole, *extra], idfs, mean, k)
                for how, choose in (("shipped", select_blocks), ("whole rest", whole_rest)):
                    got, head, tail = two_rounds(terms, idfs, mean, k, base, scale, extra, choose)
                    cells[f"{way}, {how}"]["wrong"] += not same(got, right)
                    cells[f"{way}, {how}"]["head"] += head
                    tails[f"{way}, {how}"].append(tail)
        out["k"][k] = {
            w: {
                "wrong_rankings": cells[w]["wrong"],
                "head_blocks_total": cells[w]["head"],
                "tail_blocks_total": sum(tails[w]),
                "tail_blocks_p90": sorted(tails[w])[int(0.9 * len(tails[w]))],
            }
            for w in WAYS
        } | {"every_block_total": sum(every), "every_block_median": statistics.median(every)}
        print(k, out["k"][k], flush=True)
    save("pruning.json", out)


main()
