"""What the first review of part 3 changed in the read provider, before and after, by wasiverse 0.1.0's own programs.

    cd /home/user/vfs && WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> PYTHON_IMAGE=<image file> \
      timeout 300 uv run --no-sync --with wasiverse==0.1.0 python <this file>

`Sketch` is the provider of the probe beside this file, as the text stood when it was reviewed. `Amended` starts a window
at a multiple of its size, lists `/trash` as a tree, and fetches a later window from the router it is handed as `windows`.
Neither is vfs code. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import wasiverse
from a_read_provider_over_vfs_verbs_run_by_real_programs import ANN, DATA, LIST, READ, SYSTEM, WINDOW, Sketch
from sqlalchemy import select
from wasiverse import Errno, Mount

from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Entry, tool

LAST = "\U0010ffff"


class Amended(Sketch):
    """The provider as the text now states it."""

    def __init__(self, router: Any, authority: Authority, windows: Any = None) -> None:
        super().__init__(router, authority)
        self.later = router if windows is None else windows

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> Any:
        o = self.opens[handle]
        start, body = self.windows.get(handle, (0, b""))
        if o["kind"] == "dir" or offset >= o["size"] or start <= offset < start + len(body):
            return await super().read_at(handle, offset, max_bytes)
        self.verbs["read"] += 1
        columns = DATA if o["source"] == "bytes" else READ
        window = (offset - offset % WINDOW, WINDOW)
        result = await self.later.read(o["path"], columns=columns, range=window, authority=self.authority)
        if result.failures:
            return Errno.ESTALE
        row = result.rows[0]
        if (row.version, row.content_hash) != o["seen"]:
            return Errno.ESTALE
        self.hold(handle, row.range_start or 0, row.data if o["source"] == "bytes" else (row.content or "").encode())
        start, body = self.windows[handle]
        return body[offset - start : offset - start + max_bytes]

    async def verb(self, name: str, *args: Any, **kw: Any) -> Any:
        result = await super().verb(name, *args, **kw)
        if name == "read" and not result.failures:
            self.vid = result.rows[0].vid
        return result

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> Any:
        folder = self.opens[handle]["path"]
        if folder != "/trash":
            return await super().readdir_page(handle, cursor, max_entries)
        after, *given = (cursor or "").split("\0")
        while True:
            result = await self.verb("ls", folder, after=after or None, limit=max_entries, columns=LIST)
            if result.failures:
                return self.errno(result)
            names = []
            for row in result.rows:
                name, _, deeper = str(row.path).removeprefix("/trash/").partition("/")
                while given and not name.startswith(given[-1]):
                    given.pop()
                if name not in given:
                    given.append(name)
                    names.append((name, "dir" if deeper or row.kind == "directory" else "file"))
            if result.next_after is None:
                return names, None
            name, _, deeper = str(result.next_after).removeprefix("/trash/").partition("/")
            after = f"/trash/{name}/{LAST}" if deeper else str(result.next_after)
            if names:
                return names, "\0".join((after, *given))


async def run(fs: Any, label: str, word: str, args: list[str], cls: Any, who: Authority = SYSTEM) -> None:
    files = cls(fs, who)
    done = await wasiverse.run_async(word, args, mounts=[Mount(files, "/")], max_memory_bytes=512 << 20, max_file_calls=1_000_000)
    print(f"--- {label}, {cls.__name__}: exit {done.exit_code} {done.stopped or ''}")
    for line in done.stdout.decode(errors="replace").splitlines()[:12]:
        print(f"    | {line[:160]}")
    if done.stderr:
        print(f"    err {done.stderr[-160:]!r}")
    print(f"    verbs {dict(files.verbs)}, file calls {sum(done.files.calls.values())}, refused {files.refused[:3]}")


BACKWARD = """
f = open(%r, 'rb'); at = f.seek(0, 2); total = 0
while at > 0:
    start = max(0, at - 65536); f.seek(start); total += len(f.read(at - start)); at = start
print(total)
"""
TREE = """
import os
names = os.listdir('/trash')
print(len(names), 'names,', len(set(names)), 'of them different:', sorted(set(names))[:9])
lost = 0
for n in names:
    try: os.stat('/trash/' + n)
    except OSError: lost += 1
print('names that answer no stat:', lost, '| files a walk finds:', sum(len(f) for _, _, f in os.walk('/trash')))
"""


async def main() -> None:
    fs = AsyncVirtualFileSystem()

    async def put(path: str, body: str | bytes) -> None:
        kw: Any = {"data": body} if isinstance(body, bytes) else {"content": body}
        result = await fs.write(path=path, **kw, parents=True, authority=SYSTEM)
        assert result.success, result.errors

    async def gone(path: str, **kw: Any) -> None:
        result = await fs.delete(path, authority=SYSTEM, **kw)
        assert result.success, result.errors

    print("## windows")
    await put("/work/three.txt", "x" * (3 * WINDOW))
    await put("/work/lines.txt", "".join(f"line {i:07d} xxxxxxxxxxxxxxxxxxxx\n" for i in range(100_000)))
    with tempfile.TemporaryDirectory() as folder:
        name = Path(folder) / "t.db"
        db = sqlite3.connect(name)
        db.execute("create table t(id integer primary key, k integer, s text)")
        db.executemany("insert into t values(?,?,?)", [(i, i * 7919 % 60_000, "y" * 150) for i in range(60_000)])
        db.execute("create index by_k on t(k)")
        db.commit()
        db.close()
        body = name.read_bytes()
    print("bytes of the database:", len(body))
    await put("/work/t.db", body)
    query = "select count(*), sum(length(s)) from t where k between 100 and 130"
    for cls in (Sketch, Amended):
        await run(fs, "3 MiB forward", "python3", ["-c", "print(len(open('/work/three.txt','rb').read()))"], cls)
        await run(fs, "3 MiB backward", "python3", ["-c", BACKWARD % "/work/three.txt"], cls)
        await run(fs, "3.4 MB backward, off the edges", "python3", ["-c", BACKWARD % "/work/lines.txt"], cls)
        await run(fs, "31 rows by an index", "sqlite3", ["-readonly", "/work/t.db", query], cls)
    await run(fs, "a short read inside a file", "sha256sum", ["/work/lines.txt"], Amended)
    await run(fs, "a short read inside a file", "sed", ["-n", "$p", "/work/lines.txt"], Amended)
    await run(fs, "a short read inside a file", "rg", ["-c", "line", "/work/lines.txt"], Amended)
    await run(fs, "a short read inside a file", "perl", ["-ne", "$n++; END{print $n}", "/work/lines.txt"], Amended)
    await put("/work/s.js", "console.log(require('fs').readFileSync('/work/lines.txt').length)")
    await run(fs, "a short read inside a file", "node", ["/work/s.js"], Amended)

    print("## the trash")
    entries = [Entry(path=f"/deep/d/f{i:05d}.txt", content="x\n") for i in range(600)]
    assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
    for entry in entries:
        await gone(str(entry.path))
    for path in ("/top.txt", "/other/top.txt", "/src/old.py", "/src.txt", "/src-old/a.py"):
        await put(path, f"{path}\n")
        await gone(path)
    await put("/src/new.py", "new\n")
    await gone("/src", cascade=True)
    for _ in range(2):
        await put("/twice.txt", "again\n")
        await gone("/twice.txt")
    listed = (await fs.ls("/trash", authority=SYSTEM)).rows
    print("rows of ls /trash:", len(listed), [str(r.path) for r in listed if "/deep/" not in str(r.path)])
    for cls in (Sketch, Amended):
        await run(fs, "python walks /trash", "python3", ["-c", TREE], cls)
        await run(fs, "python lists /trash", "python3", ["-c", "import os; os.listdir('/trash')"], cls)
        await run(fs, "du /trash", "du", ["-s", "/trash"], cls)
    small = Amended(fs, SYSTEM)
    number, _ = await small.open("/trash", folder_only=True, access="ro")
    pages, cursor = [], None
    while True:
        names, cursor = await small.readdir_page(number, cursor, 2)
        pages.append([n for n, _ in names])
        if cursor is None:
            break
    print("two names a page:", pages, dict(small.verbs))
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/deep/d", "ann", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/bin", "ann", "read", authority=SYSTEM)).success
    await run(fs, "ann, who holds one folder of it", "python3", ["-c", TREE], Amended, ANN)

    print("## a name no program can open")
    await put("/colon/a.txt", "hello\n")
    await put("/colon/10:30.log", "x")
    await run(fs, "du of its folder", "du", ["-s", "/colon"], Amended)
    await run(fs, "du of /bin", "du", ["-s", "/bin"], Amended)
    result = await fs.read("/dev/null/x", columns=READ, range=(0, WINDOW), authority=SYSTEM)
    print("read of a path below a device:", [(e.kind.value, e.data) for e in result.failures])

    print("## the session's stamp after a file changed between two windows")
    box: dict[str, Any] = {}
    store = fs._kernel_store

    async def rows(table: Any) -> list[Any]:
        await store.drain()

        async def ask(tx: Any) -> list[Any]:
            return [dict(r) for r in (await tx.execute(select(table))).mappings().all()]

        return await store.query(ask)

    @tool
    async def peek(ctx: AsyncToolContext) -> str:
        """Open a file through the session, let another caller change it, and read a second window."""
        guard = box["session"]._guard()
        files = Amended(guard, ANN, windows=fs if box["own"] else None)
        number, _ = await files.open("/work/three.txt", folder_only=False, access="ro")
        box["opened"] = str(files.vid)
        await put("/work/three.txt", "Z" * (3 * WINDOW))
        answer = await files.read_at(number, 2 * WINDOW, 100)
        print(f"    the second window: {answer!r}")
        return "done"

    fs.add_tool(peek)
    for name, own in (("s1", False), ("s2", True)):
        await put("/work/three.txt", "x" * (3 * WINDOW))
        box.update(session=await fs.session(name, principal="ann"), own=own, name=name)
        await box["session"].start_turn("t1")
        seen = {str(r["vid"]) for r in await rows(store.tables.stamps)}
        print("windows from the file system" if own else "windows from the guard")
        ran = await box["session"].exec("/bin/peek")
        print("    exec", ran.exit_code, [e.message for e in ran.errors])
        kept = [str(r["vid"]) == box["opened"] for r in await rows(store.tables.stamps) if r["path"] == "/work/three.txt" and str(r["vid"]) not in seen]
        print("    of the stamps left, those that name the version opened:", kept)
        reads = Counter((r["verb"], r["session_id"], r["turn_id"]) for r in await rows(store.tables.calls) if r["session_id"] == name)
        wrote = await box["session"].write(path="/work/three.txt", content="mine\n")
        print(f"    rows of the session {dict(reads)}")
        print(f"    the session's own write lands: {wrote.success} {[e.kind.value for e in wrote.errors]}")
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
