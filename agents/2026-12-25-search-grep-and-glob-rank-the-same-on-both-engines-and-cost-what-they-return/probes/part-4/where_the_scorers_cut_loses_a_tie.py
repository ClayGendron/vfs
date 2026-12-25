"""Whether the native scorer's cut at k ever answers other ids than the uncut scores, where scores tie.

Blocks are made by hand: every posting has tf 1 and one length, several terms share one idf, and each bound is the
true maximum, so sums that are equal as real numbers are formed in different orders. Counts only.
"""

import random

from vfs.models.lexical import ScoreBlock, encode_block, score_blocks, term_weight

rng = random.Random(7)
runs = wrong = 0
least = None
for _ in range(200_000):
    unit = rng.random()
    idfs = [unit * rng.randint(1, 9) for _ in range(rng.randint(4, 9))]
    held, blocks = [], []
    for term, value in enumerate(idfs):
        ids = sorted(rng.sample(range(1, 31), rng.randint(1, 4)))
        held.append(ids)
        blocks.append(ScoreBlock(term, term_weight(1, 10, 10.0, value), *encode_block(ids, [1] * len(ids), [10] * len(ids))))
    k = rng.randint(1, 5)
    whole, cut = score_blocks(blocks, idfs, 10.0, 10**9)[:k], score_blocks(blocks, idfs, 10.0, k)
    runs += 1
    if whole != cut:
        wrong += 1
        if least is None or sum(map(len, held)) < sum(map(len, least[1])):
            least = (idfs, held, k, whole, cut)
print(f"random blocks {runs}, answers that differ under the cut {wrong}")
for name, value in zip(("idfs", "ids by term", "k", "uncut", "cut"), least):
    print(f"  the smallest, {name}: {value}")

# Three equal places, one term each, every later block needed: how often a sum formed from the total less a term's
# own maximum falls under the same sum formed in the scorer's order.
under, example = 0, None
for _ in range(100_000):
    maxima = sorted((round(rng.random() * 9, 2) for _ in range(3)), reverse=True)
    theta = (maxima[0] + maxima[1]) + maxima[2]
    total = sum(maxima)
    if any(m + (total - m) < theta for m in maxima):
        under += 1
        example = example or (maxima, theta, [m + (total - m) for m in maxima])
print(f"three maxima whose rounded sum falls under a tie: {under} of 100000, the first {example}")
