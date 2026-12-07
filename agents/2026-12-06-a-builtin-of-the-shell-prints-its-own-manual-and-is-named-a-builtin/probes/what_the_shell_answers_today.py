"""What the shell answers today for the lines a builtin's manual and its name are asked through.

Run from a checkout with its environment built: ``uv run python <this file>``. It prints, for each
line, the exit status, then standard output and standard error as Python reprs, so a newline shows.
Each line runs through ``cli`` as a named caller on an open file system with ``/work`` made.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.shell.host import library_programs
from vfs.shell.programs import PROGRAMS

LINES = (
    "type grep sort search cd",
    "type -t grep; type -p grep; echo status=$?; type -P grep; echo status=$?",
    "command -v grep sort search; command -V grep",
    "which grep sort cd; echo status=$?",
    "builtin grep x /dev/null; echo status=$?",
    "help; echo status=$?",
    "help cd; echo status=$?",
    "man grep; echo status=$?",
    "grep --help; echo status=$?",
    "cat --help; echo status=$?",
    "sort --help; echo status=$?",
    "seq --help; echo status=$?",
    "which --help; echo status=$?",
    "sed --help | head -2; echo status=$?",
    "search --help; echo status=$?",
    "find --help; echo status=$?",
    "cd --help; echo status=$?",
    "type --help; echo status=$?",
    "ls /.vfs; echo status=$?",
)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    caller = Authority.of(Principal("agent"))
    print("library programs:", len(library_programs()), sorted(library_programs()))
    print("host programs:", len(PROGRAMS), sorted(PROGRAMS))
    for line in LINES:
        result = await fs.cli(line, authority=caller, cwd="/")
        print(f"$ {line}\n  exit={result.exit_code}\n  stdout={result.stdout!r}\n  stderr={result.stderr!r}")
    await fs.close()


asyncio.run(main())
