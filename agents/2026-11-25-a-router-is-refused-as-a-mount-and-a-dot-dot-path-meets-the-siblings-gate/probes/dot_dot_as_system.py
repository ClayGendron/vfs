"""Probe: the same `..` spellings as the system caller, to tell a rights answer from a routing one.

Run from the repository root: uv run python agents/<this dir>/probes/dot_dot_as_system.py
"""

from __future__ import annotations

import asyncio
import sys

sys.path.insert(0, ".")
sys.path.insert(0, sys.argv[0].rsplit("/", 1)[0])

from dot_dot_faces import SYSTEM, brief, no_grant_sibling  # noqa: E402


async def main() -> None:
    fs = await no_grant_sibling()
    for verb, call in {
        "ls": lambda: fs.ls("/mine/../course", authority=SYSTEM),
        "glob paths": lambda: fs.glob("*.md", paths=("/mine/../course",), authority=SYSTEM),
        "glob pattern": lambda: fs.glob("/mine/../course/*.md", authority=SYSTEM),
        "glob pattern root": lambda: fs.glob("/mine/../course/*.md", paths=("/",), authority=SYSTEM),
        "grep paths": lambda: fs.grep("secret", paths=("/mine/../course",), authority=SYSTEM),
        "tree": lambda: fs.tree("/mine/../course", authority=SYSTEM),
    }.items():
        print(f"{verb:18}: {brief(await call())}")


asyncio.run(main())
