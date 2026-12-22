"""Review probe for part 4: can a program's change erase one it never saw, through the session's guard or the run's record?

Run from the repository root:

    timeout 120 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-4/review_whether_a_program_can_lose_an_update_through_the_guard_and_the_record.py

It runs no program: each step is the verb call part 4's decisions say the provider makes, in the order they make it.
It counts and prints; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CAROL = Authority.of(Principal("carol"))
COLS = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
STAT = frozenset({"kind", "size_bytes", "version"})


def ans(res) -> str:  # noqa: ANN001
    if res.failures:
        return f"FAIL {res.failures[0].kind}"
    row = res.rows[0]
    return f"ok {getattr(row, 'status', '')} v{row.version} vid={row.vid}"


async def body(fs, path):  # noqa: ANN001, ANN201
    r = await fs.read(path, columns=frozenset({"content", "data", "source"}), authority=SYSTEM)
    if r.failures:
        return "absent"
    row = r.rows[0]
    return repr(row.content if row.content is not None else row.data)


async def guard_of(fs, name, *, write_guard=True):  # noqa: ANN001, ANN201
    sess = await fs.session(name, principal="ann", write_guard=write_guard)
    await sess.start_turn("t1")
    return fs._guarded(sess._ref, write_guard=write_guard, turn_number=sess.turn.number)  # noqa: SLF001


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/seed.txt", content="s", parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success
    await fs.write(path="/secret/hidden.txt", content="hidden", parents=True, authority=SYSTEM)

    print("== A. a line's write is held to what the session was shown; a program's open to write is not")
    g = await guard_of(fs, "a")
    await fs.write(path="/work/a.txt", content="v1 seen by the session\n", authority=SYSTEM)
    print("session reads a.txt:", ans(await g.read("/work/a.txt", columns=COLS, authority=ANN)))
    await fs.write(path="/work/a.txt", content="v2 by another caller\n", authority=SYSTEM)
    print("a line's write (no read first):", ans(await g.write(path="/work/a.txt", content="line\n", authority=ANN)))
    print("program open to write, decision 9's read range (0, 0):",
          ans(await g.read("/work/a.txt", columns=COLS, range=(0, 0), authority=ANN)))
    print("program commit through the guard, if_vid dropped:",
          ans(await g.write(path="/work/a.txt", content="program\n", authority=ANN)))
    print("store:", await body(fs, "/work/a.txt"), "(v2 erased; the session was never shown it)")
    g = await guard_of(fs, "a2")
    await fs.write(path="/work/a2.txt", content="v1\n", authority=SYSTEM)
    await g.read("/work/a2.txt", columns=COLS, authority=ANN)
    await fs.write(path="/work/a2.txt", content="v2 by another caller\n", authority=SYSTEM)
    print("same, the open by stat instead:", ans(await g.stat("/work/a2.txt", columns=STAT, authority=ANN)))
    print("program commit through the guard:", ans(await g.write(path="/work/a2.txt", content="program\n", authority=ANN)))
    print("store:", await body(fs, "/work/a2.txt"))

    print("\n== B. the session's stamp is not the run's record: another call of the same session moves it")
    g = await guard_of(fs, "b")
    await fs.write(path="/work/b.txt", content="v1\n", authority=SYSTEM)
    r = await g.read("/work/b.txt", columns=COLS, authority=ANN)
    record = r.rows[0].vid
    print("program reads b.txt, record:", record)
    await fs.write(path="/work/b.txt", content="v2 by another caller\n", authority=SYSTEM)
    print("another call of the same session reads b.txt:", ans(await g.read("/work/b.txt", columns=COLS, authority=ANN)))
    print("program commit through the guard, record dropped:",
          ans(await g.write(path="/work/b.txt", content="V1 UPPER\n", authority=ANN)))
    print("store:", await body(fs, "/work/b.txt"), "(v2 erased; the program read v1)")
    await fs.write(path="/work/b.txt", content="v3 by another caller\n", authority=SYSTEM)
    print("the kernel with the record as if_vid would have answered:",
          ans(await fs.write(path="/work/b.txt", content="x", if_vid=record, authority=ANN)))

    print("\n== C. an append's commit moves the record past bytes the program never saw (decisions 10 and 18)")
    await fs.write(path="/work/log.txt", content="line1\n", authority=SYSTEM)
    r = await fs.read("/work/log.txt", columns=COLS, authority=ANN)
    print("program reads log.txt:", r.rows[0].vid, repr(r.rows[0].content))
    await fs.write(path="/work/log.txt", content="other's line\n", append=True, authority=SYSTEM)
    a = await fs.write(path="/work/log.txt", content="program's line\n", append=True, authority=ANN)
    print("program's append commit, the record becomes:", ans(a))
    reopen = await fs.read("/work/log.txt", columns=COLS, range=(0, 0), authority=ANN)
    print("program's write open sees", reopen.rows[0].vid, "== record:", reopen.rows[0].vid == a.rows[0].vid)
    print("program's commit of its v1-based body with if_vid=record:",
          ans(await fs.write(path="/work/log.txt", content="line1\nprogram's line\nsummary\n", if_vid=a.rows[0].vid,
                             authority=ANN)))
    print("store:", await body(fs, "/work/log.txt"), "(the other caller's line is gone)")
    g = await guard_of(fs, "c")
    await fs.write(path="/work/log2.txt", content="line1\n", authority=SYSTEM)
    await g.read("/work/log2.txt", columns=COLS, authority=ANN)
    await g.write(path="/work/log2.txt", content="p\n", append=True, authority=ANN)
    await fs.write(path="/work/log2.txt", content="other's\n", append=True, authority=SYSTEM)
    print("through a session, a write after the session's own append:",
          ans(await g.write(path="/work/log2.txt", content="rewritten\n", authority=ANN)),
          await body(fs, "/work/log2.txt"))

    print("\n== D. a hidden file, as a caller holding nothing, under each guard a commit can carry")
    for label, kw in (("plain", {}), ("if_absent", {"if_absent": True}), ("if_vid absent", {"if_vid": "absent"})):
        print(f"carol write {label}:", ans(await fs.write(path="/secret/hidden.txt", content="x", authority=CAROL, **kw)))
    print("carol read range (0, 0):", ans(await fs.read("/secret/hidden.txt", columns=COLS, range=(0, 0), authority=CAROL)))
    print("carol mkdir over it:", ans(await fs.mkdir("/secret/hidden.txt", authority=CAROL)))
    print("carol move onto it, replace:", ans(await fs.move("/work/seed.txt", "/secret/hidden.txt", replace=True, authority=CAROL)))

    print("\n== E. a directory's move: does a child keep its vid?")
    await fs.write(path="/work/d/child.txt", content="c", parents=True, authority=SYSTEM)
    before = (await fs.stat("/work/d/child.txt", columns=STAT, authority=ANN)).rows[0].vid
    print("move /work/d /work/e:", ans(await fs.move("/work/d", "/work/e", authority=ANN)))
    after = (await fs.stat("/work/e/child.txt", columns=STAT, authority=ANN)).rows[0].vid
    print("child vid before", before, "after", after, "same:", before == after)
    print("commit at the new path with the old vid:",
          ans(await fs.write(path="/work/e/child.txt", content="x", if_vid=before, authority=ANN)))

    print("\n== F. rename over a file the run never read, then restore")
    await fs.write(path="/work/target.txt", content="target body\n", authority=SYSTEM)
    await fs.write(path="/work/tmp.txt", content="tmp\n", authority=ANN)
    print("move tmp over target, replace, no dest guard:",
          ans(await fs.move("/work/tmp.txt", "/work/target.txt", replace=True, authority=ANN)))
    t = await fs.ls("/trash/work", authority=ANN)
    print("trash rows:", [str(x.path) for x in t.rows][:6], "failures", [str(f.kind) for f in t.failures])

    print("\n== G. a valid UTF-8 body holding a NUL, sent as data")
    print("write data b'a\\x00b':", ans(await fs.write(path="/work/nul.bin", data=b"a\x00b", authority=ANN)))
    r = await fs.read("/work/nul.bin", columns=frozenset({"data", "source", "size_bytes"}), authority=ANN)
    print("read back:", r.rows[0].source, r.rows[0].data, r.rows[0].size_bytes)


asyncio.run(main())
