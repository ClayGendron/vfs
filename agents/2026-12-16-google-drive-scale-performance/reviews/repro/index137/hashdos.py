"""Does a document of chosen tokens degrade the lexical builder's interner (seeded FxHasher) to quadratic work?

Hostile tokens: 8 bytes, a fixed 3-byte prefix and 5 varying bytes. Fx's multiply keeps low hash bits a
function of low input bits only, so these land on at most ~32 bucket starts whatever the seed. Control:
8-byte tokens with all bytes random. Reports time per doubling (an order-of-magnitude signal only).
"""

import random
import sys
import time

from vfs.models.lexical import lexical_builder

ALPH = "abcdefghijklmnopqrstuvwxyz0123456789"


def tokens(n: int, hostile: bool, rng: random.Random) -> list[str]:
    seen: set[str] = set()
    while len(seen) < n:
        if hostile:
            seen.add("qzx" + "".join(rng.choice(ALPH) for _ in range(5)))
        else:
            seen.add(rng.choice("abcdefghijklmnopqrstuvwxyz") + "".join(rng.choice(ALPH) for _ in range(7)))
    return list(seen)


def run(n: int, hostile: bool) -> float:
    rng = random.Random(n)
    toks = tokens(n, hostile, rng)
    docs = [(i + 1, " ".join(toks[j : j + 5000])) for i, j in enumerate(range(0, n, 5000))]
    b = lexical_builder()
    t0 = time.perf_counter()
    b.add_docs(docs)
    return time.perf_counter() - t0


sizes = [int(x) for x in sys.argv[1:]] or [62_500, 125_000, 250_000]
for n in sizes:
    c = run(n, False)
    h = run(n, True)
    print(f"n={n:>8} control={c:8.3f}s hostile={h:8.3f}s ratio={h / c:7.1f}", flush=True)
