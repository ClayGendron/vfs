"""P3: when the wire lowers an argument the caller gave, does the answer say that rows were left out?

Each ceiling is lowered to a small number so the probe is quick; the code path is the merged one.
A caller is told of a cut by an error of kind vfs.budget_exhausted.truncated, or by a next key.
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

        verb_tool.WIRE_LIST_ROWS = 3
        verb_tool.WIRE_TRAVERSE_DEPTH = 2
        verb_tool.WIRE_TRAVERSE_LIMIT = 100

        asked = await wire(fs, "glob", {"pattern": "/many/*.txt", "max_count": 6}, ALICE)
        print(f"glob max_count=6 over 8 matches, ceiling 3: rows={len(asked.rows)} errors={kinds(asked)} next_after={asked.next_after}")
        unset = await wire(fs, "glob", {"pattern": "/many/*.txt", "max_count": None}, ALICE)
        print(f"glob max_count=null over 8 matches, ceiling 3: rows={len(unset.rows)} errors={kinds(unset)} next_after={unset.next_after}")

        for depth in (None, 5):
            walked = await wire(fs, "traverse", {"method": "outbound", "path": chain[0], "depth": depth}, ALICE)
            nodes = sorted(str(node.path) for node in walked.nodes)
            print(f"traverse depth={depth} over a 6-node chain, depth ceiling 2: nodes={len(nodes)} errors={kinds(walked)}")
        plain = await fs.traverse("outbound", chain[0], depth=None, authority=ALICE)
        print(f"the same walk in process, depth=None: nodes={len(plain.nodes)} errors={kinds(plain)}")
    finally:
        await fs.close()


asyncio.run(main())
