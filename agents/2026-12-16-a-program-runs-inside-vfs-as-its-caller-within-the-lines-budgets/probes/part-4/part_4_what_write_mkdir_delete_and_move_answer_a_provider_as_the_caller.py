"""What vfs's `write`, `mkdir`, `delete` and `move` answer for each file call a writable provider would make.

Run from the repository root:

    uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-4/part_4_what_write_mkdir_delete_and_move_answer_a_provider_as_the_caller.py

Written for part 4 of spec 6 on the branch at 3b86929b. It runs no program: wasiverse is not installed in
this environment. It counts and prints; it times nothing.
"""

import asyncio
import sqlite3

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))
COLS = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
META = frozenset({"source", "size_bytes", "version", "executable", "kind"})


def ans(res) -> str:  # noqa: ANN001
    if res.failures:
        f = res.failures[0]
        data = {k: v for k, v in (f.data or {}).items() if k in ("version", "vid", "kind", "content_hash")}
        return f"FAIL {f.kind} data={data}"
    out = []
    for r in res.rows[:2]:
        d = r.model_dump(exclude_none=True)
        out.append({k: d[k] for k in ("path", "status", "version", "vid", "source", "size_bytes", "executable",
                                      "kind", "range_start", "range_length") if k in d})
    return f"ok {out}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/a.txt", content="alpha\n", parents=True, authority=SYSTEM)
    await fs.write(path="/work/sub/deep.txt", content="deep\n", parents=True, authority=SYSTEM)
    await fs.write(path="/readonly/r.txt", content="r\n", parents=True, authority=SYSTEM)
    await fs.write(path="/addonly/old.txt", content="old\n", parents=True, authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(name="other"), "/other", authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for path, rung in (("/work", "read_write"), ("/readonly", "read"), ("/addonly", "add"), ("/other", "read_write")):
        assert (await fs.grant(path, "ann", rung, authority=SYSTEM)).success, path

    print("== A. write: a new file, an overwrite, and each guard")
    r = await fs.read("/work/a.txt", columns=COLS, range=(0, 0), authority=ANN)
    print("read range (0, 0):", ans(r), "body", repr(r.rows[0].content) if r.rows else None)
    vid = r.rows[0].vid
    print("new file, content:", ans(await fs.write(path="/work/new.txt", content="hi\n", authority=ANN)))
    print("new file, data of valid UTF-8:", ans(await fs.write(path="/work/u.txt", data="héllo".encode(), authority=ANN)))
    print("new file, data not UTF-8:", ans(await fs.write(path="/work/b.bin", data=b"\xff\x00", authority=ANN)))
    print("new file, if_vid absent:", ans(await fs.write(path="/work/n2.txt", content="x", if_vid="absent", authority=ANN)))
    print("existing, if_vid absent:", ans(await fs.write(path="/work/a.txt", content="x", if_vid="absent", authority=ANN)))
    print("existing, if_absent:", ans(await fs.write(path="/work/a.txt", content="x", if_absent=True, authority=ANN)))
    print("overwrite, no guard:", ans(w := await fs.write(path="/work/a.txt", content="beta\n", authority=ANN)))
    print("overwrite, stale if_vid:", ans(await fs.write(path="/work/a.txt", content="gamma\n", if_vid=vid, authority=ANN)))
    print("overwrite, current if_vid:", ans(await fs.write(path="/work/a.txt", content="gamma\n", if_vid=w.rows[0].vid, authority=ANN)))
    print("same body again:", ans(await fs.write(path="/work/a.txt", content="gamma\n", authority=ANN)))
    print("absent path, a vid:", ans(await fs.write(path="/work/none.txt", content="x", if_vid=vid, authority=ANN)))
    print("parent missing:", ans(await fs.write(path="/work/nodir/x.txt", content="x", authority=ANN)))
    print("parent missing, absent guard:", ans(await fs.write(path="/work/nodir/x.txt", content="x", if_vid="absent", authority=ANN)))
    print("onto a directory:", ans(await fs.write(path="/work/sub", content="x", authority=ANN)))
    print("onto a directory, its vid:", ans(await fs.write(path="/work/sub", content="x", if_vid="absent", authority=ANN)))
    print("empty body new:", ans(await fs.write(path="/work/empty.txt", content="", authority=ANN)))

    print("\n== B. who may write")
    print("read rung, overwrite:", ans(await fs.write(path="/readonly/r.txt", content="x", authority=ANN)))
    print("read rung, create:", ans(await fs.write(path="/readonly/new.txt", content="x", authority=ANN)))
    print("add rung, create:", ans(await fs.write(path="/addonly/new.txt", content="x", authority=ANN)))
    print("add rung, overwrite own:", ans(await fs.write(path="/addonly/new.txt", content="y", authority=ANN)))
    print("add rung, overwrite another's:", ans(await fs.write(path="/addonly/old.txt", content="y", authority=ANN)))
    print("add rung, append another's:", ans(await fs.write(path="/addonly/old.txt", content="y", append=True, authority=ANN)))
    print("add rung, delete another's:", ans(await fs.delete("/addonly/old.txt", authority=ANN)))
    print("nothing held, create:", ans(await fs.write(path="/readonly/x.txt", content="x", authority=CAROL)))
    print("nothing held, overwrite of a hidden file:", ans(await fs.write(path="/work/a.txt", content="x", authority=CAROL)))
    print("anonymous:", ans(await fs.write(path="/work/a.txt", content="x", authority=Authority.anonymous())))

    print("\n== C. reserved names and the path rules")
    for p in ("/bin/x", "/dev/null", "/dev/x", "/trash/work/a.txt", "/proc/x", "/.vfs/x", "/mcp/x",
              "/work/a\x01.txt", "/work/" + "d" * 300, "/work/a.txt/", "/"):
        print(f"{p[:30]!r:34} write:", ans(await fs.write(path=p, content="x", authority=ANN))[:110])
    print("mkdir /bin/d:", ans(await fs.mkdir("/bin/d", authority=ANN)))
    print("delete /dev/null:", ans(await fs.delete("/dev/null", authority=ANN)))

    print("\n== D. mkdir")
    print("new:", ans(await fs.mkdir("/work/d", authority=ANN)))
    print("existing directory:", ans(await fs.mkdir("/work/d", authority=ANN)))
    print("over a file:", ans(await fs.mkdir("/work/a.txt", authority=ANN)))
    print("parent missing:", ans(await fs.mkdir("/work/x/y", authority=ANN)))
    print("read rung:", ans(await fs.mkdir("/readonly/d", authority=ANN)))
    print("add rung:", ans(await fs.mkdir("/addonly/d", authority=ANN)))

    print("\n== E. delete")
    print("non-empty directory, cascade False:", ans(await fs.delete("/work/sub", cascade=False, authority=ANN)))
    print("empty directory, cascade False:", ans(await fs.delete("/work/d", cascade=False, authority=ANN)))
    print("a file, cascade False:", ans(await fs.delete("/work/empty.txt", cascade=False, authority=ANN)))
    print("absent:", ans(await fs.delete("/work/none.txt", cascade=False, authority=ANN)))
    cur = (await fs.read("/work/a.txt", columns=COLS, range=(0, 0), authority=ANN)).rows[0].vid
    print("a file, stale vid:", ans(await fs.delete("/work/a.txt", cascade=False, if_vid=vid, authority=ANN)))
    print("read rung:", ans(await fs.delete("/readonly/r.txt", cascade=False, authority=ANN)))

    print("\n== F. move")
    await fs.write(path="/work/m1.txt", content="m1", authority=ANN)
    await fs.write(path="/work/m2.txt", content="m2", authority=ANN)
    print("file to a free name:", ans(await fs.move("/work/m1.txt", "/work/m3.txt", authority=ANN)))
    print("file onto a file, no replace:", ans(await fs.move("/work/m3.txt", "/work/m2.txt", authority=ANN)))
    print("file onto a file, replace:", ans(await fs.move("/work/m3.txt", "/work/m2.txt", replace=True, authority=ANN)))
    print("file onto a directory:", ans(await fs.move("/work/m2.txt", "/work/sub", replace=True, authority=ANN)))
    print("directory to a free name:", ans(await fs.move("/work/sub", "/work/sub2", authority=ANN)))
    print("across mounts:", ans(await fs.move("/work/m2.txt", "/other/m2.txt", authority=ANN)))
    print("absent source:", ans(await fs.move("/work/none", "/work/none2", authority=ANN)))
    print("source stale vid:", ans(await fs.move("/work/a.txt", "/work/a2.txt", if_vid=vid, authority=ANN)))
    print("read rung:", ans(await fs.move("/readonly/r.txt", "/readonly/r2.txt", authority=ANN)))
    print("into a missing parent:", ans(await fs.move("/work/a.txt", "/work/nodir/a.txt", authority=ANN)))
    print("dest vid without replace:", ans(await fs.move("/work/a.txt", "/work/a3.txt", if_dest_vid="absent", authority=ANN)))
    print("file to a free name, replace:", ans(await fs.move("/work/m2.txt", "/work/m9.txt", replace=True, authority=ANN)))
    await fs.mkdir("/work/e1", authority=ANN)
    await fs.mkdir("/work/e2", authority=ANN)
    print("directory onto an empty directory, replace:", ans(await fs.move("/work/e1", "/work/e2", replace=True, authority=ANN)))
    print("directory onto a file, replace:", ans(await fs.move("/work/e1", "/work/m9.txt", replace=True, authority=ANN)))
    print("stat columns kind and version of a directory:", ans(await fs.stat("/work/e1", columns=frozenset({"kind", "version"}), authority=ANN)))
    print("onto itself:", ans(await fs.move("/work/a.txt", "/work/a.txt", authority=ANN)))

    print("\n== G. text and bytes, append, and the bit")
    print("executable new:", ans(await fs.write(path="/work/run.py", content="print(1)\n", executable=True, authority=ANN)))
    print("rewrite stating nothing:", ans(await fs.write(path="/work/run.py", content="print(2)\n", authority=ANN)))
    print("stat:", ans(await fs.stat("/work/run.py", columns=META, authority=ANN)))
    print("append text to text:", ans(await fs.write(path="/work/new.txt", content="more\n", append=True, authority=ANN)))
    print("append bytes to text:", ans(await fs.write(path="/work/new.txt", data=b"\xff", append=True, authority=ANN)))
    print("append to an absent file:", ans(await fs.write(path="/work/app.txt", content="a", append=True, authority=ANN)))
    print("append with a stale vid:", ans(await fs.write(path="/work/app.txt", content="b", append=True, if_vid=vid, authority=ANN)))
    print("append through a missing parent:", ans(await fs.write(path="/work/nodir/app.txt", content="a", append=True, authority=ANN)))
    r = await fs.read("/work/u.txt", columns=frozenset({"content", "source"}), authority=ANN)
    print("read back of valid UTF-8 data:", ans(r), repr(r.rows[0].content))
    print("CRLF and a NUL as text:", ans(await fs.write(path="/work/nul.txt", data=b"a\r\nb\x00c", authority=ANN)))

    print("CRLF and a NUL as content:", ans(await fs.write(path="/work/nul2.txt", content="a\r\nb\x00c", authority=ANN)))
    r = await fs.read("/work/nul2.txt", columns=frozenset({"content", "source"}), authority=ANN)
    print("read back:", ans(r), repr(r.rows[0].content) if r.rows else None)
    print("\n== H. through a session's guard")
    sess = await fs.session("s1", principal="ann")
    await sess.start_turn("t1")
    guard = fs._guarded(sess._ref, write_guard=True, turn_number=sess.turn.number)  # noqa: SLF001
    await fs.write(path="/work/g.txt", content="g1", authority=SYSTEM)
    r = await guard.read("/work/g.txt", columns=COLS, range=(0, 0), authority=ANN)
    print("guard read:", ans(r))
    await fs.write(path="/work/g.txt", content="g2 by bob", authority=SYSTEM)
    print("guard write after another changed it:", ans(await guard.write(path="/work/g.txt", content="g3", authority=ANN)))
    r = await guard.read("/work/g.txt", columns=COLS, range=(0, 0), authority=ANN)
    print("guard write after a fresh read:", ans(await guard.write(path="/work/g.txt", content="g3", authority=ANN)))
    print("guard write again, its own stamp:", ans(await guard.write(path="/work/g.txt", content="g4", authority=ANN)))
    print("guard read of an absent path:", ans(await guard.read("/work/h.txt", columns=COLS, range=(0, 0), authority=ANN)))
    await fs.write(path="/work/h.txt", content="made by another", authority=SYSTEM)
    print("guard write if_absent after another made it:", ans(await guard.write(path="/work/h.txt", content="x", if_absent=True, authority=ANN)))
    print("guard write, no if_absent, after another made it:", ans(await guard.write(path="/work/h.txt", content="x", authority=ANN)))
    try:
        await guard.write(path="/work/h.txt", content="x", if_vid="absent", authority=ANN)
        print("guard write if_vid: accepted")
    except TypeError as e:
        print("guard write if_vid:", type(e).__name__, str(e)[:80])
    sess2 = await fs.session("s2", principal="ann", write_guard=False)
    await sess2.start_turn("t1")
    g2 = fs._guarded(sess2._ref, write_guard=False, turn_number=sess2.turn.number)  # noqa: SLF001
    r = await g2.read("/work/g.txt", columns=COLS, range=(0, 0), authority=ANN)
    await fs.write(path="/work/g.txt", content="g5 by bob", authority=SYSTEM)
    print("write_guard off, write after another changed it:", ans(await g2.write(path="/work/g.txt", content="g6", authority=ANN)))
    print("write_guard off, if_vid to the kernel beside it:", ans(await fs.write(path="/work/g.txt", content="g7", if_vid=r.rows[0].vid, authority=ANN)))

    print("\n== I. statements one change costs a named caller, on SQLite in memory, once warm")
    engine = fs.mounts()[0].storage.engine.sync_engine
    count = {"n": 0}

    def note(conn, cursor, statement, *a):  # noqa: ANN001, ANN002, ARG001
        if not statement.lstrip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE")):
            count["n"] += 1

    n = {"i": 0}

    def fresh() -> str:
        n["i"] += 1
        return f"/work/c{n['i']}.txt"

    async def guarded_overwrite():  # noqa: ANN202
        p = fresh()
        made = await fs.write(path=p, content="x", authority=ANN)
        count["n"] = 0
        event.listen(engine, "before_cursor_execute", note)
        try:
            await fs.write(path=p, content="y" * 4096, if_vid=made.rows[0].vid, authority=ANN)
        finally:
            event.remove(engine, "before_cursor_execute", note)

    calls = (
        ("write, a new 4 KB file, absent guard", lambda: fs.write(path=fresh(), content="x" * 4096, if_vid="absent", authority=ANN)),
        ("read, range (0, 0)", lambda: fs.read("/work/a.txt", columns=COLS, range=(0, 0), authority=ANN)),
        ("mkdir", lambda: fs.mkdir(fresh(), authority=ANN)),
    )
    for label, make in calls:
        await make()
        count["n"] = 0
        event.listen(engine, "before_cursor_execute", note)
        try:
            await make()
        finally:
            event.remove(engine, "before_cursor_execute", note)
        print(f"{label}: {count['n']} statements")
    await guarded_overwrite()
    await guarded_overwrite()
    print(f"write, a 4 KB overwrite with its vid: {count['n']} statements")

    print("\n== J. the engine's largest value")
    print("SQLite SQLITE_LIMIT_LENGTH in this build:", sqlite3.connect(":memory:").getlimit(sqlite3.SQLITE_LIMIT_LENGTH))


asyncio.run(main())
