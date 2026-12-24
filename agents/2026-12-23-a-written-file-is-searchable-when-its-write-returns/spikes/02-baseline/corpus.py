"""A deterministic corpus of real code and prose, shaped to the reference deployment's file sizes.

    from corpus import corpus

    for path, text in corpus(10_000, seed=0):
        ...

File ``i`` of a seed is the same whatever ``count`` is asked for, so ``corpus(100)`` is a prefix of
``corpus(10_000)``, and two seeds give disjoint paths. A file is a contiguous run of lines from this
repository's tracked text, started at a random line, continued into the next source of the same
extension when its source is too short, and cut at a line near a size drawn from a log-normal law with a
4 KB median (sigma 1.3: p90 near 21 KB, mean near 9 KB). Its first line carries three tokens no other
file holds, so repeated windows do not collapse the document statistics.
"""

from __future__ import annotations

import functools
import math
import pathlib
import random
import subprocess
from collections.abc import Iterator

REPO = pathlib.Path(__file__).resolve().parents[4]
ROOTS = ("src", "tests", "context", "agents", "documentation", "crates", "docs-app", "scripts")
# Extensions that hold written code or prose; raw results (json, csv, log) are left out.
# The mix by file count: prose first, then code, whatever the source tree's own volumes are.
MIX = {".md": 0.55, ".py": 0.30, ".rs": 0.08, ".ts": 0.02, ".svelte": 0.02, ".sh": 0.02, ".toml": 0.01}
COMMENTS = {".md": "<!-- {} -->", ".svelte": "<!-- {} -->", ".rs": "// {}", ".ts": "// {}"}
MEDIAN_BYTES, SIGMA, MIN_BYTES, MAX_BYTES = 4096, 1.3, 64, 1 << 20
LETTERS = "abcdefghijklmnopqrstuvwxyz"


@functools.cache
def sources() -> dict[str, list[tuple[str, list[str], int]]]:
    """Tracked text by extension: ``(relative path, lines, characters)`` in path order, this work directory's own left out."""
    listed = subprocess.run(["git", "ls-files", "-z", *ROOTS], cwd=REPO, capture_output=True, check=True, timeout=60)
    found: dict[str, list[tuple[str, list[str], int]]] = {}
    for name in sorted(filter(None, listed.stdout.decode().split("\0"))):
        ext = pathlib.PurePosixPath(name).suffix
        path = REPO / name
        if ext not in MIX or name.startswith("agents/2026-12-23") or path.is_symlink() or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace").replace("\0", " ")
        if len(text) >= MIN_BYTES:
            found.setdefault(ext, []).append((name, text.splitlines(keepends=True), len(text)))
    return found


def unique_token(seed: int, i: int, k: int = 0) -> str:
    """A 12-letter word that file *i* of *seed* holds and, for practical purposes, no other file does."""
    rng = random.Random(f"token:{seed}:{i}:{k}")
    return "zq" + "".join(rng.choices(LETTERS, k=10))


def document(i: int, seed: int = 0) -> tuple[str, str]:
    """File *i* of *seed*: its path and its text."""
    rng = random.Random(f"doc:{seed}:{i}")
    by_ext = sources()
    ext = rng.choices(tuple(MIX), tuple(MIX.values()))[0]
    rows = by_ext[ext]
    at = rng.choices(range(len(rows)), [size for _, _, size in rows])[0]
    size = min(MAX_BYTES, max(MIN_BYTES, int(MEDIAN_BYTES * math.exp(rng.gauss(0, SIGMA)))))
    head = COMMENTS.get(ext, "# {}").format(" ".join(unique_token(seed, i, k) for k in range(3)))
    parts, held, line = [head + "\n"], len(head) + 1, rng.randrange(len(rows[at][1]))
    while held < size:
        lines = rows[at][1]
        while line < len(lines) and held < size:
            piece = lines[line][: size - held + 80]
            parts.append(piece)
            held += len(piece.encode())
            line += 1
        at, line = (at + 1) % len(rows), 0
    stem = pathlib.PurePosixPath(rows[at][0]).stem.lower().replace(" ", "-")[:40]
    folder = i // 8
    return f"/corpus/s{seed}/a{folder // 400:03d}/b{folder // 20 % 20:02d}/c{folder % 20:02d}/{stem}-{i}{ext}", "".join(parts)


def corpus(count: int, seed: int = 0) -> Iterator[tuple[str, str]]:
    """Yield the first *count* files of *seed* as ``(path, text)``."""
    for i in range(count):
        yield document(i, seed)


if __name__ == "__main__":
    sizes = sorted(len(text.encode()) for _, text in corpus(10_000))
    at = {q: sizes[int(len(sizes) * q / 100)] for q in (10, 50, 90, 99)}
    print({"files": len(sizes), "mean": sum(sizes) // len(sizes), "max": sizes[-1], **at})
    print({ext: (len(rows), sum(size for _, _, size in rows)) for ext, rows in sources().items()})
