"""Held battery: the same 484 calls by four callers over three mounts, once with no policy and once with an allow-all policy.

Expected: no exception, equal final state; the only answer differences are the duplicated refusals of finding C4.

Run from the pull request worktree: uv run --no-sync python <this file>
"""
import os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
"""Differential: no policy vs allow-all policy, same call sequence, compare answers and final state."""
import asyncio, sys, os, traceback
sys.path.insert(0, os.getcwd())
from vfs import AsyncVirtualFileSystem, InMemoryStorage, policy, Decision, Step, Entry, Edge
from vfs.ops import TwoPathOperation
from vfs.storage.replace import EditOperation
from vfs.authority import Authority, Principal

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
seen = []

@policy
async def allow_all(step: Step) -> Decision:
    seen.append((step.verb, tuple(str(p) for p in step.paths), step.subtree))
    repr(step); step.touches("/a")
    return Decision.allow()

async def make(policies):
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=policies)
    await fs.add_mount(InMemoryStorage(), "/m2", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/m3", authority=SYSTEM)
    for root in ("/", "/m2", "/m3"):
        await fs.set_posture(root, "none", authority=SYSTEM)
    await fs.grant("/", "alice", "read_write", authority=SYSTEM)
    await fs.grant("/m2", "alice", "read_write", authority=SYSTEM)
    await fs.grant("/m3", "alice", "read", authority=SYSTEM)
    await fs.grant("/m2", "bob", "read", authority=SYSTEM)
    for d in ("/a", "/m2/a", "/m3/a"):
        await fs.mkdir(d, authority=SYSTEM)
    for i in range(3):
        for root in ("", "/m2", "/m3"):
            await fs.write(path=f"{root}/a/f{i}.txt", content=f"body {i} {root}\nline2\n", authority=SYSTEM)
    return fs

def norm(x):
    if isinstance(x, BaseException):
        return ("EXC", type(x).__name__, str(x)[:200])
    d = x.model_dump(mode="json")
    def scrub(o):
        if isinstance(o, dict):
            return {k: scrub(v) for k, v in o.items() if k not in ("vid", "created_at", "updated_at", "version", "id", "deleted_at", "elapsed_ms", "content_hash", "trash_path", "timings", "granted_at", "first_at", "expires_at")}
        if isinstance(o, list):
            return [scrub(v) for v in o]
        if isinstance(o, str) and "/.vfs/trash/" in o:
            return "TRASH"
        return o
    return scrub(d)

def corpus():
    W = lambda **k: ("write", (), k)
    calls = []
    add = lambda op, *a, **k: calls.append((op, a, k))
    for who in (ALICE, BOB, Authority.anonymous(), None):
        # reads
        add("read", "/a/f0.txt", authority=who)
        add("read", paths=["/a/f0.txt", "/m2/a/f1.txt", "/m3/a/f2.txt", "/a/f0.txt", "/nope"], authority=who)
        add("read", paths=[], authority=who)
        add("read", "/a/../a/f0.txt", authority=who)
        add("read", "a/f0.txt", authority=who)
        add("read", "/a/f0.txt\x00", authority=who)
        add("read", paths=["/a/f0.txt", 5], authority=who)
        add("read", paths="/a/f0.txt", authority=who)
        add("read", "/a/f0.txt", paths=["/a/f1.txt"], authority=who)
        add("read", "/a/f0.txt", range=(0, 3), authority=who)
        add("read", "/a/f0.txt", range=(-1, 3), authority=who)
        add("stat", paths=["/a", "/m2/a", "/m3", "/zzz"], authority=who)
        add("ls", "/", authority=who); add("ls", "/a", limit=1, authority=who); add("ls", "/a", after="/a/f0.txt", authority=who)
        add("ls", "/a", after="bogus", authority=who); add("ls", "/a", after="/zzz/q", authority=who)
        add("ls", paths=["/a", "/m2/a"], authority=who)
        add("tree", "/", authority=who); add("tree", "/", max_depth=0, authority=who); add("tree", "/m2", after="/a/f0.txt", authority=who)
        add("glob", "**/*.txt", authority=who); add("glob", "**/*.txt", paths=["/m2", "/a"], authority=who); add("glob", "*.txt", paths=[], authority=who)
        add("glob", "**/*.txt", paths=["/../x"], authority=who); add("glob", "[", authority=who)
        add("grep", "body", authority=who); add("grep", "body", paths=["/m3", "/nope"], authority=who); add("grep", "(", authority=who)
        add("search", "body", authority=who); add("search", "body", paths=["/m2"], limit=0, authority=who)
        add("traverse", "neighbors", "/a/f0.txt", authority=who); add("traverse", "bogus", "/a/f0.txt", authority=who)
        add("traverse", "neighbors", paths=["/a/f0.txt", "/m2/a/f0.txt"], authority=who)
        add("grants", "/", authority=who); add("grants", "/m2/a", authority=who)
        add("exec", "/a/f0.txt", authority=who); add("exec", "/a/f0.txt", cwd="../x", authority=who); add("exec", "/a/f0.txt", args=["a\x00"], authority=who)
        # mutations
        add("write", path="/a/new.txt", content="x", authority=who)
        add("write", [Entry(path="/a/b1.txt", content="1"), Entry(path="/m2/a/b1.txt", content="2"), Entry(path="/m3/a/b1.txt", content="3")], authority=who)
        add("write", [Entry(path="/a/b1.txt", content="1"), Entry(path="/a/b1.txt", content="dup")], authority=who)
        add("write", [], authority=who)
        add("write", [{"path": "/a/d.txt", "content": "dict"}], authority=who)
        add("write", (e for e in [Entry(path="/a/gen.txt", content="g"), Entry(path="/m2/a/gen.txt", content="g")]), authority=who)
        add("write", [Entry(path="/a/x.txt", content="1")], path="/a/y.txt", content="x", authority=who)
        add("write", path="/a/nodir/x.txt", content="x", authority=who)
        add("write", path="/a/nodir/x.txt", content="x", parents=True, authority=who)
        add("write", path="/a/new.txt", content="x", if_absent=True, authority=who)
        add("write", path="/a/new.txt", content="more", append=True, authority=who)
        add("write", path="/a/new.txt", content="x", if_vid="absent", authority=who)
        add("write", path="/a/new.txt", content="x", if_vid="bogus", authority=who)
        add("write", [Entry(path="/a/v1.txt", content="1"), Entry(path="/m2/a/v1.txt", content="2")], if_vids={"/a/v1.txt": "absent", "/m2/a/v1.txt": "absent"}, authority=who)
        add("write", [Entry(path="/a/v1.txt", content="1"), Entry(path="/m2/a/v1.txt", content="2")], if_vids={"/a/v1.txt": "absent", "/zz": "absent"}, authority=who)
        add("write", path="/a/k.txt", content="k", request_key="key-1", authority=who)
        add("write", path="/a/k.txt", content="k", request_key="key-1", authority=who)
        add("write", path="/a/k.txt", content="DIFFERENT", request_key="key-1", authority=who)
        add("write", [Entry(path="/a/kb.txt", content="1"), Entry(path="/m2/a/kb.txt", content="2"), Entry(path="/m3/a/kb.txt", content="3")], request_key="key-2", authority=who)
        add("write", [Entry(path="/a/kb.txt", content="1"), Entry(path="/m2/a/kb.txt", content="2"), Entry(path="/m3/a/kb.txt", content="3")], request_key="key-2", authority=who)
        add("write", path="/a", content="x", authority=who)
        add("write", path="/", content="x", authority=who)
        add("write", path="/m2", content="x", authority=who)
        add("write", path="/.vfs/x", content="x", authority=who)
        add("write", path="/a/bin.dat", data=b"\x00\xff", authority=who)
        add("write", path="/a/bin.dat", data=b"\x00\xff", content="both", authority=who)
        add("edit", "/a/f0.txt", "body", "BODY", authority=who)
        add("edit", "/a/f0.txt", "nomatch", "x", authority=who)
        add("edit", paths=["/a/f1.txt", "/m2/a/f1.txt", "/m3/a/f1.txt"], old="body", new="B", authority=who)
        add("edit", "/a/f1.txt", edits=[EditOperation(old="line2", new="L2")], authority=who)
        add("edit", "/a/f1.txt", edits=[{"old": "L2", "new": "L3"}], authority=who)
        add("edit", "/a/f1.txt", edits=[], authority=who)
        add("edit", paths=[], old="a", new="b", authority=who)
        add("chmod", "/a/f0.txt", executable=True, authority=who)
        add("chmod", paths=["/a/f0.txt", "/m2/a/f0.txt", "/m3/a/f0.txt"], executable=True, authority=who)
        add("mkdir", "/a/sub", authority=who); add("mkdir", "/a/sub", authority=who); add("mkdir", "/a/sub", exist_ok=True, authority=who)
        add("mkdir", "/m3/sub", authority=who); add("mkdir", "/a/p/q/r", parents=True, authority=who)
        add("mkedge", source="/a/f0.txt", target="/a/f1.txt", edge_type="cites", authority=who)
        add("mkedge", [Edge(source="/a/f0.txt", target="/a/f2.txt", edge_type="cites"), Edge(source="/m2/a/f0.txt", target="/m2/a/f2.txt", edge_type="cites"), Edge(source="/m3/a/f0.txt", target="/m3/a/f2.txt", edge_type="cites")], authority=who)
        add("mkedge", source="/a/f0.txt", target="/m2/a/f1.txt", edge_type="cites", authority=who)
        add("rmedge", source="/a/f0.txt", target="/a/f1.txt", edge_type="cites", authority=who)
        add("rmedge", [Edge(source="/a/f0.txt", target="/a/f2.txt", edge_type="cites"), Edge(source="/m3/a/f0.txt", target="/m3/a/f2.txt", edge_type="cites")], authority=who)
        add("copy", "/a/f0.txt", "/a/c0.txt", authority=who)
        add("copy", copies=[("/a/f0.txt", "/a/c1.txt"), ("/m2/a/f0.txt", "/m2/a/c1.txt"), ("/m3/a/f0.txt", "/m3/a/c1.txt")], authority=who)
        add("copy", copies=[TwoPathOperation(src="/a/f0.txt", dest="/a/c2.txt"), ("/a/c2.txt", "/a/c3.txt")], authority=who)
        add("copy", copies=[("/a/f0.txt",)], authority=who); add("copy", copies=[["/a/f0.txt", "/a/c9.txt"]], authority=who)
        add("copy", "/a/f0.txt", "/m2/a/cross.txt", authority=who)
        add("copy", copies=[], authority=who)
        add("move", "/a/c0.txt", "/a/mv0.txt", authority=who)
        add("move", moves=[("/a/c1.txt", "/a/mv1.txt"), ("/m2/a/c1.txt", "/m2/a/mv1.txt"), ("/m3/a/f0.txt", "/m3/a/mv.txt")], authority=who)
        add("move", moves=[("/a/mv1.txt", "/a/mv2.txt"), ("/m2/a/mv1.txt", "/m2/a/mv2.txt")], if_vids={"/a/mv1.txt": "absent"}, authority=who)
        add("move", "/m2", "/m9", authority=who); add("move", "/a", "/m2/a2", authority=who)
        add("delete", "/a/mv0.txt", authority=who)
        add("delete", paths=["/a/f2.txt", "/m2/a/f2.txt", "/m3/a/f2.txt"], authority=who)
        add("delete", "/a/sub", cascade=False, authority=who)
        add("delete", "/m2", authority=who); add("delete", "/", authority=who)
        add("delete", paths=[], authority=who)
        add("ls", "/.vfs/trash", authority=who)
        add("restore", "/a/f2.txt", authority=who)
        add("restore", paths=["/a/f2.txt", "/m2/a/f2.txt", "/m3/a/f2.txt"], authority=who)
        add("destroy", authority=who); add("destroy", "/a", authority=who)
        add("grant", "/a", "carol", "read", authority=who); add("grant", "/m3", "carol", "read", authority=who)
        add("grant", "/a", "carol", "bogus", authority=who); add("grant", "/a", "*", "read", authority=who)
        add("grant", "/a", "carol", "read", request_key="g1", authority=who); add("grant", "/a", "carol", "read", request_key="g1", authority=who)
        add("revoke", "/a", "carol", authority=who); add("revoke", "/a", "nobody", authority=who)
        add("set_posture", "/a", "read", authority=who); add("set_posture", "/m3", "read", authority=who); add("set_posture", "/a", "none", authority=who)
        add("add_member", "group:g", "alice", authority=who); add("remove_member", "group:g", "alice", authority=who)
        add("add_member", "g", "alice", authority=who)
    return calls

async def run(fs, calls):
    out = []
    for op, a, k in calls:
        # regenerate generators per fs
        try:
            r = await getattr(fs, op)(*a, **k)
        except BaseException as e:
            r = e
        out.append(norm(r))
    return out

async def snapshot(fs):
    t = await fs.tree("/", authority=SYSTEM, columns=frozenset({"content"}))
    return sorted((r.path, r.kind, r.content) for r in t.rows)

async def main():
    fa = await make([]); fb = await make([allow_all])
    ca, cb = corpus(), corpus()
    ra = await run(fa, ca); rb = await run(fb, cb)
    diffs = 0
    excs = 0
    for (op, a, k), x, y in zip(ca, ra, rb):
        if isinstance(x, tuple) or isinstance(y, tuple):
            excs += 1
            who = k.get("authority"); kk = {q: v for q, v in k.items() if q != "authority"}
            print("EXC", op, str(a)[:100], str(kk)[:120], "|", who.actor.sub if who else None, "| nopol:", x if isinstance(x, tuple) else "ok", "| pol:", y if isinstance(y, tuple) else "ok")
        if x != y:
            diffs += 1
            who = k.get("authority"); kk = {q: v for q, v in k.items() if q != "authority"}
            print("DIFF", op, str(a)[:100], str(kk)[:120], "| who:", who.actor.sub if who else None)
            print("   nopol:", str(x)[:600]); print("   pol  :", str(y)[:600])
    sa, sb = await snapshot(fa), await snapshot(fb)
    print("calls", len(ca), "diffs", diffs, "excs", excs, "state equal", sa == sb, "policy saw", len(seen))
    if sa != sb:
        print(set(sa) ^ set(sb))
asyncio.run(main())
