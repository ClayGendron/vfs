"""Run each claim of ``README.md`` that a run can settle, on in-memory and SQLite stores, and print what happened."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as Disk
from typing import Any

import vfs
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal, SQLiteStorage, VirtualFileSystem
from vfs.ops import ALL_OPS, KEYED_OPS

SYSTEM = Authority.system()


def told(answer: Any) -> str:
    kinds = [f"{e.kind.value} {e.severity.value}" for e in answer.errors]
    rows = [str(row.path) for row in getattr(answer, "rows", ())]
    return f"success={answer.success}; rows={rows[:8]}; errors={kinds}"


async def mounts() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/a")
    await fs.add_mount(InMemoryStorage(), "/b")
    await fs.write(path="/a/d/x.md", content="All logins", parents=True)
    await fs.write(path="/a/d/s/y.md", content="second", parents=True)
    print("- a file copied across mounts:", told(await fs.copy("/a/d/x.md", "/b/x.md")))
    print("- a directory copied across mounts:", told(await fs.copy("/a/d", "/b/d")))
    print("- a file moved across mounts:", told(await fs.move("/a/d/x.md", "/b/z.md")))
    print("- a directory moved across mounts:", told(await fs.move("/a/d", "/b/z")))
    print("- a write outside every mount:", told(await fs.write(path="/note.md", content="x")))
    print("- `ls /` by the system actor:", told(await fs.ls("/", authority=SYSTEM)))
    print("- `ls /proc`:", told(await fs.ls("/proc")), "; `ls /dev`:", told(await fs.ls("/dev")))
    print("- an anonymous write beneath `/bin`:", told(await fs.write(path="/bin/x", content="x")))
    print("- an anonymous write beneath `/mcp`:", told(await fs.write(path="/mcp/x", content="x")))
    await fs.write(path="/a/raw.bin", data=b"\x00\xff")
    print("- `edit` of a binary body:", told(await fs.edit("/a/raw.bin", old="a", new="b")))
    deleted = await fs.delete("/a/d/x.md")
    trashed = await fs.ls("/trash/a/d")
    print("- a delete, then the trash:", told(deleted), "|", told(trashed))
    print("- its restore:", told(await fs.restore(str(trashed.rows[0].path))))
    payload = trashed.to_payload()
    print("- an answer read back from its payload is equal:", type(trashed).from_payload(payload).paths == trashed.paths)
    for name, face in (("async", fs), ("sync", VirtualFileSystem())):
        try:
            await fs.add_mount(face, "/c")  # ty: ignore[invalid-argument-type]
        except TypeError as error:
            print(f"- the {name} face mounted: TypeError, {str(error)[:70]}")
        if name == "sync":
            face.close()
    await fs.close()


async def search(folder: Disk) -> None:
    for name, storage in (("in memory", InMemoryStorage()), ("SQLite file", SQLiteStorage(path=str(folder / "s.db")))):
        fs = AsyncVirtualFileSystem(storage=storage)
        await fs.write(path="/a.md", content="All logins require a second factor.")
        found = await fs.search("logins", globs_not=("/bin/**", "/mcp/**"))
        print(f"- search, {name}, no provider named:", told(found), [e.message[:90] for e in found.errors])
        await fs.close()


async def rights(folder: Disk) -> None:
    bob = Authority.of(Principal("bob"))
    one = AsyncVirtualFileSystem()
    await one.add_mount(SQLiteStorage(path=str(folder / "r.db")), "/k", permissions="read")
    two = AsyncVirtualFileSystem()
    await two.add_mount(SQLiteStorage(path=str(folder / "r.db")), "/k")
    print("- a write through a face that mounts read-only:", told(await one.write(path="/k/a.md", content="x")))
    print("- the same write through a second face, same file:", told(await two.write(path="/k/a.md", content="x")))
    await two.grant("/k", "bob", "read", authority=SYSTEM)
    await two.set_posture("/k", "none", authority=SYSTEM)
    print("- a grant and a posture made on the second, read on the first:", told(await one.read("/k/a.md", authority=bob)))
    print("- the same read by anonymous:", told(await one.read("/k/a.md")))
    await one.add_mount(InMemoryStorage(), "/shut", posture="none")
    print("- a mount added with posture none, anonymous `ls`:", told(await one.ls("/shut")))
    await one.close()
    await two.close()


async def main() -> None:
    print("- version of the probe's tree:", vfs.__version__)
    print("- ops:", " ".join(sorted(str(op) for op in ALL_OPS)))
    print("- ops that take a request key:", " ".join(sorted(str(op) for op in KEYED_OPS)))
    with tempfile.TemporaryDirectory() as folder:
        await mounts()
        await search(Disk(folder))
        await rights(Disk(folder))


asyncio.run(main())
