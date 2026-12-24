"""The shared half of the lexical fresh-tier spikes: the corpus, its chunks and its terms, from vfs's own kernels.

The corpus is every tracked UTF-8 text file of the sibling checkouts, each distinct body once, shuffled by a seed.
Chunks come from ``Chunk.split_batch`` and terms from ``tokenize``, so counts and scores are the product's own.
"""

from __future__ import annotations

import json
import random
import subprocess
from collections import Counter
from pathlib import Path as FsPath
from typing import NamedTuple

from vfs.models.chunk import Chunk
from vfs.models.lexical import tokenize
from vfs.paths import Path

HERE = FsPath(__file__).resolve().parent
RAW = HERE / "raw"
SCRATCH = FsPath("/tmp/claude-0/s/006390282487/scratchpad/04")
SIBLINGS = FsPath("/home/user")
REPOS = (
    "postgres",
    "sqlite",
    "paradedb",
    "tantivy",
    "zoekt",
    "pg_textsearch",
    "pgvector",
    "VectorChord-bm25",
    "sqlite-vec",
    "vfs",
)
MAX_BYTES = 256 * 1024


class File(NamedTuple):
    path: str
    body: str


class Doc(NamedTuple):
    """One chunk as the index sees it: its text, its length in tokens, its term counts."""

    text: str
    dl: int
    tfs: dict[str, int]


def corpus(count: int | None = None, seed: int = 4) -> list[File]:
    """The first *count* files of the shuffled corpus; every one when *count* is None."""
    files, seen = [], set()
    for repo in REPOS:
        root = SIBLINGS / repo
        names = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True, timeout=60)
        for name in sorted(names.stdout.decode().split("\0")):
            path = root / name
            if not name or path.is_symlink() or not path.is_file() or not 16 <= path.stat().st_size <= MAX_BYTES:
                continue
            data = path.read_bytes()
            if b"\0" in data or data in seen:
                continue
            try:
                body = data.decode()
            except UnicodeDecodeError:
                continue
            seen.add(data)
            files.append(File(f"/{repo}/{name}", body))
    random.Random(seed).shuffle(files)
    return files if count is None else files[:count]


def split(files: list[File]) -> list[list[str]]:
    """The chunk texts of each file, through the production splitter."""
    out: list[list[str]] = []
    for at in range(0, len(files), 256):
        batch = files[at : at + 256]
        rows = [(Path("/x/file"), f.body, f.path.rsplit(".", 1)[-1] if "." in f.path else None) for f in batch]
        out += [[c.content for c in chunks] for chunks in Chunk.split_batch(rows)]
    return out


def counted(text: str) -> Doc:
    terms = tokenize(text)
    return Doc(text, len(terms), dict(Counter(terms)))


def rewritten(old: File, donor: File, rng: random.Random, *, whole: float) -> File:
    """*old* after an edit: a fifth of its lines swapped for *donor*'s, or with chance *whole* the donor's body."""
    if rng.random() < whole:
        return File(old.path, donor.body)
    lines, spare = old.body.splitlines(keepends=True), donor.body.splitlines(keepends=True)
    for _ in range(max(1, len(lines) // 5)):
        lines[rng.randrange(len(lines))] = rng.choice(spare)
    return File(old.path, "".join(lines))


def quantiles(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    pick = lambda q: ordered[min(len(ordered) - 1, int(q * len(ordered)))]  # noqa: E731
    return {
        "mean": round(sum(ordered) / len(ordered), 1),
        "p10": pick(0.1),
        "p50": pick(0.5),
        "p90": pick(0.9),
        "p99": pick(0.99),
        "max": ordered[-1],
    }


def save(name: str, value: object) -> None:
    RAW.mkdir(exist_ok=True)
    (RAW / name).write_text(json.dumps(value, indent=1) + "\n")
