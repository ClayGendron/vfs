"""P3: when the wire lowers an argument the caller gave, does the answer say that rows were left out?

Each ceiling is lowered to a small number so the probe is quick; the code path is the merged one.
A caller is told of a cut by an error of kind vfs.budget_exhausted.truncated, or by a next key.
This is the probe as run at the fix commit ebcf5edc, where the bounds are one table; the first
review's form, which lowered the three constants, is in this file's history.
"""

from __future__ import annotations

import asyncio

from _kit import ALICE, SYSTEM, kinds, wire

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.mcp import verb_tool


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        for i in range(8):
            assert (await fs.write(path=f"/many/f{i}.txt", content="needle", parents=True, authority=SYSTEM)).success
        chain = [f"/chain/n{i}.md" for i in range(6)]
        for path in chain:
            assert (await fs.write(path=path, content="c", parents=True, authority=SYSTEM)).success
        for near, far in zip(chain, chain[1:], strict=False):
            assert (await fs.mkedge(source=near, target=far, edge_type="cites", authority=SYSTEM)).success

        # The bounds are read from one table at the fix commit; the constants alone no longer steer parse.
        verb_tool.WIRE_LIST_ROWS = 3
        bound = verb_tool._WireBound
        verb_tool._WIRE_BOUNDS["glob"] = {"limit": bound(3, clamp_when_pageable=True), "max_count": bound(3)}
        verb_tool._WIRE_BOUNDS["traverse"] = {"limit": bound(100, allow_null=False), "depth": bound(2, allow_null=False)}

        asked = await wire(fs, "glob", {"pattern": "/many/*.txt", "max_count": 6}, ALICE)
        print(f"glob max_count=6 over 8 matches, ceiling 3: rows={len(asked.rows)} errors={kinds(asked)} next_after={asked.next_after}")
        unset = await wire(fs, "glob", {"pattern": "/many/*.txt", "max_count": None}, ALICE)
        print(f"glob max_count=null over 8 matches, ceiling 3: rows={len(unset.rows)} errors={kinds(unset)} next_after={unset.next_after}")

        for depth in (None, 5):
            walked = await wire(fs, "traverse", {"method": "outbound", "path": chain[0], "depth": depth}, ALICE)
            nodes = sorted(str(node.path) for node in walked.nodes)
            print(f"traverse depth={depth} over a 6-node chain, depth ceiling 2: nodes={len(nodes)} errors={kinds(walked)}")
        unsaid = await wire(fs, "traverse", {"method": "outbound", "path": chain[0]}, ALICE)
        print(f"traverse with depth and limit left out: nodes={len(unsaid.nodes)} errors={kinds(unsaid)}")
        plain = await fs.traverse("outbound", chain[0], depth=None, authority=ALICE)
        print(f"the same walk in process, depth=None: nodes={len(plain.nodes)} errors={kinds(plain)}")
    finally:
        await fs.close()


asyncio.run(main())
