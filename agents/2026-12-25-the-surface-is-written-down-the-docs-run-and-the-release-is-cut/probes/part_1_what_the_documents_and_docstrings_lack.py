"""Count two things a reader meets: exported names with no docstring, and specs whose head says unbuilt of built work."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import vfs

REPO = Path(__file__).resolve().parents[3]
INVENTORY = REPO / "agents/2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json"
UNBUILT = re.compile(r"nothing (?:in it )?is built|is not built|not yet built", re.IGNORECASE)


def owned(thing: object) -> bool:
    return str(getattr(thing, "__module__", "")).startswith("vfs")


def undocumented() -> tuple[int, dict[str, int]]:
    """Public classes and functions of ``vfs.__all__`` and the public functions of each class's own body."""
    seen, missing = 0, {}
    for name in vfs.__all__:
        thing = getattr(vfs, name)
        if inspect.isfunction(thing):
            seen += 1
            missing[name] = missing.get(name, 0) + (not thing.__doc__)
        if not inspect.isclass(thing) or not owned(thing):
            continue
        seen += 1
        missing[name] = missing.get(name, 0) + (not thing.__dict__.get("__doc__"))
        for member, value in vars(thing).items():
            under = value.__func__ if isinstance(value, (classmethod, staticmethod)) else value
            under = under.fget if isinstance(under, property) else under
            if not member.startswith("_") and inspect.isfunction(under) and owned(under):
                seen += 1
                missing[name] += not under.__doc__
    return seen, {name: count for name, count in missing.items() if count}


def stale_heads() -> tuple[int, list[str]]:
    """The directories the inventory of 2026-12-08 calls built whose spec's first six lines say otherwise."""
    records = json.loads(INVENTORY.read_text(encoding="utf-8"))
    records = records if isinstance(records, list) else next(iter(records.values()))
    built = [record["dir"] for record in records if record["state"] == "built"]
    said = []
    for name in built:
        spec = REPO / "agents" / name / "spec.md"
        if spec.exists() and UNBUILT.search("\n".join(spec.read_text(encoding="utf-8").splitlines()[:6])):
            said.append(name)
    return len(built), said


seen, missing = undocumented()
print(f"- exported classes, functions and own methods: {seen}; with no docstring of their own: {sum(missing.values())}")
for name, count in sorted(missing.items(), key=lambda pair: -pair[1]):
    print(f"    - {name}: {count}")
built, said = stale_heads()
print(f"- directories recorded as built: {built}; whose first six lines still say unbuilt: {len(said)}")
for name in said:
    print(f"    - {name}")
