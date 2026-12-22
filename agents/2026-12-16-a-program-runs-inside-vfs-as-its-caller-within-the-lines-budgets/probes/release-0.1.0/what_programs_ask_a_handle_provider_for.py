"""Which calls a handle provider of wasiverse 0.1.0 is sent when a program reads, and what each answer becomes in it.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 120 <python with wasiverse 0.1.0> -I <this file>

A provider over a small tree in memory records each call, with the loop, the thread and the context it was made on.
Nothing of vfs is used. The probe asserts nothing.
"""

from __future__ import annotations

import asyncio
import contextvars
import threading
from collections import Counter

import wasiverse
from wasiverse import Errno, Mount, Stat

MIB = 1 << 20
TREE: dict[str, bytes] = {
    "/work/a.txt": b"hello world!\n",
    "/work/d.json": b'{"a": 41}\n',
    "/work/big.txt": b"x" * (3 * MIB),
    "/work/sub/deep.txt": b"deep\n",
    "/work/s.mjs": b'import {n} from "./m.mjs"; console.log(n);\n',
    "/work/m.mjs": b"export const n = 41;\n",
    "/work/t.db.sql": b"select 1;\n",
    "/work/helpers.py": b"N = 41\n",
    "/work/r.py": b"import helpers; print(helpers.N)\n",
    **{f"/many/f{i:03d}": b"x\n" for i in range(600)},
}
CALLER: contextvars.ContextVar[str] = contextvars.ContextVar("caller", default="nobody")


class Recorder:
    """An async handle provider over TREE. `fail` maps a path to what `open` does there; `wait` holds each read."""

    def __init__(self, fail: dict[str, object] | None = None, *, wait: float = 0, async_close: bool = True) -> None:
        self.fail, self.wait, self.async_close = fail or {}, wait, async_close
        self.calls: list[str] = []
        self.where: set[tuple[bool, bool, str]] = set()
        self.loop, self.thread = asyncio.get_running_loop(), threading.get_ident()
        self.paths: dict[int, str] = {}

    def note(self, call: str) -> None:
        self.calls.append(call)
        try:
            same_loop = asyncio.get_running_loop() is self.loop
        except RuntimeError:
            same_loop = False
        self.where.add((same_loop, threading.get_ident() == self.thread, CALLER.get()))

    def lookup(self, path: str) -> Stat | Errno:
        if path in TREE:
            return Stat("file", len(TREE[path]), 1_000)
        if path == "/" or any(name.startswith(path + "/") for name in TREE):
            return Stat("dir")
        return Errno.ENOENT

    async def open(self, path: str, **flags: object) -> object:
        on = sorted(name for name, value in flags.items() if value is True)
        self.note(f"open {path} {flags['access']} {'+'.join(on)}")
        answer = self.fail.get(path)
        if isinstance(answer, BaseException):
            raise answer
        if answer is not None:
            return answer
        stat = self.lookup(path)
        if isinstance(stat, Errno):
            return stat
        handle = len(self.paths) + 1
        self.paths[handle] = path
        return handle, stat

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> object:
        self.note(f"read_at {offset},{max_bytes}")
        if self.wait:
            try:
                await asyncio.sleep(self.wait)
            except asyncio.CancelledError:
                self.calls.append("read_at cancelled")
                raise
        path = self.paths[handle]
        return Errno.EISDIR if path not in TREE else TREE[path][offset : offset + max_bytes]

    async def stat_handle(self, handle: int) -> object:
        self.note("stat_handle")
        return self.lookup(self.paths[handle])

    def close(self, handle: int, *, commit: bool = True) -> object:
        if not self.async_close:
            self.note(f"close commit={commit}")
            return None

        async def later() -> None:
            self.note(f"close commit={commit}")

        return later()

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> object:
        self.note(f"readdir_page {cursor} {max_entries}")
        base = self.paths[handle].rstrip("/") + "/"
        names = sorted({n[len(base) :].split("/")[0] for n in TREE if n.startswith(base)})
        page = [n for n in names if cursor is None or n > cursor][:max_entries]
        kinds = [(n, "file" if base + n in TREE else "dir") for n in page]
        return kinds, page[-1] if page and page[-1] != names[-1] else None

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> object:
        self.note(f"stat_path {path} {'follow' if follow_symlinks else 'nofollow'}")
        return self.lookup(path)

    def readlink(self, request: dict[str, object]) -> Errno:
        self.note(f"readlink {request['path']!r}")
        return Errno.EINVAL

    async def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> None:
        self.note(f"set_flags append={append} nonblock={nonblock}")

    async def write(self, *_: object, **__: object) -> Errno:
        self.note("write")
        return Errno.EROFS

    set_size = sync = mkdir = remove = rmdir = rename = write


async def run(label: str, word: str, args: list[str], provider: Recorder | None = None, **options: object) -> Recorder:
    files = provider or Recorder()
    done = await wasiverse.run_async(word, args, mounts=[Mount(files, "/")], **options)
    seen = Counter(files.calls)
    reads = [call for call in seen if call.startswith("read_at")]
    shown = [f"{call[:60]}{f' x{n}' if n > 1 else ''}" for call, n in seen.items() if call not in reads[4:]]
    print(f"--- {label}: exit {done.exit_code} stopped {done.stopped}")
    for line in done.stdout.decode(errors="replace").splitlines()[:24]:
        print(f"    | {line[:150]}")
    if done.stderr:
        print(f"    err {done.stderr[-160:]!r}")
    more = f" ... {len(shown) - 26} more kinds" if len(shown) > 26 else ""
    print(f"    {len(files.calls)} calls, wasiverse counted {sum(done.files.calls.values())}, {len(reads)} kinds of read_at")
    print(f"      {'; '.join(shown[:26])}{more}")
    if done.files.faults:
        print(f"    faults {[(f.method, f.path, f.error) for f in done.files.faults]}")
    if done.files.refused:
        print(f"    refused {[(r.method, r.paths, r.errno.name, r.at, r.cause) for r in done.files.refused]}")
    return files


OPENS = """
import os
for p in PATHS:
    try:
        open(p).read(); print(p, "read")
    except OSError as e:
        print(p, type(e).__name__, e.errno, e.strerror)
"""


async def main() -> None:
    CALLER.set("ann")
    mount = Mount(Recorder(), "/")
    print("the mount's kind:", mount.kind, "| writable:", mount.writable, "| Errno members:", len(Errno))
    print("## what each program asks for")
    first = await run("jq reads a file", "jq", [".a", "/work/d.json"])
    print("    each call on the caller's loop, on its thread, in the caller's context:", first.where)
    await run("jq by a relative name", "jq", [".a", "d.json"], cwd="/work")
    await run("awk reads a file", "awk", ["{print $1}", "/work/a.txt"])
    await run("awk reads 3 MiB", "awk", ["END{print NR}", "/work/big.txt"])
    await run("rev reads a file", "rev", ["/work/a.txt"])
    await run("sha256sum reads 3 MiB", "sha256sum", ["/work/big.txt"])
    await run("realpath", "realpath", ["/work/sub/../a.txt"])
    await run("readlink of a file", "readlink", ["/work/a.txt"])
    await run("rg over a folder", "rg", ["deep", "/work"])
    await run("du of 600 names", "du", ["-s", "/many"])
    await run("node imports a sibling", "node", ["s.mjs"], cwd="/work")
    await run("sqlite3 reads a script", "sqlite3", [":memory:", ".read /work/t.db.sql"])
    await run("perl reads and lists", "perl", ["-e", "open(F,'/work/a.txt'); print <F>; opendir(D,'/work/sub'); print readdir D"])
    code = "import os; f=open('/work/a.txt'); s=f.read(); print(len(s)); a=os.stat('/work/a.txt').st_ino; b=os.fstat(f.fileno()).st_ino; print(a==b)"
    await run("python reads one file and compares inodes", "python3", ["-c", code])
    code = (
        "import os, hashlib\n"
        "print(len(os.listdir('/many')), os.path.exists('/none'), hashlib.sha256(open('/work/big.txt','rb').read()).hexdigest()[:4])\n"
        "f=open('/work/big.txt','rb'); f.seek(2_000_000); print(len(f.read(100)))\n"
        "print(open('/work/sub/../a.txt').read(3), open('/work/./a.txt').read(3))\n"
        "for act in ['os.symlink(\"/a\",\"/b\")','os.link(\"/work/a.txt\",\"/b\")','os.mkdir(\"/b\")','open(\"/work/a.txt\",\"w\")','os.utime(\"/work/a.txt\")','open(\"/work/a.txt\",\"r+\")']:\n"
        "    try: eval(act); print(act,'ok')\n"
        "    except OSError as e: print(act, type(e).__name__, e.errno)\n"
    )
    await run("python lists 600, reads 3 MiB, seeks, climbs, and tries to write", "python3", ["-c", code])
    await run("python3 r.py imports helpers beside it", "python3", ["r.py"], cwd="/work", local_imports=True)

    print("## names the release refuses before the provider")
    names = ["/work/2026-12-22T10:00.log", "/work/aux.py", "/work/con", "/work/end.", "/work/end ", "/work/a\\b", "/work/" + "n" * 256, "/work/" + "x/" * 600 + "y"]
    code = OPENS.replace("PATHS", repr(names)).replace("print(p,", "print(p[:30],")
    await run("python opens names a host would misread", "python3", ["-c", code])

    print("## what an answer of `open` becomes in the program")
    fail = {
        "/bare": FileNotFoundError(), "/denied": PermissionError(), "/oserror5": OSError(5, "x"),
        "/oserror": OSError("no number"), "/runtime": RuntimeError("boom"), "/none": (1, None), "/negative": (1, Stat("file", 0, -1)),
        "/enoent": Errno.ENOENT, "/estale": Errno.ESTALE, "/edquot": Errno.EDQUOT, "/ecanceled": Errno.ECANCELED,
        "/etimedout": Errno.ETIMEDOUT, "/enotsup": Errno.ENOTSUP, "/enosys": Errno.ENOSYS, "/eio": Errno.EIO,
    }
    await run("python opens each", "python3", ["-c", OPENS.replace("PATHS", repr(list(fail)))], Recorder(fail))

    print("## a run cancelled while a read waits")
    for async_close in (True, False):
        files = Recorder(wait=30, async_close=async_close)
        try:
            await asyncio.wait_for(wasiverse.run_async("awk", ["1", "/work/a.txt"], mounts=[Mount(files, "/")]), 0.5)
        except TimeoutError:
            print(f"    close answered by {'a coroutine' if async_close else 'a plain function'}: {files.calls[-3:]}")
    print("## max_file_calls=5, and the calls a program makes past it")
    await run("sha256sum under five calls", "sha256sum", ["/work/big.txt"], max_file_calls=5)


asyncio.run(main())
