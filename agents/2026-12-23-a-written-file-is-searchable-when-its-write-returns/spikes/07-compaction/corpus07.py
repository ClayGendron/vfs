"""Study 02's size law over a wider text: file ``i`` is a window of real lines, its size log-normal (median 4 KB).

``documents(start, stop)`` answers ``(path, text)`` pairs; file ``i`` is the same whatever range is asked for.
Study 02 cuts its windows from this repository alone, whose vocabulary saturates; the number of distinct grams
and terms a segment holds is what this study counts, so the windows here are cut from the text files of the
sibling checkouts (Java, Go, C, C++, Rust, Python, Markdown and more) and the installed packages. Files are read
in place; nothing is copied into the repository. Each file opens with three tokens no other file holds.
"""

from __future__ import annotations

import bisect
import functools
import math
import pickle
import random
import statistics
import sys
from pathlib import Path

ROOTS = [
    *(Path("/home/user") / name for name in (
        "elasticsearch", "lucene", "milvus", "vespa", "lance", "qdrant", "tantivy", "zoekt", "postgres",
        "paradedb", "manticoresearch", "vfs/documentation", "vfs/context", "vfs/src",
    )),
    Path("/home/user/vfs/.venv/lib/python3.13/site-packages"),
    Path.home() / ".cargo/registry/src",
]
EXTS = {".py", ".md", ".txt", ".rst", ".java", ".go", ".rs", ".c", ".h", ".cpp", ".cc", ".js", ".ts", ".html",
        ".yml", ".yaml", ".sql", ".sh", ".toml", ".adoc", ".asciidoc", ".xml", ".proto"}
SCRATCH = Path("/tmp/claude-0/s/006390282487/scratchpad/07")
MEDIAN, SIGMA, LOW, HIGH = 4096, 1.3, 64, 1 << 20


@functools.cache
def sources() -> tuple[list[tuple[str, str]], list[int]]:
    """``(extension, text)`` of every source ordered by extension then path, and the running byte totals."""
    cache = SCRATCH / "sources.pkl"
    if cache.exists():
        found = pickle.loads(cache.read_bytes())
    else:
        names = sorted({p for root in ROOTS if root.exists() for p in root.rglob("*")
                        if p.suffix in EXTS and "/.git/" not in str(p)}, key=lambda p: (p.suffix, str(p)))
        found, seen = [], set()
        for name in names:
            try:
                if not 64 <= name.stat().st_size <= 400_000:
                    continue
                text = name.read_text("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if "\x00" not in text and hash(text) not in seen:
                seen.add(hash(text))
                found.append((name.suffix, text))
        cache.write_bytes(pickle.dumps(found))
    totals, total = [], 0
    for _ext, text in found:
        total += len(text)
        totals.append(total)
    return found, totals


def token(i: int, k: int) -> str:
    return "zq" + "".join(random.Random(f"token:{i}:{k}").choices("abcdefghijklmnopqrstuvwxyz", k=10))


def document(i: int) -> tuple[str, str]:
    rng = random.Random(f"doc:{i}")
    found, totals = sources()
    spot = rng.randrange(totals[-1])
    at = bisect.bisect_right(totals, spot)
    ext, text = found[at]
    offset = spot - (totals[at - 1] if at else 0)
    offset = text.rfind("\n", 0, offset) + 1
    size = min(HIGH, max(LOW, int(MEDIAN * math.exp(rng.gauss(0, SIGMA)))))
    parts, held = [f"# {token(i, 0)} {token(i, 1)} {token(i, 2)}\n"], 40
    while held < size:
        piece = text[offset : offset + size - held]
        parts.append(piece)
        held += len(piece)
        at, offset = (at + 1) % len(found), 0
        text = found[at][1]
    return f"/c/a{i // 8000:03d}/b{i // 400 % 20:02d}/c{i // 20 % 20:02d}/f{i}{ext}", "".join(parts)


def documents(start: int, stop: int) -> list[tuple[str, str]]:
    return [document(i) for i in range(start, stop)]


if __name__ == "__main__":
    got = documents(0, int(sys.argv[1]))
    sizes = sorted(len(text.encode()) for _path, text in got)
    print(len(sources()[0]), "sources,", sources()[1][-1], "characters")
    print(len(got), "files", sum(sizes), "bytes; quartiles", statistics.quantiles(sizes, n=4), "mean", sum(sizes) // len(got), "max", sizes[-1])
