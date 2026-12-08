"""Probe F: one index pass at the end of a read, or one after each batch; and what a search sees in between.

Run: uv run python f_index_steps.py <tree-root> <scratch-directory>

The first 20,000 files of the tree are written in four batches of 5,000,
twice, each time into a fresh SQLite database. In arrangement 1 the full
index pass runs once, after the last batch. In arrangement 2 the full
pass runs after the first batch and the incremental pass after each
later one. A file holding one word that occurs nowhere else is then
written, and grep and search are asked for the word before and after
the incremental pass that covers it.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.storage.backends.sqlite import SQLiteStorage

sys.path.insert(0, str(Path(__file__).parent))
from b_walk import ordered  # noqa: E402
from c_write_rate import Statements  # noqa: E402

BATCH = 5_000
BATCHES = 4
WORD = "zebrafinchquorum"


def batches(root: str) -> list[list[Entry]]:
    out: list[list[Entry]] = [[]]
    for path, found in ordered(root):
        if found is None:
            continue
        if len(out[-1]) == BATCH:
            if len(out) == BATCHES:
                break
            out.append([])
        with open(root + path, "rb") as handle:
            out[-1].append(Entry(path=path, content=handle.read().decode("utf-8")))
    return out


def fresh(database: str) -> SQLiteStorage:
    for suffix in ("", "-wal", "-shm"):
        Path(database + suffix).unlink(missing_ok=True)
    return SQLiteStorage(path=database)


async def timed(label: str, statements: Statements, call) -> float:  # noqa: ANN001
    began = time.perf_counter()
    answer = await call()
    took = time.perf_counter() - began
    count, _ = statements.take()
    detail = "" if answer.success else f" errors {[str(error)[:160] for error in answer.errors[:2]]}"
    print(f"  {label}: ok {answer.success} {took:.1f}s statements {count}{detail}")
    return took


async def arrangement_one(groups: list[list[Entry]], database: str) -> None:
    print("arrangement 1: four batches written, then one full index pass")
    storage = fresh(database)
    statements = Statements(storage)
    system = Authority.system()
    writing = 0.0
    for number, group in enumerate(groups):
        writing += await timed(f"write batch {number}", statements, lambda group=group: storage.write(entries=group, parents=True, authority=system))
    indexing = await timed("rebuild", statements, storage.rebuild)
    print(f"  writes {writing:.1f}s, index {indexing:.1f}s, total {writing + indexing:.1f}s")
    await storage.close()


async def arrangement_two(groups: list[list[Entry]], database: str) -> None:
    print("arrangement 2: the full pass after the first batch, the incremental pass after each later one")
    storage = fresh(database)
    statements = Statements(storage)
    system = Authority.system()
    writing = indexing = 0.0
    before = await storage.refresh()
    statements.take()
    print(f"  refresh before any index: ok {before.success} {[(error.kind, error.message) for error in before.errors]}")
    for number, group in enumerate(groups):
        writing += await timed(f"write batch {number}", statements, lambda group=group: storage.write(entries=group, parents=True, authority=system))
        indexing += await timed("rebuild" if number == 0 else "refresh", statements, storage.rebuild if number == 0 else storage.refresh)
    print(f"  writes {writing:.1f}s, index {indexing:.1f}s, total {writing + indexing:.1f}s")

    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.write(path="/probe/unindexed.md", content=f"A line holding {WORD} once.\n", parents=True, authority=system)
    for moment in ("before the incremental pass", "after the incremental pass"):
        found = await fs.grep(WORD, authority=system)
        ranked = await fs.search(WORD, authority=system)
        print(
            f"  {moment}: grep ok {found.success} matches {len(found)} "
            f"search ok {ranked.success} hits {len(ranked)} "
            f"search errors {[(error.kind, error.message[:120]) for error in ranked.errors]}"
        )
        if moment.startswith("before"):
            await timed("refresh over one file", statements, storage.refresh)
    await fs.close()


async def unindexed(database: str) -> None:
    print("a storage that never ran an index pass")
    storage = fresh(database)
    system = Authority.system()
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.write(path="/probe/unindexed.md", content=f"A line holding {WORD} once.\n", parents=True, authority=system)
    found = await fs.grep(WORD, authority=system)
    ranked = await fs.search(WORD, authority=system)
    print(
        f"  grep ok {found.success} matches {len(found)}; search ok {ranked.success} hits {len(ranked)} "
        f"errors {[(error.kind, error.message[:160]) for error in ranked.errors]}"
    )
    await fs.close()


async def main(root: str, scratch: str) -> None:
    os.makedirs(scratch, exist_ok=True)
    groups = batches(root)
    print("files", sum(len(group) for group in groups), "bytes", sum(len(entry.content or "") for group in groups for entry in group))
    await unindexed(scratch + "/f0.db")
    await arrangement_one(groups, scratch + "/f1.db")
    await arrangement_two(groups, scratch + "/f2.db")


if __name__ == "__main__":
    asyncio.run(main(os.path.abspath(sys.argv[1]), sys.argv[2]))
