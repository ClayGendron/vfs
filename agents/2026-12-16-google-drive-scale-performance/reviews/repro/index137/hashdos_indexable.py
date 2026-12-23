"""Hostile files that pass the posting index's gate (<= 2 MiB, <= 20,000 distinct grams) and still flood the interner.

Tokens: fixed 3-byte prefix + 5 letters from a 20-letter alphabet; ~13,800 possible trigrams at most.
"""

import itertools
import sys
import time

from vfs.models.lexical import lexical_builder
from vfs.storage.backends.database.indexing import MAX_INDEXABLE_BYTES, _indexable

ALPH = "abcdefghijklmnopqrst"
n_files = int(sys.argv[1])
hostile = sys.argv[2] == "hostile"
gen = ("qzx" + "".join(p) for p in itertools.product(ALPH, repeat=5))
if not hostile:
    import random

    rng = random.Random(1)
    gen = (rng.choice(ALPH) + "".join(rng.choice(ALPH) for _ in range(7)) for _ in itertools.count())
per_file = (MAX_INDEXABLE_BYTES - 1024) // 9
docs = []
for i in range(n_files):
    body = " ".join(itertools.islice(gen, per_file))
    docs.append((i + 1, body))
print("per_file_tokens", per_file, "bytes", len(docs[0][1]), "indexable", all(_indexable(d) for _, d in docs))
b = lexical_builder()
t0 = time.perf_counter()
b.add_docs(docs)
print(f"files={n_files} hostile={hostile} add_docs={time.perf_counter() - t0:.2f}s vocab={len(b.vocabulary())}")
