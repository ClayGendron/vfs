"""What a caller can learn, through the three verbs part 3's provider calls, of what it may not see.

Run from the repository root (no wasiverse needed; it calls vfs verbs as a provider built by part 3 would):

    timeout 300 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-3/review_what_a_caller_can_learn_through_the_verbs_a_provider_calls.py

Written by the review of part 3 of spec 6. It counts and prints; it times nothing.
"""

import asyncio

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CAROL = Authority.of(Principal("carol"))
READ_COLUMNS = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
STAT_COLUMNS = frozenset({"path", "kind", "size_bytes", "updated_at"})
LIST_COLUMNS = frozenset({"path", "kind"})
MIB = 1 << 20


def kind(res) -> str:  # noqa: ANN001
    if res.failures:
        f = res.failures[0]
        return f"{f.kind.value if hasattr(f.kind, 'value') else f.kind} data={f.data}"
    return f"ok rows={len(res.rows)}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/a.txt", content="alpha\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/listed.txt", content="listed\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/hidden.txt", content="hidden\n", authority=SYSTEM)
    await fs.write(path="/private/hdir/inner.txt", content="inner\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/gone.txt", content="gone\n", authority=SYSTEM)
    await fs.write(path="/work/mixed/a.txt", content="a\n", parents=True, authority=SYSTEM)
    for i in range(600):
        await fs.write(path=f"/work/mixed/h{i:04d}.txt", content="h\n", authority=SYSTEM)
    await fs.write(path="/work/mixed/z.txt", content="z\n", authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work/a.txt", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/work/mixed/a.txt", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/work/mixed/z.txt", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/private/listed.txt", "ann", "list", authority=SYSTEM)).success
    assert (await fs.delete("/private/gone.txt", authority=SYSTEM)).success

    print("== 1. a path beneath a file or directory the caller cannot see, against one beneath nothing")
    for who, name in ((ANN, "ann"), (CAROL, "carol")):
        for p in ("/private/hidden.txt/x", "/private/none.txt/x", "/private/hdir/x", "/private/nodir/x",
                  "/private/listed.txt/x", "/private/hdir", "/private/hdir/inner.txt"):
            r = await fs.read(p, columns=READ_COLUMNS, range=(0, MIB), authority=who)
            s = await fs.stat(p, columns=STAT_COLUMNS, authority=who)
            ls = await fs.ls(p, limit=256, columns=LIST_COLUMNS, authority=who)
            print(f"{name:6} {p:26} read: {kind(r)[:60]:60} stat: {kind(s)[:40]:40} ls: {kind(ls)[:40]}")

    print("\n== 2. a listing of a directory whose children are mostly hidden: pages, and what next_after names")
    after = None
    pages = 0
    names: list[str] = []
    cursors: list[str | None] = []
    while True:
        res = await fs.ls("/work/mixed", after=after, limit=256, columns=LIST_COLUMNS, authority=ANN)
        pages += 1
        names += [str(r.path) for r in res.rows]
        cursors.append(None if res.next_after is None else str(res.next_after))
        if res.failures:
            print("failure", kind(res))
            break
        if res.next_after is None:
            break
        after = str(res.next_after)
    print("pages", pages, "names", names, "cursors", cursors)
    hidden_cursor = await fs.ls("/work/mixed", after="/work/mixed/h0300.txt", limit=256, columns=LIST_COLUMNS, authority=ANN)
    absent_cursor = await fs.ls("/work/mixed", after="/work/mixed/nope.txt", limit=256, columns=LIST_COLUMNS, authority=ANN)
    print("after a hidden child:", kind(hidden_cursor), [str(r.path) for r in hidden_cursor.rows])
    print("after an absent child:", kind(absent_cursor))

    print("\n== 3. the trash view and the reserved names, as ann and carol")
    for who, name in ((ANN, "ann"), (CAROL, "carol")):
        for p in ("/trash", "/trash/private", "/trash/private/gone.txt", "/dev/stdout", "/dev/stderr", "/mcp", "/bin"):
            r = await fs.read(p, columns=READ_COLUMNS, range=(0, MIB), authority=who)
            ls = await fs.ls(p, limit=256, columns=LIST_COLUMNS, authority=who)
            print(f"{name:6} {p:26} read: {kind(r)[:50]:50} ls: {kind(ls)[:30]:30} {[str(x.path) for x in ls.rows][:4]}")

    print("\n== 4. statements a verb costs ann at a hidden path, a listed path and an absent path, on SQLite, warm")
    engine = fs.mounts()[0].storage.engine.sync_engine
    count = {"n": 0}

    def note_sql(conn, cursor, statement, *a):  # noqa: ANN001, ANN002, ARG001
        if not statement.lstrip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE")):
            count["n"] += 1

    for p in ("/private/hidden.txt", "/private/none.txt", "/private/hdir/inner.txt", "/private/nodir/inner.txt"):
        for verb in ("read", "stat"):
            def make(verb=verb, p=p):  # noqa: ANN001, ANN202
                if verb == "read":
                    return fs.read(p, columns=READ_COLUMNS, range=(0, MIB), authority=ANN)
                return fs.stat(p, columns=STAT_COLUMNS, authority=ANN)
            await make()
            count["n"] = 0
            event.listen(engine, "before_cursor_execute", note_sql)
            try:
                res = await make()
            finally:
                event.remove(engine, "before_cursor_execute", note_sql)
            print(f"{verb:5} {p:28} {count['n']} statements  {kind(res)[:30]}")

    print("\n== 5. a window held across a revoke")
    assert (await fs.grant("/work/b.txt", "ann", "read", authority=SYSTEM)).success if False else True
    await fs.write(path="/work/b.txt", content="b" * (2 * MIB), authority=SYSTEM)
    assert (await fs.grant("/work/b.txt", "ann", "read", authority=SYSTEM)).success
    first = await fs.read("/work/b.txt", columns=READ_COLUMNS, range=(0, MIB), authority=ANN)
    print("first window as ann:", kind(first), "bytes", len(first.rows[0].content or ""))
    rv = await fs.revoke("/work/b.txt", "ann", authority=SYSTEM)
    print("revoke:", rv.success)
    second = await fs.read("/work/b.txt", columns=READ_COLUMNS, range=(MIB, MIB), authority=ANN)
    print("second window after the revoke:", kind(second))
    print("a provider built as decisions 10 and 12 say answers read_at inside the first window from memory, with no verb: "
          "the 1 MiB already fetched stays readable to the program until the handle closes or the window is dropped")
    await fs.close()


asyncio.run(main())
