"""P9: does a folder policy let an fs-only outbound walk through when the call comes over the wire?

The step adds the mount root to reach unless method is outbound and edge_types equals ("fs",). The probe
guards /contracts with a policy and walks /public over fs edges, in process and through the verb tool,
whose JSON array is a list before it is parsed.
"""

from __future__ import annotations

import asyncio

from _kit import ALICE, SYSTEM, kinds, wire

from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy


@policy
async def guard_contracts(step: Step) -> Decision:
    if step.touches("/contracts"):
        return Decision.deny("contracts guarded")
    return Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[guard_contracts])
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/public/index.md", content="p", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/public/other.md", content="p", authority=SYSTEM)).success
        assert (await fs.write(path="/contracts/secret.md", content="s", parents=True, authority=SYSTEM)).success
        assert (
            await fs.mkedge(source="/public/index.md", target="/public/other.md", edge_type="cites", authority=SYSTEM)
        ).success
        direct = await fs.traverse("outbound", "/public", edge_types=("fs",), depth=None, authority=ALICE)
        print(f"in process, fs only from /public: success={direct.success} nodes={len(direct.nodes)} {kinds(direct)}")
        wired = await wire(fs, "traverse", {"method": "outbound", "path": "/public", "edge_types": ["fs"]}, ALICE)
        print(f"over the wire, fs only from /public: success={wired.success} nodes={len(wired.nodes)} {kinds(wired)}")
        cites = await wire(fs, "traverse", {"method": "outbound", "path": "/public/index.md"}, ALICE)
        print(f"over the wire, authored edges inside /public: success={cites.success} nodes={len(cites.nodes)} {kinds(cites)}")
    finally:
        await fs.close()


asyncio.run(main())
