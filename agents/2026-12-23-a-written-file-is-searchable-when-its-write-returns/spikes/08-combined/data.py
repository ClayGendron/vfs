"""The files every run stores, derived once by vfs's own kernels: chunks, term counts, the gram signature.

    uv run python data.py        # derives 14,000 files into the scratch directory, about a minute

The first 10,000 files are the tier; the rest are the files a measured write adds. The corpus is study 02's.
Terms come from ``tokenize``, grams from the production fold, chunks from the production splitter.
"""

from __future__ import annotations

import gc
import pickle
import random
import sys
import time
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple

sys.path.append(str(Path(__file__).resolve().parents[1] / "02-baseline"))

from corpus import corpus

from vfs.models.chunk import Chunk
from vfs.models.code_grams import unique_code_grams
from vfs.models.lexical import tokenize
from vfs.paths import Path as VfsPath

SCRATCH = Path("/tmp/claude-0/s/006390282487/scratchpad/08")
RESULTS = Path(__file__).parent / "results"
TIER, RESERVE = 10_000, 4_000
EDITED, ROUNDS = 100, 10


class Piece(NamedTuple):
    text: str
    first: int
    last: int
    digest: str
    dl: int
    tfs: dict[str, int]


class File(NamedTuple):
    path: str
    body: str
    digest: str
    pieces: list[Piece]
    lg: int
    bits: bytes


def signature(grams: set[int]) -> tuple[int, bytes]:
    """Study 03's scaled signature: one hash a gram, a power of two of bits at or above 2.5 a gram, 512 at least."""
    lg = max(9, (len(grams) * 5 // 2 - 1).bit_length())
    out, shift = bytearray(1 << (lg - 3)), 32 - lg
    for gram in grams:
        at = ((gram * 0x9E3779B1) & 0xFFFFFFFF) >> shift
        out[at >> 3] |= 1 << (at & 7)
    return lg, bytes(out)


def derived(files: list[tuple[str, str]]) -> list[File]:
    out: list[File] = []
    for at in range(0, len(files), 256):
        batch = files[at : at + 256]
        cut = Chunk.split_batch([(VfsPath("/x/file"), body, path.rsplit(".", 1)[-1]) for path, body in batch])
        for (path, body), chunks in zip(batch, cut, strict=True):
            pieces = []
            for c in chunks:
                terms = tokenize(c.content)
                digest = sha256(c.content.encode()).hexdigest()
                pieces.append(Piece(c.content, c.line_start, c.line_end, digest, len(terms), dict(Counter(terms))))
            lg, bits = signature(unique_code_grams(body))
            out.append(File(path, body, sha256(body.encode()).hexdigest(), pieces, lg, bits))
    return out


def edited(files: list[File]) -> list[list[File]]:
    """Ten successive edits of each file: one line in twenty, at least one, swapped for a line of another file."""
    rng, spare = random.Random(8), [line for f in files for line in f.body.splitlines(keepends=True)]
    rounds, now = [], files
    for _ in range(ROUNDS):
        changed = []
        for f in now:
            lines = f.body.splitlines(keepends=True)
            for _swap in range(max(1, len(lines) // 20)):
                lines[rng.randrange(len(lines))] = rng.choice(spare)
            changed.append((f.path, "".join(lines)))
        now = derived(changed)
        rounds.append(now)
    return rounds


def load(name: str = "files") -> list:
    """The derived files; the collector is told to skip them, or its passes over them show up as 180 ms stalls."""
    with (SCRATCH / f"{name}.pickle").open("rb") as handle:
        held = pickle.load(handle)
    gc.collect()
    gc.freeze()
    return held


def main() -> None:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    files = derived(list(corpus(TIER + RESERVE, seed=0)))
    middling = [f for f in files[:2_500] if 1_000 <= len(f.body) <= 20_000][:EDITED]
    for name, value in (("files", files), ("edits", [middling, *edited(middling)])):
        with (SCRATCH / f"{name}.pickle").open("wb") as handle:
            pickle.dump(value, handle, protocol=5)
    print(len(files), "files in", round(time.perf_counter() - start, 1), "s")


if __name__ == "__main__":
    # Through the module's own name, so the pickled classes are found by the other scripts.
    __import__("data").main()
