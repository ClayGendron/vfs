"""Generate a folder of small text files in the shape the reference deployment describes.

Run: uv run python gen_tree.py <root> <files> [seed]

The shape aimed at: one directory for every ten files, a quarter of the
directories empty of files, a median directory of two files, one directory
of 1,533 entries, a mean depth near six, and a median file of 4 KB. The
realized shape is printed, because the aim and the result differ.
"""

from __future__ import annotations

import os
import random
import statistics
import sys
import time
from pathlib import Path

WORDS = (
    "policy login device ticket service desk password rotate reset report hardware key agent folder index "
    "search database version change delete restore mount grant posture caller server client token verify "
    "kernel driver module config build target source header include static struct return error value"
).split()
SUFFIXES = (".md", ".py", ".c", ".h", ".txt", ".rs", ".toml", ".json")
BIG_DIRECTORY = 1533


def main(root: Path, files: int, seed: int) -> None:
    rng = random.Random(seed)
    began = time.perf_counter()
    root.mkdir(parents=True, exist_ok=True)

    # One pool of text that every file slices, so generation is not the cost measured.
    pool = "\n".join(" ".join(rng.choices(WORDS, k=rng.randint(4, 14))) for _ in range(40_000)) + "\n"
    pool_bytes = pool.encode()

    directories = max(1, files // 10)
    parents: list[int] = [-1]
    depths: list[int] = [0]
    names: list[str] = [""]
    for index in range(1, directories):
        # Two draws; the deeper is kept about one time in four, which gives a mean depth near six.
        a, b = rng.randrange(index), rng.randrange(index)
        deeper, shallower = (a, b) if depths[a] >= depths[b] else (b, a)
        parent = deeper if rng.random() < 0.27 else shallower
        parents.append(parent)
        depths.append(depths[parent] + 1)
        names.append(f"{rng.choice(WORDS)}{index:x}")

    paths: list[Path] = [root]
    for index in range(1, directories):
        paths.append(paths[parents[index]] / names[index])
    for path in paths:
        path.mkdir(exist_ok=True)

    # A quarter of the directories hold no file; the rest draw a heavy-tailed share.
    weights = [0.0 if rng.random() < 0.25 else min(400.0, rng.paretovariate(0.95)) for _ in range(directories)]
    big = rng.randrange(directories)
    weights[big] = 0.0
    counts = [0] * directories
    counts[big] = min(BIG_DIRECTORY, files)
    remaining = files - counts[big]
    holders = [index for index, weight in enumerate(weights) if weight > 0]
    for index in rng.choices(holders, weights=[weights[index] for index in holders], k=remaining):
        counts[index] += 1

    sizes: list[int] = []
    written = 0
    for index, count in enumerate(counts):
        for number in range(count):
            size = min(256 * 1024, max(16, int(rng.lognormvariate(8.3178, 1.0))))  # median e^8.3178 = 4096
            start = rng.randrange(len(pool_bytes) - 1)
            body = (f"# file {index:x}-{number:x}\n".encode() + (pool_bytes[start:] + pool_bytes)[:size])[:size]
            # Cut at a line end so no multi-byte sequence is split; the pool is ASCII, so any cut is whole.
            target = paths[index] / f"{rng.choice(WORDS)}-{number:x}{rng.choice(SUFFIXES)}"
            with open(target, "wb") as handle:
                handle.write(body)
            sizes.append(len(body))
            written += 1

    file_depths = [depths[index] + 1 for index, count in enumerate(counts) for _ in range(count)]
    print("root", root)
    print("files", written, "directories", directories, "bytes", sum(sizes))
    print("file size: median", int(statistics.median(sizes)), "mean", int(statistics.fmean(sizes)), "max", max(sizes))
    print("files per directory: median", int(statistics.median(counts)), "mean", round(statistics.fmean(counts), 1),
          "max", max(counts), "empty share", round(sum(1 for c in counts if c == 0) / directories, 3))
    print("directory depth: mean", round(statistics.fmean(depths), 2), "max", max(depths),
          "share at 8 or more", round(sum(1 for d in depths if d >= 8) / directories, 3))
    print("file depth: mean", round(statistics.fmean(file_depths), 2))
    print("generated in seconds", round(time.perf_counter() - began, 1))
    os.sync()


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 8)
