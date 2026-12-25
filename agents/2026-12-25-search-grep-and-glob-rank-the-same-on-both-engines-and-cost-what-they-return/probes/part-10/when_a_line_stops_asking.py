"""What a served line holds today, and when a program that answers a page at a time is asked for its next page.

Part 1 counts, for `grep -rn x / | head -1` over 2,000 files, the verb calls, the rows and the bodies `dev` reads.
Part 3 counts the `ls` calls of the library's `ls -R`, whose walk already waits for its reader (`stdout_wanted`).
Part 2 puts a paged program in the place of `find`: `start` opens a generator over `glob` with `after` and `limit`,
each feed takes one page, and a drop closes it. It counts the pages each line asked for. The machine is not changed.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import patch

from vfs import AsyncVirtualFileSystem, Entry
from vfs.authority import Authority, Principal
from vfs.shell import host_components, programs, run_line
from vfs.shell.invocation import Ran
from vfs.storage.backends.database import grep as grep_module

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
FILES = 2_000
runner = host_components.ProgramRunner
state: dict[str, int] = {}


def add(name: str, count: int = 1) -> None:
    state[name] = state.get(name, 0) + count


def paged(first: int, then: int, width: int) -> Any:
    """`find` as a generator of pages of `glob`, each path padded to `width` bytes of line."""

    async def pages(fs: Any) -> Any:
        after, limit = None, first
        while True:
            found = await fs.glob("*", paths=("/d",), kind="file", after=after, limit=limit, authority=ADA)
            add("pages")
            add("rows", len(found.rows))
            yield "".join(f"{row.path}".ljust(width, ".") + "\n" for row in found.rows).encode()
            after, limit = found.next_after, then
            if after is None:
                return

    live: dict[str, Any] = {}
    today_feed, today_drop = runner.feed, runner.drop

    async def find(caller: Any, asked: Any) -> Any:
        ran = Ran(((1, b"PAGED"),), 0)
        live["next"] = pages(caller.fs)
        return ran

    async def feed(self: Any, caller: Any, args: dict[str, Any]) -> tuple[str, object]:
        key = args["program"]
        if key not in live and self._running.get(key, [(b"",)])[0][0] == b"PAGED":
            live[key] = live.pop("next")
        if key not in live:
            return await today_feed(self, caller, args)
        try:
            page = await anext(live[key])
        except StopAsyncIteration:
            del live[key], self._running[key]
            return "output", (b"", b"", 0)
        return "output", (page, b"", None)

    def drop(self: Any, key: str) -> None:
        if key in live:
            live.pop(key)
            add("dropped")
        today_drop(self, key)

    return find, feed, drop


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    entries = [Entry(path=f"/d/{n // 100:02}/f{n:05}.md", content=f"x marks {n}\nno\n") for n in range(FILES)]
    assert (await fs.write(entries=entries, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    print("# When a line stops asking\n\n## 1. What `dev` holds today\n")
    content, grep = grep_module.content_for_entries, fs.grep

    async def counted_content(*args: Any, **named: Any) -> Any:
        bodies = await content(*args, **named)
        add("bodies read", len(bodies))
        return bodies

    async def counted_grep(*args: Any, **named: Any) -> Any:
        answer = await grep(*args, **named)
        add("grep calls")
        add("rows held", len(answer.rows))
        return answer

    with patch.object(grep_module, "content_for_entries", counted_content), patch.object(fs, "grep", counted_grep):
        for line in ("grep -rn marks /d | head -1", "grep -rq marks /d", "grep -rn marks /d | wc -l"):
            state.clear()
            ran = await run_line(fs, line, ADA, cwd="/")
            print(f"- `{line}`: printed {ran.stdout.strip()!r}, status {ran.exit_code}, {state}")
    print("\n## 2. A program that answers a page at a time\n")
    shapes = [(100, 1_000, 0), (1_000, 1_000, 0), (100, 1_000, 1_000), (10, 10, 0)]
    lines = ["find | head -1", "find | head -150 | tail -1", "find | wc -l", "find | sort | head -1"]
    lines += ["find >/d/out; wc -l </d/out", "find | while read -r a; do echo one; break; done", "find | true"]
    for first, then, width in shapes:
        print(f"First page {first} files, later pages {then}, lines of {width or 'their own'} bytes:\n")
        find, feed, drop = paged(first, then, width)
        with (
            patch.dict(programs.PROGRAMS, {"find": find}),
            patch.object(runner, "feed", feed),
            patch.object(runner, "drop", drop),
        ):
            for line in lines:
                state.clear()
                ran = await run_line(fs, line, ADA, cwd="/")
                print(f"- `{line}`: printed {ran.stdout.strip()[:24]!r}, status {ran.exit_code}, {state}")
                await fs.delete("/d/out", authority=SYSTEM)
        print()
    print("## 3. The library's `ls -R`, which waits until its reader asks\n")
    listed = fs.ls

    async def counted_ls(*args: Any, **named: Any) -> Any:
        add("ls calls")
        return await listed(*args, **named)

    with patch.object(fs, "ls", counted_ls):
        for line in ("ls -R /d | head -1", "ls -R /d | head -30 | tail -1", "ls -R /d | wc -l"):
            state.clear()
            ran = await run_line(fs, line, ADA, cwd="/")
            print(f"- `{line}`: printed {ran.stdout.strip()!r}, status {ran.exit_code}, {state}")
    await fs.close()


asyncio.run(main())
