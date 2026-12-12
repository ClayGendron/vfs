"""P2: what does the MCP write pre-flight cost a caller who is allowed to write?

Counts the statements one large write.entries call issues as alice, who holds read_write, with the
pre-flight as merged and with it replaced by a stub that admits at once. It then times the hash the
pre-flight exists to avoid, for the largest batch the wire accepts, as a bench figure and not a pin.
"""

from __future__ import annotations

import asyncio
import hashlib
from time import perf_counter

from _kit import ALICE, SYSTEM, recorded, wire

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.mcp.schemas import WIRE_MAX_RAW_BYTES
from vfs.models import MEASURE_OFFLOAD_BYTES


async def count(stubbed: bool) -> int:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.mkdir("/inbox", authority=SYSTEM)).success
        assert (await fs.grant("/inbox", "alice", "read_write", authority=SYSTEM)).success
        warm = {"entries": [{"path": "/inbox/warm.txt", "content": "w" * MEASURE_OFFLOAD_BYTES}]}
        assert (await wire(fs, "write", warm, ALICE)).success
        if stubbed:

            async def admit(*args: object, **kwargs: object) -> None:
                return None

            fs._probe_write_admits = admit  # type: ignore[method-assign]
        statements = recorded(storage)
        arguments = {"entries": [{"path": "/inbox/a.txt", "content": "x" * MEASURE_OFFLOAD_BYTES}]}
        assert (await wire(fs, "write", arguments, ALICE)).success
        return len(statements)
    finally:
        await fs.close()


async def main() -> None:
    merged = await count(stubbed=False)
    stubbed = await count(stubbed=True)
    print(f"statements for one allowed large write: with pre-flight {merged}, without {stubbed}, extra {merged - stubbed}")
    body = b"x" * WIRE_MAX_RAW_BYTES
    started = perf_counter()
    hashlib.sha256(body).hexdigest()
    print(f"SHA-256 of the largest wire batch ({WIRE_MAX_RAW_BYTES} bytes): {(perf_counter() - started) * 1000:.1f} ms")


asyncio.run(main())
