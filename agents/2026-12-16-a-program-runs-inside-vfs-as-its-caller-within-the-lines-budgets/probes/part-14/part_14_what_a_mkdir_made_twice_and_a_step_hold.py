"""Whether a `mkdir` made a second time changes anything, and what a step a policy sees holds.

Asks: (A) a folder made, then made again by a run started again: does the second `mkdir`
change the store, with `parents` and `exist_ok`, and as the provider sends it (both false)?
(B) two writes to one path with other bodies, other guards and `append`: do the steps a policy
is handed differ beyond their paths, so that an answer can be bound to more than the path?

Run from /home/user/vfs:
    timeout 60 uv run --no-sync python \
      agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-14/part_14_what_a_mkdir_made_twice_and_a_step_hold.py
"""

from __future__ import annotations

import asyncio
import dataclasses

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, WriteStep, policy
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
seen: list[WriteStep] = []


@policy(name="records_writes")
async def records_writes(step: WriteStep) -> Decision:
    seen.append(step)
    return Decision.allow()


def fields_of(step: WriteStep) -> dict[str, object]:
    return {f.name: getattr(step, f.name) for f in dataclasses.fields(step) if f.name not in ("authority",)}


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[records_writes])
    await fs.add_mount(InMemoryStorage(), "/w", authority=SYSTEM)

    print("== A. a folder made twice")
    for label, kw in (("parents and exist_ok", {"parents": True, "exist_ok": True}), ("as the provider sends it", {})):
        base = "/w/out1" if kw else "/w/out2"
        first = await fs.mkdir(f"{base}/sub", **kw, authority=SYSTEM) if kw else await fs.mkdir(base, authority=SYSTEM)
        before = await fs.stat(path=base if not kw else f"{base}/sub", authority=SYSTEM)
        second = await fs.mkdir(f"{base}/sub", **kw, authority=SYSTEM) if kw else await fs.mkdir(base, authority=SYSTEM)
        after = await fs.stat(path=base if not kw else f"{base}/sub", authority=SYSTEM)
        b, a = before.rows[0], after.rows[0]
        same = (getattr(b, "vid", None), getattr(b, "modified_at", None)) == (getattr(a, "vid", None), getattr(a, "modified_at", None))
        kind = None if second.success else second.errors[0].kind
        print(f"{label}: first success {first.success} | second success {second.success} kind {kind} | folder's row unchanged: {same} (vid {getattr(a, "vid", None)}, modified {getattr(a, "modified_at", None)})")
    listing = await fs.ls(path="/w/out1", authority=SYSTEM)
    print("children of /w/out1 after both:", [r.path for r in listing.rows])

    print("== B. what a write's step holds beyond its path")
    seen.clear()
    await fs.write(path="/w/a.txt", content="old body", authority=SYSTEM)
    await fs.write(path="/w/a.txt", content="approved body", authority=ALICE)
    await fs.write(path="/w/a.txt", content="another body", authority=ALICE)
    await fs.write(path="/w/a.txt", content="another body", append=True, authority=ALICE)
    for i, step in enumerate(seen):
        f = fields_of(step)
        print(f"step {i}: reach {step.reach} | content {f.get('content')!r} | append {f.get('append')} | if_vid {f.get('if_vid')}")
    if len(seen) >= 2:
        print("same reach in steps 0 and 1:", seen[0].reach == seen[1].reach, "| same fields:", fields_of(seen[0]) == fields_of(seen[1]))
    print("public canonical form on a step:", hasattr(seen[0], "canonical") if seen else None)


asyncio.run(main())
