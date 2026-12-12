"""P1: does the MCP write pre-flight change the answer of a keyed write sent again, by batch size?

A keyed write answers a second send with the kept answer. The probe sends one keyed write.entries call
as alice over a file the system actor owns, revokes her grant, and sends the same call again: once with a body under MEASURE_OFFLOAD_BYTES
(no pre-flight) and once at or past it (pre-flight runs).
"""

from __future__ import annotations

import asyncio

from _kit import ALICE, SYSTEM, kinds, wire

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.models import MEASURE_OFFLOAD_BYTES


async def scenario(size: int, label: str) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.mkdir("/inbox", authority=SYSTEM)).success
        assert (await fs.write(path="/inbox/a.txt", content="base", authority=SYSTEM)).success
        assert (await fs.grant("/inbox", "alice", "read_write", authority=SYSTEM)).success
        arguments = {"entries": [{"path": "/inbox/a.txt", "content": "x" * size}], "request_key": "key-1"}
        first = await wire(fs, "write", arguments, ALICE)
        assert (await fs.revoke("/inbox", "alice", authority=SYSTEM)).success
        again = await wire(fs, "write", arguments, ALICE)
        print(f"{label}: first success={first.success}; sent again after revoke: success={again.success} {kinds(again)}")
    finally:
        await fs.close()


async def main() -> None:
    await scenario(64, "small body (no pre-flight)")
    await scenario(MEASURE_OFFLOAD_BYTES, "large body (pre-flight) ")


asyncio.run(main())
