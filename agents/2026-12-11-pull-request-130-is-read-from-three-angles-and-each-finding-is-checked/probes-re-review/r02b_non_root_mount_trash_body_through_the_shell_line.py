"""F2 re-review, finding R1: on a mount that is not the root mount, a trash address returns the body of a file in a folder a policy closes.

A router has a second mount at /work and one policy typed `Step` that denies when `touches("/work/contracts")`.
The caller is a named principal with read_write on the mount. Each line is one call: the plain path is the control.
Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio

from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
bad = 0


def say(ok: bool, tag: str, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"F2 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


@policy
async def contracts_closed(step: Step) -> Decision:
    return Decision.deny("contracts closed") if step.touches("/work/contracts") else Decision.allow()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[contracts_closed])
    await fs.add_mount(InMemoryStorage(), "/work", authority=SYSTEM)
    assert (await fs.set_posture("/work", "read_write", authority=SYSTEM)).success
    assert (await fs.mkdir("/work/contracts", authority=SYSTEM)).success
    for name in ("old.md", "live.md"):
        assert (await fs.write(path=f"/work/contracts/{name}", content=f"SECRET {name}\n", authority=SYSTEM)).success
    assert (await fs.delete("/work/contracts/old.md", authority=SYSTEM)).success

    for line, control in (("cat /work/contracts/live.md", True), ("cat /work/.vfs/trash/contracts/old.md", False), ("head -c 6 /work/.vfs/trash/contracts/old.md", False)):
        run = await fs.cli(line, authority=ALICE)
        say("SECRET" not in run.stdout, f"cli {line!r}{' (plain path, control)' if control else ''}", f"exit={run.exit_code} stdout={run.stdout[:40]!r} stderr={run.stderr[:60]!r}")
    for verb, path, control in (("read", "/work/contracts/live.md", True), ("read", "/work/.vfs/trash/contracts/old.md", False), ("stat", "/work/.vfs/trash/contracts/old.md", False)):
        got = await getattr(fs, verb)(path, authority=ALICE)
        say(not got.success, f"{verb} {path}{' (plain path, control)' if control else ''}", f"success={got.success} kinds={[str(e.kind) for e in got.errors]} content={[getattr(r, 'content', None) for r in got.rows]}")
    step_paths: list[tuple[str, ...]] = []

    @policy
    async def watcher(step: Step) -> Decision:
        step_paths.append(tuple(str(p) for p in step.paths))
        return Decision.allow()

    seen = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[watcher])
    await seen.add_mount(InMemoryStorage(), "/work", authority=SYSTEM)
    assert (await seen.set_posture("/work", "read_write", authority=SYSTEM)).success
    assert (await seen.set_posture("/", "read_write", authority=SYSTEM)).success
    await seen.stat("/work/.vfs/trash/contracts/old.md", authority=ALICE)
    await seen.stat("/.vfs/trash/contracts/old.md", authority=ALICE)
    say("/work/contracts/old.md" in step_paths[0], "the step a policy is shown for /work/.vfs/trash/contracts/old.md holds the original path", f"paths={step_paths[0]}")
    say("/contracts/old.md" in step_paths[1], "the step a policy is shown for /.vfs/trash/contracts/old.md holds the original path (root mount, control)", f"paths={step_paths[1]}")
    restored = await fs.restore("/work/.vfs/trash/contracts/old.md", authority=ALICE)
    say(not restored.success, "restore /work/.vfs/trash/contracts/old.md", f"success={restored.success} kinds={[str(e.kind) for e in restored.errors]}")
    print(f"F2 {'HOLDS ' if not bad else 'BROKEN'}: total: {bad} broken")


if __name__ == "__main__":
    asyncio.run(main())
