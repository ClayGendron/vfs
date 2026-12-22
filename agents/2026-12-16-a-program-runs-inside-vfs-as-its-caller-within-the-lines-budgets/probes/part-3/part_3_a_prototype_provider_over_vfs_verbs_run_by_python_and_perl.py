"""A prototype of part 3's read provider over vfs's verbs, run by the built wasiverse's Python and Perl.

Nothing is installed. The built wasiverse package is put on the path through a scratch directory holding one
symbolic link to it, and the store is the one part_3_what_each_program_asks_a_handle_provider_for.py makes
(Python and Perl at their pinned bytes):

    mkdir -p <scratch>/wv && ln -sfn /home/user/wasi-python/.venv/lib/python3.13/site-packages/wasiverse <scratch>/wv/
    cd /home/user/vfs && PYTHONPATH=<scratch>/wv WASIVERSE_ARTIFACTS=<scratch>/p3store \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 600 uv run --no-sync python <this file>

The provider here is a throwaway sketch of the decisions, written in the probe; it is not vfs code. It runs on
the file system's own loop (no thread hop, which is part 6's), counts the verb calls a policy is shown, and
prints what each program saw. It times nothing.
"""

import asyncio
import contextvars
import hashlib
from datetime import UTC, datetime

import wasiverse
from wasiverse import Errno, HandleMount, Stat

from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, Principal, Step, policy

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CAROL = Authority.of(Principal("carol"))
ANON = Authority.anonymous()
MIB = 1 << 20
WINDOW = MIB
TEXT = frozenset({"content", "source", "size_bytes", "version", "content_hash"})
DATA = frozenset({"data", "source", "size_bytes", "version", "content_hash"})
STAT = frozenset({"path", "kind", "size_bytes", "updated_at"})
LIST = frozenset({"path", "kind"})
ERRNO = {
    "vfs.not_found": Errno.ENOENT, "vfs.permission_denied": Errno.EACCES, "vfs.permission_denied.policy": Errno.EACCES,
    "vfs.unauthenticated": Errno.EACCES, "vfs.invalid": Errno.EINVAL, "vfs.unaddressable": Errno.ENAMETOOLONG,
    "vfs.timeout": Errno.ETIMEDOUT, "vfs.cancelled": Errno.ECANCELED, "vfs.unsupported": Errno.ENOTSUP,
    "vfs.conflict": Errno.ESTALE, "vfs.conflict.changed": Errno.ESTALE,
}
EPOCH = datetime.fromtimestamp(0, UTC)


def errno_of(res, verb):  # noqa: ANN001, ANN201
    kind = str(res.failures[0].kind.value if hasattr(res.failures[0].kind, "value") else res.failures[0].kind)
    if kind == "vfs.wrong_kind":
        return Errno.EISDIR if verb == "read" else Errno.ENOTDIR
    return ERRNO.get(kind, Errno.EIO)


class Open:
    def __init__(self, path, kind, size=0, version=None, digest=None, source=None, window=b"", start=0, mtime=0):  # noqa: ANN001, PLR0913
        self.path, self.kind, self.size, self.version, self.digest = path, kind, size, version, digest
        self.source, self.window, self.start, self.mtime = source, window, start, mtime


class VerbProvider:
    """Each file call that needs the store is one verb of `router` as `authority`, run in the context it was made in."""

    def __init__(self, router, authority, after_first_window=None):  # noqa: ANN001
        self.router, self.authority, self.after = router, authority, after_first_window
        self.context = contextvars.copy_context()
        self.opens: dict[int, Open] = {}
        self.next = 1
        self.verbs: dict[str, int] = {}

    async def _verb(self, name, *args, **kw):  # noqa: ANN001, ANN002, ANN003, ANN202
        self.verbs[name] = self.verbs.get(name, 0) + 1
        coro = getattr(self.router, name)(*args, authority=self.authority, **kw)
        return await asyncio.get_running_loop().create_task(coro, context=self.context.copy())

    def _handle(self, o):  # noqa: ANN001, ANN202
        h = self.next
        self.next += 1
        self.opens[h] = o
        return h, Stat("dir" if o.kind == "dir" else "file", o.size, o.mtime)

    async def open(self, path, *, folder_only, follow_symlinks, create, directory, exclusive, truncate, access, append):  # noqa: ANN001, ANN201, ARG002, PLR0913
        if access != "ro" or create or truncate or append or exclusive:
            return Errno.EROFS
        if folder_only or directory:
            res = await self._verb("stat", path, columns=STAT)
            if res.failures:
                return errno_of(res, "stat")
            row = res.rows[0]
            if row.kind != "directory":
                return Errno.ENOTDIR
            return self._handle(Open(path, "dir", mtime=_ns(row.updated_at)))
        res = await self._verb("read", path, columns=TEXT, range=(0, WINDOW))
        if res.failures:
            if errno_of(res, "read") == Errno.EISDIR:
                return self._handle(Open(path, "dir"))
            return errno_of(res, "read")
        row = res.rows[0]
        window = b"" if row.content is None else row.content.encode()
        return self._handle(Open(path, "file", row.size_bytes or 0, row.version, row.content_hash, row.source,
                                 window, row.range_start or 0))

    async def read_at(self, handle, offset, max_bytes):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        if o.kind == "dir":
            return Errno.EISDIR
        if offset >= o.size:
            return b""
        end = min(offset + max_bytes, o.size)
        if not (o.window and o.start <= offset and end <= o.start + len(o.window)):
            if self.after is not None and o.window:
                await self.after()
            cols = DATA if o.source == "bytes" else TEXT
            res = await self._verb("read", o.path, columns=cols, range=(offset, max(max_bytes, WINDOW)))
            if res.failures:
                return errno_of(res, "read")
            row = res.rows[0]
            if (row.version, row.content_hash) != (o.version, o.digest):
                return Errno.ESTALE
            body = row.data if o.source == "bytes" else (row.content or "").encode()
            o.window, o.start = body, row.range_start or offset
        return o.window[offset - o.start:end - o.start]

    async def stat_handle(self, handle):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        return Stat("dir" if o.kind == "dir" else "file", o.size, o.mtime)

    async def close(self, handle, *, commit=True):  # noqa: ANN001, ANN201, ARG002
        self.opens.pop(handle, None)

    async def readdir_page(self, handle, cursor=None, max_entries=256):  # noqa: ANN001, ANN201
        o = self.opens[handle]
        res = await self._verb("ls", o.path, after=cursor, limit=max_entries, columns=LIST)
        if res.failures:
            return errno_of(res, "ls")
        ents = [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in res.rows]
        return ents, None if res.next_after is None else str(res.next_after)

    async def stat_path(self, path, *, follow_symlinks=True):  # noqa: ANN001, ANN201, ARG002
        res = await self._verb("stat", path, columns=STAT)
        if res.failures:
            return errno_of(res, "stat")
        row = res.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", row.size_bytes or 0, _ns(row.updated_at))

    def readlink(self, req):  # noqa: ANN001, ANN201, ARG002
        return Errno.EINVAL

    async def set_flags(self, handle, *, append=False, nonblock=False):  # noqa: ANN001, ANN201, ARG002
        return None

    async def sync(self, handle, *, data_only=False):  # noqa: ANN001, ANN201, ARG002
        return None

    async def write(self, handle, data, *, offset=None, append=False):  # noqa: ANN001, ANN201, ARG002
        return Errno.EROFS

    async def set_size(self, handle, size):  # noqa: ANN001, ANN201, ARG002
        return Errno.EROFS

    async def mkdir(self, path):  # noqa: ANN001, ANN201, ARG002
        self.verbs["mkdir-reached"] = self.verbs.get("mkdir-reached", 0) + 1
        return Errno.EROFS

    async def unlink(self, path):  # noqa: ANN001, ANN201, ARG002
        return Errno.EROFS

    async def rmdir(self, path):  # noqa: ANN001, ANN201, ARG002
        return Errno.EROFS

    async def rename(self, a, b):  # noqa: ANN001, ANN201, ARG002
        return Errno.EROFS


def _ns(stamp):  # noqa: ANN001, ANN202
    if stamp is None:
        return 0
    return ((stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)) - EPOCH) // __import__("datetime").timedelta(microseconds=1) * 1000


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    big = ("a" * (MIB - 1)) + "é" + ("b" * (2 * MIB))
    await fs.write(path="/work/a.txt", content="héllo\nworld\n", parents=True, authority=SYSTEM)
    await fs.write(path="/work/b.bin", data=bytes([0xFF, 0x00, 0xFE, 0x41]) * 4, authority=SYSTEM)
    await fs.write(path="/work/big.txt", content=big, authority=SYSTEM)
    await fs.write(path="/work/data.csv", content="region,total\neast,1200\nwest,950\n", authority=SYSTEM)
    await fs.write(path="/work/sub/deep.txt", content="deep\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/listed.txt", content="listed\n", parents=True, authority=SYSTEM)
    await fs.write(path="/private/hidden.txt", content="hidden\n", authority=SYSTEM)
    await fs.write([Entry(path=f"/work/many/f{i:05d}.txt", content="x\n") for i in range(10_000)], parents=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/private/listed.txt", "ann", "list", authority=SYSTEM)).success
    steps: list[str] = []

    @policy
    async def count(step: Step) -> Decision:
        steps.append(step.verb)
        return Decision.allow()

    fs.add_policy(count)

    async def run(label, argv, program="python", who=ANN, after=None):  # noqa: ANN001, ANN202
        p = VerbProvider(fs, who, after)
        steps.clear()
        d = await wasiverse.run_async(argv, program=program, mounts=[HandleMount(p, "/")], deadline_s=300)
        out = d.stdout.decode(errors="replace").strip()
        print(f"--- {label}")
        print(f"    stdout: {out[:300]!r}")
        if d.exit_code:
            print(f"    exit {d.exit_code} stderr {d.stderr[-200:]!r}")
        print(f"    verb calls by the provider {p.verbs}; policy steps {len(steps)}; wasiverse file calls {sum(d.files.calls.values())} faults {len(d.files.faults)}")

    ref = hashlib.sha256(big.encode()).hexdigest()
    await run("python reads a.txt as ann", ["-c", "print(open('/work/a.txt').read(), end='')"])
    await run("python reads big.txt (3 MiB, 'é' across the first window's end) whole, as ann",
              ["-c", f"import hashlib; b=open('/work/big.txt','rb').read(); print(len(b), hashlib.sha256(b).hexdigest() == {ref!r})"])
    await run("python seeks to 2,000,000 in big.txt and reads 100", ["-c", "f=open('/work/big.txt','rb'); f.seek(2_000_000); print(f.read(100)[:3])"])
    await run("python reads the bytes file", ["-c", "print(open('/work/b.bin','rb').read().hex())"])
    await run("python lists /work/many (10,000)", ["-c", "import os; n=os.listdir('/work/many'); print(len(n), n[0], n[-1])"])
    await run("python os.walk /work/sub", ["-c", "import os\nfor r,d,f in os.walk('/work/sub'): print(r,d,f)"])
    probe_open = ("import os\nfor p in ['/work/none.txt','/private/hidden.txt','/private/listed.txt','/work/a.txt','/work']:\n"
                  "    try:\n        open(p).read(); print(p, 'read')\n    except OSError as e:\n        print(p, type(e).__name__, e.errno)\n"
                  "print([os.path.exists(p) for p in ['/work/none.txt','/private/hidden.txt','/private/listed.txt']])")
    await run("python opens five paths, as ann", ["-c", probe_open])
    await run("python opens five paths, as carol (no grant)", ["-c", probe_open], who=CAROL)
    await run("python opens five paths, anonymous", ["-c", probe_open], who=ANON)
    await run("python lists the root, /bin, /dev, reads /dev/null and /dev/stdin, as ann",
              ["-c", "import os\nprint(sorted(os.listdir('/')), os.listdir('/bin'), sorted(os.listdir('/dev')))\n"
                     "print(repr(open('/dev/null').read()))\ntry:\n    open('/dev/stdin').read()\nexcept OSError as e:\n    print('stdin', e.errno)"])
    await run("python mkdir on the read-only mount", ["-c", "import os\ntry:\n    os.mkdir('/work/new')\nexcept OSError as e:\n    print(type(e).__name__, e.errno)"])

    async def change_big() -> None:
        await fs.write(path="/work/big.txt", content="short now\n", authority=SYSTEM)

    await run("python reads big.txt while another caller rewrites it after the first window",
              ["-c", "f=open('/work/big.txt','rb')\ntry:\n    b=f.read(); print('read', len(b))\nexcept OSError as e:\n    print(type(e).__name__, e.errno)"],
              after=change_big)
    await fs.write(path="/work/big.txt", content=big, authority=SYSTEM)
    await run("pandas read_csv of data.csv, as ann", ["-c", "import pandas as pd; print(pd.read_csv('/work/data.csv')['total'].sum())"])
    await run("perl reads a.txt and lists /work/sub, as ann",
              ["-e", "open(my $f,'<','/work/a.txt') or die $!; print <$f>; opendir(my $d,'/work/sub') or die $!; print join(',', sort grep {!/^\\./} readdir $d), qq(\\n)"],
              program="perl")


asyncio.run(main())
