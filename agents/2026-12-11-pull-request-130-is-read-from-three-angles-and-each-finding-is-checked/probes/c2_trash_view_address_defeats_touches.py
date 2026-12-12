"""C2: a policy that guards a folder with `step.touches("/contracts")` is passed by the trash-view address of the same rows.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio
from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
seen: list[tuple] = []


@policy
async def frozen(step: Step) -> Decision:
    hit = step.touches("/contracts")
    seen.append((step.verb, [str(p) for p in step.paths], step.subtree, hit))
    return Decision.deny("Contracts are frozen until Friday.") if hit else Decision.allow()


def line(tag: str, r) -> str:
    return f"{tag}: success={r.success} errors={[str(e.kind) for e in r.errors]}"


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[frozen])
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    await fs.mkdir("/contracts", authority=SYSTEM)
    await fs.write(path="/contracts/acme.md", content="LIVE TERMS", authority=SYSTEM)
    await fs.write(path="/contracts/old.md", content="OLD TERMS", authority=SYSTEM)
    await fs.delete("/contracts/old.md", authority=SYSTEM)

    live = await fs.read("/contracts/acme.md", authority=ALICE)
    print(line("read    /contracts/acme.md           ", live))
    plain = await fs.restore("/contracts/old.md", authority=ALICE)
    print(line("restore /contracts/old.md            ", plain))
    aliased_read = await fs.read("/.vfs/trash/contracts/old.md", authority=ALICE)
    print(line("read    /.vfs/trash/contracts/old.md ", aliased_read), "content=", [r.content for r in aliased_read.rows])
    aliased_stat = await fs.stat("/.vfs/trash/contracts/old.md", authority=ALICE)
    print(line("stat    /.vfs/trash/contracts/old.md ", aliased_stat))
    aliased_tree = await fs.tree("/.vfs/trash/contracts", authority=ALICE, columns=frozenset({"content"}))
    print(line("tree    /.vfs/trash/contracts        ", aliased_tree), "content=", [r.content for r in aliased_tree.rows])
    aliased = await fs.restore("/.vfs/trash/contracts/old.md", authority=ALICE)
    print(line("restore /.vfs/trash/contracts/old.md ", aliased))
    now = await fs.tree("/contracts", authority=SYSTEM)
    listing = sorted(r.path for r in now.rows)
    print("live rows under /contracts after the aliased restore:", listing)
    for step in seen:
        if "/.vfs/trash" in str(step[1]):
            print("  step shown to the policy:", step)
    await fs.close()
    wrote = aliased.success and "/contracts/old.md" in listing
    disclosed = aliased_read.success and [r.content for r in aliased_read.rows] == ["OLD TERMS"]
    if not live.success and not plain.success and wrote and disclosed:
        print("C2 REPRODUCED: the policy refuses the plain read and restore, and the trash-view address reads the deleted body and restores the file into /contracts")
    else:
        print("C2 not reproduced")


asyncio.run(main())
