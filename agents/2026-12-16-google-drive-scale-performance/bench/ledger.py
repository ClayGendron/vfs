"""The complexity ledger: what each head added to the code, printed beside what it saved.

A benchmark rewards whatever makes its numbers fall, and each number here can be made to fall by
adding a table, a cache or a tuned constant. The ledger puts that price beside the gain. Lines
added and removed, and schema tables and indexes, are computed from the diff; the rest is a list
kept by hand, one item per line of code, which a test checks still says what it is listed for.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
from dataclasses import dataclass
from typing import Literal

HEADS = ("29591618", "1bc11eba", "39e0e731", "fc2cb009")
"""``dev`` and the three stacked heads, each measured against the one before it."""

ItemKind = Literal["constant", "cache", "background", "loosened"]
KINDS: tuple[ItemKind, ...] = ("constant", "cache", "background", "loosened")


@dataclass(frozen=True)
class Item:
    """One piece of machinery a head added: a tuning constant, a cache, a background task or a loosened pin."""

    head: str
    kind: ItemKind
    path: str
    line: int
    needle: str
    note: str


_DB = "src/vfs/storage/backends/database"
ITEMS: tuple[Item, ...] = (
    Item("1bc11eba", "constant", f"{_DB}/rights.py", 181, "RIGHTS_CACHE", "rights cache entries, 1,024 to 16,384"),
    Item("1bc11eba", "constant", f"{_DB}/ranges.py", 214, "_INLINE_OPEN_LIMIT = 8", "grant ranges inlined"),
    Item("1bc11eba", "constant", f"{_DB}/indexing.py", 145, "_SCAN_YIELD_ROWS", "scan yield, 256 to 1,024"),
    Item("1bc11eba", "constant", f"{_DB}/bulk.py", 73, "_COPY_TUPLES_PAGE", "COPY page of 20,000 tuples"),
    Item("1bc11eba", "constant", f"{_DB}/lexical.py", 90, "_SCAN_PAGE_ROWS", "lexical scan page of 4,096"),
    Item("1bc11eba", "constant", "crates/vfs-core/src/glob.rs", 747, "num_threads(threads)", "Rust pool on every core"),
    Item(
        "1bc11eba",
        "loosened",
        "tests/storage/database/test_statistics.py",
        65,
        "GLOB_INDEXES",
        "the plan pin admits one more index",
    ),
    Item("39e0e731", "background", f"{_DB}/engine.py", 453, "asyncio.create_task", "the materialization loop"),
    Item("39e0e731", "cache", f"{_DB}/engine.py", 245, "_rights_mat_queue", "a queue of whole resolutions"),
    Item("39e0e731", "constant", f"{_DB}/engine.py", 449, ">= 256", "materialization queue cap"),
    Item(
        "39e0e731",
        "constant",
        f"{_DB}/rights_materialization.py",
        54,
        "SPAN_MATERIALIZE_THRESHOLD",
        "grants before a caller is materialized, 32",
    ),
    Item("39e0e731", "constant", f"{_DB}/rights_materialization.py", 57, "SKIP_SCAN_CAP", "owner skip scan cap"),
    Item("39e0e731", "loosened", "tests/storage/database/test_rights.py", 2440, "<= 3", "an ls statement count"),
    Item("39e0e731", "loosened", "tests/storage/database/test_rights.py", 2863, "<= 256", "the queue's length"),
    Item(
        "39e0e731",
        "loosened",
        "tests/support/statements.py",
        35,
        "background maintenance statement",
        "every statement count drops background statements",
    ),
    Item("fc2cb009", "constant", f"{_DB}/traverse.py", 90, "_CTE_MAX_DEPTH", "recursion depth served by SQL"),
    Item("fc2cb009", "constant", f"{_DB}/traverse.py", 91, "_CTE_MAX_SEEDS", "seeds served by SQL"),
    Item("fc2cb009", "constant", f"{_DB}/traverse.py", 92, "_CTE_MEET_MAX_SEEDS", "meet seeds served by SQL"),
    Item("fc2cb009", "constant", f"{_DB}/traverse.py", 94, "_CTE_FIXED_BINDS", "bind estimate"),
    Item("fc2cb009", "cache", f"{_DB}/traverse.py", 95, "_CTE_STMT_CACHE_MAX", "statement cache of 32"),
    Item("fc2cb009", "loosened", "tests/storage/database/test_traverse.py", 659, "1 <= len(rec.hops()) <= 2", "hops"),
)

_SCHEMA = re.compile(r"\b(Table|Index)\(")


# ---------------------------------------------------------------------------
# The ledger of one head
# ---------------------------------------------------------------------------


def diff_counts(base: str, head: str) -> dict[str, int]:
    """Lines added and removed under ``src/`` and ``crates/``, and schema tables and indexes net added."""
    counts = dict.fromkeys(("src_added", "src_removed", "crates_added", "crates_removed", "tables", "indexes"), 0)
    for tree in ("src", "crates"):
        for row in _git("diff", "--numstat", base, head, "--", f":(top){tree}").splitlines():
            added, removed, _ = row.split("\t", 2)
            if added != "-":
                counts[f"{tree}_added"] += int(added)
                counts[f"{tree}_removed"] += int(removed)
    for line in _git("diff", "-U0", base, head, "--", ":(top)src").splitlines():
        if line[:1] not in "+-" or line.startswith(("+++", "---")):
            continue
        for kind in _SCHEMA.findall(line):
            counts["tables" if kind == "Table" else "indexes"] += 1 if line[0] == "+" else -1
    return counts


def items_of(head: str) -> list[Item]:
    """The hand-kept items of one head."""
    return [item for item in ITEMS if head.startswith(item.head) or item.head.startswith(head)]


def line_at(commit: str, path: str, line: int) -> str:
    """Line *line* of *path* at *commit*, or an empty string past its end."""
    lines = _git("show", f"{commit}:{path}").splitlines()
    return lines[line - 1] if 0 < line <= len(lines) else ""


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _git(*arguments: str) -> str:
    here = pathlib.Path(__file__).resolve().parent
    done = subprocess.run(["git", "-C", str(here), *arguments], capture_output=True, text=True, check=True, timeout=60)
    return done.stdout
