"""Read each code span of the table "Every New Name" of the planned API's index, and say which of them is built."""

from __future__ import annotations

import re
from pathlib import Path

import vfs

REPO = Path(__file__).resolve().parents[5]
HOLDERS = {"fs": vfs.AsyncVirtualFileSystem, "session": vfs.AsyncSession, "step": vfs.Step}


def built(name: str) -> bool:
    first, _, rest = name.partition(".")
    at: object = HOLDERS.get(first, vfs) if rest else vfs
    for part in (rest if rest and first in HOLDERS else name).split("."):
        if not hasattr(at, part) and part not in getattr(at, "__annotations__", {}):
            return False
        at = getattr(at, part, None)
    return True


def main() -> None:
    page = (REPO / "documentation/reference/planned-api/index.md").read_text(encoding="utf-8")
    table = page.split("## Every New Name")[1].split("\n## ")[0]
    for line in table.splitlines():
        if not line.startswith("| ") or line.startswith("| For"):
            continue
        row, names = line.strip("| ").split(" | ", 1)
        spans = re.findall(r"`([^`]+)`", names)
        lawful = [name for name in spans if re.fullmatch(r"[A-Za-z_]+(\.[A-Za-z_]+)*", name)]
        print(f"- {row}: built {[n for n in lawful if built(n)]}; not built {[n for n in lawful if not built(n)]}; no name {[n for n in spans if n not in lawful]}")
    for name in ("step.parameters", "step.to_payload", "step.path", "policies.review", "interrupt", "require_approval"):
        print(f"- `{name}`: {'built' if built(name) else 'not built'}")


main()
