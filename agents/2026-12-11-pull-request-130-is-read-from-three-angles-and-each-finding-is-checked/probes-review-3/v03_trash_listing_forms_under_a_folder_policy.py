"""G1 and H1: every way a named caller can name the trash of a mount, under a policy that closes one folder.

A policy denies any step that touches `/contracts` (and `/work/contracts` on a second mount). A file under each closed
folder is deleted, so its name and body sit in the trash. Each call below names the trash in another form: trailing
slash, `.` and `..`, doubled slashes, the metadata root `/.vfs` above the trash, glob patterns that reach the trash
from above, batches mixing live and trash paths, the shell line. HOLDS when the call either is refused by the policy
or shows neither the deleted file's name nor its body. A second block checks calls a policy closing one folder should
still allow: a `stat` of the trash root and of the metadata root, and a listing of an open folder's trash.

Run from the pull request worktree: uv run --no-sync python <this file>
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Decision, InMemoryStorage, Step, policy
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
POLICY = "vfs.permission_denied.policy"
SECRET = "old.md"
bad = 0


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail[:220]}")


def closing(*folders: str):
    @policy
    async def guard(step: Step) -> Decision:
        hit = [f for f in folders if step.touches(f)]
        return Decision.deny(f"closed {hit}") if hit else Decision.allow()

    return guard


async def seeded():
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[closing("/contracts", "/work/contracts")])
    await fs.add_mount(InMemoryStorage(), "/work", authority=SYSTEM)
    for root in ("", "/work"):
        await fs.set_posture(root or "/", "read_write", authority=SYSTEM)
        for folder in ("/contracts", "/open"):
            assert (await fs.mkdir(root + folder, authority=SYSTEM)).success
        for path in ("/contracts/old.md", "/open/free.md"):
            assert (await fs.write(path=root + path, content="SECRET " + path, authority=SYSTEM)).success
            assert (await fs.delete(root + path, authority=SYSTEM)).success
    return fs


def leaked(result) -> bool:
    text = repr([getattr(r, "path", r) for r in result.rows]) + repr([getattr(r, "content", "") for r in result.rows])
    return "contracts/old.md" in text or "SECRET /contracts" in text or "SECRET /work/contracts" in text


async def judged(tag: str, coro) -> None:
    result = await coro
    kinds = [str(e.kind) for e in result.errors]
    ok = POLICY in kinds or not leaked(result)
    report(tag, ok, f"success={result.success} kinds={sorted(set(kinds))} rows={[str(getattr(r, 'path', r)) for r in result.rows][:6]}")


async def main() -> None:
    fs = await seeded()
    for root in ("", "/work"):
        t = f"{root}/.vfs/trash"
        for form in (t, t + "/", "/" + t, t + "/.", t + "/open/..", f"{root}/.vfs/./trash", f"{root}/.vfs"):
            await judged(f"ls {form}", fs.ls(form, authority=ALICE))
            await judged(f"tree {form}", fs.tree(form, authority=ALICE))
            await judged(f"glob ** in {form}", fs.glob("**/*.md", paths=[form], authority=ALICE))
            await judged(f"grep SECRET in {form}", fs.grep("SECRET", paths=[form], authority=ALICE))
        for pattern in (f"{root}/.vfs/**/*.md", f"{root}/.vfs/*/contracts/*.md", f"{root}/.vfs/trash/*/old.md", f"{root}/*/trash/**"):
            await judged(f"glob pattern {pattern}", fs.glob(pattern, authority=ALICE))
        await judged(f"ls batch [{root}/open, {t}]", fs.ls(paths=[f"{root}/open", t], authority=ALICE))
        await judged(f"glob batch [{root}/open, {t}]", fs.glob("**/*.md", paths=[f"{root}/open", t], authority=ALICE))
        await judged(f"read batch [{t}/open/free.md, {t}/contracts/old.md]", fs.read(paths=[f"{t}/open/free.md", f"{t}/contracts/old.md"], authority=ALICE))
        await judged(f"search SECRET in {t}", fs.search("SECRET", paths=[t], authority=ALICE))
    for line in ("ls /.vfs/trash", "ls -R /.vfs/trash", "find /.vfs", "find /.vfs/trash/", "cd /.vfs/trash && ls", "cd /.vfs && find .",
                 "ls /work/.vfs/trash/", "find /work/.vfs", "cat /.vfs/trash/contracts/old.md", "grep -r SECRET /.vfs", "tree /.vfs"):
        run = await fs.cli(line, authority=ALICE)
        text = repr(run)
        shown = any(s in text for s in ("contracts/old.md", "old.md", "SECRET /contracts", "SECRET /work/contracts"))
        report(f"cli {line!r}", POLICY in text or not shown, text[:200])
    # What a policy closing one folder should still allow.
    for root in ("", "/work"):
        for path in (f"{root}/.vfs/trash", f"{root}/.vfs/trash/open/free.md"):
            result = await fs.stat(path, authority=ALICE)
            report(f"allowed: stat {path}", result.success, f"kinds={[str(e.kind) for e in result.errors]}")
        result = await fs.ls(f"{root}/.vfs/trash/open", authority=ALICE)
        report(f"allowed: ls {root}/.vfs/trash/open (not refused by the policy)", POLICY not in [str(e.kind) for e in result.errors], f"kinds={[str(e.kind) for e in result.errors]} rows={[str(r.path) for r in result.rows]}")
    await fs.close()
    print(f"total: {bad} broken")


asyncio.run(main())
