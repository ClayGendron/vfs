"""Whether read_write at a mount point means read of every file beneath it. States only."""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal


async def main() -> None:
    system, caller = Authority.system(), Authority.of(Principal("caller"))
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.write([Entry(path="/secret/plan.md", content="x")], parents=True, authority=system)
    await fs.set_posture("/", "read_write", authority=system)
    await fs.set_posture("/secret", "none", authority=system)
    read = await fs.read("/secret/plan.md", authority=caller)
    print(f"- the caller reads /secret/plan.md: success={read.success} kinds={[str(e.kind) for e in read.errors]}")
    ran = await fs.install_extensions("/", authority=caller)
    print(f"- the caller runs install_extensions('/'), the check a pass will use: success={ran.success}")
    await fs.close()


asyncio.run(main())
