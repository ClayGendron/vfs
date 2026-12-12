"""Held battery: the rights matrix, 6 ladder levels x 5 callers x 52 calls plus the final state, as canonical JSON lines.

Write the lines to a file and compare three runs:
  1. the pull request worktree:               uv run --no-sync python <this file> > pr.jsonl
  2. the same with an allow-all policy:        uv run --no-sync python <this file> --policy > pr_policy.jsonl
  3. dev's Python sources (git archive origin/dev src/vfs, with the worktree's built vfs/_native*.so copied in):
       PYTHONPATH=<dev copy>/src <worktree>/.venv/bin/python <this file> > dev.jsonl
Observed: 1 and 3 are identical (1,590 lines each); 1 and 2 differ in 17 lines, all b_copy and b_mkedge refusals whose
errors are duplicated (finding C4), with equal success flags and equal final state. A caller name may follow the flags.
"""
import asyncio, sys, json
from vfs import AsyncVirtualFileSystem, InMemoryStorage, Entry
from vfs.authority import Authority, Principal
try:
    from vfs import Edge
except Exception:
    from vfs.models import Edge
POLICIES = []
if "--policy" in sys.argv:
    sys.argv.remove("--policy")
    from vfs import Decision, Step, policy

    @policy
    async def ALLOW(step: Step) -> Decision:
        return Decision.allow()

    POLICIES = [ALLOW]
SYSTEM = Authority.system()
LEVELS = ["none", "list", "read", "add", "contribute", "read_write"]
OPS = ["read", "stat", "ls", "write_new", "write_over_a", "write_over_b", "append_a", "append_b", "if_absent", "parents", "edit_a", "edit_b", "delete_a", "delete_b", "delete_dir", "delete_dir_nc",
       "restore_a", "restore_b", "destroy", "mkdir", "mkdir_p", "chmod_a", "chmod_b", "move_a", "move_b", "move_dir", "move_onto", "copy_a", "copy_onto", "mkedge", "rmedge", "grant", "revoke", "grants",
       "set_posture", "add_member", "remove_member", "b_write", "b_delete", "b_edit", "b_move", "b_copy", "b_chmod", "b_restore", "b_mkedge", "write_vid_absent", "delete_trash_view", "write_dir_path", "tree", "glob", "grep", "traverse"]

async def setup(level):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), **({"policies": POLICIES} if POLICIES else {}))
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.mkdir("/d", authority=SYSTEM)
    ents = []
    for op in OPS:
        ents += [Entry(path=f"/d/{op}_a.txt", content="alpha one\n", owner_id="alice"), Entry(path=f"/d/{op}_b.txt", content="beta one\n", owner_id="bob"),
                 Entry(path=f"/d/{op}_t.txt", content="trash a\n", owner_id="alice"), Entry(path=f"/d/{op}_u.txt", content="trash b\n", owner_id="bob")]
    r = await fs.write(ents, authority=SYSTEM); assert r.success, r.errors
    for op in ("delete_dir", "delete_dir_nc", "move_dir"):
        await fs.mkdir(f"/d/{op}_dir", authority=SYSTEM)
        await fs.write([Entry(path=f"/d/{op}_dir/in_a.txt", content="x", owner_id="alice"), Entry(path=f"/d/{op}_dir/in_b.txt", content="x", owner_id="bob")], authority=SYSTEM)
    r = await fs.delete(paths=[f"/d/{op}_{s}.txt" for op in OPS for s in ("t", "u")], authority=SYSTEM); assert r.success, r.errors
    r = await fs.mkedge(source="/d/rmedge_a.txt", target="/d/rmedge_b.txt", edge_type="cites", authority=SYSTEM)
    await fs.add_member("group:g", "carol", authority=SYSTEM)
    await fs.grant("/d", "alice", "read_write", authority=SYSTEM)
    await fs.grant("/d/revoke_a.txt", "dave", "read", authority=SYSTEM)
    if level != "none":
        await fs.grant("/d", "bob", level, authority=SYSTEM)
        await fs.grant("/d", "group:g", level, authority=SYSTEM)
    return fs

def calls(fs, who):
    A = dict(authority=who); p = lambda op, s: f"/d/{op}_{s}.txt"
    return [
        ("read", lambda: fs.read(paths=[p("read", "a"), p("read", "b")], **A)), ("stat", lambda: fs.stat(paths=[p("stat", "a"), "/d"], **A)), ("ls", lambda: fs.ls("/d", limit=3, **A)),
        ("tree", lambda: fs.tree("/d", limit=3, **A)), ("glob", lambda: fs.glob("/d/glob_*", **A)), ("grep", lambda: fs.grep("alpha", paths=["/d/grep_a.txt"], **A)), ("traverse", lambda: fs.traverse("neighbors", "/d/rmedge_a.txt", **A)),
        ("write_new", lambda: fs.write(path="/d/write_new_n.txt", content="n", **A)), ("write_over_a", lambda: fs.write(path=p("write_over_a", "a"), content="over", **A)),
        ("write_over_b", lambda: fs.write(path=p("write_over_b", "b"), content="over", **A)), ("append_a", lambda: fs.write(path=p("append_a", "a"), content="more", append=True, **A)),
        ("append_b", lambda: fs.write(path=p("append_b", "b"), content="more", append=True, **A)), ("if_absent", lambda: fs.write(path=p("if_absent", "a"), content="x", if_absent=True, **A)),
        ("parents", lambda: fs.write(path="/d/parents_x/y/z.txt", content="deep", parents=True, **A)), ("write_vid_absent", lambda: fs.write(path=p("write_vid_absent", "a"), content="x", if_vid="absent", **A)),
        ("write_dir_path", lambda: fs.write(path="/d", content="x", **A)),
        ("edit_a", lambda: fs.edit(p("edit_a", "a"), "alpha", "ALPHA", **A)), ("edit_b", lambda: fs.edit(p("edit_b", "b"), "beta", "BETA", **A)),
        ("delete_a", lambda: fs.delete(p("delete_a", "a"), **A)), ("delete_b", lambda: fs.delete(p("delete_b", "b"), **A)), ("delete_dir", lambda: fs.delete("/d/delete_dir_dir", **A)),
        ("delete_dir_nc", lambda: fs.delete("/d/delete_dir_nc_dir", cascade=False, **A)), ("delete_trash_view", lambda: fs.delete("/.vfs/trash/d/delete_trash_view_t.txt", **A)),
        ("restore_a", lambda: fs.restore(p("restore_a", "t"), **A)), ("restore_b", lambda: fs.restore("/.vfs/trash" + p("restore_b", "u"), **A)), ("destroy", lambda: fs.destroy("/.vfs/trash" + p("destroy", "t"), **A)),
        ("mkdir", lambda: fs.mkdir("/d/mkdir_new", **A)), ("mkdir_p", lambda: fs.mkdir("/d/mkdir_p/q/r", parents=True, **A)),
        ("chmod_a", lambda: fs.chmod(p("chmod_a", "a"), executable=True, **A)), ("chmod_b", lambda: fs.chmod(p("chmod_b", "b"), executable=True, **A)),
        ("move_a", lambda: fs.move(p("move_a", "a"), "/d/move_a_moved.txt", **A)), ("move_b", lambda: fs.move(p("move_b", "b"), "/d/move_b_moved.txt", **A)),
        ("move_dir", lambda: fs.move("/d/move_dir_dir", "/d/move_dir_moved", **A)), ("move_onto", lambda: fs.move(p("move_onto", "b"), p("move_onto", "a"), **A)),
        ("copy_a", lambda: fs.copy(p("copy_a", "a"), "/d/copy_a_copied.txt", **A)), ("copy_onto", lambda: fs.copy(p("copy_onto", "a"), p("copy_onto", "b"), **A)),
        ("mkedge", lambda: fs.mkedge(source=p("mkedge", "a"), target=p("mkedge", "b"), edge_type="cites", **A)), ("rmedge", lambda: fs.rmedge(source=p("rmedge", "a"), target=p("rmedge", "b"), edge_type="cites", **A)),
        ("grant", lambda: fs.grant(p("grant", "a"), "erin", "read", **A)), ("revoke", lambda: fs.revoke(p("revoke", "a"), "dave", **A)), ("grants", lambda: fs.grants(p("grants", "a"), **A)),
        ("set_posture", lambda: fs.set_posture(p("set_posture", "a"), "read", **A)), ("add_member", lambda: fs.add_member("group:h", "zed", **A)), ("remove_member", lambda: fs.remove_member("group:g", "carol", **A)),
        ("b_write", lambda: fs.write([Entry(path="/d/b_write_n.txt", content="n"), Entry(path=p("b_write", "a"), content="o"), Entry(path=p("b_write", "b"), content="o")], **A)),
        ("b_delete", lambda: fs.delete(paths=[p("b_delete", "a"), p("b_delete", "b")], **A)), ("b_edit", lambda: fs.edit(paths=[p("b_edit", "a"), p("b_edit", "b")], old="one", new="1", **A)),
        ("b_move", lambda: fs.move(moves=[(p("b_move", "b"), "/d/b_move_m1.txt"), (p("b_move", "a"), "/d/b_move_m2.txt")], **A)),
        ("b_copy", lambda: fs.copy(copies=[(p("b_copy", "b"), "/d/b_copy_c1.txt"), ("/d/b_copy_c1.txt", "/d/b_copy_c2.txt")], **A)),
        ("b_chmod", lambda: fs.chmod(paths=[p("b_chmod", "b"), p("b_chmod", "a")], executable=True, **A)), ("b_restore", lambda: fs.restore(paths=[p("b_restore", "u"), p("b_restore", "t")], **A)),
        ("b_mkedge", lambda: fs.mkedge([Edge(source=p("b_mkedge", "b"), target=p("b_mkedge", "a"), edge_type="x"), Edge(source=p("b_mkedge", "a"), target=p("b_mkedge", "b"), edge_type="x")], **A)),
    ]

def canon(r):
    if isinstance(r, BaseException): return ["EXC", type(r).__name__]
    out = {"success": r.success, "errors": sorted([str(e.kind), str(e.severity), str(e.path)] for e in r.errors)}
    for attr in ("rows", "nodes", "grants"):
        v = getattr(r, attr, None)
        if v: out[attr] = sorted(str(getattr(x, "path", None) or getattr(x, "path_prefix", None)) + ":" + str(getattr(x, "content", "") or "")[:20] for x in v)
    return out

async def main():
    whos = {"bob": Authority.of(Principal("bob")), "carol": Authority.of(Principal("carol")), "anon": Authority.anonymous(),
            "room": Authority.on_behalf_of({Principal("alice"), Principal("bob")}, actor=Principal("bot", kind="service")),
            "bob_via_svc": Authority.on_behalf_of({Principal("bob")}, actor=Principal("svc", kind="service"))}
    sel = sys.argv[1:] or list(whos)
    for level in LEVELS:
        for wname in sel:
            fs = await setup(level)
            for label, thunk in calls(fs, whos[wname]):
                try: r = await thunk()
                except BaseException as e: r = e
                print(json.dumps([level, wname, label, canon(r)], sort_keys=True))
            t = await fs.tree("/", authority=SYSTEM, columns=frozenset({"content"}))
            tt = await fs.tree("/.vfs/trash", authority=SYSTEM)
            print(json.dumps([level, wname, "STATE", sorted([x.path, x.content] for x in t.rows), sorted(x.path for x in tt.rows)]))
            await fs.close()
asyncio.run(main())
