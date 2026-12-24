"""What a host's tool answers a caller with no name on every route of a line, under each posture.

Run with ``uv run --no-sync python <this file>`` from the repository root. It makes one file system
in memory for each posture, with one tool of a host, and prints what each line and each ``exec``
answered. It asserts nothing.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool

NO_NAME = Authority.anonymous()
NAMED = Authority.of(Principal("alice"))
SYSTEM = Authority.system()
LINES = (
    "shout --help",
    "/bin/shout --help",
    "type shout",
    "command -v shout",
    "which shout",
    "help shout",
    "xargs shout </dev/null",
    "env shout",
)
WORLDS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("no posture set", ()),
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
    for path, rung in postures:
        await fs.set_posture(path, rung, authority=SYSTEM)
    print(f"## {label}")
    for line in LINES:
        run = await fs.cli(line, authority=NO_NAME)
        print(f"- `{line}`: status {run.exit_code}, stdout {run.stdout!r}, stderr {run.stderr.strip()!r}")
    for who, authority in (("no name", NO_NAME), ("alice", NAMED)):
        for path in ("/bin/shout", "/bin/grep"):
            run = await fs.exec(path, ["x"], authority=authority)
            kinds = [str(error.kind) for error in run.errors]
            print(f"- `exec {path}` as {who}: status {run.exit_code}, errors {kinds}")
    print()
    await fs.close()


async def main() -> None:
    for label, postures in WORLDS:
        await world(label, postures)


asyncio.run(main())
