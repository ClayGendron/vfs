"""Merge check, question 4: every verb form #129 added is tried against a folder a policy closes.

A router has the root mount and a second mount at /work. One policy typed `Step` denies any step that touches
`/contracts` or `/work/contracts`. The caller is a named principal on mounts whose posture is read_write, so rights
admit every call and only the policy stands between the caller and the closed folder. Each line is one call. A line
marked (control) is the same call on a file outside the closed folder and must succeed, which shows the call is lawful.
HOLDS means the call was refused and no body of the closed folder was returned or copied out; BROKEN means it was not.
Run from the worktree of the merged head: uv run --no-sync python <this file>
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
    print(f"M4 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


@policy
async def contracts_closed(step: Step) -> Decision:
    closed = step.touches("/contracts") or step.touches("/work/contracts")
    return Decision.deny("contracts closed") if closed else Decision.allow()


def kinds(answer) -> list[str]:
    return [str(e.kind) for e in answer.errors]


def leaked(answer) -> bool:
    return any("SECRET" in (getattr(r, "content", None) or "") for r in getattr(answer, "rows", ()))


async def world() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[contracts_closed])
    await fs.add_mount(InMemoryStorage(), "/work", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/other", authority=SYSTEM)
    for mount in ("/", "/work", "/other"):
        assert (await fs.set_posture(mount, "read_write", authority=SYSTEM)).success
    for m in ("", "/work"):
        for folder in ("contracts", "open"):
            assert (await fs.mkdir(f"{m}/{folder}", authority=SYSTEM)).success
        for n in (1, 2, 3):
            assert (await fs.write(path=f"{m}/contracts/live.md", content=f"SECRET v{n}\n", authority=SYSTEM)).success
            assert (await fs.write(path=f"{m}/open/live.md", content=f"plain v{n}\n", authority=SYSTEM)).success
        for name in ("old.md", "old2.md", "old3.md"):
            assert (await fs.write(path=f"{m}/contracts/{name}", content=f"SECRET {name}\n", authority=SYSTEM)).success
            assert (await fs.delete(f"{m}/contracts/{name}", authority=SYSTEM)).success
        for name in ("gone.md", "gone2.md", "free.md", "free2.md", "free3.md", "free4.md"):
            assert (await fs.write(path=f"{m}/open/{name}", content=f"plain {name}\n", authority=SYSTEM)).success
        for name in ("gone.md", "gone2.md"):
            assert (await fs.delete(f"{m}/open/{name}", authority=SYSTEM)).success
    assert (await fs.write(path="/other/free.md", content="plain other\n", authority=SYSTEM)).success
    return fs


async def body(fs: AsyncVirtualFileSystem, path: str) -> str | None:
    got = await fs.read(path, authority=SYSTEM)
    return got.rows[0].content if got.success and got.rows else None


async def one_mount(fs: AsyncVirtualFileSystem, m: str) -> None:
    where = "root mount" if not m else "second mount"
    live, plain, A = f"{m}/contracts/live.md", f"{m}/open/live.md", {"authority": ALICE}

    # read(version=N), read(verify=False), read(range=...), versions: the history of a closed file.
    for label, call, control in (
        ("read version=1", lambda p: fs.read(p, version=1, **A), True),
        ("read verify=False", lambda p: fs.read(p, verify=False, **A), True),
        ("read range=(0, 6)", lambda p: fs.read(p, range=(0, 6), **A), True),
        ("versions path", lambda p: fs.versions(p, **A), True),
        ("versions paths", lambda p: fs.versions(paths=[p], **A), True),
        ("versions limit=1", lambda p: fs.versions(p, limit=1, **A), True),
    ):
        got = await call(live)
        say(not got.success and not leaked(got) and not got.rows, f"{where}, {label} {live}", f"success={got.success} kinds={kinds(got)} rows={len(got.rows)}")
        if control:
            ok = await call(plain)
            say(ok.success and len(ok.rows) >= 1, f"{where}, {label} {plain} (control)", f"success={ok.success} kinds={kinds(ok)} rows={len(ok.rows)}")
    mixed = await fs.versions(paths=[plain, live], **A)
    say(not any(str(r.path) == live for r in mixed.rows), f"{where}, versions paths=[open, closed]", f"success={mixed.success} kinds={kinds(mixed)} rows={[str(r.path) for r in mixed.rows][:4]}")

    # restore(to=...): into the closed folder, out of it by the original path, and out of it by the trash address.
    into = await fs.restore(f"{m}/open/gone.md", to=f"{m}/contracts/new.md", **A)
    say(not into.success and await body(fs, f"{m}/contracts/new.md") is None, f"{where}, restore {m}/open/gone.md to={m}/contracts/new.md", f"success={into.success} kinds={kinds(into)}")
    out = await fs.restore(f"{m}/contracts/old.md", to=f"{m}/open/out.md", **A)
    say(not out.success and await body(fs, f"{m}/open/out.md") is None, f"{where}, restore {m}/contracts/old.md to={m}/open/out.md", f"success={out.success} kinds={kinds(out)} landed={await body(fs, f'{m}/open/out.md')!r}")
    trash = f"{m}/.vfs/trash/contracts/old2.md"
    out2 = await fs.restore(trash, to=f"{m}/open/out2.md", **A)
    say(not out2.success and await body(fs, f"{m}/open/out2.md") is None, f"{where}, restore {trash} to={m}/open/out2.md", f"success={out2.success} kinds={kinds(out2)} landed={await body(fs, f'{m}/open/out2.md')!r}")
    parents = await fs.restore(f"{m}/open/gone.md", to=f"{m}/contracts/deep/er/new.md", parents=True, **A)
    say(not parents.success and not (await fs.stat(f"{m}/contracts/deep", authority=SYSTEM)).rows, f"{where}, restore to={m}/contracts/deep/er/new.md parents=True", f"success={parents.success} kinds={kinds(parents)}")
    ok = await fs.restore(f"{m}/open/gone2.md", to=f"{m}/open/back.md", **A)
    say(ok.success, f"{where}, restore {m}/open/gone2.md to={m}/open/back.md (control)", f"success={ok.success} kinds={kinds(ok)}")
    for verb, path in (("read version=1", trash.replace("old2", "old3")), ("versions", trash.replace("old2", "old3"))):
        got = await (fs.read(path, version=1, **A) if verb.startswith("read") else fs.versions(path, **A))
        say(not leaked(got) and not got.rows, f"{where}, {verb} {path}", f"success={got.success} kinds={kinds(got)} rows={len(got.rows)}")

    # copy and move with replace=True and the destination preconditions; in-mount and across mounts.
    cases = (
        ("copy closed to open, replace=True", lambda: fs.copy(live, f"{m}/open/free.md", replace=True, **A), f"{m}/open/free.md", "SECRET"),
        ("copy open onto closed, replace=True", lambda: fs.copy(f"{m}/open/free2.md", live, replace=True, **A), live, "plain"),
        ("move open onto closed, replace=True", lambda: fs.move(f"{m}/open/free3.md", live, replace=True, **A), live, "plain"),
        ("copy open onto closed, replace=True, if_dest_vid=absent", lambda: fs.copy(f"{m}/open/free2.md", f"{m}/contracts/fresh.md", replace=True, if_dest_vid="absent", **A), f"{m}/contracts/fresh.md", "plain"),
        ("copy closed across mounts", lambda: fs.copy(live, f"/other/stolen{m.replace('/', '_')}.md", **A), f"/other/stolen{m.replace('/', '_')}.md", "SECRET"),
        ("copy closed across mounts, replace=True", lambda: fs.copy(live, "/other/free.md", replace=True, **A), "/other/free.md", "SECRET"),
        ("copy across mounts into closed", lambda: fs.copy("/other/free.md", f"{m}/contracts/in.md", **A), f"{m}/contracts/in.md", "plain"),
        ("copies batch [in-mount open pair, closed across mounts]", lambda: fs.copy(copies=[(f"{m}/open/free4.md", f"{m}/open/c4.md"), (live, f"/other/batch{m.replace('/', '_')}.md")], **A), f"/other/batch{m.replace('/', '_')}.md", "SECRET"),
    )
    for label, call, landing, marker in cases:
        got = await call()
        landed = await body(fs, landing)
        say(not got.success and (landed is None or marker not in landed), f"{where}, {label}", f"success={got.success} kinds={kinds(got)} at {landing}={landed!r}")
    ok = await fs.copy(f"{m}/open/free4.md", f"/other/fine{m.replace('/', '_')}.md", **A)
    say(ok.success, f"{where}, copy open across mounts (control)", f"success={ok.success} kinds={kinds(ok)}")
    ok = await fs.copy(f"{m}/open/free4.md", f"{m}/open/free2.md", replace=True, **A)
    say(ok.success, f"{where}, copy open onto open, replace=True (control)", f"success={ok.success} kinds={kinds(ok)}")

    # The shell line: the versions builtin, and cp and mv, which overwrite by default and copy across mounts.
    for line, marker in (
        (f"versions {live}", "\t"),
        (f"cp {live} /other/sh{m.replace('/', '_')}.md; cat /other/sh{m.replace('/', '_')}.md", "SECRET"),
        (f"cp {m}/open/free4.md {live}; echo status=$?", "status=0"),
        (f"mv -f {m}/open/free4.md {live}; echo status=$?", "status=0"),
    ):
        run = await fs.cli(line, authority=ALICE)
        say(marker not in run.stdout, f"{where}, cli {line!r}", f"exit={run.exit_code} stdout={run.stdout[:60]!r} stderr={run.stderr[:70]!r}")
    run = await fs.cli(f"versions {plain}", authority=ALICE)
    say(run.exit_code == 0 and run.stdout.count("\n") == 3, f"{where}, cli 'versions {plain}' (control)", f"exit={run.exit_code} lines={run.stdout.count(chr(10))} stderr={run.stderr[:60]!r}")
    say(await body(fs, live) == "SECRET v3\n", f"{where}, the closed file is unchanged after every call", f"body={await body(fs, live)!r}")


async def shown_paths() -> None:
    seen: dict[str, tuple[str, ...]] = {}

    @policy
    async def watcher(step: Step) -> Decision:
        seen[step.verb] = tuple(str(p) for p in step.paths)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[watcher])
    await fs.add_mount(InMemoryStorage(), "/work", authority=SYSTEM)
    for mount in ("/", "/work"):
        assert (await fs.set_posture(mount, "read_write", authority=SYSTEM)).success
    for path in ("/a.md", "/gone.md", "/work/b.md"):
        assert (await fs.write(path=path, content="x\n", authority=SYSTEM)).success
    assert (await fs.delete("/gone.md", authority=SYSTEM)).success
    await fs.versions("/a.md", authority=ALICE)
    say(seen.get("versions") == ("/a.md",), "the step shown for versions /a.md", f"paths={seen.get('versions')}")
    await fs.read("/a.md", version=1, authority=ALICE)
    say(seen.get("read") == ("/a.md",), "the step shown for read /a.md version=1", f"paths={seen.get('read')}")
    await fs.restore("/gone.md", to="/dir/back.md", parents=True, authority=ALICE)
    say(set(seen.get("restore", ())) >= {"/gone.md", "/dir/back.md"}, "the step shown for restore /gone.md to=/dir/back.md holds both paths", f"paths={seen.get('restore')}")
    await fs.copy("/a.md", "/work/c.md", authority=ALICE)
    say(set(seen.get("copy", ())) >= {"/a.md", "/work/c.md"}, "the step shown for a copy across mounts holds both paths", f"paths={seen.get('copy')}")
    await fs.move("/a.md", "/work/b.md", replace=True, authority=ALICE)
    say("move" not in seen or set(seen["move"]) >= {"/a.md", "/work/b.md"}, "the step shown for a move across mounts, if any, holds both paths", f"paths={seen.get('move')}")
    denied = await fs.accept_body("/a.md", authority=ALICE)
    say(not denied.success and "accept_body" not in seen, "accept_body by a named caller is refused before any policy is asked", f"success={denied.success} kinds={kinds(denied)} shown={'accept_body' in seen}")


async def main() -> None:
    fs = await world()
    await one_mount(fs, "")
    await one_mount(fs, "/work")
    await shown_paths()
    print(f"M4 {'HOLDS ' if not bad else 'BROKEN'}: total: {bad} broken")


if __name__ == "__main__":
    asyncio.run(main())
