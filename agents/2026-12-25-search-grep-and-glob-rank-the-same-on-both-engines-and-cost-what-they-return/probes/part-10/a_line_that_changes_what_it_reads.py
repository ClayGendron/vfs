"""What a line prints and stores when a loop changes the files that a paged `find` is still listing.

`find` is replaced by one that asks `glob` for a page of 4 files a feed. Each line runs three ways over 24 files: on
`dev`; with the pages alone; and with the pages read to their end before a change of the line lands beneath the root
(`_Host._mutate` waits for them), as decision 15 has it: of a copy only the destination counts. For each run the
probe prints how many files were changed twice, the `glob` calls, and the calls made at a change.
The machine is not changed, so the wait of decision 9 is imitated: a feed answers nothing while the loop has steps
left to take over the files it was given, for at most 60 feeds in a row.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import patch

from vfs import AsyncVirtualFileSystem, Entry
from vfs.authority import Authority, Principal
from vfs.shell import host, host_components, programs, run_line
from vfs.shell.invocation import Ran

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
FILES, PAGE, PATIENCE = 24, 4, 60
DEEP = "/d/a"
MARK = b"PAGED"
Runner, Host = host_components.ProgramRunner, host._Host
FEED, DROP, MUTATE = Runner.feed, Runner.drop, Host._mutate
LINES = {
    "mv, the same folder": 'find /d -type f | while read -r f; do mv "$f" "$f.bak"; done',
    "cp, the same folder": 'find /d -type f | while read -r f; do cp "$f" "$f.bak"; done',
    "mv, a later folder": 'find /d -type f | while read -r f; do mv "$f" "/d/z/${f##*/}.bak"; done',
    "mv of a file still ahead": 'find /d -type f | while read -r f; do [ -e $D/f20 ] && mv $D/f20 $D/e20; echo "$f"; done',
    "cp, another folder": 'find /d -type f | while read -r f; do cp "$f" "/bk/${f##*/}"; done',
    "written elsewhere": 'find /d -type f | while read -r f; do echo "$f"; done > /out',
}


class Paged:
    """The open listings of one line, and what is read ahead of them."""

    def __init__(self, *, settled: bool) -> None:
        self.settled = settled
        self.starting: Any = None
        self.open: dict[str, dict[str, Any]] = {}
        self.calls = self.at_a_change = self.given = self.changes = self.idle = 0

    async def ask(self, one: dict[str, Any]) -> bytes:
        found = await one["fs"].glob("*", paths=("/d",), kind="file", after=one["after"], limit=PAGE, authority=ADA)
        self.calls += 1
        one["after"], one["ended"] = found.next_after, found.next_after is None
        return "".join(f"{row.path}\n" for row in found.rows).encode()

    async def find(self, caller: Any, _asked: Any) -> Any:
        self.starting = {"fs": caller.fs, "after": None, "ended": False, "begun": False, "ahead": []}
        return Ran(((1, MARK),), 0)

    async def feed(self, runner: Any, caller: Any, args: dict[str, Any]) -> tuple[str, object]:
        key = args["program"]
        if runner._running.get(key, [(b"",)])[0][0] == MARK and key not in self.open:
            self.open[key] = self.starting
        if key not in self.open:
            return await FEED(runner, caller, args)
        one = self.open[key]
        if self.changes < self.given and self.idle < PATIENCE:
            self.idle += 1
            return "output", (b"", b"", None)
        self.idle = 0
        if one["ahead"] or not one["ended"]:
            one["begun"] = True
            page = one["ahead"].pop(0) if one["ahead"] else await self.ask(one)
            self.given += page.count(b"\n")
            return "output", (page, b"", None)
        del self.open[key], runner._running[key]
        return "output", (b"", b"", 0)

    def drop(self, runner: Any, key: str) -> None:
        self.open.pop(key, None)
        DROP(runner, key)

    async def mutate(self, line: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
        # A copy does not change its source, so only its destination counts.
        named = ("path", "to") if op == "copy" else ("path", "from", "to")
        paths = [args[name] for name in named if name in args]
        if self.settled and any(path == "/" or f"{path}/".startswith("/d/") for path in paths):
            for one in self.open.values():
                while one["begun"] and not one["ended"]:
                    self.at_a_change += 1
                    one["ahead"].append(await self.ask(one))
        self.changes += 1
        return await MUTATE(line, op, args)


async def run(line: str, paged: Paged | None) -> str:
    fs = AsyncVirtualFileSystem()
    entries = [Entry(path=f"{DEEP}/f{n:02}", content="x\n") for n in range(FILES)]
    assert (await fs.write(entries=entries, parents=True, authority=SYSTEM)).success
    assert (await fs.mkdir("/d/z", authority=SYSTEM)).success
    assert (await fs.mkdir("/bk", authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    if paged is None:
        ran = await run_line(fs, f"D={DEEP}; {line}", ADA, cwd="/")
    else:
        with (
            patch.dict(programs.PROGRAMS, {"find": paged.find}),
            patch.object(Runner, "feed", lambda self, caller, args: paged.feed(self, caller, args)),
            patch.object(Runner, "drop", lambda self, key: paged.drop(self, key)),
            patch.object(Host, "_mutate", lambda self, op, args: paged.mutate(self, op, args)),
        ):
            ran = await run_line(fs, f"D={DEEP}; {line}", ADA, cwd="/")
    copied = len((await fs.glob("*", paths=("/bk",), kind="file", authority=SYSTEM)).rows)
    names = [str(row.path) for row in (await fs.glob("*", paths=("/d",), kind="file", authority=SYSTEM)).rows]
    await fs.close()
    twice = sum(name.count(".bak") > 1 for name in names)
    calls = "" if paged is None else f", {paged.calls} glob calls, {paged.at_a_change} of them at a change"
    printed = len([one for one in ran.stdout.splitlines() if one.startswith("/d/")])
    beside = f" and {copied} in /bk" if copied else ""
    return f"status {ran.exit_code}, {len(names)} files{beside}, {twice} changed twice, {printed} lines printed{calls}"


async def main() -> None:
    print(f"# A line that changes what it reads\n\n{FILES} files beneath `D`, which is `/d/a`, pages of {PAGE}.")
    for name, line in LINES.items():
        print(f"\n`{line}` ({name}):\n")
        print(f"- on `dev`: {await run(line, None)}")
        print(f"- pages alone: {await run(line, Paged(settled=False))}")
        print(f"- pages, read to their end before a change: {await run(line, Paged(settled=True))}")


asyncio.run(main())
