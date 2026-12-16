"""The complexity ledger: what one commit added to the code against another, read from the diff alone.

A benchmark rewards whatever makes its numbers fall, and each number here can be made to fall by
adding a table, a cache or a tuned constant. The ledger puts that price beside the gain: lines added
and removed under ``src/`` and ``crates/``, schema tables and indexes net added, module-level numeric
constants added or changed, and test pins loosened from an equality to a bound, each with its
``path:line``. It works for any pair of commits; nothing in it is kept by hand.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Iterator

_SCHEMA = re.compile(r"\b(Table|Index)\(")
_NUMBER = r"[-+]?(?:0x[0-9a-fA-F_]+|[0-9][0-9_]*(?:\.[0-9_]+)?)"
_PY_CONSTANT = re.compile(rf"^(_?[A-Z][A-Z0-9_]*)\s*(?::[^=]+)?=\s*{_NUMBER}\s*(?:#.*)?$")
_RS_CONSTANT = re.compile(rf"^(?:pub(?:\([a-z]+\))?\s+)?const\s+([A-Z][A-Z0-9_]*)\s*:[^=]+=\s*{_NUMBER}[a-z0-9]*\s*;")
_BOUND = re.compile(r"\s*(<=|>=|<|>)\s*")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")


@dataclass(frozen=True)
class Item:
    """One line of the ledger: what it is, where it stands in the newer commit, and the line itself."""

    path: str
    line: int
    name: str
    change: Literal["added", "changed", "loosened"]
    text: str


@dataclass(frozen=True)
class Ledger:
    """What *head* added against *base*: line counts, schema objects, constants and loosened pins."""

    base: str
    head: str
    lines: dict[str, int]
    schema: dict[str, int]
    constants: list[Item]
    loosened: list[Item]


# ---------------------------------------------------------------------------
# The ledger of a pair of commits
# ---------------------------------------------------------------------------


def ledger(base: str, head: str) -> Ledger:
    """The ledger of *head* against *base*, from ``git diff`` in the repository holding this file."""
    lines = dict.fromkeys(("src_added", "src_removed", "crates_added", "crates_removed"), 0)
    for tree in ("src", "crates"):
        for row in _git("diff", "--numstat", base, head, "--", f":(top){tree}").splitlines():
            added, removed, _ = row.split("\t", 2)
            if added != "-":
                lines[f"{tree}_added"] += int(added)
                lines[f"{tree}_removed"] += int(removed)
    code = _git("diff", "-U0", base, head, "--", ":(top)src", ":(top)crates")
    tests = _git("diff", "-U0", base, head, "--", ":(top)tests")
    return Ledger(base, head, lines, schema_in(code), constants_in(code), loosened_in(tests))


def commit_order(commit: str) -> int:
    """How many commits *commit* stands on, so a stack of heads sorts oldest first."""
    return int(_git("rev-list", "--count", commit).strip() or 0)


def constants_in(diff: str) -> list[Item]:
    """Module-level numeric constants a unified diff adds, and those it changes (removed and added again)."""
    removed = {m.group(1) for _, _, sign, text in _lines(diff) if sign == "-" and (m := _constant(text))}
    return [
        Item(path, line, m.group(1), "changed" if m.group(1) in removed else "added", text.strip())
        for path, line, sign, text in _lines(diff)
        if sign == "+" and (m := _constant(text))
    ]


def schema_in(diff: str) -> dict[str, int]:
    """Tables and indexes a unified diff adds, net of those it removes."""
    counts = {"tables": 0, "indexes": 0}
    for _, _, sign, text in _lines(diff):
        for kind in _SCHEMA.findall(text):
            counts["tables" if kind == "Table" else "indexes"] += 1 if sign == "+" else -1
    return counts


def loosened_in(diff: str) -> list[Item]:
    """Added test lines that are a removed line of the same hunk with its ``==`` turned into a bound."""
    found: list[Item] = []
    removed: set[str] = set()
    for path, line, sign, text in _lines(diff):
        if sign == "@":
            removed = set()
        elif sign == "-" and "==" in text:
            removed.add(text.strip())
        elif sign == "+" and _BOUND.search(text) and _BOUND.sub(" == ", text).strip() in removed:
            found.append(Item(path, line, "", "loosened", text.strip()))
    return found


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _lines(diff: str) -> Iterator[tuple[str, int, str, str]]:
    # Each changed line with its file, its line in the newer commit, and its sign; "@" opens a hunk.
    path, line = "", 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else ""
        elif raw.startswith("--- "):
            continue
        elif hunk := _HUNK.match(raw):
            line = int(hunk.group(1))
            yield path, line, "@", ""
        elif raw[:1] == "+":
            yield path, line, "+", raw[1:]
            line += 1
        elif raw[:1] == "-":
            yield path, line, "-", raw[1:]


def _constant(text: str) -> re.Match[str] | None:
    return _PY_CONSTANT.match(text) or _RS_CONSTANT.match(text)


def _git(*arguments: str) -> str:
    here = pathlib.Path(__file__).resolve().parent
    done = subprocess.run(["git", "-C", str(here), *arguments], capture_output=True, text=True, check=True, timeout=60)
    return done.stdout
