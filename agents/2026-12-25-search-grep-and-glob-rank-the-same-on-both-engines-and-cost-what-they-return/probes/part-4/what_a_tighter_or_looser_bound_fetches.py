"""What bound names the fewest later blocks and stays exact: over many segments, with a rare word, and at exact ties.

Same harness as round_two_against_every_block.py (kernel only). `overlap` is the bound left for later: a block's
rest counts, for each other slot of its segment, the greatest maximum among that slot's blocks whose id range meets
its own. Counts only.
"""

from __future__ import annotations

import random
from bisect import bisect_left, bisect_right

import round_two_against_every_block as base
from vfs.models.lexical import ScoreBlock, decode_summary, score_blocks

plain = base.named


def named(rule, held, cands, scores, theta, segment_of):
    if rule != "overlap":
        return plain(rule, held, cands, scores, theta, segment_of)
    out = []
    for i, s in enumerate(held):
        firsts = list(s.first_ids)
        best = [float("-inf")] * len(firsts)
        for c, score in zip(cands, scores):
            b = bisect_right(firsts, c) - 1
            if b >= 0:
                best[b] = max(best[b], score)
        chosen = []
        for b, m in enumerate(s.max_weights):
            low, high = firsts[b], firsts[b + 1] if b + 1 < len(firsts) else 1 << 62
            rest = 0.0
            for j, other in enumerate(held):
                if j == i or segment_of[j] != segment_of[i]:
                    continue
                start = max(0, bisect_right(other.first_ids, low) - 1)
                stop = bisect_left(other.first_ids, high)
                rest += max(other.max_weights[start:stop], default=0.0)
            if m + rest >= theta * (1 - 1e-9) or best[b] + m + rest >= theta * (1 - 1e-9):
                chosen.append(b)
        out.append(chosen)
    return out


base.named = named
RULES = ["shipped", "every other", "every other of the segment, margin", "overlap"]


def with_rare(rng, n):
    docs = base.spread(rng, n)
    return [(i, body + (" rare rare" if rng.random() < 0.004 else "")) for i, body in docs]


print("Two to three common words and one rare word, k=10 and k=1000")
for live, k in ((1, 10), (1, 1000), (8, 10), (8, 1000)):
    rng, tally = random.Random(9), {}
    for _ in range(2):
        docs = with_rare(rng, 24_000)
        queries = [("rare", *rng.sample([f"w{i}" for i in range(14)], rng.choice((2, 3)))) for _ in range(25)]
        base.run(docs, queries, k, live, RULES, tally)
    print(f"\n{live} live segment(s), k={k}")
    for key, value in tally.items():
        print(f"  {key}: {value}")

print("\nCommon words alone, the overlap bound beside the rest")
for k in (10, 1000):
    rng, tally = random.Random(4), {}
    docs = base.spread(rng, 24_000)
    queries = [tuple(rng.sample([f"w{i}" for i in range(14)], rng.choice((2, 3, 4)))) for _ in range(30)]
    base.run(docs, queries, k, 1, RULES, tally)
    print(f"\n1 live segment, k={k}")
    for key, value in tally.items():
        print(f"  {key}: {value}")

print("\nOne text many times, 3,000 in the base and as many in a delta; the k-th place is a tie, k=1500")
tally = {}
rng = random.Random(1)
for trial in range(60):
    words = [f"t{i}" for i in range(rng.randint(3, 7))]
    body = " ".join(w for w in words for _ in range(rng.randint(1, 4)))
    # The filler makes the words' idfs differ from corpus to corpus and from one another.
    fill = [" ".join(rng.sample(words, 1)) for _ in range(rng.randint(5, 900))]
    docs = [(i + 1, t) for i, t in enumerate([body] * 3000 + fill)]
    docs += [(len(docs) + i + 1, body) for i in range(len(docs))]
    base.run(docs, [tuple(words)], 1500, 2, ["shipped", "every other", "every other of the segment", "every other of the segment, margin"], tally)
for key, value in tally.items():
    print(f"  {key}: {value}")
