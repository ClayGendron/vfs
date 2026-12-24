"""What vfs's `read`, `stat` and `ls` answer for each file call a provider would make, as the caller.

Run from the repository root:

    uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-3/part_3_what_read_stat_and_ls_answer_a_provider_as_the_caller.py

Written for part 3 of spec 6 on the branch at e0e4d761. It runs no program: wasiverse is not installed
in this environment. It counts and prints; it times nothing.
"""



import asyncio
import contextvars
import threading
import unicodedata

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, Principal, Step, policy
from vfs.call_ids import current_call
from vfs.result_errors import ErrorKind

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CAROL = Authority.of(Principal("carol"))
ANON = Authority.anonymous()
TEXT_COLS = frozenset({"content", "source", "size_bytes", "version", "content_hash", "kind"})
DATA_COLS = frozenset({"data", "source", "size_bytes", "version", "content_hash"})
STAT_COLS = frozenset({"path", "kind", "size_bytes", "updated_at", "version"})
LS_COLS = frozenset({"path", "kind"})
MIB = 1 << 20


def answer(res) -> str:  # noqa: ANN001
    if res.failures:
        f = res.failures[0]
        return f"{f.kind.value if hasattr(f.kind, 'value') else f.kind}"
    rows = res.rows
    if not rows:
        return "no rows"
    r = rows[0]
    keys = {k: v for k, v in r.model_dump(exclude_none=True).items() if k not in ("content", "data")}
    body = r.content if r.content is not None else r.data
    blen = None if body is None else len(body.encode() if isinstance(body, str) else body)
    return f"{len(rows)} rows; first {keys}; body bytes {blen}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    big = ("a" * (MIB - 1)) + "é" + ("b" * (2 * MIB))  # 'é' straddles the byte 1 MiB - 1 .. 1 MiB
    await fs.write(path="/work/a.txt", content="héllo\nworld\n", parents=True, authority=SYSTEM)
    await fs.write(path="/work/b.bin", data=bytes([0xFF, 0x00, 0xFE, 0x41]) * 4, authority=SYSTEM)
    await fs.write(path="/work/big.txt", content=big, authority=SYSTEM)
    await fs.write(path="/work/sub/deep.txt", content="deep\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/listed.txt", content="listed\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/hidden.txt", content="hidden\n", authority=SYSTEM)
    many = [Entry(path=f"/work/many/f{i:05d}.txt", content="x\n") for i in range(10_000)]
    w = await fs.write(many, parents=True, authority=SYSTEM)
    print("10,000-file batch written:", w.success, len(w.rows))
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/private/listed.txt", "ann", "list", authority=SYSTEM)).success

    print("\n== A. each verb, each caller, each kind of path")
    paths = ["/work/a.txt", "/work/b.bin", "/work/sub", "/work/none.txt", "/private/listed.txt",
             "/private/hidden.txt", "/private/none.txt"]
    for who, auth in (("ann", ANN), ("carol", CAROL), ("anonymous", ANON)):
        for p in paths:
            st = await fs.stat(p, columns=STAT_COLS, authority=auth)
            rd = await fs.read(p, columns=TEXT_COLS, range=(0, 65536), authority=auth)
            ls = await fs.ls(p, limit=256, columns=LS_COLS, authority=auth)
            print(f"{who:9} {p:22} stat: {answer(st)}")
            print(f"{'':9} {'':22} read: {answer(rd)}")
            print(f"{'':9} {'':22} ls:   {answer(ls)}")

    print("\n== B. a ranged read of text counts UTF-8 bytes and snaps outward at a character")
    for off, n in ((0, 5), (1, 2), (MIB - 1, 2), (MIB, 4), (MIB - 1, 1), (3 * MIB - 2, 65536), (3 * MIB + 1, 10)):
        rd = await fs.read("/work/big.txt", columns=TEXT_COLS, range=(off, n), authority=ANN)
        r = rd.rows[0] if rd.rows else None
        if r is None:
            print(f"range ({off}, {n}): {answer(rd)}")
            continue
        print(f"range ({off}, {n}): range_start {r.range_start} range_length {r.range_length} "
              f"body bytes {len(r.content.encode()) if r.content is not None else None} size_bytes {r.size_bytes} "
              f"version {r.version} hash set {r.content_hash is not None} verified {r.range_verified}")
    rd = await fs.read("/work/a.txt", columns=TEXT_COLS, range=(0, 65536), authority=ANN)
    print("a.txt: size_bytes", rd.rows[0].size_bytes, "len(content.encode())", len(rd.rows[0].content.encode()))

    print("\n== C. a bytes body: the text columns, then the data columns")
    rd = await fs.read("/work/b.bin", columns=TEXT_COLS, range=(0, 65536), authority=ANN)
    print("text columns:", answer(rd))
    rd = await fs.read("/work/b.bin", columns=DATA_COLS, range=(2, 4), authority=ANN)
    print("data range (2, 4):", answer(rd), rd.rows[0].data if rd.rows else None)
    both = await fs.read("/work/b.bin", columns=TEXT_COLS | DATA_COLS, range=(0, 4), authority=ANN)
    print("both body columns with a range:", answer(both))
    rd = await fs.read("/work/a.txt", columns=DATA_COLS, range=(0, 4), authority=ANN)
    print("data columns of a text body:", answer(rd))

    rd = await fs.read("/work/a.txt", columns=TEXT_COLS | {"updated_at"}, range=(0, 64), authority=ANN)
    print("a ranged read that also asks updated_at:", answer(rd))

    print("\n== D. a version moves under a reader")
    first = (await fs.read("/work/a.txt", columns=TEXT_COLS, range=(0, 4), authority=ANN)).rows[0]
    await fs.write(path="/work/a.txt", content="changed\n", authority=SYSTEM)
    second = (await fs.read("/work/a.txt", columns=TEXT_COLS, range=(4, 4), authority=ANN)).rows[0]
    print("version", first.version, "->", second.version, "hash equal", first.content_hash == second.content_hash)
    vr = await fs.read("/work/a.txt", columns=TEXT_COLS, range=(0, 4), version=first.version, authority=ANN)
    print("version= with range:", answer(vr))

    print("\n== E. a directory of 10,000 children in pages of 256")
    after, pages, names = None, 0, 0
    while True:
        page = await fs.ls("/work/many", after=after, limit=256, columns=LS_COLS, authority=ANN)
        pages += 1
        names += len(page.rows)
        if pages == 1:
            print("first page:", len(page.rows), "rows; next_after", page.next_after, "; row", page.rows[0].model_dump(exclude_none=True))
        if page.next_after is None:
            break
        after = str(page.next_after)
    print("pages", pages, "names", names)
    bad = await fs.ls("/work/many", after="/elsewhere/x", limit=256, columns=LS_COLS, authority=ANN)
    print("a cursor that names no child:", answer(bad))
    unpaged = await fs.ls("/work/many", columns=LS_COLS, authority=ANN)
    print("unpaged:", len(unpaged.rows), "rows", [w.kind for w in unpaged.warnings])

    print("\n== F. the root and its reserved names, as ann")
    for p in ("/", "/bin", "/dev", "/dev/null", "/dev/stdin", "/mcp", "/proc", "/trash", "/tmp", "/home", "/.vfs", "/usr/local/bin/python.wasm"):
        st = await fs.stat(p, columns=STAT_COLS, authority=ANN)
        rd = await fs.read(p, columns=TEXT_COLS, range=(0, 65536), authority=ANN)
        ls = await fs.ls(p, limit=256, columns=LS_COLS, authority=ANN)
        print(f"{p:28} stat: {answer(st)}")
        print(f"{'':28} read: {answer(rd)}")
        print(f"{'':28} ls:   {answer(ls)} {[str(r.path) + ':' + str(r.kind) for r in ls.rows][:8]}")

    print("\n== G. path forms vfs's gate takes or refuses")
    nfd = unicodedata.normalize("NFD", "/work/a.txt".replace("a.txt", "é.txt"))
    await fs.write(path="/work/é.txt", content="nfc\n", authority=SYSTEM)
    for p in ("/work/ a.txt ", "work/a.txt", "/work/../work/a.txt", nfd, "/work/A.TXT", "/work/a\x01.txt",
              "/work/a\u200b.txt", "/" + "d" * 300, "/work/" + "/".join(["d" * 200] * 6), "/work/a.txt/"):
        rd = await fs.read(p, columns=TEXT_COLS, range=(0, 64), authority=ANN)
        f = rd.failures[0] if rd.failures else None
        print(f"{p[:40]!r:44} {answer(rd)[:80]} {('detail=' + str(getattr(f, 'message', ''))[:70]) if f else ''}")

    print("\n== I. statements one file call costs a named caller, on SQLite in memory, once warm")
    engine = fs.mounts()[0].storage.engine.sync_engine
    count = {"n": 0}

    def note_sql(conn, cursor, statement, *a):  # noqa: ANN001, ANN002, ARG001
        if not statement.lstrip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE")):
            count["n"] += 1

    calls = (
        ("read, a window of 1 MiB of big.txt", lambda: fs.read("/work/big.txt", columns=TEXT_COLS, range=(0, MIB), authority=ANN)),
        ("read, a window of data of b.bin", lambda: fs.read("/work/b.bin", columns=DATA_COLS, range=(0, MIB), authority=ANN)),
        ("stat of a file", lambda: fs.stat("/work/sub/deep.txt", columns=STAT_COLS, authority=ANN)),
        ("stat of an absent path", lambda: fs.stat("/work/sub/none", columns=STAT_COLS, authority=ANN)),
        ("ls, one page of 256 of /work/many", lambda: fs.ls("/work/many", after="/work/many/f05000.txt", limit=256, columns=LS_COLS, authority=ANN)),
        ("read of a directory (wrong_kind)", lambda: fs.read("/work/sub", columns=TEXT_COLS, range=(0, MIB), authority=ANN)),
    )
    for label, make in calls:
        await make()
        count["n"] = 0
        event.listen(engine, "before_cursor_execute", note_sql)
        try:
            await make()
        finally:
            event.remove(engine, "before_cursor_execute", note_sql)
        print(f"{label}: {count['n']} statements")

    print("\n== H. a verb called from another thread's loop: which call is its parent")
    seen: list[tuple[str, str | None]] = []

    @policy
    async def note(step: Step) -> Decision:
        c = current_call()
        seen.append((step.verb, None if c is None else c.parent_call_id))
        return Decision.allow()

    fs.add_policy(note)
    main_loop = asyncio.get_running_loop()
    outer_ids: list[str] = []

    async def as_if_exec() -> None:
        # Stands in for exec: a logged verb whose body hops the provider's calls across loops.
        call = current_call()
        outer_ids.append(call.call_id if call else "none")
        captured = contextvars.copy_context()

        async def one_call(with_context: bool) -> None:
            coro = fs.read("/work/sub/deep.txt", columns=TEXT_COLS, range=(0, 64), authority=ANN)
            if with_context:
                await asyncio.get_running_loop().create_task(coro, context=captured.copy())
            else:
                await coro

        def other_thread() -> None:
            async def run_there() -> None:
                for flag in (False, True):
                    fut = asyncio.run_coroutine_threadsafe(one_call(flag), main_loop)
                    await asyncio.wrap_future(fut)
            asyncio.run(run_there())

        # A plain thread, as a pool's worker is: it does not inherit this task's context.
        t = threading.Thread(target=other_thread)
        t.start()
        while t.is_alive():
            await asyncio.sleep(0.01)

    from vfs.call_ids import Call, call_scope  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415
    from vfs.call_ids import ulid_at  # noqa: PLC0415
    with call_scope(Call(call_id=ulid_at(datetime.now(UTC)), parent_call_id=None, kernel=fs)):
        await as_if_exec()
    print("outer call id", outer_ids, "; inner reads (verb, parent), first without the captured context, then with it:", seen[-2:])
    fs.remove_policy(note)


asyncio.run(main())
