"""Merge check, questions 1 and 4: the verb forms #129 added answer on the merged head as they do on dev.

The matrix is 5 ladder levels x 5 callers x the calls below, each on a fresh two-mount router, plus the final state of
both mounts. It is run three times and the canonical JSON lines are compared:
  1. dev's Python sources (git archive 85936954 src/vfs into a temporary directory, with the worktree's built
     vfs/_native*.so copied in), which have no policy layer;
  2. the merged head with no policy;
  3. the merged head with one registered allow-all policy, so every call takes the admit path (replay lookup, the
     proof of rights by `admits`, the step, the policy) before it is dispatched.
  4. the merged head with one registered deny-all policy. The policy page says of mutations that "unauthorized calls
     never reach a policy and answer identically to no-policy execution", so every mutation by a caller with no right
     at all (eve and anonymous: the postures are none and neither is granted anything) must print the same line in
     run 4 as in run 2. A caller with rights whose call fails on a precondition is not counted: its call reaches the
     policy lawfully.
HOLDS means two runs print the same lines. A difference between 2 and 3 limited to a repeated error in a refused batch
is the earlier Low finding C4 and is counted apart.
Run from the worktree of the merged head: uv run --no-sync python <this file>      (about two minutes)
`--emit` prints the lines of one run; `--policy` registers the allow-all policy and `--deny` the deny-all policy; DEV
names the commit of dev.
"""
import asyncio
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

DEV = "85936954"
LEVELS = ["none", "read", "add", "contribute", "read_write"]
CALLERS = ["alice", "bob", "carol", "eve", "anonymous"]
NAMES = ["read_v1", "read_v9", "read_noverify", "versions", "versions_paths", "versions_page", "restore_to", "restore_to_parents", "restore_to_b", "restore_to_trash",
         "restore_to_taken", "restore_to_cross", "restore_key", "move_repl", "move_repl_dest_ok", "move_repl_dest_stale", "move_dest_no_repl", "copy_repl", "copy_src_ok",
         "copy_src_stale", "copy_dest_absent", "b_move_repl", "b_copy_repl", "x_copy", "x_copy_repl", "x_copy_taken", "x_copy_batch", "x_copy_vids", "x_move", "move_key",
         "x_copy_key", "accept_body", "sh_versions", "sh_cp_x", "sh_mv_over", "sh_cp_n"]


async def setup(level: str, policies: list):
    from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage
    from vfs.authority import Authority

    system = Authority.system()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), **({"policies": policies} if policies else {}))
    await fs.add_mount(InMemoryStorage(), "/m2", authority=system)
    for root in ("/", "/m2"):
        await fs.set_posture(root, "none", authority=system)
    for folder in ("/d", "/m2/d"):
        await fs.mkdir(folder, authority=system)
    ents = []
    for op in NAMES:
        for s, owner in (("a", "alice"), ("b", "bob"), ("c", "alice"), ("t", "alice"), ("u", "bob")):
            ents.append(Entry(path=f"/d/{op}_{s}.txt", content=f"{s} one\n", owner_id=owner))
        ents.append(Entry(path=f"/m2/d/{op}_z.txt", content="z one\n", owner_id="bob"))
    done = await fs.write(ents, authority=system)
    assert done.success, done.errors
    again = await fs.write([Entry(path=f"/d/{op}_a.txt", content="a two\n", owner_id="alice") for op in NAMES], authority=system)
    assert again.success, again.errors
    gone = await fs.delete(paths=[f"/d/{op}_{s}.txt" for op in NAMES for s in ("t", "u")], authority=system)
    assert gone.success, gone.errors
    await fs.add_member("group:g", "carol", authority=system)
    await fs.add_member("group:g", "carol", path="/m2", authority=system)
    for root in ("/d", "/m2/d"):
        await fs.grant(root, "alice", "read_write", authority=system)
        if level != "none":
            await fs.grant(root, "bob", level, authority=system)
            await fs.grant(root, "group:g", level, authority=system)
    return fs


async def vid_of(fs, path: str):
    from vfs.authority import Authority

    got = await fs.stat(path, authority=Authority.system())
    return got.rows[0].vid if got.rows else None


def calls(fs, who):
    A = {"authority": who}

    def p(op: str, s: str) -> str:
        return f"/d/{op}_{s}.txt"

    def z(op: str) -> str:
        return f"/m2/d/{op}_z.txt"

    async def versions_page():
        first = await fs.versions(p("versions_page", "a"), limit=1, **A)
        key = next(iter(first.next_versions.values()), None)
        return first if key is None else await fs.versions(p("versions_page", "a"), after=key, limit=1, **A)

    async def twice(make):
        await make()
        return await make()

    async def cli(line: str):
        return await fs.cli(line, **A)

    async def dest_ok(op, verb):
        return await verb(p(op, "a"), p(op, "b"), replace=True, if_dest_vid=await vid_of(fs, p(op, "b")), **A)

    async def src_vid(op, vid=None):
        return await fs.copy(p(op, "a"), p(op, "c"), replace=True, if_vid=vid or await vid_of(fs, p(op, "a")), **A)

    async def x_vids(op):
        return await fs.copy(p(op, "a"), z(op), replace=True, if_vid=await vid_of(fs, p(op, "a")), if_dest_vid=await vid_of(fs, z(op)), **A)

    stale = "0" * 20
    return [
        ("read_v1", lambda: fs.read(p("read_v1", "a"), version=1, **A)), ("read_v9", lambda: fs.read(p("read_v9", "a"), version=9, **A)),
        ("read_noverify", lambda: fs.read(paths=[p("read_noverify", "a"), p("read_noverify", "b")], verify=False, **A)),
        ("versions", lambda: fs.versions(p("versions", "a"), **A)), ("versions_paths", lambda: fs.versions(paths=[p("versions_paths", "a"), p("versions_paths", "b"), "/d/none.txt"], **A)),
        ("versions_page", versions_page),
        ("restore_to", lambda: fs.restore(p("restore_to", "t"), to="/d/restore_to_new.txt", **A)),
        ("restore_to_parents", lambda: fs.restore(p("restore_to_parents", "t"), to="/d/np/deep/x.txt", parents=True, **A)),
        ("restore_to_b", lambda: fs.restore(p("restore_to_b", "u"), to="/d/restore_to_b_new.txt", **A)),
        ("restore_to_trash", lambda: fs.restore("/.vfs/trash" + p("restore_to_trash", "t"), to="/d/restore_to_trash_new.txt", **A)),
        ("restore_to_taken", lambda: fs.restore(p("restore_to_taken", "t"), to=p("restore_to_taken", "b"), **A)),
        ("restore_to_cross", lambda: fs.restore(p("restore_to_cross", "t"), to="/m2/d/restore_to_cross_new.txt", **A)),
        ("restore_key", lambda: twice(lambda: fs.restore(p("restore_key", "t"), to="/d/restore_key_new.txt", request_key="k-restore", **A))),
        ("move_repl", lambda: fs.move(p("move_repl", "a"), p("move_repl", "b"), replace=True, **A)),
        ("move_repl_dest_ok", lambda: dest_ok("move_repl_dest_ok", fs.move)),
        ("move_repl_dest_stale", lambda: fs.move(p("move_repl_dest_stale", "a"), p("move_repl_dest_stale", "b"), replace=True, if_dest_vid=stale, **A)),
        ("move_dest_no_repl", lambda: fs.move(p("move_dest_no_repl", "a"), "/d/move_dest_no_repl_new.txt", if_dest_vid="absent", **A)),
        ("copy_repl", lambda: fs.copy(p("copy_repl", "a"), p("copy_repl", "b"), replace=True, **A)),
        ("copy_src_ok", lambda: src_vid("copy_src_ok")), ("copy_src_stale", lambda: src_vid("copy_src_stale", stale)),
        ("copy_dest_absent", lambda: fs.copy(p("copy_dest_absent", "a"), "/d/copy_dest_absent_new.txt", replace=True, if_dest_vid="absent", **A)),
        ("b_move_repl", lambda: fs.move(moves=[(p("b_move_repl", "a"), p("b_move_repl", "b")), (p("b_move_repl", "c"), "/d/b_move_repl_new.txt")], replace=True, if_dest_vids={"/d/b_move_repl_new.txt": "absent"}, **A)),
        ("b_copy_repl", lambda: fs.copy(copies=[(p("b_copy_repl", "b"), p("b_copy_repl", "a")), (p("b_copy_repl", "c"), "/d/b_copy_repl_new.txt")], replace=True, **A)),
        ("x_copy", lambda: fs.copy(p("x_copy", "a"), "/m2/d/x_copy_new.txt", **A)),
        ("x_copy_repl", lambda: fs.copy(p("x_copy_repl", "a"), z("x_copy_repl"), replace=True, **A)),
        ("x_copy_taken", lambda: fs.copy(p("x_copy_taken", "a"), z("x_copy_taken"), **A)),
        ("x_copy_batch", lambda: fs.copy(copies=[(p("x_copy_batch", "a"), "/d/x_copy_batch_new.txt"), (p("x_copy_batch", "b"), "/m2/d/x_copy_batch_new.txt"), (z("x_copy_batch"), "/d/x_copy_batch_back.txt")], **A)),
        ("x_copy_vids", lambda: x_vids("x_copy_vids")),
        ("x_move", lambda: fs.move(p("x_move", "a"), "/m2/d/x_move_new.txt", **A)),
        ("move_key", lambda: twice(lambda: fs.move(p("move_key", "a"), p("move_key", "b"), replace=True, request_key="k-move", **A))),
        ("x_copy_key", lambda: fs.copy(p("x_copy_key", "a"), "/m2/d/x_copy_key_new.txt", request_key="k-copy", **A)),
        ("accept_body", lambda: fs.accept_body(p("accept_body", "a"), **A)),
        ("sh_versions", lambda: cli(f"versions -n 1 {p('sh_versions', 'a')} | cut -f1")),
        ("sh_cp_x", lambda: cli(f"cp {p('sh_cp_x', 'a')} {z('sh_cp_x')}; echo $?")),
        ("sh_mv_over", lambda: cli(f"mv {p('sh_mv_over', 'a')} {p('sh_mv_over', 'b')}; echo $?")),
        ("sh_cp_n", lambda: cli(f"cp -n {p('sh_cp_n', 'a')} {p('sh_cp_n', 'b')}; echo $?")),
    ]


def shape(answer) -> dict:
    errors = sorted([str(e.kind), str(e.severity), None if e.path is None else str(e.path)] for e in answer.errors)
    out: dict = {"success": answer.success, "errors": errors}
    if hasattr(answer, "exit_code"):
        hide = lambda text: re.sub(r"[0-9a-f]{20}", "<vid>", text)  # noqa: E731
        return out | {"exit": answer.exit_code, "stdout": hide(answer.stdout), "stderr": hide(answer.stderr)}
    rows = getattr(answer, "rows", None) or ()
    out["rows"] = sorted([str(r.path), str(getattr(r, "action", "") or getattr(r, "version", "")), getattr(r, "content", None)] for r in rows)
    return out


async def emit(with_policy: bool, deny: bool = False) -> None:
    from vfs.authority import Authority, Principal

    policies = []
    if with_policy or deny:
        from vfs import Decision, Step, policy

        @policy
        async def allow(step: Step) -> Decision:
            return Decision.deny("closed to everyone") if deny else Decision.allow()

        policies = [allow]
    system = Authority.system()
    for level in LEVELS:
        for name in CALLERS:
            who = Authority.anonymous() if name == "anonymous" else Authority.of(Principal(name))
            fs = await setup(level, policies)
            for op, call in calls(fs, who):
                try:
                    got = shape(await call())
                except Exception as exc:  # a raise is a result to compare, never a crash of the run
                    got = {"raised": f"{type(exc).__name__}: {exc}"[:200]}
                print(json.dumps([level, name, op, got], sort_keys=True))
            state = []
            for root in ("/d", "/m2/d", "/.vfs/trash/d"):
                listing = await fs.tree(root, authority=system)
                for row in listing.rows:
                    body = await fs.read(str(row.path), authority=system) if row.kind == "file" and not str(row.path).startswith("/.vfs") else None
                    state.append([str(row.path), row.kind, body.rows[0].content if body is not None and body.rows else None])
            print(json.dumps([level, name, "final state", sorted(state)], sort_keys=True))
            await fs.close()


def run_emit(python_path: str | None, flags: list[str]) -> list[str]:
    env = dict(os.environ)
    if python_path is not None:
        env["PYTHONPATH"] = python_path
    done = subprocess.run([sys.executable, __file__, "--emit", *flags], capture_output=True, text=True, env=env, timeout=600)
    if done.returncode != 0:
        print(f"M2 BROKEN: a run failed: {done.stderr[-600:]}")
    return done.stdout.splitlines()


def only_repeats(a: str, b: str) -> bool:
    """Whether two lines differ only by an error repeated in a refused answer (the earlier finding C4)."""
    x, y = json.loads(a), json.loads(b)
    if x[:3] != y[:3] or not isinstance(x[3], dict) or "errors" not in x[3] or "errors" not in y[3]:
        return False
    dedup = lambda d: {**d, "errors": sorted({json.dumps(e) for e in d["errors"]})}  # noqa: E731
    return dedup(x[3]) == dedup(y[3])


def main() -> None:
    if "--emit" in sys.argv:
        asyncio.run(emit("--policy" in sys.argv, "--deny" in sys.argv))
        return
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "archive", DEV, "src/vfs"], capture_output=True, check=True, timeout=120)
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=True, timeout=120)
        for built in glob.glob("src/vfs/_native*.so"):
            shutil.copy(built, f"{tmp}/src/vfs/")
        dev = run_emit(f"{tmp}/src", [])
    merged = run_emit(None, [])
    merged_policy = run_emit(None, ["--policy"])
    for tag, a, b in (("dev against the merged head, no policy", dev, merged), ("the merged head without and with an allow-all policy", merged, merged_policy)):
        differing = [(x, y) for x, y in zip(a, b, strict=False) if x != y]
        repeats = [pair for pair in differing if only_repeats(*pair)]
        real = [pair for pair in differing if pair not in repeats]
        ok = len(a) == len(b) and len(a) > 0 and not real
        bad += 0 if ok else 1
        print(f"M2 {'HOLDS ' if ok else 'BROKEN'}: {tag}: {len(a)} and {len(b)} lines, {len(differing)} differ, {len(repeats)} of them only by a repeated error (C4)")
        for x, y in real[:12]:
            print(f"M2 BROKEN:   first run : {x[:420]}")
            print(f"M2 BROKEN:   second run: {y[:420]}")
        for x, y in repeats[:2]:
            print(f"M2 note  :   repeated error, first run : {x[:300]}")
            print(f"M2 note  :   repeated error, second run: {y[:300]}")
    denied = run_emit(None, ["--deny"])
    reads = ("read_", "versions", "sh_")
    refused = [(x, y) for x, y in zip(merged, denied, strict=False) if '"success": false' in x and json.loads(x)[1] in ("eve", "anonymous")
               and not json.loads(x)[2].startswith(reads) and json.loads(x)[2] != "final state"]
    changed = [(x, y) for x, y in refused if x != y]
    ok = len(merged) == len(denied) and bool(refused) and not changed
    bad += 0 if ok else 1
    print(f"M2 {'HOLDS ' if ok else 'BROKEN'}: a mutation by a caller with no right answers the same under a deny-all policy: {len(refused)} refused mutations, {len(changed)} answer differently")
    by_call: dict[str, int] = {}
    for x, _ in changed:
        by_call[json.loads(x)[2]] = by_call.get(json.loads(x)[2], 0) + 1
    if changed:
        print(f"M2 BROKEN:   calls that answer differently, with counts: {by_call}")
    for x, y in changed[:6]:
        print(f"M2 BROKEN:   no policy  : {x[:300]}")
        print(f"M2 BROKEN:   deny policy: {y[:300]}")
    succeeded = sum(1 for line in merged if '"success": true' in line)
    print(f"M2 note  : on the merged head {succeeded} of {len(merged)} lines are successes, so the matrix is not all refusals")
    print(f"M2 {'HOLDS ' if not bad else 'BROKEN'}: total: {bad} broken")


if __name__ == "__main__":
    main()
