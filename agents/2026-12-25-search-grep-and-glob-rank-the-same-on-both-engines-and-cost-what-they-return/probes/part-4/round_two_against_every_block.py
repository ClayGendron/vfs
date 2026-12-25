"""Which later blocks round two names, and whether its top k is the top k of every block.

Kernel only, no store: the native builder makes the blocks, the native scorer scores them, and the rule that
names the later blocks is run in four forms. The reference scores every block with no cut (k past the corpus).
Counts of wrong answers and of fetched blocks; no clock.
"""

from __future__ import annotations

import random
from array import array
from bisect import bisect_right

from vfs import _native
from vfs.models.lexical import BlockSummary, ScoreBlock, SummaryRow, decode_summary, score_blocks, select_blocks

HEAD = 8
MARGIN = 1e-9


def built(docs, live=1):
    """Segments of *docs*: per segment, (summaries by term, blocks by term); all weighed under the first's statistics."""
    size = -(-len(docs) // live)
    out, base = [], None
    for at in range(0, len(docs), size):
        builder = _native.LexicalBuilder()
        builder.add_docs(docs[at : at + size])
        if base is None:
            base = builder.finish()
        else:
            held = {t: s.idf for t, s in out[0][0].items()}
            builder.finish_under(base[1], [held.get(t, 1.0) for t, _ in builder.vocabulary()])
        summaries, blocks = {}, {}
        while batch := builder.next_df_batch(1000):
            summaries.update({row[0]: SummaryRow(*row) for row in batch})
        while batch := builder.next_batch(1000):
            for term, no, _count, ids, tfs, dls in batch:
                blocks.setdefault(term, []).append((no, ids, tfs, dls))
        out.append((summaries, blocks))
    return base[1], out


def named(rule, held, cands, scores, theta, segment_of):
    """The later blocks each overflowing slot fetches under *rule*; *held* is each slot's decoded summary."""
    if rule == "shipped":
        return select_blocks(held, cands, scores, theta)
    maxima = [max(s.max_weights) for s in held]
    bar = theta * (1 - MARGIN) if rule.endswith("margin") else theta
    out = []
    for i, s in enumerate(held):
        rest = 0.0
        for j, m in enumerate(maxima):
            if j != i and ("segment" not in rule or segment_of[j] == segment_of[i]):
                rest += m
        best = [float("-inf")] * len(s.first_ids)
        for c, score in zip(cands, scores):
            b = bisect_right(s.first_ids, c) - 1
            if b >= 0:
                best[b] = max(best[b], score)
        out.append([b for b, (m, l) in enumerate(zip(s.max_weights, best)) if m + rest >= bar or l + m + rest >= bar])
    return out


def run(docs, queries, k, live, rules, tally):
    avg, segments = built(docs, live)
    for query in queries:
        slots = [(at, t) for t in query for at, (s, _b) in enumerate(segments) if t in s]
        decoded = [decode_summary(segments[at][0][t].blocks) for at, t in slots]
        idfs = [segments[at][0][t].idf for at, t in slots]
        every = [
            [ScoreBlock(i, decoded[i].max_weights[no], ids, tfs, dls) for no, ids, tfs, dls in segments[at][1][t]]
            for i, (at, t) in enumerate(slots)
        ]
        flat = [b for bs in every for b in bs]
        exact = score_blocks(flat, idfs, avg, 10**9)[:k]
        cut = score_blocks(flat, idfs, avg, k)
        tally["queries"] = tally.get("queries", 0) + 1
        tally["scorer cut: ids differ"] = tally.get("scorer cut: ids differ", 0) + ([i for i, _ in cut] != [i for i, _ in exact])
        head = [b for bs in every for b in bs[:HEAD]]
        first = score_blocks(head, idfs, avg, 10**9)
        theta = first[k - 1][1] if len(first) >= k else 0.0
        score_of = dict(first)
        cands = sorted(score_of)
        over = [i for i in range(len(slots)) if len(every[i]) > HEAD]
        tally["overflowing slots"] = tally.get("overflowing slots", 0) + len(over)
        tally["later blocks held"] = tally.get("later blocks held", 0) + sum(len(every[i]) - HEAD for i in over)
        for rule in rules:
            chosen = named(rule, [decoded[i] for i in over], cands, [score_of[c] for c in cands], theta, [slots[i][0] for i in over])
            tail = [every[i][no] for i, nos in zip(over, chosen) for no in nos if no >= HEAD]
            # An uncut scorer over what was fetched, so a difference is the rule's and not the scorer's cut.
            got = score_blocks(head + tail, idfs, avg, 10**9)[:k]
            t = tally.setdefault(rule, {"ids differ": 0, "scores differ past 1e-9": 0, "later blocks fetched": 0})
            t["ids differ"] += [i for i, _ in got] != [i for i, _ in exact]
            t["scores differ past 1e-9"] += any(abs(a[1] - b[1]) > 1e-9 for a, b in zip(got, exact))
            t["later blocks fetched"] += len(tail)


def spread(rng, n):
    words = [f"w{i}" for i in range(60)]
    weights = [1 / (i + 1) ** 0.6 for i in range(60)]
    return [(i + 1, " ".join(rng.choices(words, weights, k=rng.randint(5, 60)))) for i in range(n)]


def tied(rng, n):
    bodies = [" ".join(rng.choices([f"w{i}" for i in range(8)], k=rng.randint(4, 9))) for _ in range(6)]
    return [(i + 1, rng.choice(bodies)) for i in range(n)]


RULES = ["shipped", "every other", "every other of the segment", "every other of the segment, margin"]

def main():
    print("Two terms, one later block each over one id range, maxima 3.0 and 1.0, theta 3.5, no candidate in range")
    pair = [BlockSummary(array("q", [1]), array("d", [3.0])), BlockSummary(array("q", [1]), array("d", [1.0]))]
    print("  shipped kernel:", select_blocks(pair, [], [], 3.5), " every other:", named("every other", pair, [], [], 3.5, [0, 0]))

    for name, make, n, terms in (("spread", spread, 12_000, 14), ("tied", tied, 6_000, 8)):
        for live in (1, 4):
            for k in (10, 1000):
                rng = random.Random(4)
                tally = {}
                for _ in range(3):
                    docs = make(rng, n)
                    queries = [tuple(rng.sample([f"w{i}" for i in range(terms)], rng.choice((2, 3, 4)))) for _ in range(40)]
                    run(docs, queries, k, live, RULES, tally)
                print(f"\n{name} corpus, {n} chunks, {live} live segment(s), k={k}")
                for key, value in tally.items():
                    print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
