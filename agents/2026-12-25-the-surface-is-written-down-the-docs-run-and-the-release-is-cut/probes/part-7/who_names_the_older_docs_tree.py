"""Which tracked file outside ``agents/``, the archives of ``context/`` and ``docs/`` itself names ``docs/`` or MkDocs?

``context/standards/roadmap.md`` is counted and not listed. Run from the repository root:
``timeout 60 uv run python <this file>``.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

LEFT_OUT = ("agents/", "docs/", "context/", "docs-app/bun.lock", "tests/fixtures/", "uv.lock")
KEPT = "context/standards/"
NAMED = re.compile(
    r"(?<![\w/-])docs/(?:how-to|reference|explanation|tutorials|index|contributing|_build)"
    r"|mkdocs|MkDocs|deploy-docs|pytest docs|`docs/`|\"docs\"[,)]? ?[/).]|/ \"docs\"|/vfs/docs/|/site$"
)


def main() -> None:
    names = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True, timeout=30).stdout.split("\n")
    for name in names:
        if not name or (name.startswith(LEFT_OUT) and not name.startswith(KEPT)):
            continue
        try:
            lines = Path(name).read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, IsADirectoryError, FileNotFoundError):
            continue
        found = [(n, line.strip()[:130]) for n, line in enumerate(lines, 1) if NAMED.search(line)]
        if name.startswith((KEPT + "roadmap", KEPT + "grades", KEPT + "mutant")):
            if found:
                print(f"- `{name}`: {len(found)} lines, a record and not a reader")
            continue
        for number, line in found:
            print(f"- `{name}:{number}`: {line}")


if __name__ == "__main__":
    main()
