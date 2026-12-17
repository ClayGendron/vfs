"""Lexical builder add_docs over natural text (the repo's own source and fixtures), best of 3 runs."""

import pathlib
import sys
import time

from vfs.models.lexical import lexical_builder

root = pathlib.Path(sys.argv[1])
texts = []
for p in sorted(root.rglob("*")):
    if p.suffix in {".py", ".md", ".rs", ".json", ".txt"} and p.is_file() and ".venv" not in p.parts and "target" not in p.parts:
        try:
            texts.append(p.read_text("utf-8"))
        except (UnicodeDecodeError, OSError):
            pass
docs = [(i + 1, t) for i, t in enumerate(texts)]
mb = sum(len(t) for t in texts) / 1e6
best = 1e9
for _ in range(3):
    b = lexical_builder()
    t0 = time.perf_counter()
    b.add_docs(docs)
    best = min(best, time.perf_counter() - t0)
    vocab = len(b.vocabulary())
print(f"docs={len(docs)} MB={mb:.0f} vocab={vocab} best_add_docs={best:.2f}s")
