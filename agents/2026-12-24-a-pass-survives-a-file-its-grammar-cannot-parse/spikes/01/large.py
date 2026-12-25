"""Peak memory and counters of the largest ordinary files of a language, one child a file.

``large.py PROBE CORPUS_TSV GRAMMAR...``; the child's peak is its own, so no earlier parse is in it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from child import GIB, parse

if __name__ == "__main__":
    probe, corpus, *grammars = sys.argv[1:]
    listed = [line.rstrip("\n").split("\t") for line in open(corpus, encoding="utf-8")]
    print("grammar | bytes | callbacks | callbacks/KB | reads/KB | state KB/KB | peak MB | peak/body | s | file")
    for grammar in grammars:
        paths = sorted((Path(p) for g, p in listed if g == grammar), key=lambda path: -path.stat().st_size)[:3]
        for path in paths:
            row = parse(probe, grammar, path.read_bytes(), "chunk=1024", "shim", memory=6 * GIB, deadline=60)
            kb = row["bytes"] / 1024
            peak = row["peak_kb"] - row["base_kb"]
            print(
                f"{grammar} | {row['bytes']:,} | {row['calls']:,} | {row['calls'] / kb:.1f} | {row['reads'] / kb:.1f} | "
                f"{row['state'] / kb / 1024:.2f} | {peak / 1024:.0f} | {peak / kb:.0f} | {row['parse_s']:.2f} | {path.name}"
            )
