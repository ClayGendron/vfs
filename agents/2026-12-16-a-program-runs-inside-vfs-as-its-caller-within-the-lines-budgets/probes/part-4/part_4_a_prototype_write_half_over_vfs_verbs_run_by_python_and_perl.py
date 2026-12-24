"""A prototype of part 4's write half over vfs's verbs, run by the built wasiverse's Python and Perl.

Nothing is installed. The built wasiverse package is put on the path through a scratch directory holding one
symbolic link to it, and the store is the one part_4_what_a_writable_handle_provider_is_sent_for_each_write.py
makes (Python and Perl at their pinned bytes):

    mkdir -p <scratch>/wv && ln -sfn /home/user/wasi-python/.venv/lib/python3.13/site-packages/wasiverse <scratch>/wv/
    cd /home/user/vfs && PYTHONPATH=<scratch>/wv WASIVERSE_ARTIFACTS=<scratch>/p4store \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 600 uv run --no-sync python <this file>

The provider is a throwaway sketch of the decisions, written in the probe; it is not vfs code. It keeps one
pending body a path for the run, writes it at a close with commit or at a sync, drops it at a close without
commit, and guards each write by the version the run last saw of the path. It counts verb calls; it times nothing.
"""

import asyncio

import wasiverse
from wasiverse import Errno, HandleMount, Stat

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
MIB = 1 << 20
COLS = frozenset({"content", "source", "size_bytes", "version", "content_hash"})
DATA = frozenset({"data", "source", "size_bytes", "version", "content_hash"})
STAT = frozenset({"path", "kind", "size_bytes"})
ERRNO = {"vfs.not_found": Errno.ENOENT, "vfs.permission_denied": Errno.EACCES, "vfs.unauthenticated": Errno.EACCES,
         "vfs.invalid": Errno.EINVAL, "vfs.conflict": Errno.ESTALE, "vfs.conflict.changed": Errno.ESTALE,
         "vfs.exists": Errno.EEXIST, "vfs.not_empty": Errno.ENOTEMPTY, "vfs.cross_mount": Errno.EXDEV,
         "vfs.read_only": Errno.EROFS, "vfs.busy": Errno.EBUSY}
ABSENT = "absent"


def errno_of(res):  # noqa: ANN001, ANN201
    f = res.failures[0]
    kind = str(f.kind.value if hasattr(f.kind, "value") else f.kind)
    if kind == "vfs.wrong_kind":
        return Errno.EISDIR if (f.data or {}).get("kind") == "directory" else Errno.ENOTDIR
    return ERRNO.get(kind, Errno.EIO)


class Pending:
    def __init__(self, path, body, base_vid, exclusive):  # noqa: ANN001
        self.path, self.body, self.guard, self.exclusive = path, body, base_vid, exclusive
        self.dirty, self.handles = False, 0


class Proto:
    """Reads as part 3 decides (a sketch), writes as part 4 decides (a sketch)."""

    def __init__(self, fs, authority, *, on_first_write=None):  # noqa: ANN001
        self.fs, self.who, self.verbs, self.h, self.nxt = fs, authority, [], {}, 1
        self.seen: dict[str, str] = {}
        self.pending: dict[str, Pending] = {}
        self.on_first_write = on_first_write

    def verb(self, name, path):  # noqa: ANN001
        self.verbs.append((name, path))

    async def _whole(self, path):  # noqa: ANN001
        self.verb("read", path)
        r = await self.fs.read(path, columns=COLS, authority=self.who)
        if r.failures:
            return r, None
        row = r.rows[0]
        if row.source == "bytes":
            self.verb("read", path)
            r = await self.fs.read(path, columns=DATA, authority=self.who)
            row = r.rows[0]
            return r, bytearray(row.data)
        return r, bytearray(row.content.encode())

    async def open(self, path, **kw):  # noqa: ANN001
        write = kw["access"] != "ro" or kw["create"] or kw["truncate"] or kw["append"]
        if path in self.pending:
            p = self.pending[path]
            if kw["create"] and kw["exclusive"]:
                return Errno.EEXIST
            if kw["truncate"]:
                p.body, p.dirty = bytearray(), True
            p.handles += 1
            h = self.nxt; self.nxt += 1; self.h[h] = ("file", path, kw["append"])
            return h, Stat("file", len(p.body))
        if kw["directory"] or kw["folder_only"] or path in ("/", "/work"):
            self.verb("stat", path)
            r = await self.fs.stat(path, columns=STAT, authority=self.who)
            if r.failures:
                return errno_of(r)
            h = self.nxt; self.nxt += 1; self.h[h] = ("dir", path, False)
            return h, Stat("dir")
        r, body = await self._whole(path)
        if r.failures:
            e = errno_of(r)
            if e == Errno.ENOENT and write and kw["create"]:
                if path in self.seen and self.seen[path] != ABSENT:
                    return Errno.ESTALE
                p = self.pending[path] = Pending(path, bytearray(), ABSENT, kw["exclusive"])
                p.dirty, p.handles = True, 1
                h = self.nxt; self.nxt += 1; self.h[h] = ("file", path, kw["append"])
                return h, Stat("file", 0)
            return e
        vid = r.rows[0].vid
        if write:
            if kw["create"] and kw["exclusive"]:
                return Errno.EEXIST
            if path in self.seen and self.seen[path] != vid:
                return Errno.ESTALE
            p = self.pending[path] = Pending(path, body, vid, False)
            if kw["truncate"]:
                p.body, p.dirty = bytearray(), True
            p.handles = 1
            self.seen[path] = vid
            h = self.nxt; self.nxt += 1; self.h[h] = ("file", path, kw["append"])
            return h, Stat("file", len(p.body))
        self.seen[path] = vid
        h = self.nxt; self.nxt += 1; self.h[h] = ("ro", path, bytes(body))
        return h, Stat("file", len(body))

    async def read_at(self, h, off, n):  # noqa: ANN001
        kind, path, extra = self.h[h]
        if kind == "ro":
            return extra[off:off + n]
        return bytes(self.pending[path].body[off:off + n])

    async def write(self, h, data, *, offset=None, append=False):  # noqa: ANN001
        _, path, app = self.h[h]
        p = self.pending[path]
        if self.on_first_write and path == self.on_first_write[0]:
            hook, self.on_first_write = self.on_first_write, None
            await hook[1]()
        off = len(p.body) if (append or app or offset is None) else offset
        if off > len(p.body):
            p.body.extend(b"\0" * (off - len(p.body)))
        p.body[off:off + len(data)] = data
        p.dirty = True
        return len(data)

    async def set_size(self, h, size):  # noqa: ANN001
        p = self.pending[self.h[h][1]]
        del p.body[size:]
        p.body.extend(b"\0" * (size - len(p.body)))
        p.dirty = True

    async def set_flags(self, h, *, append=False, nonblock=False):  # noqa: ANN001
        return None

    async def stat_handle(self, h):  # noqa: ANN001
        kind, path, extra = self.h[h]
        if kind == "dir":
            return Stat("dir")
        return Stat("file", len(extra) if kind == "ro" else len(self.pending[path].body))

    async def _commit(self, p):  # noqa: ANN001
        try:
            text = {"content": p.body.decode()}
        except UnicodeDecodeError:
            text = {"data": bytes(p.body)}
        self.verb("write", p.path)
        guard = {"if_vid": ABSENT} if p.guard == ABSENT else {"if_vid": p.guard}
        r = await self.fs.write(path=p.path, **text, **guard, authority=self.who)
        if r.failures:
            e = errno_of(r)
            return Errno.EEXIST if (e == Errno.EEXIST and p.exclusive) else (Errno.ESTALE if e == Errno.EEXIST else e)
        p.guard = self.seen[p.path] = r.rows[0].vid
        p.dirty = False
        return None

    async def sync(self, h, *, data_only=False):  # noqa: ANN001
        kind, path, _ = self.h[h]
        if kind == "file" and self.pending[path].dirty:
            return await self._commit(self.pending[path])
        return None

    async def close(self, h, *, commit=True):  # noqa: ANN001
        kind, path, _ = self.h.pop(h)
        if kind != "file":
            return None
        p = self.pending[path]
        p.handles -= 1
        answer = await self._commit(p) if (commit and p.dirty) else None
        if p.handles == 0:
            del self.pending[path]
        return answer

    async def readdir_page(self, h, cursor=None, max_entries=256):  # noqa: ANN001
        r = await self.fs.ls(self.h[h][1], authority=self.who)
        return [(str(x.path).rsplit("/", 1)[-1], "dir" if x.kind == "directory" else "file") for x in r.rows], None

    async def stat_path(self, path, *, follow_symlinks=True):  # noqa: ANN001
        if path in self.pending:
            return Stat("file", len(self.pending[path].body))
        self.verb("stat", path)
        r = await self.fs.stat(path, columns=STAT, authority=self.who)
        if r.failures:
            return errno_of(r)
        row = r.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", row.size_bytes or 0)

    async def mkdir(self, path):  # noqa: ANN001
        self.verb("mkdir", path)
        r = await self.fs.mkdir(path, authority=self.who)
        return errno_of(r) if r.failures else None

    async def unlink(self, path):  # noqa: ANN001
        self.verb("delete", path)
        vid = self.seen.get(path)
        r = await self.fs.delete(path, cascade=False, if_vid=vid if vid not in (None, ABSENT) else None, authority=self.who)
        if r.failures:
            return errno_of(r)
        self.seen[path] = ABSENT
        return None

    async def rmdir(self, path):  # noqa: ANN001
        self.verb("delete", path)
        r = await self.fs.delete(path, cascade=False, authority=self.who)
        return errno_of(r) if r.failures else None

    async def rename(self, a, b):  # noqa: ANN001
        self.verb("move", f"{a} -> {b}")
        r = await self.fs.move(a, b, replace=True, authority=self.who)
        if r.failures:
            return errno_of(r)
        self.seen.pop(b, None)
        self.seen[a] = ABSENT
        return None

    def set_times(self, req):  # noqa: ANN001
        self.verbs.append(("set_times request", repr(sorted(req))))
        return None


async def run(fs, label, code, **kw):  # noqa: ANN001
    hook = kw.pop("hook", None)
    p = Proto(fs, ANN, on_first_write=hook)
    d = await wasiverse.run_async(["-c", code], program="python", mounts=[HandleMount(p, "/", writable=True)],
                                  deadline_s=120, **kw)
    show(label, d, p)
    return p


def show(label, d, p):  # noqa: ANN001
    print(f"--- {label}")
    print(f"    exit {d.exit_code} trapped {d.trapped!r} stdout {d.stdout.decode()[-200:]!r}")
    if d.stderr:
        print(f"    stderr {d.stderr.decode()[-200:]!r}")
    counts: dict[str, int] = {}
    for name, _ in p.verbs:
        counts[name] = counts.get(name, 0) + 1
    shown = [v for v in p.verbs if not (v[0] in ("stat", "read") and not str(v[1]).startswith("/work"))]
    print(f"    verb calls {counts}; on /work: {shown[:12]}{' ...' if len(shown) > 12 else ''}")


async def state(fs, *paths):  # noqa: ANN001
    out = []
    for path in paths:
        r = await fs.read(path, columns=frozenset({"content", "data", "source", "version"}), authority=SYSTEM)
        if r.failures:
            out.append(f"{path}: absent")
        else:
            row = r.rows[0]
            out.append(f"{path}: v{row.version} {row.source} {row.content if row.content is not None else row.data!r}")
    print("    store:", "; ".join(out))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/a.txt", content="alpha\n", parents=True, authority=SYSTEM)
    await fs.write(path="/readonly/r.txt", content="r\n", parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read_write", authority=SYSTEM)).success
    assert (await fs.grant("/readonly", "ann", "read", authority=SYSTEM)).success

    async def bob_rewrites_a():
        await fs.write(path="/work/a.txt", content="bob was here\n", authority=SYSTEM)

    await run(fs, "read, then rewrite: no other change", "s=open('/work/a.txt').read(); open('/work/a.txt','w').write(s.upper())")
    await state(fs, "/work/a.txt")
    await run(fs, "read, another caller rewrites between the program's write and its close",
              "s=open('/work/a.txt').read()\nf=open('/work/a.txt','w'); f.write(s.lower())\ntry:\n    f.close()\nexcept OSError as e:\n    print('close', e.errno)",
              hook=("/work/a.txt", bob_rewrites_a))
    await state(fs, "/work/a.txt")
    await run(fs, "three files, the third refused at its close",
              "for p in ('/work/one.txt', '/work/two.txt', '/readonly/three.txt'):\n    f = open(p, 'w'); f.write(p)\n    try:\n        f.close()\n    except OSError as e:\n        print(p, e.errno); raise SystemExit(1)")
    await state(fs, "/work/one.txt", "/work/two.txt", "/readonly/three.txt")
    await run(fs, "a closed file, then an open one, then out of fuel",
              "open('/work/kept.txt','w').write('kept')\nf=open('/work/lost.txt','w'); f.write('lost'); f.flush()\nwhile True: pass",
              fuel=2_000_000_000)
    await state(fs, "/work/kept.txt", "/work/lost.txt")
    await run(fs, "an open file, then exit 3", "import sys; f=open('/work/exit3.txt','w'); f.write('x'); f.flush(); sys.exit(3)")
    await state(fs, "/work/exit3.txt")
    await run(fs, "open to write and close with nothing written", "open('/work/empty.txt','w').close()")
    await state(fs, "/work/empty.txt")
    await run(fs, "bytes that are not UTF-8, and UTF-8 bytes", "open('/work/b.bin','wb').write(b'\\xff\\x00'); open('/work/u.txt','wb').write('héllo'.encode())")
    await state(fs, "/work/b.bin", "/work/u.txt")
    await run(fs, "write, flush, then stat and read back before the close",
              "import os; f=open('/work/p.txt','w'); f.write('abc'); f.flush(); print(os.stat('/work/p.txt').st_size, open('/work/p.txt').read()); f.close()")
    await run(fs, "two handles on one path", "f=open('/work/a.txt','r+b'); g=open('/work/a.txt','r+b'); f.write(b'11'); f.flush(); g.write(b'2'); g.flush(); f.close(); g.close(); print(open('/work/a.txt','rb').read())")
    await state(fs, "/work/a.txt")
    await run(fs, "fsync writes once, the close again", "import os; f=open('/work/s.txt','w'); f.write('one'); f.flush(); os.fsync(f.fileno()); f.write('two'); f.close()")
    await state(fs, "/work/s.txt")
    await run(fs, "exclusive create of an existing file", "try:\n    open('/work/a.txt','x')\nexcept OSError as e:\n    print('x', e.errno)")
    await run(fs, "rmdir of a non-empty directory, rename across mounts is not tried here, rename onto a file",
              "import os\nos.mkdir('/work/d'); open('/work/d/f','w').write('f')\ntry: os.rmdir('/work/d')\nexcept OSError as e: print('rmdir', e.errno)\nos.rename('/work/d/f', '/work/one.txt')")
    await state(fs, "/work/one.txt", "/work/d/f")
    await run(fs, "utime", "import os; os.utime('/work/one.txt', (1, 2)); print('utime ok')")
    p = await run(fs, "1,000 new files", "for i in range(1000):\n    open(f'/work/many{i}.txt','w').write('x')")
    print(f"    1,000 new files: {len(p.verbs)} verb calls")
    perl = Proto(fs, ANN)
    d = await wasiverse.run_async(["-pi", "-e", "s/one/ONE/", "/work/one.txt"], program="perl",
                                  mounts=[HandleMount(perl, "/", writable=True)], deadline_s=120)
    show("perl -pi, in place", d, perl)
    await state(fs, "/work/one.txt")


asyncio.run(main())
