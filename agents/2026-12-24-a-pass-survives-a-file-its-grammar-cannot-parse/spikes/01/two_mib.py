"""The worst shapes at the largest body the pass will index, and padded ones. ``two_mib.py PROBE [options]``."""

from __future__ import annotations

import json
import sys

from child import GIB, parse
from hostile import body

MIB2 = 2 * 1024 * 1024
WORST = (
    ("lua", "prose"),
    ("lua", "a-less"),
    ("html", "div"),
    ("svelte", "a-less"),
    ("xml", "a-less"),
    ("rst", "a-less"),
    ("d", "a-less"),
    ("d", "quote"),
    ("fsharp", "paren"),
    ("dart", "bracket"),
    ("gleam", "paren"),
    ("julia", "quote"),
    ("scala", "bracket"),
    ("kotlin", "minified"),
    ("bash", "div"),
    ("cpp", "a-less"),
    ("elm", "a-less"),
    ("swift", "div"),
    ("java", "a-less"),
    ("csharp", "a-less"),
    ("groovy", "a-less"),
    ("rust", "quote"),
    ("make", "a-less"),
)
SHOWN = (
    "outcome",
    "stopped_by",
    "calls",
    "reads",
    "state",
    "bad",
    "heap",
    "last_byte",
    "parse_s",
    "total_s",
    "max_gap_s",
    "peak_kb",
    "said",
)

if __name__ == "__main__":
    probe, *options = sys.argv[1:]
    for grammar, comment in (("java", b"/*"), ("csharp", b"/*")):
        hostile = comment + b" padding" * 12_288 + b"*/\n" + body("a-less", 32_768)
        row = parse(probe, grammar, hostile, *options, memory=6 * GIB, deadline=60)
        print("padded 131 KB", grammar, json.dumps({key: row.get(key) for key in SHOWN}), flush=True)
    for grammar, kind in WORST:
        row = parse(probe, grammar, body(kind, MIB2), *options, memory=6 * GIB, deadline=30)
        print("2 MiB", grammar, kind, json.dumps({key: row.get(key) for key in SHOWN}), flush=True)
