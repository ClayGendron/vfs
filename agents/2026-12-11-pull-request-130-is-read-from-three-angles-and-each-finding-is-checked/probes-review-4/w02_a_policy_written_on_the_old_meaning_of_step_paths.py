"""W2: a policy that reads `step.paths` as every path the step reaches, its meaning at c27fc2c7, on the tree as it is now.

`Step.paths` is now the caller's own batch or scope argument, and `Step.reach` the old tuple. The policy below
denies any step whose `step.paths` holds a path under /contracts. BROKEN marks a call the policy denied at c27fc2c7
(`step.paths` was the reach) that now lands with no policy refusal; RAISES marks a call where the policy now raises
(fail closed, a traceback in the log). The reach-based twin of each line shows what `step.reach` still catches.
Run from the worktree: uv run --no-sync python <this file>
"""
import asyncio
import logging

from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy
from vfs.authority import Authority, Principal

logging.disable(logging.CRITICAL)
SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
raised: list[str] = []


async def on_old_meaning(step: Step) -> Decision:
    try:
        hit = any(str(p).startswith("/contracts") for p in step.paths)
    except (AttributeError, TypeError) as exc:
        raised.append(type(exc).__name__)
        raise
    return Decision.deny("frozen") if hit else Decision.allow()


async def on_reach(step: Step) -> Decision:
    return Decision.deny("frozen") if any(str(p).startswith("/contracts") for p in step.reach) else Decision.allow()


async def seeded(check):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[policy(check)])
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    for folder in ("/contracts", "/other"):
        await fs.mkdir(folder, authority=SYSTEM)
    for path in ("/contracts/a.md", "/contracts/old.md", "/other/b.md"):
        await fs.write(path=path, content="x " + path, authority=SYSTEM)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    await fs.delete("/contracts/old.md", authority=SYSTEM)
    return fs


TRASH = "/.vfs/trash/contracts/old.md"
CALLS = [
    ("read paths=[trash address of /contracts/old.md]", lambda fs: fs.read(paths=[TRASH], authority=ALICE)),
    ("stat paths=[trash address]", lambda fs: fs.stat(paths=[TRASH], authority=ALICE)),
    ("versions paths=[trash address]", lambda fs: fs.versions(paths=[TRASH], authority=ALICE)),
    ("restore paths=[trash address] (a mutation)", lambda fs: fs.restore(paths=[TRASH], authority=ALICE)),
    ("read paths=['/contracts/a.md']", lambda fs: fs.read(paths=["/contracts/a.md"], authority=ALICE)),
    ("read '/contracts/a.md' (single form)", lambda fs: fs.read("/contracts/a.md", authority=ALICE)),
    ("copy /other/b.md -> /contracts/c.md", lambda fs: fs.copy("/other/b.md", "/contracts/c.md", authority=ALICE)),
    ("read '/other/b.md' (single form, outside the folder)", lambda fs: fs.read("/other/b.md", authority=ALICE)),
]


def denied(result) -> bool:
    return any(str(e.kind).startswith("vfs.permission_denied.policy") for e in result.errors)


async def main() -> None:
    broken = 0
    for tag, call in CALLS:
        raised.clear()
        fs = await seeded(on_old_meaning)
        old = await call(fs)
        await fs.close()
        fs = await seeded(on_reach)
        new = await call(fs)
        await fs.close()
        if raised:
            label = "RAISES"
        elif denied(new) and not denied(old):
            label, broken = "BROKEN", broken + 1
        else:
            label = "HOLDS "
        print(f"{label}: {tag}: step.paths policy -> success={old.success} policy_refused={denied(old)} raised={raised[:1]};"
              f" step.reach policy -> policy_refused={denied(new)}")
    print(f"total: {broken} broken (a call the old meaning caught that now lands)")


asyncio.run(main())
