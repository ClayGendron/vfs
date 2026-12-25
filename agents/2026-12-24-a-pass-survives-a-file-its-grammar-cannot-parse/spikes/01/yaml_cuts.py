"""Where the two splitters cut real files of one grammar. ``yaml_cuts.py CORPUS_TSV [GRAMMAR]``, the TSV from corpus.py."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from vfs.models.chunking import split_code, split_with_line_ranges


def cuts(text: str, pieces: list[str]) -> list[int]:
    """The offset each piece after the first starts at; pieces are found in order, since blank ones were dropped."""
    found, at = [], 0
    for piece in pieces:
        start = text.index(piece, at)
        found.append(start)
        at = start + len(piece)
    return found[1:]


def kind(text: str, cut: int) -> str:
    """What the cut falls on: the top level, a nested item, or the inside of a line."""
    line = text.rfind("\n", 0, cut) + 1
    end = text.find("\n", cut)
    before, after = text[line:cut], text[cut : end if end >= 0 else len(text)]
    if before.strip():
        return "inside a line"
    whole = (before + after) or " "
    if not whole.strip():
        return "at a blank line"
    return "at a top-level line" if not whole[0].isspace() else "at a nested line"


if __name__ == "__main__":
    wanted = sys.argv[2] if len(sys.argv) > 2 else "yaml"
    paths = [line.rstrip("\n").split("\t")[1] for line in open(sys.argv[1]) if line.startswith(wanted + "\t")]
    totals: dict[str, Counter] = {"grammar": Counter(), "plain": Counter()}
    chunks = Counter()
    same = 0
    for path in paths:
        text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
        if len(text.encode()) <= 2048:
            continue
        by = {
            "grammar": [piece for piece, _a, _b in split_code(text, language=wanted)],
            "plain": [piece for piece, _a, _b in split_with_line_ranges(text)],
        }
        chunks["files"] += 1
        same += by["grammar"] == by["plain"]
        for name, pieces in by.items():
            chunks[name] += len(pieces)
            totals[name].update(kind(text, cut) for cut in cuts(text, pieces))
    print(wanted, dict(chunks), "identical files:", same)
    for name, counted in totals.items():
        whole = sum(counted.values())
        print(name, {key: f"{n} ({100 * n / whole:.1f}%)" for key, n in counted.most_common()})
