"""Whether the `legs` a door `search` would hand a program differ when files the caller cannot see hold the query.

Two file systems, identical for `ann` (read at /work/a.md and /work/b.md), one also holding 50 hidden files under
/work/secret that contain the query. Compares ann's `search` payload, as `to_payload` makes it, between the two.

Run from the repository root:

    timeout 120 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13-review/review_whether_a_searchs_legs_tell_a_caller_of_files_it_cannot_see.py

It compares payloads; it times nothing.
"""

import asyncio
import json

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


async def build(hidden):
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/a.md", content="the quarterly budget is set\n", parents=True, authority=SYSTEM)
    await fs.write(path="/work/b.md", content="a plan without the word\n", authority=SYSTEM)
    if hidden:
        batch = [Entry(path=f"/work/secret/s{i}.md", content="budget budget budget quarterly\n") for i in range(hidden)]
        assert (await fs.write(batch, parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for p in ("/work/a.md", "/work/b.md"):
        assert (await fs.grant(p, "ann", "read", authority=SYSTEM)).success
    return fs


def strip(payload):
    for row in payload.get("rows", []):
        for k in ("created_at", "updated_at", "vid", "content_hash"):
            row.pop(k, None)
    return payload


async def main():
    out = {}
    for hidden in (0, 50):
        fs = await build(hidden)
        res = await fs.search("quarterly budget", paths=["/work"], authority=ANN)
        p = strip(res.to_payload(include_bytes=False, max_errors=100))
        out[hidden] = p
        print(f"hidden={hidden}: success={res.success} rows={[r['path'] for r in p['rows']]} scores={[r.get('score') for r in p['rows']]}")
        print(f"  legs={json.dumps(p.get('legs'))[:900]}")
    print("legs equal:", out[0].get("legs") == out[50].get("legs"))
    print("rows equal:", out[0].get("rows") == out[50].get("rows"))


asyncio.run(main())
