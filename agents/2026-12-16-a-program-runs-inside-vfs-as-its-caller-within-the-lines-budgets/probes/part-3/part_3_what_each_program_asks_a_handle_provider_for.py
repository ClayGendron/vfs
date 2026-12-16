"""What each program asks an async provider for, on the built wasiverse at b79f2eb.

Run from /home/user/wasi-python with `uv run --no-sync`; it sets WASIVERSE_ARTIFACTS itself to a store of
hard links it makes under the scratch directory (Python and Perl at their pinned bytes), since utils and jq
are not at their pinned bytes in this build: those two run through `run_wasm` with a sync provider of the
same shape, and Perl and Python through `run_async` with an async one. A recording async HandleFileProvider serves an in-memory tree mounted at "/", read-only; every call
and its arguments are printed for common acts of utils, jq, perl and python. A path provider
(Mount) is run over the same acts for the large file and the large directory, to compare.
"""
import asyncio, errno, os, pathlib, shutil
BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p3store")
shutil.rmtree(STORE, ignore_errors=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    (STORE).mkdir(parents=True, exist_ok=True); os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")
UTILS = pathlib.Path("/home/user/wasi-python/guests/utils/target/wasm32-wasip1/release/wasiverse-utils.wasm").read_bytes()
JQ = (BUILD / "guests" / "jq.wasm").read_bytes()
import wasiverse
from wasiverse import Errno, HandleMount, Mount, Stat

BIG = bytes(range(256)) * (3 * 4096)          # 3 MiB
FILES = {
    "/work/a.txt": "héllo\nworld\n".encode(),
    "/work/d.json": b'{"a": 41, "b": [1, 2]}\n',
    "/work/data.csv": b"region,total\neast,1200\nwest,950\n",
    "/work/sub/deep.txt": b"deep\n",
    "/work/big.bin": BIG,
    "/secret.txt": b"nope\n",
}
for i in range(600):
    FILES[f"/work/many/f{i:04d}.txt"] = b"x\n"
DENIED = {"/secret.txt"}

def is_dir(p):
    pre = "/" if p == "/" else p + "/"
    return p == "/" or any(k.startswith(pre) for k in FILES)

def children(p):
    pre = "/" if p == "/" else p + "/"
    out = {}
    for k in FILES:
        if k.startswith(pre):
            head, _, rest = k[len(pre):].partition("/")
            out[head] = "dir" if rest else "file"
    return sorted(out.items())

class HP:
    def __init__(self): self.seen, self.h, self.nxt = [], {}, 1
    async def open(self, path, **kw):
        flags = {k: v for k, v in kw.items() if v and k != "access"}
        self.seen.append(("open", path, kw["access"], flags))
        if path in DENIED: return Errno.EACCES
        if path in FILES:
            if kw["directory"] or kw["folder_only"]: return Errno.ENOTDIR
            st = Stat("file", len(FILES[path]), 1)
        elif is_dir(path): st = Stat("dir", 0, 1)
        else: return Errno.ENOENT
        h = self.nxt; self.nxt += 1; self.h[h] = path
        return h, st
    async def read_at(self, handle, offset, max_bytes):
        self.seen.append(("read_at", self.h[handle], offset, max_bytes))
        return FILES[self.h[handle]][offset:offset + max_bytes]
    async def write(self, handle, data, *, offset=None, append=False):
        self.seen.append(("write", handle)); return Errno.EROFS
    async def set_size(self, handle, size): self.seen.append(("set_size", handle)); return Errno.EROFS
    async def set_flags(self, handle, *, append=False, nonblock=False): self.seen.append(("set_flags", handle))
    async def stat_handle(self, handle):
        p = self.h[handle]; self.seen.append(("stat_handle", p))
        return Stat("file", len(FILES[p]), 1) if p in FILES else Stat("dir", 0, 1)
    async def sync(self, handle, *, data_only=False): self.seen.append(("sync", handle))
    async def close(self, handle, *, commit=True):
        self.seen.append(("close", self.h.pop(handle), commit))
    async def readdir_page(self, handle, cursor=None, max_entries=256):
        p = self.h[handle]; self.seen.append(("readdir_page", p, cursor, max_entries))
        ents = children(p); start = int(cursor or 0); page = ents[start:start + max_entries]
        nxt = str(start + len(page)) if start + len(page) < len(ents) else None
        return page, nxt
    async def stat_path(self, path, *, follow_symlinks=True):
        self.seen.append(("stat_path", path, follow_symlinks))
        if path in DENIED: return Errno.EACCES
        if path in FILES: return Stat("file", len(FILES[path]), 1)
        if is_dir(path): return Stat("dir", 0, 1)
        return Errno.ENOENT
    async def mkdir(self, path): self.seen.append(("mkdir", path)); return Errno.EROFS
    async def unlink(self, path): self.seen.append(("unlink", path)); return Errno.EROFS
    async def rmdir(self, path): self.seen.append(("rmdir", path)); return Errno.EROFS
    async def rename(self, a, b): self.seen.append(("rename", a, b)); return Errno.EROFS

class SHP(HP):
    """The same provider with plain methods, for run_wasm, which is sync."""
for _n in ("open", "read_at", "write", "set_size", "set_flags", "stat_handle", "sync", "close",
           "readdir_page", "stat_path", "mkdir", "unlink", "rmdir", "rename"):
    def _mk(name):
        coro = getattr(HP, name)
        def f(self, *a, **k):
            c = coro(self, *a, **k)
            try:
                c.send(None)
            except StopIteration as e:
                return e.value
        return f
    setattr(SHP, _n, _mk(_n))

class SHPL(SHP):
    """The sync provider with a readlink that answers EINVAL, "not a symbolic link", for every path."""
    def readlink(self, req):
        self.seen.append(("readlink", req.get("path"))); return Errno.EINVAL

class PP:
    def __init__(self): self.seen = []
    async def stat(self, path):
        self.seen.append(("stat", path))
        if path in FILES: return Stat("file", len(FILES[path]), 1)
        if is_dir(path): return Stat("dir", 0, 1)
        raise FileNotFoundError(errno.ENOENT, "absent", path)
    async def list(self, path):
        self.seen.append(("list", path)); return children(path)
    async def read(self, path):
        self.seen.append(("read", path, len(FILES.get(path, b""))))
        if path in FILES: return FILES[path]
        if is_dir(path): raise IsADirectoryError(errno.EISDIR, "dir", path)
        raise FileNotFoundError(errno.ENOENT, "absent", path)

class SPP(PP):
    pass
for _n in ("stat", "list", "read"):
    def _mk2(name):
        coro = getattr(PP, name)
        def f(self, *a):
            c = coro(self, *a)
            try:
                c.send(None)
            except StopIteration as e:
                return e.value
        return f
    setattr(SPP, _n, _mk2(_n))

def summarise(seen, limit=40):
    out = []
    for s in seen:
        if out and out[-1][0] == s[:1] + s[1:2] and s[0] in ("read_at", "readdir_page"):
            out[-1][1].append(s); continue
        out.append((s[:1] + s[1:2], [s]))
    lines = []
    for key, group in out:
        if len(group) > 3:
            lines.append(f"    {group[0]} ... {len(group)} calls ... {group[-1]}")
        else:
            lines.extend(f"    {g}" for g in group)
    return "\n".join(lines[:limit]) + (f"\n    ... {len(lines) - limit} more lines" if len(lines) > limit else "")

async def act(label, argv, program, provider_cls=HP, **kw):
    if program in ("utils", "jq") and provider_cls in (HP, PP):
        provider_cls = SHP if provider_cls is HP else SPP
    p = provider_cls()
    m = Mount(p, "/") if provider_cls in (PP, SPP) else HandleMount(p, "/")
    if program in ("utils", "jq"):
        d = wasiverse.run_wasm(UTILS if program == "utils" else JQ, argv, mounts=[m], deadline_s=120, **kw)
    else:
        d = await wasiverse.run_async(argv, program=program, mounts=[m], deadline_s=120, **kw)
    counts = {}
    for s in p.seen: counts[s[0]] = counts.get(s[0], 0) + 1
    print(f"--- {label}  [{program} {'path' if provider_cls in (PP, SPP) else 'handle'} provider]")
    print(f"exit {d.exit_code} trapped {d.trapped!r}  stdout {d.stdout[:160]!r}")
    if d.stderr: print(f"stderr {d.stderr[-240:]!r}")
    print(f"calls {counts}  files.calls {dict(d.files.calls)} faults {d.files.faults}")
    print(summarise(p.seen))

PY_READ = "print(open('/work/a.txt').read(), end='')"
PY_STAT = "import os; s=os.stat('/work/a.txt'); print(s.st_size, oct(s.st_mode))"
PY_LIST = "import os; n=os.listdir('/work/many'); print(len(n), n[:2])"
PY_ABSENT = "import os\ntry:\n    open('/work/none.txt')\nexcept OSError as e:\n    print(type(e).__name__, e.errno)"
PY_DENIED = "try:\n    open('/secret.txt')\nexcept OSError as e:\n    print(type(e).__name__, e.errno)"
PY_RANGE = "f=open('/work/big.bin','rb'); f.seek(2_000_000); b=f.read(100); print(len(b), b[:4].hex())"
PY_WHOLE = "b=open('/work/big.bin','rb').read(); print(len(b))"
PY_WALK = "import os\nfor r, d, f in os.walk('/work/sub'): print(r, d, f)"
PY_PATHS = "for p in ['/work/./a.txt', '/work//a.txt', '/work/sub/../a.txt', '/work/a.txt/']:\n    try:\n        print(p, len(open(p).read()))\n    except OSError as e:\n        print(p, type(e).__name__, e.errno)"
PY_WRITE = "try:\n    open('/work/x.txt','w').write('x')\nexcept OSError as e:\n    print(type(e).__name__, e.errno)"
PY_EXISTS = "import os; print(os.path.exists('/work/none.txt'), os.path.isdir('/work'), os.path.isfile('/work/a.txt'))"
PY_CSV = "import pandas as pd; print(pd.read_csv('/work/data.csv')['total'].sum())"

async def main():
    await act("rev a.txt", ["rev", "/work/a.txt"], "utils")
    await act("sha256sum big.bin (3 MiB)", ["sha256sum", "/work/big.bin"], "utils")
    await act("sha256sum big.bin (3 MiB)", ["sha256sum", "/work/big.bin"], "utils", PP)
    await act("du -a /work/sub", ["du", "-a", "/work/sub"], "utils")
    await act("du -s /work/many (600 children)", ["du", "-s", "/work/many"], "utils")
    await act("du -s /work/many (600 children)", ["du", "-s", "/work/many"], "utils", PP)
    await act("realpath /work/sub/../a.txt", ["realpath", "/work/sub/../a.txt"], "utils")
    await act("readlink /work/a.txt", ["readlink", "/work/a.txt"], "utils")
    await act("realpath, readlink answering EINVAL", ["realpath", "/work/sub/../a.txt"], "utils", SHPL)
    await act("readlink, readlink answering EINVAL", ["readlink", "/work/a.txt"], "utils", SHPL)
    await act("rev absent", ["rev", "/work/none.txt"], "utils")
    await act("rev denied (EACCES)", ["rev", "/secret.txt"], "utils")
    await act("rev a directory", ["rev", "/work"], "utils")
    await act("jq . d.json", ["jq", ".a", "/work/d.json"], "jq")
    await act("perl opendir many", ["-e", "opendir(my $d, '/work/many') or die $!; my @n = grep {!/^\\./} readdir $d; print scalar(@n), qq(\\n)"], "perl")
    await act("perl -e -d -s", ["-e", "print join(',', (-e '/work/a.txt')?1:0, (-d '/work')?1:0, (-s '/work/a.txt'), (-e '/work/none')?1:0), qq(\\n)"], "perl")
    await act("perl read big in 64k chunks", ["-e", "open(my $f, '<:raw', '/work/big.bin') or die $!; my $n=0; while (read($f, my $b, 65536)) { $n += length $b } print $n, qq(\\n)"], "perl")
    await act("perl absent and /dev/null", ["-e", "open(my $f, '<', '/work/none') or print qq(absent: $!\\n); open(my $g, '<', '/dev/null') and print qq(devnull ok\\n)"], "perl")
    for label, code in [("python read a.txt", PY_READ), ("python os.stat", PY_STAT), ("python listdir many", PY_LIST),
                        ("python absent", PY_ABSENT), ("python denied", PY_DENIED), ("python seek+read 100 of 3 MiB", PY_RANGE),
                        ("python read whole 3 MiB", PY_WHOLE), ("python os.walk", PY_WALK), ("python path forms", PY_PATHS),
                        ("python write on read-only mount", PY_WRITE), ("python exists/isdir/isfile", PY_EXISTS),
                        ("python pd.read_csv", PY_CSV)]:
        await act(label, ["-c", code], "python")
    await act("python read whole 3 MiB", ["-c", PY_WHOLE], "python", PP)

asyncio.run(main())
