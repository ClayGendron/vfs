"""A prototype of part 4's write half over vfs's verbs, run by real programs on wasiverse 0.1.0.

Run from the repository root, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The provider and the guard are throwaway sketches of the decisions, not vfs code, on SQLite in memory. An open to
read reads the whole body, where part 3 reads a window; a handle opened to write reads windows as decided. It counts and prints; it times nothing and asserts nothing.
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
    """The guard with the keywords part 4 adds: a given vid, or `absent`, is held to the stamp, then sent."""

    async def _given(self, op: str, given: dict[str, str | None], kw: dict) -> object:
        held = await self._held(op, [normalize_path(p) for p in given], None, kw.get("authority"))
        if isinstance(held, Rows):
            return held
        for path, vid in given.items():
            stamp = held.vids.get(normalize_path(path))
            if stamp is not None and vid not in (None, stamp):
                return refused(op, classified(ErrorKind.changed, normalize_path(path)))
        return {p: vid if vid is not None else held.vids.get(normalize_path(p)) for p, vid in given.items()}

    async def write(self, entries: Any = None, *, path: Any = None, if_vid: Any = None, **kw: Any) -> Any:
        if if_vid is None:
            return await super().write(entries, path=path, **kw)
        vids = await self._given("write", {path: if_vid}, kw)
        if isinstance(vids, Rows):
            return vids
        result = _worded(await self._fs.write(path=path, if_vid=vids[path], **kw), vids)
        return await self._left(result, None, appended=bool(kw.get("append")))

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


WINDOW = 1 << 20


@dataclass
class Body:
    """One path's pending body: `data` once whole, `tail` the unsent bytes while the program only appended."""

    path: str
    guard: str | None
    size: int
    data: bytearray | None = None
    tail: bytearray | None = None
    changed: bool = False
    exclusive: bool = False
    writers: int = 0
    mixed: bool = False
    shown: bool = False
    failed: tuple[Errno, str] | None = None
    told: bool = False

    def __len__(self) -> int:
        return len(self.data) if self.data is not None else self.size + len(self.tail or b"")

    @property
    def held(self) -> int:
        return len(self.data or b"") + len(self.tail or b"")


@dataclass
class Handle:
    path: str
    body: Body | None = None
    whole: bytes = b""
    writes: bool = False
    folder: bool = False
    sink: bool = False
    vid: str | None = None
    window: tuple[int, bytes] = (0, b"")


@dataclass
class Files:
    """The write half of the decisions, over a router of verbs; `windows` is where a pinned read goes."""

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
    hold_bytes: int = 64 << 20
    windows: Any = None

    async def verb(self, name: str, *args: Any, keep: bool = True, on: Any = None, **kw: Any) -> Any:
        self.verbs.append((name, *args, *([kw["path"]] if "path" in kw else [])))
        answer = await getattr(on or self.router, name)(*args, authority=ANN, **kw)
        if answer.failures and keep and name not in ("stat", "read", "ls"):
            self.refusals.append((name, str(answer.failures[0].kind)))
        return answer

    def hold(self, handle: Handle) -> int:
        self.handles[len(self.handles) + 1] = handle
        return len(self.handles)

    def errno(self, answer: Any, *sent: str) -> Errno:
        """The errno of a refused change; `not_found` at a path sent with a vid is a file that has gone."""
        fact = answer.failures[0]
        if str(fact.kind) == "vfs.not_found" and str(fact.path) in sent:
            return Errno.ESTALE
        return errno_of(fact.kind, fact.data)

    # --- opens -----------------------------------------------------------

    async def open(self, path: str, **f: Any) -> Any:
        path = normalize_path(path)
        if f["access"] == "ro" and not (f["create"] or f["truncate"]):
            return await self.open_to_read(path)
        if path == "/dev/null":
            if f["create"] and f["exclusive"]:
                return Errno.EEXIST
            return self.hold(Handle(path, sink=True)), Stat("file", 0)
        body = self.bodies.get(path)
        if body is None:
            body = await self.find(path, f)
            if isinstance(body, Errno):
                return body
            self.bodies[path] = body
        elif f["create"] and f["exclusive"]:
            return Errno.EEXIST
        elif f["truncate"] and self.stale(body):
            return Errno.ESTALE
        if f["truncate"]:
            self.cut_to_nothing(body)
        body.writers += 1
        return self.hold(Handle(path, body, writes=True)), Stat("file", len(body))

    def stale(self, body: Body) -> bool:
        """Whether a body may not be replaced whole: others' bytes are in it, or the record names another version."""
        if self.bodies.get(body.path, body) is not body:
            return False
        return body.mixed or self.seen.get(body.path, body.guard) != body.guard

    async def find(self, path: str, f: dict) -> Body | Errno:
        adds = f["append"] and not f["truncate"] and not f["exclusive"]
        tail = bytearray() if adds else None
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
            body = Body(path, "absent", 0, bytearray(), tail, True, f["exclusive"])
            return Errno.ESTALE if not adds and self.stale(body) else body
        row = found.rows[0]
        if row.kind == "directory":
            return Errno.EISDIR
        if f["create"] and f["exclusive"]:
            return Errno.EEXIST
        body = Body(path, row.vid, row.size_bytes or 0, tail=tail)
        if adds:
            return body
        if row.can_write is not True:
            return Errno.EACCES
        if row.vid is None:
            return Errno.ENOTSUP
        return Errno.ESTALE if self.stale(body) else body

    async def open_to_read(self, path: str) -> Any:
        body = self.bodies.get(path)
        if body is not None and body.changed:
            return self.hold(Handle(path, body)), Stat("file", len(body))
        read = await self.verb("read", path, columns=frozenset({"content", "source", "version"}))
        if read.failures:
            fact = read.failures[0]
            if str(fact.kind) == "vfs.wrong_kind":
                return self.hold(Handle(path, folder=True)), Stat("dir")
            if str(fact.kind) == "vfs.not_found":
                self.seen[path] = "absent"
            return errno_of(fact.kind)
        vid = self.seen[path] = read.rows[0].vid
        whole = await self.stored(path, read)
        return self.hold(Handle(path, whole=whole, vid=vid)), Stat("file", len(whole))

    async def stored(self, path: str, read: Any) -> bytes:
        if read.rows[0].source == "bytes":
            read = await self.verb("read", path, columns=frozenset({"data", "source", "version"}))
            return bytes(read.rows[0].data)
        return read.rows[0].content.encode()

    # --- the body --------------------------------------------------------

    async def fetch(self, body: Body, offset: int, *, shown: bool) -> tuple[int, bytes] | Errno:
        """The window of the stored body that holds *offset*, at the version its guard names.

        The first window a program is shown is the router's read, so a session is stamped with it, and the body
        stands on the version it answers. Every other goes past the session's guard and must be of that version.
        """
        first = shown and not body.shown
        if body.mixed and not first:
            return Errno.ESTALE
        begin = offset - offset % WINDOW
        for column in ("content", "data"):
            read = await self.verb(
                "read",
                body.path,
                columns=frozenset({column, "source", "version", "size_bytes"}),
                range=(begin, WINDOW),
                on=self.router if first else self.windows or self.router,
            )
            if read.failures or not (first or read.rows[0].vid == body.guard):
                return Errno.ESTALE
            row = read.rows[0]
            if first:
                body.guard, body.size, body.mixed, body.shown, first = row.vid, row.size_bytes or 0, False, True, False
            if shown:
                self.seen[body.path] = body.guard
            if (row.source == "bytes") == (column == "data"):
                return row.range_start or 0, bytes(row.data) if column == "data" else (row.content or "").encode()
        return Errno.EIO

    async def gather(self, body: Body, held: Handle, *, shown: bool) -> Errno | None:
        """Hold the stored body whole, with the unsent tail after it, from the window *held* has and those it lacks."""
        if body.data is not None:
            return None
        if self.over(body.size):
            return Errno.EFBIG
        whole = bytearray()
        window: Any = held.window
        while len(whole) < body.size or (shown and not body.shown):
            if not window[0] <= len(whole) < window[0] + len(window[1]):
                window = await self.fetch(body, len(whole), shown=shown)
                if isinstance(window, Errno):
                    return window
                if self.over(body.size):
                    return Errno.EFBIG
            start, piece = window
            if start + len(piece) <= len(whole) < body.size:
                return Errno.EIO
            whole += piece[len(whole) - start :]
        body.data = whole + (body.tail or b"")
        return None

    def over(self, more: int) -> bool:
        bodies = {id(h.body): h.body for h in self.handles.values() if h is not None and h.body is not None}
        return sum(body.held for body in bodies.values()) + more > self.hold_bytes

    def fail(self, body: Body, errno: Errno) -> Errno:
        body.failed = body.failed or (errno, "vfs.budget_exhausted" if errno is Errno.EFBIG else str(errno.name))
        return errno

    def change(self, body: Body) -> None:
        """Mark a change: every handle of the body, and each reader of the version it stands on, now reads the body."""
        body.changed = True
        for held in self.handles.values():
            if held is None:
                continue
            if held.body is body:
                held.window = (0, b"")
            elif held.body is None and held.path == body.path and held.vid is not None and held.vid == body.guard:
                held.body, held.whole, body.shown = body, b"", True

    def cut_to_nothing(self, body: Body) -> None:
        body.data, body.tail, body.failed = bytearray(), None, None
        self.change(body)

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> Any:
        held = self.handles[handle]
        body = held.body
        if held.sink:
            return b""
        if body is None:
            return held.whole[offset : offset + max_bytes]
        if body.data is None and body.changed:
            failed = await self.gather(body, held, shown=True)
            if failed:
                return failed
        if body.data is not None:
            return bytes(body.data[offset : offset + max_bytes])
        if offset >= body.size:
            return b""
        start, window = held.window
        if not start <= offset < start + len(window):
            fetched = await self.fetch(body, offset, shown=True)
            if isinstance(fetched, Errno):
                return fetched
            held.window = start, window = fetched
        return window[offset - start : offset - start + max_bytes]

    async def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> Any:
        if self.hook is not None:
            hook, self.hook = self.hook, None
            await hook()
        if self.handles[handle].sink:
            return len(data)
        body = self.handles[handle].body
        if body.failed:
            return body.failed[0]
        if append and body.tail is not None:
            if self.over(len(data) * (2 if body.data is not None else 1)):
                return self.fail(body, Errno.EFBIG)
            body.tail.extend(data)
            if body.data is not None:
                body.data.extend(data)
        else:
            failed = await self.whole(self.handles[handle])
            if failed:
                return failed
            at = len(body.data) if append else offset
            if self.over(max(0, at + len(data) - len(body.data))):
                return self.fail(body, Errno.EFBIG)
            body.data.extend(b"\0" * (at - len(body.data)))
            body.data[at : at + len(data)] = data
            body.tail = None
        self.change(body)
        return len(data)

    async def whole(self, held: Handle) -> Errno | None:
        """Make ready to change a body in the middle: the record is looked at, then the stored body is held."""
        body = held.body
        if body.tail is not None and self.stale(body):
            return self.fail(body, Errno.ESTALE)
        failed = await self.gather(body, held, shown=False)
        return self.fail(body, failed) if failed else None

    async def set_size(self, handle: int, size: int) -> Any:
        if self.handles[handle].sink:
            return None
        body = self.handles[handle].body
        if size == 0:
            if self.stale(body):
                return self.fail(body, Errno.ESTALE)
            return self.cut_to_nothing(body)
        if body.failed:
            return body.failed[0]
        failed = await self.whole(self.handles[handle])
        if failed:
            return failed
        if self.over(max(0, size - len(body.data))):
            return self.fail(body, Errno.EFBIG)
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

    # --- commits ---------------------------------------------------------

    async def commit(self, body: Body) -> Errno | None:
        if self.bodies.get(body.path) is not body:
            return None
        if body.failed:
            if not body.told:
                self.refusals.append(("not saved", body.failed[1]))
                body.told = True
            return body.failed[0]
        if not body.changed:
            return None
        sent = bytes(body.data if body.tail is None else body.tail)
        try:
            text: dict = {"data": sent} if b"\0" in sent else {"content": sent.decode()}
        except UnicodeDecodeError:
            text = {"data": sent}
        return await (self.commit_whole(body, text) if body.tail is None else self.commit_tail(body, text))

    async def commit_whole(self, body: Body, text: dict) -> Errno | None:
        answer = await self.verb("write", path=body.path, **text, if_vid=body.guard)
        if answer.failures:
            if str(answer.failures[0].kind) == "vfs.exists":
                return Errno.EEXIST if body.exclusive else Errno.ESTALE
            return self.errno(answer, *([body.path] if body.guard != "absent" else []))
        row = answer.rows[0]
        if row.status == "created":
            self.made.add(body.path)
        self.seen[body.path] = body.guard = row.vid
        body.changed, body.exclusive, body.size = False, False, len(body.data)
        return None

    async def commit_tail(self, body: Body, text: dict) -> Errno | None:
        """Send appended bytes under the guard first; refused, send them bare, since an append must land."""
        guarded = not body.mixed and body.guard not in (None, "absent")
        answer = None
        if guarded:
            answer = await self.verb("write", path=body.path, **text, append=True, if_vid=body.guard, keep=False)
            if answer.failures:
                kind = str(answer.failures[0].kind)
                if not kind.startswith("vfs.conflict") and self.errno(answer, body.path) is not Errno.ESTALE:
                    self.refusals.append(("write", kind))
                    return self.errno(answer, body.path)
                body.mixed, guarded, answer = True, False, None
        if answer is None:
            answer = await self.verb("write", path=body.path, **text, append=True)
        if answer.failures:
            return self.errno(answer)
        row = answer.rows[0]
        if row.status == "created":
            self.made.add(body.path)
        if guarded or (body.guard == "absent" and row.status == "created"):
            if not guarded or self.seen.get(body.path) == body.guard:
                self.seen[body.path] = row.vid
            body.guard = row.vid
        else:
            body.mixed, body.data = True, None
        body.tail, body.changed, body.size = bytearray(), False, row.size_bytes or 0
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
        if commit and (held.body.changed or held.body.failed):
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

    # --- names -----------------------------------------------------------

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
            return self.errno(answer, *([path] if vid else []))
        self.seen[path] = "absent"
        self.made.discard(path)
        self.folders.discard(path)
        return None

    async def rename(self, old: str, new: str) -> Errno | None:
        old, new = normalize_path(old), normalize_path(new)
        if old == new:
            found = await self.stat_path(old)
            return found if isinstance(found, Errno) else None
        body = self.bodies.get(old)
        if body is not None:
            failed = await self.commit(body)
            if failed:
                return failed
        source, there = self.seen.get(old), self.seen.get(new)
        sent = [path for path, vid in ((old, source), (new, there)) if vid not in (None, "absent")]
        mine = old in self.made
        if not mine or there in (None, "absent"):
            over: dict = {} if mine or there == "absent" else {"replace": True, "if_dest_vid": there}
            moved = await self.verb("move", old, new, if_vid=source, **over, keep=not mine)
            if not moved.failures:
                self.carry(old, new, moved.rows[0], mine)
                return None
            kind = str(moved.failures[0].kind)
            if there == "absent" and kind == "vfs.exists":
                return Errno.ESTALE
            if not mine or kind != "vfs.exists":
                return self.errno(moved, *sent)
        copied = await self.verb("copy", old, new, replace=True, if_vid=source, if_dest_vid=there)
        if copied.failures:
            return self.errno(copied, *sent)
        self.bodies.pop(new, None)
        self.seen[new] = copied.rows[0].vid
        await self.verb("delete", old, cascade=False, if_vid=source)
        self.seen[old] = "absent"
        self.made.discard(old)
        if body is not None:
            self.bodies[new] = self.bodies.pop(old)
            body.path, body.guard = new, copied.rows[0].vid
        return None

    def carry(self, old: str, new: str, row: Any, mine: bool) -> None:
        """Follow a landed move: the keys at or beneath the new name go, and those of the old name take their place."""

        def under(path: str, root: str) -> bool:
            return path == root or path.startswith(root + "/")

        for keyed in (self.seen, self.bodies):
            for path in [path for path in keyed if under(path, new)]:
                del keyed[path]
            for path in [path for path in keyed if under(path, old)]:
                keyed[new + path.removeprefix(old)] = keyed.pop(path)
        for path, body in self.bodies.items():
            body.path = path
        made = {path for path in self.made if not under(path, new)}
        self.made = {new + path.removeprefix(old) if under(path, old) else path for path in made}
        self.folders = {path for path in self.folders if not (under(path, old) or under(path, new))}
        if row.kind == "file":
            self.seen[old], self.seen[new] = "absent", row.vid
            if new in self.bodies:
                self.bodies[new].guard = row.vid

    async def set_times(self, request: dict) -> Any:
        found = await self.stat_path("/" + (request["path"] or "")) if request["path"] is not None else None
        return found if isinstance(found, Errno) else None


async def go(label: str, router: Any, program: str, args: list[str], *, hook: Any = None, **limits: Any) -> Files:
    files = Files(router, hook, windows=getattr(router, "_fs", None), hold_bytes=limits.pop("hold_bytes", 64 << 20))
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

    async def put(path: str, text: str) -> None:
        await fs.write(path=path, content=text, authority=SYSTEM)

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
    for then in ("open('log','w').close()", "import os; os.replace('log','log.1')", "import os; os.remove('log')"):
        await fs.write(path="/work/log", content="one\n", authority=SYSTEM)
        await py(f"read, append, then {then}", f"open('log').read()\nwith open('log','a') as f: f.write('two\\n')\n{then}")
    await py("four appends in one open, another caller's append after the first",
             "f=open('a.txt','ab',buffering=0)\nimport os\nfor i in range(4): f.write(b'x\\n'); os.fsync(f.fileno())",
             hook=another("/work/a.txt", "theirs three\n", append=True))
    await fs.write(path="/work/a.txt", content="theirs\ntheirs too\nmine\n", authority=SYSTEM)
    await py("append to a file that is absent, nothing written", "open('log','a').close()")
    await store(fs, "/work/log")
    await py("a reader opened before a write in the middle", "r=open('a.txt','rb',buffering=0); w=open('a.txt','r+b'); w.seek(1); "
             "w.write(b'__'); w.close(); print(r.read(6), open('a.txt','rb').read(6))")
    await fs.write(path="/work/big.txt", content="abcdefgh" * 393_216, authority=SYSTEM)
    await py("open 3 MiB `r+` and read 100 bytes in two places, holding at most 1 MiB",
             "f=open('big.txt','r+b',buffering=0); f.read(100); f.seek(2<<20); print(len(f.read(100))); f.close()", hold_bytes=1 << 20)
    await fs.write(path="/work/good.txt", content="good bytes", authority=SYSTEM)
    await go("perl: 300,000 bytes over a good file, holding at most 100,000", fs, "perl",
             ["-e", "open(F, '>', 'good.txt'); print F 'x' x 300000; close F; print 'saved'"], hold_bytes=100_000)
    await store(fs, "/work/good.txt")
    await py("the same", "open('good.txt','w').write('x'*300000)", hold_bytes=100_000)
    await py("a rename into a missing folder", "import os\nopen('t9','w').close()\ntry: os.replace('t9','no/x')\nexcept OSError as e: print(e)")
    await py("/dev/null", "import os; print(open(os.devnull,'w').write('x'))")
    await go("awk: /dev/null", fs, "awk", ['BEGIN { print "x" > "/dev/null" }'])
    await go("node: /dev/null", fs, "node", ["-e", "require('fs').writeFileSync('/dev/null','x')"])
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
    await handle.read("/work/u")
    await fs.delete("/work/u", authority=SYSTEM)
    await py("a blind write of a file the session read and another caller deleted", "with open('u','w') as f: f.write('mine')", router=guard)
    await store(fs, "/work/u")
    await fs.write(path="/work/sl", content="one\n", authority=SYSTEM)
    await py("read, append, rewrite through the session", "open('sl').read()\nwith open('sl','a') as f: f.write('two\\n')\nwith open('sl','w') as f: f.write('three\\n')", router=guard)
    await store(fs, "/work/sl")
    await fs.write(path="/work/big.txt", content="abcdefgh" * 393_216, authority=SYSTEM)
    await handle.read("/work/big.txt")
    await put("/work/ed", "one\n")
    await handle.read("/work/ed")
    await put("/work/ed", "their two\n")
    edit = "f=open('ed','r+')\nt=f.read()\nf.seek(0)\nf.write(t.upper())\nf.close()"
    await py("an edit through `r+` of a file changed since a line of the session read it", edit, router=guard)
    await store(fs, "/work/ed")
    await put("/work/ed", "their three\n")
    await py("the same with nothing read", "f=open('ed','r+')\nf.write('MINE')\nf.close()", router=guard)
    await store(fs, "/work/ed")
    await handle.read("/work/big.txt")
    await py("`r+` of 3 MiB, one window read, another caller's rewrite, a read of the next",
             "f=open('big.txt','r+b',buffering=0); f.read(10); w=open('zz9','w'); w.write('1'); w.close(); f.seek(1<<20)\n"
             "try: f.read(10)\nexcept OSError as e: print(e)", router=guard, hook=another("/work/big.txt", "THEIRS " * 300_000))
    after = await handle.write(path="/work/big.txt", content="mine")
    print("    the session's own write afterwards:", [str(f.kind) for f in after.failures])
    try:
        await handle.rewind(before_turn="t1", files=True)
    except VFSError as error:
        print("rewind refused:", type(error).__name__)


asyncio.run(main())
