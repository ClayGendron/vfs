"""What a copy with replace=True does when it is sent a second time, with a kept answer and without one.

Run with: uv run python <this file>. In-memory SQLite. ``replay_hours=0`` stands for an answer that has expired, sent
with no key since such a storage refuses one. Prints the body left at the destination, never a time.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority
from vfs.storage.backends.memory import InMemoryStorage


async def run(hours: int) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(replay_hours=hours), default_authority=Authority.system())
    key = {"request_key": "job-1"} if hours else {}
    await fs.write(path="/a.txt", content="from a")
    await fs.write(path="/b.txt", content="old b")
    first = await fs.copy("/a.txt", "/b.txt", replace=True, **key)
    await fs.write(path="/b.txt", content="written between")
    second = await fs.copy("/a.txt", "/b.txt", replace=True, **key)
    body = (await fs.read("/b.txt")).one().content
    print(f"replay_hours={hours}: first {first.success}, second {second.success}, body left: {body!r}")
    print("  traits:", dict(fs._mounts[next(iter(fs._mounts))].storage.traits()))
    await fs.close()


async def main() -> None:
    await run(24)
    await run(0)


asyncio.run(main())
