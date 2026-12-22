"""A prototype of part 4's write half over vfs's verbs, run by real programs on wasiverse 0.1.0.

Run from the repository root, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The provider and the guard are throwaway sketches of the decisions, not vfs code, on SQLite in memory. A read open
reads the whole body, where part 3 reads a window. It counts and prints; it times nothing and asserts nothing.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import wasiverse
from wasiverse import Errno, Mount, Stat

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.call_ids import SessionLabel, session_scope
from vfs.exceptions import VFSError
from vfs.paths import normalize_path
from vfs.result_errors import ErrorKind
from vfs.results import Rows, classified, refused
from vfs.session_guard import SessionGuard, _worded

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
STAT = frozenset({"path", "kind", "size_bytes"})
WRITE_STAT = frozenset({"kind", "size_bytes", "version", "content_hash", "source", "can_write"})
BODY = frozenset({"content", "data", "source", "version"})
ERRNOS = {
    "vfs.not_found": Errno.ENOENT, "vfs.permission_denied": Errno.EACCES, "vfs.unauthenticated": Errno.EACCES,
    "vfs.invalid": Errno.EINVAL, "vfs.conflict": Errno.ESTALE, "vfs.conflict.changed": Errno.ESTALE,
    "vfs.exists": Errno.EEXIST, "vfs.not_empty": Errno.ENOTEMPTY, "vfs.cross_mount": Errno.EXDEV,
    "vfs.unsupported": Errno.ENOTSUP,
}


def errno_of(kind: object, data: dict | None = None) -> Errno:
    if str(kind) == "vfs.wrong_kind":
        return Errno.EISDIR if (data or {}).get("kind") == "directory" else Errno.ENOTDIR
    return ERRNOS.get(str(kind), Errno.EIO)


class Guard(SessionGuard):
    """The guard with the keywords part 4 adds: a given vid is held to the stamp, then sent; `absent` is sent."""

    async def _given(self, op: str, given: dict[str, str | None], kw: dict) -> object:
        held = await self._held(op, [normalize_path(p) for p in given], None, kw.get("authority"))
        if isinstance(held, Rows):
            return held
        for path, vid in given.items():
            stamp = held.vids.get(normalize_path(path))
            if stamp is not None and vid not in (None, "absent", stamp):
                return refused(op, classified(ErrorKind.changed, normalize_path(path)))
        return {p: vid if vid is not None else held.vids.get(normalize_path(p)) for p, vid in given.items()}

    async def write(self, entries: Any = None, *, path: Any = None, if_vid: Any = None, **kw: Any) -> Any:
        if if_vid is None:
            return await super().write(entries, path=path, **kw)
        vids = await self._given("write", {path: if_vid}, kw)
        if isinstance(vids, Rows):
            return vids
        return await self._left(_worded(await self._fs.write(path=path, if_vid=vids[path], **kw), vids), None)

    async def delete(self, path: Any = None, paths: Any = None, *, if_vid: Any = None, **kw: Any) -> Any:
        vids = await self._given("delete", {path: if_vid}, kw)
        if isinstance(vids, Rows):
            return vids
        return await self._left(_worded(await self._fs.delete(path, if_vid=vids[path], **kw), vids), None)

    async def _pair(self, op: str, src: str, dest: str, if_vid: Any, if_dest_vid: Any, kw: dict) -> Any:
        given = {src: if_vid, dest: if_dest_vid} if kw.get("replace") else {src: if_vid}
        vids = await self._given(op, given, kw)
        if isinstance(vids, Rows):
            return vids
        verb = getattr(self._fs, op)
        return await self._left(_worded(await verb(src, dest, if_vid=vids[src], if_dest_vid=vids.get(dest), **kw), vids), None)

    async def move(self, src: Any = None, dest: Any = None, moves: Any = None, *, if_vid: Any = None,
                   if_dest_vid: Any = None, **kw: Any) -> Any:
        return await self._pair("move", src, dest, if_vid, if_dest_vid, kw)

    async def copy(self, src: Any = None, dest: Any = None, copies: Any = None, *, if_vid: Any = None,
                   if_dest_vid: Any = None, **kw: Any) -> Any:
        return await self._pair("copy", src, dest, if_vid, if_dest_vid, kw)


@dataclass
class Body:
    """One path's pending body: `data` once whole, `tail` while the program only appended."""

    path: str
    guard: str
    size: int
    data: bytearray | None = None
    tail: bytearray | None = None
    changed: bool = False
    exclusive: bool = False
    writers: int = 0

    def __len__(self) -> int:
        return len(self.data) if self.data is not None else self.size + len(self.tail or b"")


@dataclass
class Handle:
    path: str
    body: Body | None = None
    whole: bytes = b""
    writes: bool = False
    folder: bool = False


@dataclass
class Files:
    """The write half of the decisions, over a router of verbs."""

    router: Any
    hook: Any = None
    verbs: list = field(default_factory=list)
    seen: dict = field(default_factory=dict)
    made: set = field(default_factory=set)
    folders: set = field(default_factory=set)
    bodies: dict = field(default_factory=dict)
    handles: dict = field(default_factory=dict)
    refusals: list = field(default_factory=list)
    closes: list = field(default_factory=list)

    async def verb(self, name: str, *args: Any, keep: bool = True, **kw: Any) -> Any:
        self.verbs.append((name, *args, *([kw["path"]] if "path" in kw else [])))
        answer = await getattr(self.router, name)(*args, authority=ANN, **kw)
        if answer.failures and keep and name not in ("stat", "read", "ls"):
            self.refusals.append((name, str(answer.failures[0].kind)))
        return answer

    def hold(self, handle: Handle) -> int:
        self.handles[len(self.handles) + 1] = handle
        return len(self.handles)

    async def open(self, path: str, **f: Any) -> Any:
        path = normalize_path(path)
        if f["access"] == "ro":
            return await self.open_to_read(path)
        body = self.bodies.get(path)
        if body is None:
            body = await self.find(path, f)
            if isinstance(body, Errno):
                return body
            self.bodies[path] = body
        elif f["create"] and f["exclusive"]:
            return Errno.EEXIST
        if f["truncate"]:
            stale = self.stale(body)
            if stale:
                return stale
            body.data, body.tail = bytearray(), None
            self.change(body)
        body.writers += 1
        return self.hold(Handle(path, body, writes=True)), Stat("file", len(body))

    def stale(self, body: Body) -> Errno | None:
        """Whether the record holds another vid than a body about to become whole; an unlinked body is never held."""
        if self.bodies.get(body.path, body) is not body:
            return None
        return Errno.ESTALE if self.seen.get(body.path, body.guard) != body.guard else None

    async def find(self, path: str, f: dict) -> Body | Errno:
        found = await self.verb("stat", path, columns=WRITE_STAT)
        if found.failures:
            kind = str(found.failures[0].kind)
            if kind != "vfs.not_found" or not f["create"]:
                return errno_of(kind)
            parent = path.rsplit("/", 1)[0] or "/"
            if parent not in self.folders:
                above = await self.verb("stat", parent, columns=WRITE_STAT)
                if above.failures:
                    return errno_of(above.failures[0].kind)
                if above.rows[0].kind != "directory":
                    return Errno.ENOTDIR
                if above.rows[0].can_write is not True:
                    return Errno.EACCES
                self.folders.add(parent)
            body = Body(path, "absent", 0, bytearray(), bytearray() if f["append"] else None, True, f["exclusive"])
            return self.stale(body) or body
        row = found.rows[0]
        if row.kind == "directory":
            return Errno.EISDIR
        if f["create"] and f["exclusive"]:
            return Errno.EEXIST
        body = Body(path, row.vid, row.size_bytes or 0, tail=bytearray() if f["append"] else None)
        if f["append"]:
            return body
        return Errno.EACCES if row.can_write is not True else (self.stale(body) or body)

    async def open_to_read(self, path: str) -> Any:
        body = self.bodies.get(path)
        if body is not None:
            return self.hold(Handle(path, body)), Stat("file", len(body))
        read = await self.verb("read", path, columns=frozenset({"content", "source", "version"}))
        if read.failures:
            fact = read.failures[0]
            if str(fact.kind) == "vfs.wrong_kind":
                return self.hold(Handle(path, folder=True)), Stat("dir")
            if str(fact.kind) == "vfs.not_found":
                self.seen[path] = "absent"
            return errno_of(fact.kind)
        self.seen[path] = read.rows[0].vid
        whole = await self.stored(path, read)
        return self.hold(Handle(path, whole=whole)), Stat("file", len(whole))

    async def stored(self, path: str, read: Any) -> bytes:
        if read.rows[0].source == "bytes":
            read = await self.verb("read", path, columns=frozenset({"data", "source", "version"}))
            return bytes(read.rows[0].data)
        return read.rows[0].content.encode()

    async def fetch(self, body: Body) -> Errno | None:
        if body.data is None:
            read = await self.verb("read", body.path, columns=frozenset({"content", "source", "version"}))
            if read.failures or read.rows[0].vid != body.guard:
                return Errno.ESTALE
            self.seen[body.path] = body.guard
            body.data = bytearray(await self.stored(body.path, read)) + (body.tail or b"")
        return None

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> Any:
        held = self.handles[handle]
        if held.body is None:
            return held.whole[offset : offset + max_bytes]
        failed = await self.fetch(held.body)
        return failed or bytes(held.body.data[offset : offset + max_bytes])

    def change(self, body: Body) -> None:
        body.changed = True
        for held in self.handles.values():
            if held is not None and held.path == body.path and held.body is None and not held.folder:
                held.body = body

    async def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> Any:
        if self.hook is not None:
            hook, self.hook = self.hook, None
            await hook()
        body = self.handles[handle].body
        if append and body.tail is not None:
            body.tail.extend(data)
            if body.data is not None:
                body.data.extend(data)
        else:
            failed = (self.stale(body) if body.tail is not None else None) or await self.fetch(body)
            if failed:
                return failed
            at = len(body.data) if append else offset
            body.data.extend(b"\0" * (at - len(body.data)))
            body.data[at : at + len(data)] = data
            body.tail = None
        self.change(body)
        return len(data)

    async def set_size(self, handle: int, size: int) -> Any:
        body = self.handles[handle].body
        failed = (self.stale(body) if body.tail is not None else None) or await self.fetch(body)
        if failed:
            return failed
        del body.data[size:]
        body.data.extend(b"\0" * (size - len(body.data)))
        body.tail = None
        self.change(body)
        return None

    async def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> None: ...

    async def stat_handle(self, handle: int) -> Stat:
        held = self.handles[handle]
        size = len(held.body) if held.body is not None else len(held.whole)
        return Stat("dir") if held.folder else Stat("file", size)

    async def commit(self, body: Body) -> Errno | None:
        if not body.changed or self.bodies.get(body.path) is not body:
            return None
        sent = bytes(body.data if body.tail is None else body.tail)
        try:
            text: dict = {"data": sent} if b"\0" in sent else {"content": sent.decode()}
        except UnicodeDecodeError:
            text = {"data": sent}
        if body.tail is not None:
            guard: dict = {"append": True}
        else:
            guard = {"if_absent": True} if body.guard == "absent" else {"if_vid": body.guard}
        answer = await self.verb("write", path=body.path, **text, **guard)
        if answer.failures:
            kind = str(answer.failures[0].kind)
            if kind == "vfs.exists":
                return Errno.EEXIST if body.exclusive else Errno.ESTALE
            return Errno.ESTALE if kind == "vfs.not_found" and "if_vid" in guard else errno_of(kind)
        row = answer.rows[0]
        if row.status == "created":
            self.made.add(body.path)
        body.guard, body.changed, body.exclusive = row.vid, False, False
        if body.tail is None:
            self.seen[body.path] = row.vid
        else:
            body.data, body.tail, body.size = None, bytearray(), row.size_bytes or 0
        return None

    async def sync(self, handle: int, *, data_only: bool = False) -> Errno | None:
        held = self.handles[handle]
        return await self.commit(held.body) if held.writes else None

    def close(self, handle: int, *, commit: bool = True) -> Any:
        """A plain function: a cancelled run closes from code that cannot wait, and a commit is awaited."""
        self.closes.append(commit)
        held, self.handles[handle] = self.handles[handle], None
        if not held.writes:
            return None
        if commit and held.body.changed:
            return self.last(held.body)
        return self.let_go(held.body)

    async def last(self, body: Body) -> Errno | None:
        try:
            return await self.commit(body)
        finally:
            self.let_go(body)

    def let_go(self, body: Body) -> None:
        body.writers -= 1
        if body.writers == 0 and self.bodies.get(body.path) is body:
            del self.bodies[body.path]

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> Any:
        page = await self.verb("ls", self.handles[handle].path)
        return [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in page.rows], None

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> Any:
        path = normalize_path(path)
        if path in self.bodies:
            return Stat("file", len(self.bodies[path]))
        found = await self.verb("stat", path, columns=STAT)
        if found.failures:
            return errno_of(found.failures[0].kind)
        row = found.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", row.size_bytes or 0)

    async def mkdir(self, path: str) -> Errno | None:
        made = await self.verb("mkdir", path)
        return errno_of(made.failures[0].kind) if made.failures else None

    async def remove(self, path: str) -> Errno | None:
        path = normalize_path(path)
        body = self.bodies.pop(path, None)
        if body is not None and body.guard == "absent":
            return None
        return await self.gone(path, "file", Errno.EISDIR)

    async def rmdir(self, path: str) -> Errno | None:
        return await self.gone(normalize_path(path), "directory", Errno.ENOTDIR)

    async def gone(self, path: str, kind: str, other: Errno) -> Errno | None:
        found = await self.verb("stat", path, columns=frozenset({"kind", "version"}))
        if found.failures:
            return errno_of(found.failures[0].kind)
        if found.rows[0].kind != kind:
            return other
        vid = self.seen.get(path, found.rows[0].vid) if kind == "file" else None
        if vid == "absent":
            return Errno.ESTALE
        answer = await self.verb("delete", path, cascade=False, if_vid=vid)
        if answer.failures:
            return errno_of(answer.failures[0].kind)
        self.seen[path] = "absent"
        self.made.discard(path)
        self.folders.discard(path)
        return None

    async def rename(self, old: str, new: str) -> Errno | None:
        old, new = normalize_path(old), normalize_path(new)
        body = self.bodies.get(old)
        if body is not None:
            failed = await self.commit(body)
            if failed:
                return failed
        source, there = self.seen.get(old), self.seen.get(new)
        mine = old in self.made
        if not mine or there in (None, "absent"):
            over: dict = {} if mine or there == "absent" else {"replace": True, "if_dest_vid": there}
            moved = await self.verb("move", old, new, if_vid=source, **over, keep=not mine)
            if not moved.failures:
                self.bodies.pop(new, None)
                self.seen[old], self.seen[new] = "absent", moved.rows[0].vid
                if mine:
                    self.made.remove(old)
                    self.made.add(new)
                if body is not None:
                    self.bodies[new] = self.bodies.pop(old)
                    body.path, body.guard = new, moved.rows[0].vid
                return None
            kind = str(moved.failures[0].kind)
            if there == "absent" and kind == "vfs.exists":
                return Errno.ESTALE
            if not mine or kind != "vfs.exists":
                return errno_of(kind, moved.failures[0].data)
        copied = await self.verb("copy", old, new, replace=True, if_vid=source, if_dest_vid=there)
        if copied.failures:
            return errno_of(copied.failures[0].kind, copied.failures[0].data)
        self.bodies.pop(new, None)
        self.seen[new] = copied.rows[0].vid
        await self.verb("delete", old, cascade=False, if_vid=source)
        self.seen[old] = "absent"
        self.made.discard(old)
        if body is not None:
            self.bodies[new] = self.bodies.pop(old)
            body.path, body.guard = new, copied.rows[0].vid
        return None

    async def set_times(self, request: dict) -> Any:
        found = await self.stat_path("/" + (request["path"] or "")) if request["path"] is not None else None
        return found if isinstance(found, Errno) else None


async def go(label: str, router: Any, program: str, args: list[str], *, hook: Any = None, **limits: Any) -> Files:
    files = Files(router, hook)
    done = await wasiverse.run_async(program, args, mounts=[Mount(files, "/", writable=True)], cwd="/work", **limits)
    err = done.stderr.decode().strip().splitlines()[-1:] or ""
    print(f"--- {label}\n    exit {done.exit_code} stopped {done.stopped!r} stdout {done.stdout.decode()!r} stderr {err!r}")
    own = [v for v in files.verbs if any(str(p).startswith("/work") for p in v[1:])]
    print(f"    verbs {dict(Counter(v[0] for v in own))}: {own if len(own) < 12 else '...'}")
    if files.refusals or done.files.faults:
        print(f"    refused {files.refusals} faults {done.files.faults}")
    return files


async def store(fs: AsyncVirtualFileSystem, *paths: str) -> None:
    for path in paths:
        read = await fs.read(path, columns=BODY | {"executable"}, authority=SYSTEM)
        if read.failures:
            print(f"    {path}: absent")
            continue
        row = read.rows[0]
        kept = len((await fs.versions(path, authority=SYSTEM)).rows)
        text = row.content if row.source == "text" else f"{len(row.data)} bytes"
        print(f"    {path}: v{row.version}, {kept} versions, {row.source}, executable {row.executable}: {text[:80]!r}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.cli("true", authority=SYSTEM)
    await fs.write(path="/work/a.txt", content="abc\n", parents=True, authority=SYSTEM, executable=True)
    await fs.write(path="/ro/r.txt", content="r\n", parents=True, authority=SYSTEM)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/work", "ann", "read_write", authority=SYSTEM)
    await fs.grant("/ro", "ann", "read", authority=SYSTEM)
    await fs.write(path="/adds/log", content="theirs\n", parents=True, authority=SYSTEM)
    await fs.grant("/adds", "ann", "add", authority=SYSTEM)
    await fs.write(path="/shared/s.txt", content="theirs\n", parents=True, authority=SYSTEM)
    await fs.grant("/shared", "ann", "contribute", authority=SYSTEM)

    def another(path: str, text: str, **kw: Any) -> Any:
        return lambda: fs.write(path=path, content=text, authority=SYSTEM, **kw)

    def py(label: str, code: str, **kw: Any) -> Any:
        return go(f"python: {label}", kw.pop("router", fs), "python", ["-c", code], **kw)

    rewrite = "s=open('a.txt').read()\nwith open('a.txt','w') as f: f.write(s.upper())"
    await py("read, then rewrite", rewrite)
    await store(fs, "/work/a.txt")
    await py("read, then rewrite, another caller's write in between", rewrite, hook=another("/work/a.txt", "theirs\n"))
    await store(fs, "/work/a.txt")
    await py("open to write and write nothing", "open('e.txt','w').close()")
    await store(fs, "/work/e.txt")
    await py("append, another caller's append in between, then a rewrite",
             "open('a.txt').read()\nwith open('a.txt','a') as f: f.write('mine\\n')\ntry: open('a.txt','w')\nexcept OSError as e: print(e)",
             hook=another("/work/a.txt", "theirs too\n", append=True))
    await store(fs, "/work/a.txt")
    await py("append to a file that is absent, nothing written", "open('log','a').close()")
    await store(fs, "/work/log")
    await py("a reader opened before a write in the middle", "r=open('a.txt','rb',buffering=0); w=open('a.txt','r+b'); w.seek(1); "
             "w.write(b'__'); w.close(); print(r.read(6), open('a.txt','rb').read(6))")
    await py("write, flush, stat and read back before the close",
             "import os; f=open('p','w'); f.write('abc'); f.flush(); print(os.stat('p').st_size, open('p').read()); f.close()")
    await py("remove while open, then write and close", "import os; f=open('p','w'); os.remove('p'); f.write('x'); f.close()")
    await store(fs, "/work/p")
    await py("remove while open a file never written to the store", "import os; f=open('zz','w'); f.write('x'); os.remove('zz'); f.close()")
    await store(fs, "/work/zz")
    await py("rename while open, then write and close", "import os; f=open('t','w'); f.write('1'); os.rename('t','u'); f.write('2'); f.close()")
    await store(fs, "/work/t", "/work/u")
    await py("save by a temporary file and os.replace, the target never read", "import os\nwith open('.tmp','w') as f: f.write('new body\\n')\nos.replace('.tmp','a.txt')")
    await store(fs, "/work/a.txt", "/work/.tmp")
    await py("a missing folder, a read-only file, a folder with no right to create",
             "for p in ('no/x', '/ro/r.txt', '/ro/new', '/hidden/x'):\n  try: open(p,'w')\n  except OSError as e: print(e)")
    await py("at the rung `add`: append to another's file, overwrite it, make a file, overwrite it",
             "with open('/adds/log','a') as f: f.write('mine\\n')\ntry: open('/adds/log','w')\nexcept OSError as e: print(e)\n"
             "for i in '12':\n  with open('/adds/own','w') as f: f.write(i)")
    await store(fs, "/adds/log", "/adds/own")
    save = "import os\nwith open('/shared/.t','w') as f: f.write('ann\\n')\nos.replace('/shared/.t','/shared/s.txt')"
    files = await py("at the rung `contribute`: save by a temporary file over another's file, never read", save)
    print("    ", files.verbs)
    await store(fs, "/shared/s.txt", "/shared/.t")
    for rung in ("adds", "shared"):
        await fs.write(path=f"/{rung}/mine", content="m", authority=ANN)
        await fs.write(path=f"/{rung}/other", content="o", authority=SYSTEM)
        held = await fs.move(f"/{rung}/mine", f"/{rung}/other", replace=True, if_dest_vid="absent", authority=ANN)
        plain = await fs.move(f"/{rung}/mine", f"/{rung}/other", authority=ANN)
        print(f"    /{rung}: a move onto another's file, replacing under `absent` {[str(f.kind) for f in held.failures]}, "
              f"not replacing {[str(f.kind) for f in plain.failures]}")
    await go("node: writeFileSync into a missing folder", fs, "node", ["-e", "require('fs').writeFileSync('no/x','1')"])
    await py("bytes, text with a NUL, text", "open('b1','wb').write(b'\\xff'); open('b2','w').write('a\\0b'); open('b3','wb').write('h\\u00e9'.encode())")
    await store(fs, "/work/b1", "/work/b2", "/work/b3")
    await py("two files closed, one open, then out of fuel", "open('k1','w').write('1'); open('k2','w').write('2'); f=open('k3','w'); f.write('3'); f.flush()\nwhile True: pass", max_fuel=2_000_000_000)
    await store(fs, "/work/k1", "/work/k2", "/work/k3")
    files = Files(fs)
    loop = "open('c1','w').write('1'); f=open('c2','w'); f.write('2'); f.flush(); r=open('a.txt')\nwhile True: pass"
    task = asyncio.ensure_future(wasiverse.run_async(
        "python", ["-c", loop], mounts=[Mount(files, "/", writable=True)], cwd="/work"))
    while ("read", "/work/a.txt") not in files.verbs:
        await asyncio.sleep(0.05)
    task.cancel()
    ended = (await asyncio.gather(task, return_exceptions=True))[0]
    print(f"--- python: cancelled with one file closed and one open: {type(ended).__name__}, commit flags {files.closes}, "
          f"handles left {sum(h is not None for h in files.handles.values())}")
    await store(fs, "/work/c1", "/work/c2")
    files = await py("1,000 new files in one folder", "for i in range(1000):\n  with open(f'm{i}','w') as f: f.write('x')", max_file_calls=100_000)
    print(f"    {len(files.verbs)} verb calls in all")
    await fs.write(path="/work/a.txt", content="abc\n", authority=SYSTEM)
    await go("sed -i", fs, "sed", ["-i", "s/abc/ABC/", "a.txt"])
    await store(fs, "/work/a.txt")
    await go("perl -pi", fs, "perl", ["-pi", "-e", "s/ABC/xyz/", "a.txt"])
    await store(fs, "/work/a.txt")
    await go("awk: print > file", fs, "awk", ['BEGIN { print "x" > "out.txt"; print "y" >> "out.txt" }'])
    await store(fs, "/work/out.txt")
    await go("sqlite3: a table and a row", fs, "sqlite3", ["x.db", "create table t(a); insert into t values (1);"])
    await store(fs, "/work/x.db", "/work/x.db-journal")
    await go("sqlite3: read it back", fs, "sqlite3", ["x.db", "select a from t;"])

    print("\n=== through a session, in a turn")
    await fs.write(path="/work/a.txt", content="one\n", authority=SYSTEM)
    await fs.write(path="/work/gone.txt", content="gone\n", authority=SYSTEM)
    handle = await fs.session("s", principal="ann")
    first = await handle.start_turn("t1")
    await handle.read("/work/a.txt")
    turn = await handle.start_turn("t2")
    guard = Guard(fs, fs._kernel_store, handle._ref, fs._stamp_meter, write_guard=True, turn_number=turn.number)
    label = SessionLabel(handle._ref.owner_id, "s", turn.id, turn.number)
    with session_scope(label, kernel=fs):
        await py("save by a temporary file over a file a line read", "import os\nwith open('.t','w') as f: f.write('two\\n')\nos.replace('.t','a.txt')", router=guard)
        await py("more changes", "import os; os.mkdir('sd'); open('sd/n','w').write('n'); os.remove('gone.txt'); open('u','a').write('more')", router=guard)
    await store(fs, "/work/a.txt", "/work/sd/n", "/work/gone.txt", "/work/u")
    back = await handle.rewind(before_turn="t2", files=True)
    print(f"--- rewind before t2: turns {first.number}, {turn.number}; files put back {sorted(str(r.path) for r in back.files.rows)}")
    await store(fs, "/work/a.txt", "/work/sd/n", "/work/gone.txt", "/work/u")
    turn = await handle.start_turn("t3")
    guard = Guard(fs, fs._kernel_store, handle._ref, fs._stamp_meter, write_guard=True, turn_number=turn.number)
    await handle.read("/work/a.txt")
    await fs.write(path="/work/a.txt", content="theirs\n", authority=SYSTEM)
    await py("a blind overwrite of a file changed since the session read it", "with open('a.txt','w') as f: f.write('mine')", router=guard)
    await store(fs, "/work/a.txt")
    try:
        await handle.rewind(before_turn="t1", files=True)
    except VFSError as error:
        print("rewind refused:", type(error).__name__)


asyncio.run(main())
