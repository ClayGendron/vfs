"""List every spec, plan and part under ``agents/`` whose first six lines say it is not built, beside the fold's state."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
AGENTS = REPO / "agents"
INVENTORY = AGENTS / "2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json"
UNBUILT = re.compile(r"nothing (?:in it |of this unit |here )?is built|is not built|not yet built|unbuilt", re.IGNORECASE)
TONIGHT = "2026-12-25"

records = json.loads(INVENTORY.read_text(encoding="utf-8"))
records = records if isinstance(records, list) else next(iter(records.values()))
state = {record["dir"]: record["state"] for record in records}

opened: Counter[str] = Counter()
said: Counter[tuple[str, str]] = Counter()
names: list[str] = []
for directory in sorted(AGENTS.iterdir()):
    if not directory.is_dir() or directory.name[:10] >= TONIGHT:
        continue
    for page in sorted([*directory.glob("spec.md"), *directory.glob("plan.md"), *directory.glob("part-*.md")]):
        kind = page.name.split("-")[0].removesuffix(".md")
        opened[kind] += 1
        if UNBUILT.search("\n".join(page.read_text(encoding="utf-8").splitlines()[:6])):
            recorded = state.get(directory.name, "later than the fold")
            said[kind, recorded] += 1
            names.append(f"{recorded}: {page.relative_to(AGENTS)}")

print(f"- files opened, tonight's directories left out: {dict(sorted(opened.items()))}")
print(f"- files whose first six lines say unbuilt: {len(names)}")
for (kind, recorded), count in sorted(said.items()):
    print(f"    - {kind}, recorded as {recorded}: {count}")
print("- the files:")
for name in sorted(names):
    print(f"    - {name}")
