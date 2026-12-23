"""add_raw_docs (and indexing._feed_docs) against add_docs(folded_bytes(...)), the dev-era feed."""

import random

from vfs.models.code_grams import folded_bytes
from vfs.models.postings import postings_builder
from vfs.storage.backends.database.indexing import _feed_docs

rng = random.Random(3)
PIECES = ["a", "B", "\r", "\n", "\r\n", "\x00", "é", "É", "ß", "K", "İ", "ı", "́", "中", "😀", "Σ", "ς", " ", "_", "ﬁ"]


def doc() -> str:
    return "".join(rng.choice(PIECES) for _ in range(rng.choice([0, 1, 2, 3, 10, 300, 5000])))


def drain(b) -> list:
    out = []
    while (batch := b.next_batch(1 << 16)) is not None:
        out.extend((g, bytes(blob), c) for g, blob, c in batch)
    return out


bad = 0
for trial in range(300):
    n = rng.choice([1, 3, 7, 8, 9, 40])
    docs = [(i + 1, doc()) for i in range(n)]
    surrogate = trial % 10 == 0
    if surrogate:
        docs[rng.randrange(n)] = (docs[0][0] if n == 1 else docs[rng.randrange(n)][0], "x\ud800yz abc")
        docs = sorted(dict(docs).items())
    a = postings_builder()
    _feed_docs(a, docs)
    b = postings_builder()
    b.add_docs([(i, folded_bytes(t)) for i, t in docs])
    if drain(a) != drain(b):
        bad += 1
        print("MISMATCH trial", trial, surrogate)

# error type on a surrogate straight into add_raw_docs
try:
    postings_builder().add_raw_docs([(1, "a\ud800b")])
except Exception as exc:  # noqa: BLE001
    print("surrogate raises", type(exc).__name__)
# non-increasing ids are refused before any doc is posted
p = postings_builder()
try:
    p.add_raw_docs([(1, "abcdef"), (1, "ghijkl")])
except ValueError as exc:
    print("dup id refused:", exc)
print("trials 300 mismatches", bad)
