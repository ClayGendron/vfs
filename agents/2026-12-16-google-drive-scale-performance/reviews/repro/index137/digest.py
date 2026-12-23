"""Digest every lexical and posting row the engine emits for a natural corpus plus a hostile mix, to diff dev vs PR."""

import hashlib
import pathlib
import random
import sys

from vfs.models.code_grams import folded_bytes
from vfs.models.lexical import lexical_builder
from vfs.models.postings import postings_builder

root = pathlib.Path(sys.argv[1])
texts = []
for p in sorted(root.rglob("*")):
    if p.suffix in {".py", ".md", ".rs"} and p.is_file() and ".venv" not in p.parts and "target" not in p.parts:
        try:
            texts.append(p.read_text("utf-8"))
        except (UnicodeDecodeError, OSError):
            pass
rng = random.Random(5)
PIECES = ["a", "B", "\r\n", "\x00", "é", "É", "ß", "K", "İ", "ı", "́", "中", "😀", "Σ", "ς", " ", "_", "ﬁ", "Zz9", "x" * 70]
texts += ["".join(rng.choice(PIECES) for _ in range(rng.choice([1, 50, 2000]))) for _ in range(500)]
docs = [(i + 1, t) for i, t in enumerate(texts)]

h = hashlib.sha256()
lb = lexical_builder()
lengths = lb.add_docs(docs)
h.update(repr(lengths).encode())
h.update(repr(lb.vocabulary()).encode())
h.update(repr(lb.finish()).encode())
while (b := lb.next_df_batch(5000)) is not None:
    h.update(repr([(t, d, i, m, bytes(s)) for t, d, i, m, s in b]).encode())
while (b := lb.next_batch(5000)) is not None:
    h.update(repr([(t, n, c, bytes(x), bytes(y), bytes(z)) for t, n, c, x, y, z in b]).encode())
print("lexical", h.hexdigest()[:16])
pb = postings_builder()
pb.add_docs([(i, folded_bytes(t)) for i, t in docs])
h2 = hashlib.sha256()
while (b := pb.next_batch(1 << 20)) is not None:
    h2.update(repr([(g, bytes(x), c) for g, x, c in b]).encode())
print("postings", h2.hexdigest()[:16])
