"""Print what five of the things the review left alone do today, on the storage in memory.

Run from the root of the checkout: ``uv run python <this file>``.
"""

from __future__ import annotations

import asyncio
import logging
import resource
import time
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal, tool

logging.disable(logging.CRITICAL)
SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


@tool
def count(items: list[list[int]]) -> str:
    """Count the items."""
    return str(len(items))


def said(result) -> str:
    return "done" if result.success else ", ".join(f"{found.kind.value} at {found.path}" for found in result.errors)


def peak() -> int:
    """The most memory this process has held, in MiB."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


async def a_program_of_the_shell_reads_the_file_its_group_writes(fs: AsyncVirtualFileSystem) -> None:
    line = "cd /work; { echo alpha; grep -r alpha . >&2; } > out.txt"
    ran = await fs.cli(line, authority=BOB)
    after = await fs.cli("cat /work/out.txt", authority=BOB)
    print(f"1. {line}\n   grep found {ran.stderr!r}, and out.txt holds {after.stdout!r} after")


async def grants_beside_a_hidden_file(fs: AsyncVirtualFileSystem) -> None:
    for path in ("/work/hidden.md", "/work/absent.md"):
        asked, stood = await fs.grants(path, authority=BOB), await fs.stat(path, authority=BOB)
        print(f"2. {path}: grants answers {said(asked)}; stat answers {said(stood)}")


async def grep_over_many_named_files(fs: AsyncVirtualFileSystem) -> None:
    for many in (500, 1_000, 2_000):
        paths = tuple(f"/many/f{number:04}.md" for number in range(many))
        start = time.perf_counter()
        found = await fs.grep("needle", paths=paths, allow_scan=True, authority=SYSTEM)
        print(f"3. grep at {many} files named one by one: {len(found.rows)} rows, {time.perf_counter() - start:.2f} s")


async def one_word_of_json(fs: AsyncVirtualFileSystem) -> None:
    fs.add_tool(count)
    before = peak()
    word = "[" + ",".join(["[]"] * 20_000_000) + "]"
    ran = await fs.exec("/bin/count", args=("--items", word), authority=BOB)
    print(f"4. one word of {len(word) >> 20} MiB: status {ran.exit_code}, memory from {before} to {peak()} MiB")


async def a_tool_whose_entry_is_still_being_written() -> None:
    storage = InMemoryStorage()
    write_tools = storage.write_tools

    async def slow(texts: Any) -> Any:
        await asyncio.sleep(3)
        return await write_tools(texts)

    storage.write_tools = slow
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(count)
    for moment in ("while the entry is written", "after it"):
        ran = await fs.exec("/bin/count", arguments={"items": [[1]]}, authority=BOB)
        retryable = [error.retryable for error in ran.errors]
        print(f"12. exec {moment}: status {ran.exit_code}, {said(ran)}, retryable {retryable}")
        await asyncio.sleep(3)
    await fs.close()


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    for path in ("/work/seed.md", "/work/hidden.md"):
        await fs.write(path=path, content="x", parents=True, authority=SYSTEM)
    files = [f"/many/f{number:04}.md" for number in range(2_000)]
    for path in files:
        await fs.write(path=path, content="needle", parents=True, authority=SYSTEM)
    await fs.set_posture("/work/hidden.md", "none", authority=SYSTEM)
    await a_program_of_the_shell_reads_the_file_its_group_writes(fs)
    await grants_beside_a_hidden_file(fs)
    await grep_over_many_named_files(fs)
    await one_word_of_json(fs)
    await fs.close()
    await a_tool_whose_entry_is_still_being_written()


asyncio.run(main())
