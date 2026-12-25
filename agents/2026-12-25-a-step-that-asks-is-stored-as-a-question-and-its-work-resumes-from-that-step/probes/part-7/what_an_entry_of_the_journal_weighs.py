"""The encoded bytes of one journal entry of each usual kind, with a real row's vid and hash, and of a loop's journal."""

from __future__ import annotations

import asyncio
import json

from vfs import AsyncVirtualFileSystem, Authority, Principal

ALICE = Authority.of(Principal("alice"))
DIGEST = "0" * 32


def weight(entry) -> int:
    return len(json.dumps(entry, separators=(",", ":")).encode())


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/contracts/2026", parents=True, authority=ALICE)
    path = "/contracts/2026/acme-master-agreement.md"
    await fs.write(path=path, content="x" * 4096, authority=ALICE)
    row = (await fs.read(path, columns=frozenset({"content", "content_hash"}), authority=ALICE)).rows[0]
    ref = {"path": path, "version": row.version, "vid": row.vid, "hash": row.content_hash, "entry": "0" * 26}
    kinds = {
        "a read kept as a reference": [12, "0.1#3", "read", DIGEST, "ref", ref],
        "a later slice of the same open": [13, "0.1#4", "read", DIGEST, "seen", None],
        "the same 4 KB body as bytes": [12, "0.1#3", "read", DIGEST, "data", ["A" * 5464, True]],
        "a stat": [14, "0.1#5", "stat", DIGEST, "stat", ["file", 4096, False, 1766620800000000, True, True]],
        "a write done": [15, "0.1#6", "write", DIGEST, "done", None],
        "a refusal": [16, "0.1#7", "stat", DIGEST, "error", "not_found"],
        "a page of 1,000 names of 20 characters": [17, "0#8", "list", DIGEST, "entries", [[["n" * 20, "file", False, True, True]] * 1000, None]],
    }
    for name, entry in kinds.items():
        print(f"- {name}: {weight(entry)} bytes")
    print("- vid:", len(row.vid or ""), "characters; hash:", len(row.content_hash or ""), "characters")
    each = weight(kinds["a read kept as a reference"]) + weight(kinds["a stat"])
    print("- files a loop may stat and read before 16 MiB:", (16 << 20) // each)
    await fs.close()


asyncio.run(main())
