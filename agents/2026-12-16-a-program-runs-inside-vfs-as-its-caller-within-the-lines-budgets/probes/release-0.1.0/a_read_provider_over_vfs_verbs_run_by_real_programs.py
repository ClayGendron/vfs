"""A sketch of part 3's read provider over vfs's verbs, run by wasiverse 0.1.0's own python, jq, awk, rev, rg and sqlite3.

    cd /home/user/vfs && WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> PYTHON_IMAGE=<image file> \
      timeout 240 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The provider is a throwaway sketch of the part's decisions; it is not vfs code. Each verb is awaited where the program's
file call arrives, on the file system's loop, with no copy of the context. A policy counts the steps. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from collections import Counter, OrderedDict
from datetime import UTC, datetime, timedelta
from typing import Any

import wasiverse
from sqlalchemy import event, select
from sqlalchemy.engine import Engine
from wasiverse import Errno, Mount, Snapshot, Stat

from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Decision, Entry, Principal, Step, policy, tool
from vfs.call_ids import current_call
from vfs.result_errors import ErrorKind, kind_family

SYSTEM, ANON = Authority.system(), Authority.anonymous()
ANN, CAROL = Authority.of(Principal("ann")), Authority.of(Principal("carol"))
WINDOW, HELD = 1 << 20, 4
READ = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
DATA = READ - {"content"} | {"data"}
STAT = frozenset({"path", "kind", "size_bytes", "updated_at"})
LIST = frozenset({"path", "kind"})
ERRNO = {
    ErrorKind.not_found: Errno.ENOENT, ErrorKind.permission_denied: Errno.EACCES, ErrorKind.policy_denied: Errno.EACCES,
    ErrorKind.unauthenticated: Errno.EACCES, ErrorKind.invalid: Errno.EINVAL, ErrorKind.timeout: Errno.ETIMEDOUT,
}
EPOCH = datetime.fromtimestamp(0, UTC)
# The shell's engine is made first, since the change of part 2 that makes any order work is not built.
asyncio.run(AsyncVirtualFileSystem().cli("true", authority=ANN))
IMAGE = Snapshot.load(os.environ["PYTHON_IMAGE"])


def ns(stamp: datetime | None) -> int:
    if stamp is None:
        return 0
    return max(0, ((stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)) - EPOCH) // timedelta(microseconds=1) * 1000)


class Sketch:
    """The read half: `open`, `read_at`, `readdir_page` and `stat_path` await a verb, and the rest are plain functions."""

    def __init__(self, router: Any, authority: Authority, between: Any = None) -> None:
        self.router, self.authority, self.between = router, authority, between
        self.opens: dict[int, dict[str, Any]] = {}
        self.windows: OrderedDict[int, tuple[int, bytes]] = OrderedDict()
        self.verbs: Counter[str] = Counter()
        self.refused: list[tuple[str, str]] = []

    async def verb(self, name: str, *args: Any, **kw: Any) -> Any:
        self.verbs[name] += 1
        result = await getattr(self.router, name)(*args, authority=self.authority, **kw)
        if result.failures:
            self.refused.append((name, f"{args[0]} {result.failures[0].kind.value}"))
        return result

    def errno(self, result: Any) -> Errno:
        fact = result.failures[0]
        if fact.kind == ErrorKind.wrong_kind:
            return Errno.EISDIR if (fact.data or {}).get("kind") == "directory" else Errno.ENOTDIR
        return ERRNO.get(kind_family(fact.kind), Errno.EIO)

    def handle(self, **facts: Any) -> tuple[int, Stat]:
        number = max(self.opens, default=0) + 1
        self.opens[number] = facts
        return number, self.stat_handle(number)

    def hold(self, handle: int, start: int, body: bytes) -> None:
        self.windows[handle] = (start, body)
        self.windows.move_to_end(handle)
        while len(self.windows) > HELD:
            self.windows.popitem(last=False)

    async def open(self, path: str, *, folder_only: bool, access: str, **_: Any) -> Any:
        if access != "ro":
            return Errno.EROFS
        if not folder_only:
            result = await self.verb("read", path, columns=READ, range=(0, WINDOW))
            if not result.failures:
                row = result.rows[0]
                opened = self.handle(path=path, kind="file", size=row.size_bytes or 0, mtime=ns(row.updated_at),
                                     seen=(row.version, row.content_hash), source=row.source)
                if row.source == "text":
                    self.hold(opened[0], row.range_start or 0, (row.content or "").encode())
                return opened
            if result.failures[0].kind != ErrorKind.wrong_kind:
                return self.errno(result)
        result = await self.verb("stat", path, columns=STAT)
        if result.failures:
            return self.errno(result)
        row = result.rows[0]
        return self.handle(path=path, kind="dir", size=0, mtime=ns(row.updated_at)) if row.kind == "directory" else Errno.ENOTDIR

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> Any:
        o = self.opens[handle]
        if o["kind"] == "dir":
            return Errno.EISDIR
        if offset >= o["size"]:
            return b""
        start, body = self.windows.get(handle, (0, b""))
        if not start <= offset < start + len(body):
            if self.between is not None:
                await self.between()
            result = await self.verb("read", o["path"], columns=DATA if o["source"] == "bytes" else READ, range=(offset, WINDOW))
            if result.failures:
                return self.errno(result)
            row = result.rows[0]
            if (row.version, row.content_hash) != o["seen"]:
                return Errno.ESTALE
            start, body = row.range_start or 0, row.data if o["source"] == "bytes" else (row.content or "").encode()
        self.hold(handle, start, body)
        return body[offset - start : offset - start + max_bytes]

    def stat_handle(self, handle: int) -> Stat:
        o = self.opens[handle]
        return Stat(o["kind"], o["size"], o["mtime"])

    def close(self, handle: int, *, commit: bool = True) -> None:
        self.opens.pop(handle)
        self.windows.pop(handle, None)

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> Any:
        result = await self.verb("ls", self.opens[handle]["path"], after=cursor, limit=max_entries, columns=LIST)
        if result.failures:
            return self.errno(result)
        rows = [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in result.rows]
        return rows, None if result.next_after is None else str(result.next_after)

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Any:
        result = await self.verb("stat", path, columns=STAT)
        if result.failures:
            return self.errno(result)
        row = result.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", row.size_bytes or 0, ns(row.updated_at))

    def readlink(self, request: Any) -> Errno:
        return Errno.EINVAL

    def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> None:
        return None


OPENS = """
import os
for p in %r:
    try:
        n = len(open(p).read()); print(p[:40], 'read', n)
    except OSError as e:
        print(p[:40], type(e).__name__, e.errno)
"""


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    big = "a" * (WINDOW - 1) + "é" + "b" * (2 * WINDOW)
    files: dict[str, str | bytes] = {
        "/work/a.txt": "héllo\nworld\n", "/work/big.txt": big, "/work/b.bin": bytes([255, 0, 254, 65]) * 4,
        "/work/d.json": '{"a": 41}\n', "/work/data.csv": "region,total\neast,1200\nwest,950\n", "/work/sub/deep.txt": "deep\n",
        "/work/10:30.log": "colon\n", "/private/listed.txt": "listed\n", "/private/hidden.txt": "hidden\n",
        "/gone/below.txt": "x\n", "/top.txt": "x\n",
    }
    for path, body in files.items():
        kw = {"data": body} if isinstance(body, bytes) else {"content": body}
        assert (await fs.write(path=path, **kw, parents=True, authority=SYSTEM)).success
    entries = [Entry(path=f"/work/many/f{i:05d}.txt", content="x\n") for i in range(10_000)]
    assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    for path, right in (("/work", "read"), ("/private/listed.txt", "list"), ("/gone", "read_write"), ("/top.txt", "read_write"), ("/bin", "read")):
        assert (await fs.grant(path, "ann", right, authority=SYSTEM)).success
    for path in ("/gone/below.txt", "/top.txt"):
        print("delete", path, (await fs.delete(path, authority=ANN)).success)
    steps: list[tuple[str, str | None, bool]] = []
    slow = {"on": False}

    @policy
    async def count(step: Step) -> Decision:
        call = current_call()
        steps.append((step.verb, call and call.parent_call_id, step.via is not None))
        if slow["on"] and step.verb == "read":
            await asyncio.sleep(30)
        if step.verb == "read" and step.touches("/work/denied.txt"):
            return Decision.deny("no")
        return Decision.allow()

    fs.add_policy(count)

    async def run(label: str, word: str, args: list[str], who: Authority = ANN, between: Any = None, **kw: Any) -> Sketch:
        files = Sketch(fs, who, between)
        steps.clear()
        done = await wasiverse.run_async(word, args, mounts=[Mount(files, "/")], max_memory_bytes=512 << 20, **kw)
        print(f"--- {label}: exit {done.exit_code} {done.stopped or ''}")
        for line in done.stdout.decode(errors="replace").splitlines()[:20]:
            print(f"    | {line[:140]}")
        if done.stderr:
            print(f"    err {done.stderr[-180:]!r}")
        print(f"    verbs {dict(files.verbs)}, policy steps {len(steps)}, file calls {sum(done.files.calls.values())}, faults {list(done.files.faults)}")
        shown = [f"{verb} {what}" for verb, what in files.refused][:9]
        if shown:
            print(f"    refused {shown}{' ...' if len(files.refused) > 9 else ''}")
        return files

    print("## reading")
    await run("jq reads a JSON file", "jq", [".a", "/work/d.json"])
    await run("jq by a relative name", "jq", [".a", "d.json"], cwd="/work")
    await run("rev of a hidden file", "rev", ["/private/hidden.txt"])
    await run("awk reads 3 MiB, 1,024 bytes a call", "awk", ["END{print NR, length($0)}", "/work/big.txt"])
    await run("rg over /work/sub", "rg", ["deep", "/work/sub"])
    await run("sqlite3 with no file", "sqlite3", [":memory:", "select 1"])
    digest = hashlib.sha256(big.encode()).hexdigest()
    code = (
        "import hashlib, os\n"
        f"b=open('/work/big.txt','rb').read(); print(len(b), hashlib.sha256(b).hexdigest() == '{digest}')\n"
        "f=open('/work/big.txt','rb'); f.seek(2_000_000); print(len(f.read(100)))\n"
        "print(open('/work/b.bin','rb').read().hex())\n"
        "n=os.listdir('/work/many'); print(len(n), n[0], n[-1])\n"
    )
    await run("python reads 3 MiB, seeks, reads bytes, lists 10,000", "python3", ["-c", code])
    five = ["/work/none.txt", "/private/hidden.txt", "/private/listed.txt", "/work/a.txt", "/work"]
    for name, who in (("ann", ANN), ("carol, with no grant", CAROL), ("a caller with no name", ANON)):
        await run(f"python opens five paths as {name}", "python3", ["-c", OPENS % five], who)
    names = ["/dev", "/bin", "/mcp", "/trash", "/trash/top.txt", "/trash/gone/below.txt", "/trash/below.txt", "/", "/bin/ls", "/dev/null", "/dev/stdin", "/proc", "/tmp", "/home", "/.vfs", "/work/10:30.log",
             "/work/a\x01.txt", "/work/" + "é" * 120, "/work/" + "y/" * 550]
    more = "print(sorted(os.listdir('/')), os.listdir('/work')[:2], os.listdir('/trash'))\n"
    await run("python opens the root's own names and refused forms", "python3", ["-c", OPENS % names + more])
    code = "import pandas as pd; print(pd.read_csv('/work/data.csv')['total'].sum())"
    await run("pandas reads a CSV, as a fork of the image", "python3", ["-c", code], snapshot=IMAGE)

    print("## a file changed between two windows")

    async def change() -> None:
        assert (await fs.write(path="/work/big.txt", content="short now\n", authority=SYSTEM)).success

    code = "f=open('/work/big.txt','rb')\ntry:\n    print(len(f.read()))\nexcept OSError as e:\n    print(type(e).__name__, e.errno)"
    await run("python reads on", "python3", ["-c", code], between=change)

    print("## the row, the line and the session of each verb")
    box: dict[str, Any] = {}

    @tool
    async def peek(ctx: AsyncToolContext) -> str:
        """Run jq inside a call of `exec`, as part 6's word will."""
        box["exec"] = current_call().call_id
        files = Sketch(box["session"]._guard() if "session" in box else fs, ANN)
        done = await wasiverse.run_async("jq", [".a", "/work/d.json"], mounts=[Mount(files, "/")])
        return done.stdout.decode()

    fs.add_tool(peek)
    session = await fs.session("s1", principal="ann")
    await session.start_turn("t1")

    print("    read of the root's directories:", [(p, e.kind.value, e.data) for p in ("/", "/trash", "/bin", "/dev", "/mcp", "/work")
                                                for e in (await fs.read(p, authority=ANN)).failures])

    async def query(statement: Any) -> list[Any]:
        store = fs._kernel_store
        await store.drain()

        async def rows(tx: Any) -> list[Any]:
            return [dict(r) for r in (await tx.execute(statement)).mappings().all()]

        return await store.query(rows)

    tables = fs._kernel_store.tables
    for label in ("a direct exec", "a line", "a session's exec"):
        steps.clear()
        if label == "a session's exec":
            box["session"] = session
            answer = await session.exec("/bin/peek")
        else:
            answer = await (fs.cli("peek", authority=ANN) if label == "a line" else fs.exec("/bin/peek", authority=ANN))
        if "exec" not in box:
            print("   ", label, answer.exit_code, [(e.kind.value, e.message) for e in answer.errors])
            continue
        below = [r for r in await query(select(tables.calls)) if r["parent_call_id"] == box["exec"]]
        reads = [s for s in steps if s[0] == "read"]
        print(f"    {label}: {answer.stdout.strip()!r}; rows beneath the exec {[(r['verb'], r['session_id'], r['turn_id']) for r in below]};",
              f"steps beneath it {[s[1] == box['exec'] for s in reads]}, via a line {[s[2] for s in reads]}")
    print("    stamps:", [(r["path"], r["vid"] is not None) for r in await query(select(tables.stamps))])

    print("## a run cancelled while a policy holds its read")
    slow["on"] = True
    before = set(asyncio.all_tasks())
    try:
        await asyncio.wait_for(wasiverse.run_async("jq", [".a", "/work/d.json"], mounts=[Mount(Sketch(fs, ANN), "/")]), 0.5)
    except TimeoutError:
        left = [t for t in asyncio.all_tasks() if t not in before and not t.done()]
        print("    tasks started since and still running:", [t.get_coro().__qualname__ for t in left])
        await asyncio.sleep(0.2)
        print("    0.2 s later:", len([t for t in left if not t.done()]))
    slow["on"] = False

    print("## statements of one verb as ann, warm, on SQLite")
    count_sql = {"n": 0}

    def note(_c: Any, _u: Any, statement: str, *_: Any) -> None:
        count_sql["n"] += not statement.lstrip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"))

    event.listen(Engine, "before_cursor_execute", note)
    asked = [("read", "/work/a.txt"), ("read", "/work/none.txt"), ("read", "/private/hidden.txt"), ("read", "/none/x"), ("read", "/work"),
             ("stat", "/work/a.txt"), ("stat", "/work/none.txt"), ("ls", "/work/many")]
    for verb, path in asked:
        kw: dict[str, Any] = {"read": {"columns": READ, "range": (0, WINDOW)}, "stat": {"columns": STAT}, "ls": {"columns": LIST, "limit": 256}}[verb]
        for _ in range(2):
            await fs._kernel_store.drain()
            count_sql["n"] = 0
            result = await getattr(fs, verb)(path, authority=ANN, **kw)
            spent = count_sql["n"]
        print(f"    {verb} {path}: {spent} statements, {[e.kind.value for e in result.failures] or len(result.rows)}")
    row = (await fs.read("/work/a.txt", columns=READ, range=(0, WINDOW), authority=ANN)).rows[0]
    print("    a window over a whole small file: range_verified", row.range_verified, "| vid beside version:", row.vid is not None)
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
