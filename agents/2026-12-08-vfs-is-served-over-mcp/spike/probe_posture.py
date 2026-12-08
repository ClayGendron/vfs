"""Probe: can a stated posture be told from the default one a fresh mount starts with?

Run: uv run --no-sync python probe_posture.py
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage

SYSTEM = Authority.system()


async def rows(fs: AsyncVirtualFileSystem, path: str) -> list[dict[str, object]]:
    answer = await fs.grants(path, authority=SYSTEM)
    return [grant.model_dump(exclude_none=True) for grant in answer.grants if grant.principal_id == "*"]


async def main() -> None:
    fresh = AsyncVirtualFileSystem()
    print("fresh, never stated      :", await rows(fresh, "/"))
    stated = AsyncVirtualFileSystem()
    await stated.set_posture("/", "read_write", authority=SYSTEM)
    print("stated read_write        :", await rows(stated, "/"))
    closed = AsyncVirtualFileSystem()
    await closed.set_posture("/", "none", authority=SYSTEM)
    await closed.add_mount(InMemoryStorage(), "/scratch", authority=SYSTEM)
    print("closed root              :", await rows(closed, "/"))
    print("mount added, no posture  :", await rows(closed, "/scratch"))
    anon = Authority.anonymous()
    write = await closed.write(path="/scratch/x.md", content="x\n", authority=anon)
    print("anonymous write under the closed root, in the new mount:", write.success)
    for fs in (fresh, stated, closed):
        await fs.close()


asyncio.run(main())
