"""What a caller with no name runs in a line under each posture a host might set.

Run with ``uv run --no-sync python <this file>`` from the repository root. It makes one file system
in memory for each posture, with one file and one tool of a host, and prints what each line
answered. It asserts nothing.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, tool

NO_NAME = Authority.anonymous()
SYSTEM = Authority.system()
LINES = (
    "echo hi",
    "cat /a.md",
    "grep -c h /a.md",
    "ls /bin",
    "echo x > /b.md",
    "shout",
)
WORLDS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("no posture set", ()),
    ("a posture of none at /bin", (("/bin", "none"),)),
    ("a posture of read at /", (("/", "read"),)),
    ("a posture of list at /", (("/", "list"),)),
    ("a posture of none at /", (("/", "none"),)),
)


@tool
def shout(text: str = "hi") -> str:
    """Print a word in capitals."""
    return text.upper()


async def world(label: str, postures: tuple[tuple[str, str], ...]) -> None:
    fs = AsyncVirtualFileSystem()
    fs.add_tool(shout)
    await fs.write(path="/a.md", content="hello\n", authority=SYSTEM)
    for path, rung in postures:
        await fs.set_posture(path, rung, authority=SYSTEM)
    print(f"## {label}")
    for line in LINES:
        run = await fs.cli(line, authority=NO_NAME)
        print(f"`{line}`: status {run.exit_code}, stdout {run.stdout!r}, stderr {run.stderr.strip()!r}")
    print()
    await fs.close()


async def main() -> None:
    for label, postures in WORLDS:
        await world(label, postures)


asyncio.run(main())
