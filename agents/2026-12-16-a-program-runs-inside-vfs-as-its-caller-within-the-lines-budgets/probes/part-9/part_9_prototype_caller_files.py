"""A throwaway prototype of parts 3 and 4's provider over vfs's verbs, imported by part 9's probes; it prints nothing.

It is not vfs code. It is a sketch of the decisions the probes need: an open for reading is one `read` of a 1 MiB
window; `stat_path` one `stat`; a page one `ls`; an open to write one `stat`; writes held in memory and committed
as one `write` at a close with commit, carrying the version the run saw (`if_vid`) or `if_absent`. It counts
every provider call wasiverse makes and every verb call it makes, by kind and by path. It runs on the file
system's own loop (no thread hop, which is part 6's).

Run the probes that import it from the vfs checkout with the built wasiverse put on the path through a scratch
directory holding one symbolic link to it:

    mkdir -p <scratch>/wv && ln -sfn /home/user/wasi-python/.venv/lib/python3.13/site-packages/wasiverse <scratch>/wv/
    cd /home/user/vfs && PYTHONPATH=<scratch>/wv:<this folder> WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 900 uv run --no-sync python <probe>
"""

import asyncio
import contextvars
from collections import Counter
from datetime import UTC, datetime, timedelta

from wasiverse import Errno, Stat

WINDOW = 1 << 20
TEXT = frozenset({"content", "source", "size_bytes", "version", "content_hash", "updated_at"})
DATA = frozenset({"data", "source", "size_bytes", "version", "content_hash", "updated_at"})
STAT = frozenset({"path", "kind", "size_bytes", "updated_at"})
WSTAT = frozenset({"kind", "size_bytes", "version", "content_hash", "updated_at", "source"})
LIST = frozenset({"path", "kind"})
ERRNO = {
    "vfs.not_found": Errno.ENOENT, "vfs.permission_denied": Errno.EACCES, "vfs.permission_denied.policy": Errno.EACCES,
    "vfs.unauthenticated": Errno.EACCES, "vfs.invalid": Errno.EINVAL, "vfs.unaddressable": Errno.ENAMETOOLONG,
    "vfs.conflict": Errno.ESTALE, "vfs.conflict.changed": Errno.ESTALE, "vfs.exists": Errno.EEXIST,
}
EPOCH = datetime.fromtimestamp(0, UTC)


def errno_of(res):  # noqa: ANN001, ANN201
    f = res.failures[0]
    kind = str(f.kind.value if hasattr(f.kind, "value") else f.kind)
    if kind == "vfs.wrong_kind":
        return Errno.EISDIR if (f.data or {}).get("kind") == "directory" else Errno.ENOTDIR
    return ERRNO.get(kind, Errno.EIO)


def ns(stamp):  # noqa: ANN001, ANN201
    if stamp is None:
        return 0
    stamp = stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)
    return (stamp - EPOCH) // timedelta(microseconds=1) * 1000


class Opened:
    def __init__(self, path, kind, size=0, vid=None, digest=None, source=None, window=b"", start=0, mtime=0):  # noqa: ANN001, PLR0913
        self.path, self.kind, self.size, self.vid, self.digest = path, kind, size, vid, digest
        self.source, self.window, self.start, self.mtime = source, window, start, mtime
        self.pending: bytearray | None = None
        self.guard: object = None


class CallerFiles:
    """Each file call that needs the store is one verb of `router` as `authority`; every call is recorded."""

    def __init__(self, router, authority, *, verb_budget=None):  # noqa: ANN001
        self.router, self.authority = router, authority
        self.context = contextvars.copy_context()
        self.opens: dict[int, Opened] = {}
        self.next = 1
        self.calls: list[tuple[str, str]] = []  # every provider call: (method, path)
        self.verbs: list[tuple[str, str]] = []  # every verb call: (verb, path)
        self.verb_budget = verb_budget

    def counts(self) -> tuple[Counter, Counter]:
        return Counter(m for m, _ in self.calls), Counter(v for v, _ in self.verbs)

    async def _verb(self, name, path, *args, **kw):  # noqa: ANN001, ANN002, ANN003, ANN202
        if self.verb_budget is not None and len(self.verbs) >= self.verb_budget:
            return None
        self.verbs.append((name, path))
        if name == "write":  # write's first positional is a batch of entries
            coro = self.router.write(path=path, authority=self.authority, **kw)
        else:
            coro = getattr(self.router, name)(path, *args, authority=self.authority, **kw)
        return await asyncio.get_running_loop().create_task(coro, context=self.context.copy())

    def _handle(self, o):  # noqa: ANN001, ANN202
        h = self.next
        self.next += 1
        self.opens[h] = o
        return h, Stat("dir" if o.kind == "dir" else "file", o.size, o.mtime)

    async def open(self, path, *, folder_only, follow_symlinks, create, directory, exclusive, truncate, access, append):  # noqa: ANN001, ANN201, ARG002, PLR0913
        self.calls.append(("open", path))
        if access != "ro" or create or truncate or append or exclusive:
            res = await self._verb("stat", path, columns=WSTAT)
            if res is None:
                return Errno.EDQUOT
            if res.failures:
                e = errno_of(res)
                if e != Errno.ENOENT or not create:
                    return e
                o = Opened(path, "file")
                o.pending, o.guard = bytearray(), "absent"
                return self._handle(o)
            row = res.rows[0]
            if row.kind == "directory":
                return Errno.EISDIR
            o = Opened(path, "file", row.size_bytes or 0, row.vid, row.content_hash, row.source, mtime=ns(row.updated_at))
            o.pending, o.guard = bytearray(), row.vid
            if not truncate:
                return Errno.ENOTSUP  # the probes never rewrite in place
            return self._handle(o)
        if folder_only or directory:
            res = await self._verb("stat", path, columns=STAT)
            if res is None:
                return Errno.EDQUOT
            if res.failures:
                return errno_of(res)
            row = res.rows[0]
            if row.kind != "directory":
                return Errno.ENOTDIR
            return self._handle(Opened(path, "dir", mtime=ns(row.updated_at)))
        res = await self._verb("read", path, columns=TEXT, range=(0, WINDOW))
        if res is None:
            return Errno.EDQUOT
        if res.failures:
            e = errno_of(res)
            if e == Errno.EISDIR:
                return self._handle(Opened(path, "dir"))
            if e == Errno.ENOTDIR:
                st = await self._verb("stat", path, columns=STAT)
                if st is not None and not st.failures and st.rows[0].kind == "directory":
                    return self._handle(Opened(path, "dir"))
            return e
        row = res.rows[0]
        window = b"" if row.content is None else row.content.encode()
        return self._handle(Opened(path, "file", row.size_bytes or 0, row.vid, row.content_hash, row.source,
                                   window, row.range_start or 0, ns(row.updated_at)))

    async def read_at(self, handle, offset, max_bytes):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        self.calls.append(("read_at", o.path))
        if o.kind == "dir":
            return Errno.EISDIR
        if o.pending is not None:
            return bytes(o.pending[offset:offset + max_bytes])
        if offset >= o.size:
            return b""
        end = min(offset + max_bytes, o.size)
        if not (o.window and o.start <= offset and end <= o.start + len(o.window)):
            cols = DATA if o.source == "bytes" else TEXT
            res = await self._verb("read", o.path, columns=cols, range=(offset, WINDOW))
            if res is None:
                return Errno.EDQUOT
            if res.failures:
                return errno_of(res)
            row = res.rows[0]
            if row.content_hash != o.digest:
                return Errno.ESTALE
            body = row.data if o.source == "bytes" else (row.content or "").encode()
            o.window, o.start = body, row.range_start or offset
        return o.window[offset - o.start:end - o.start]

    async def stat_handle(self, handle):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        self.calls.append(("stat_handle", o.path))
        size = len(o.pending) if o.pending is not None else o.size
        return Stat("dir" if o.kind == "dir" else "file", size, o.mtime)

    async def write(self, handle, data, *, offset=None, append=False):  # noqa: ANN001, ANN201, ARG002
        o = self.opens[handle]
        self.calls.append(("write", o.path))
        at = len(o.pending) if offset is None else offset
        o.pending[at:at + len(data)] = data
        return len(data)

    async def close(self, handle, *, commit=True):  # noqa: ANN001, ANN201
        o = self.opens.pop(handle, None)
        self.calls.append(("close", o.path if o else "?"))
        if o is None or o.pending is None or not commit:
            return None
        body = bytes(o.pending)
        guard = {"if_absent": True} if o.guard == "absent" else {"if_vid": o.guard}
        try:
            text = {"content": body.decode()} if b"\0" not in body else {"data": body}
        except UnicodeDecodeError:
            text = {"data": body}
        res = await self._verb("write", o.path, **text, **guard)
        if res is None:
            return Errno.EDQUOT
        return errno_of(res) if res.failures else None

    async def readdir_page(self, handle, cursor=None, max_entries=256):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        self.calls.append(("readdir_page", o.path))
        res = await self._verb("ls", o.path, after=cursor, limit=max_entries, columns=LIST)
        if res is None:
            return Errno.EDQUOT
        if res.failures:
            return errno_of(res)
        ents = [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in res.rows]
        return ents, None if res.next_after is None else str(res.next_after)

    async def stat_path(self, path, *, follow_symlinks=True):  # noqa: ANN001, ANN201, ARG002
        self.calls.append(("stat_path", path))
        res = await self._verb("stat", path, columns=STAT)
        if res is None:
            return Errno.EDQUOT
        if res.failures:
            return errno_of(res)
        row = res.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", row.size_bytes or 0, ns(row.updated_at))

    def readlink(self, req):  # noqa: ANN001, ANN201
        self.calls.append(("readlink", str(req)))
        return Errno.EINVAL

    async def set_flags(self, handle, *, append=False, nonblock=False):  # noqa: ANN001, ANN201, ARG002
        self.calls.append(("set_flags", ""))

    async def sync(self, handle, *, data_only=False):  # noqa: ANN001, ANN201, ARG002
        self.calls.append(("sync", ""))

    async def set_size(self, handle, size):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        self.calls.append(("set_size", o.path))
        del o.pending[size:]

    async def mkdir(self, path):  # noqa: ANN001, ANN201
        self.calls.append(("mkdir", path))
        return Errno.EROFS

    async def unlink(self, path):  # noqa: ANN001, ANN201
        self.calls.append(("unlink", path))
        return Errno.EROFS

    async def rmdir(self, path):  # noqa: ANN001, ANN201
        self.calls.append(("rmdir", path))
        return Errno.EROFS

    async def rename(self, a, b):  # noqa: ANN001, ANN201
        self.calls.append(("rename", a))
        return Errno.EROFS
