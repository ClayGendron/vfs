"""The limits the spec decides, and the shapes the Markdown probes add to those of ``../01/hostile.py``."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "01"))

from hostile import KINDS, body

LIMITS = {
    "budget": (256, 192, 65_536),
    "bad": (4_096, 0, 4_096),
    "recover": (1_024, 288, 16_384),
    "state": (256 << 10, 80 << 10, 48 << 20),
    "memory": (256 << 20, 0, 256 << 20),
}
READS = (1_024, 160, 32_768)
OWN_READS = dict.fromkeys(("d", "fsharp", "gleam", "julia"), (1_024, 1_024, 262_144))
OWN_READS |= {"markdown": (1_024, 192, 65_536), "rst": (256, 16, 4_096)}
# The probe's name of a limit, and the field of its answer that holds the count.
COUNTS = {
    "budget": "calls",
    "state": "state",
    "memory": "heap",
    "recover": "recover",
    "reads": "reads",
    "bad": "bad",
}


def limits(grammar: str) -> dict[str, tuple[int, int, int]]:
    return LIMITS | {"reads": OWN_READS.get(grammar, READS)}


def options(grammar: str) -> list[str]:
    """The probe's arguments for one parse as the spec has it."""
    named = [f"{name}={','.join(map(str, triple))}" for name, triple in limits(grammar).items()]
    return [*named, "chunk=1024", "aligned", "hard"]


def share(row: dict, name: str) -> float:
    """How much of the limit *name* the parse in *row* spent; over 1 is a stop."""
    floor, per_kb, cap = limits(row["grammar"])[name]
    return row[COUNTS[name]] / min(floor + per_kb * row["bytes"] // 1024, cap)


MARKDOWN = {
    "cells": lambda n: (b"|a|a\n|-|-\n" + b"|a|a\n" * n)[:n],
    "cellrow": lambda n: (b"|a" * (n // 4) + b"\n" + b"|-" * (n // 4))[:n],
    "links": lambda n: (b"[a](b)" * n)[:n],
    "stars": lambda n: (b"*a " * n)[:n],
    "imgs": lambda n: (b"![" * n)[:n],
    "ticks": lambda n: b"".join(b"`" * i + b"a" for i in range(1, int((2 * n) ** 0.5)))[:n],
    "paras": lambda n: (b"a\n\n" * n)[:n],
}


def markdown_body(kind: str, size: int) -> bytes:
    return MARKDOWN[kind](size) if kind in MARKDOWN else body(kind, size)


MARKDOWN_KINDS = (*KINDS, *MARKDOWN)
