"""F2 re-review: a folder policy must refuse the trash-view address of rows under the folder, on every step type, and must leave the bare trash root and the retention destroy alone.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import asyncio

from vfs import (
    AsyncVirtualFileSystem,
    Decision,
    DestroyStep,
    InMemoryStorage,
    Mutation,
    ReadStep,
    RestoreStep,
    StatStep,
    Step,
    policy,
)
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
POLICY = "vfs.permission_denied.policy"
bad = 0


def folder_policy(annotation, folder: str):
    async def guard(step) -> Decision:
        return Decision.deny(f"{folder} is frozen") if step.touches(folder) else Decision.allow()

    guard.__annotations__ = {"step": annotation, "return": Decision}
    guard.__name__ = f"guard_{getattr(annotation, '__name__', 'union')}"
    return policy(guard)


def kinds(result) -> list[str]:
    return [str(e.kind) for e in result.errors]


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"F2 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


async def seeded(policies, mount_at: str | None = None):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    root = ""
    if mount_at is not None:
        await fs.add_mount(InMemoryStorage(), mount_at, authority=SYSTEM)
        root = mount_at
    await fs.set_posture(root or "/", "read_write", authority=SYSTEM)
    for folder in ("/contracts", "/contracts/deep", "/contracts/deep/inner", "/other"):
        made = await fs.mkdir(root + folder, authority=SYSTEM)
        assert made.success, (folder, made.errors)
    for path in ("/contracts/old.md", "/contracts/deep/inner/x.md", "/contracts/live.md", "/other/free.md"):
        wrote = await fs.write(path=root + path, content="BODY " + path, authority=SYSTEM)
        assert wrote.success, (path, wrote.errors)
    for path in ("/contracts/old.md", "/contracts/deep", "/other/free.md"):
        gone = await fs.delete(root + path, authority=SYSTEM)
        assert gone.success, (path, gone.errors)
    return fs, root


async def expect_refused(tag: str, coro) -> None:
    result = await coro
    refused = (not result.success) and POLICY in kinds(result)
    report(tag, refused, f"success={result.success} errors={kinds(result)}")


async def expect_not_policy(tag: str, coro) -> None:
    result = await coro
    report(tag, POLICY not in kinds(result), f"success={result.success} errors={kinds(result)}")


async def main() -> None:
    # 1. Every step type the record names, on a single mount.
    for annotation, verb in (
        (ReadStep, "read"),
        (StatStep, "stat"),
        (RestoreStep, "restore"),
        (DestroyStep, "destroy"),
        (Mutation, "restore"),
        (Mutation, "destroy"),
        (Step, "read"),
        (Step, "stat"),
        (Step, "ls"),
        (Step, "tree"),
        (Step, "glob"),
        (Step, "grep"),
    ):
        fs, _ = await seeded([folder_policy(annotation, "/contracts")])
        name = getattr(annotation, "__name__", str(annotation))
        address = "/.vfs/trash/contracts/old.md"
        if verb in ("read", "stat", "restore", "destroy"):
            await expect_refused(f"{name} policy, {verb} {address}", getattr(fs, verb)(address, authority=ALICE))
        elif verb == "ls":
            await expect_refused(f"{name} policy, ls /.vfs/trash/contracts", fs.ls("/.vfs/trash/contracts", authority=ALICE))
        elif verb == "tree":
            await expect_refused(f"{name} policy, tree /.vfs/trash/contracts", fs.tree("/.vfs/trash/contracts", authority=ALICE))
        elif verb == "glob":
            await expect_refused(
                f"{name} policy, glob under /.vfs/trash/contracts",
                fs.glob("*.md", paths=["/.vfs/trash/contracts"], authority=ALICE),
            )
        elif verb == "grep":
            await expect_refused(
                f"{name} policy, grep under /.vfs/trash/contracts",
                fs.grep("BODY", paths=["/.vfs/trash/contracts"], authority=ALICE),
            )
        await fs.close()

    # 2. Batch forms and nested trashed folders.
    fs, _ = await seeded([folder_policy(Step, "/contracts")])
    await expect_refused(
        "Step policy, read(paths=[free, trashed contract])",
        fs.read(paths=["/.vfs/trash/other/free.md", "/.vfs/trash/contracts/old.md"], authority=ALICE),
    )
    await expect_refused(
        "Step policy, restore(paths=[...]) batch",
        fs.restore(paths=["/.vfs/trash/other/free.md", "/.vfs/trash/contracts/old.md"], authority=ALICE),
    )
    await expect_refused(
        "Step policy, read nested /.vfs/trash/contracts/deep/inner/x.md",
        fs.read("/.vfs/trash/contracts/deep/inner/x.md", authority=ALICE),
    )
    await expect_refused(
        "Step policy, restore nested folder /.vfs/trash/contracts/deep",
        fs.restore("/.vfs/trash/contracts/deep", authority=ALICE),
    )
    await expect_refused(
        "Step policy, non-canonical //.vfs/trash/./contracts/old.md",
        fs.read("//.vfs/trash/./contracts/old.md", authority=ALICE),
    )
    # 3. What the decision says must NOT be refused.
    await expect_not_policy("Step policy, ls /.vfs/trash (bare root)", fs.ls("/.vfs/trash", authority=ALICE))
    await expect_not_policy("Step policy, tree /.vfs/trash (bare root)", fs.tree("/.vfs/trash", authority=ALICE))
    await expect_not_policy("Step policy, read /.vfs/trash/other/free.md (other folder)", fs.read("/.vfs/trash/other/free.md", authority=ALICE))
    await expect_not_policy("Step policy, retention destroy() as alice", fs.destroy(authority=ALICE))
    await fs.close()

    # 4. A policy on a deeper folder, and a look-alike path that is not a trash address.
    fs, _ = await seeded([folder_policy(Step, "/contracts/deep/inner")])
    await expect_not_policy("inner-folder policy, read /.vfs/trash/contracts/old.md (sibling)", fs.read("/.vfs/trash/contracts/old.md", authority=ALICE))
    await expect_refused("inner-folder policy, restore /.vfs/trash/contracts/deep (ancestor, subtree)", fs.restore("/.vfs/trash/contracts/deep", authority=ALICE))
    await fs.close()

    # 5. A policy that guards the whole tree with touches("/") still sees the bare root.
    fs, _ = await seeded([folder_policy(Step, "/")])
    await expect_refused("root policy touches('/'), ls /.vfs/trash", fs.ls("/.vfs/trash", authority=ALICE))
    await fs.close()

    # 6. Two mounts: the same rule on a mount that is not at the root.
    for annotation, verb in ((ReadStep, "read"), (StatStep, "stat"), (RestoreStep, "restore"), (DestroyStep, "destroy"), (Mutation, "restore"), (Step, "read")):
        fs, root = await seeded([folder_policy(annotation, "/work/contracts")], mount_at="/work")
        name = getattr(annotation, "__name__", str(annotation))
        address = f"{root}/.vfs/trash/contracts/old.md"
        if verb in ("read", "stat"):
            await expect_refused(f"second mount, control: {name} policy, {verb} {root}/contracts/live.md (plain path)", getattr(fs, verb)(f"{root}/contracts/live.md", authority=ALICE))
        if verb == "restore":
            await expect_refused(f"second mount, control: {name} policy, restore {root}/contracts/old.md (plain path)", fs.restore(f"{root}/contracts/old.md", authority=ALICE))
        await expect_refused(f"second mount, {name} policy, {verb} {address}", getattr(fs, verb)(address, authority=ALICE))
        await fs.close()
    fs, root = await seeded([folder_policy(Step, "/work/contracts")], mount_at="/work")
    await expect_not_policy("second mount, ls /work/.vfs/trash (bare root)", fs.ls("/work/.vfs/trash", authority=ALICE))
    await fs.close()

    print(f"F2 SUMMARY: {bad} broken case(s)")


asyncio.run(main())
