"""Sort every spec, plan, part and numbered spec by what its first eight lines say of its state."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
AGENTS = ROOT / "agents"
FOLD = AGENTS / "2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0" / "data" / "inventory.json"
UNBUILT = re.compile(
    r"nothing (here )?is built|not (yet )?built|unbuilt|nothing (has been|was) built|no code|not reviewed", re.I
)
STATED = re.compile(
    r"\b(is built|was built|were built|are built|built on 20|built in|built and|built by|landed|as built|superseded"
    r"|withdrawn|held|folded|closed on|merged)\b",
    re.I,
)


def opened() -> list[Path]:
    names = ("spec.md", "plan.md", "part-*.md", "overview.md", "[0-9][0-9]-*.md")
    found = {path for name in names for path in AGENTS.glob(f"2026-*/{name}")}
    return sorted(path for path in found if not path.parent.name.startswith("2026-12-25"))


def state(path: Path) -> str:
    head = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()][1:7]
    text = " ".join(head)
    if UNBUILT.search(text):
        return "says unbuilt"
    return "names a state" if STATED.search(text) else "says neither"


raw = json.loads(FOLD.read_text(encoding="utf-8"))
rows = raw if isinstance(raw, list) else next(iter(raw.values()))
folded = {Path(row["dir"]).name: row["state"] for row in rows}
grouped: defaultdict[str, list[str]] = defaultdict(list)
counts: Counter[tuple[str, str]] = Counter()
for path in opened():
    known = folded.get(path.parent.name, "later than the fold") if path.name == "spec.md" else "a plan's file"
    counts[state(path), known] += 1
    grouped[state(path)].append(f"{path.relative_to(AGENTS)} | {known}")

print(f"- files opened, those of 2026-12-25 left out: {sum(counts.values())}")
for (said, known), number in sorted(counts.items()):
    print(f"- {said}; {known} in the fold's inventory: {number}")
for said in ("says unbuilt", "says neither", "names a state"):
    print(f"\n## {said}: {len(grouped[said])}\n")
    print("\n".join(f"- `{line}`" for line in grouped[said]))
