"""What a writable HandleMount's provider is sent for each kind of write, on the built wasiverse at b79f2eb.

Run from /home/user/wasi-python with `uv run --no-sync`; it makes a store of hard links under the scratch
directory (Python and Perl at their pinned bytes), as part 3's first probe does. utils is not at its pinned
bytes in this build, so it runs through `run_wasm` with a sync provider of the same shape. awk is not built here.
A recording provider serves an in-memory tree at "/", writable, and applies each write faithfully so the program
goes on; every call is printed with its arguments (data as its length). It counts; it times nothing.
"""
import asyncio, os, pathlib, resource, shutil
BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p4store")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")
UTILS = pathlib.Path("/home/user/wasi-python/guests/utils/target/wasm32-wasip1/release/wasiverse-utils.wasm").read_bytes()
import wasiverse
from wasiverse import Errno, HandleMount, Stat


class W:
    """A writable in-memory handle provider that records every call."""

    def __init__(self):
        self.seen, self.nxt, self.h = [], 1, {}
        self.files = {"/work/a.txt": bytearray(b"abcdefgh\n"), "/work/b.txt": bytearray(b"bee\n")}
        self.dirs = {"/", "/work", "/work/full"}
        self.files["/work/full/x"] = bytearray(b"x")

    def rec(self, *a):
        self.seen.append(a)

    async def open(self, path, **kw):
        self.rec("open", path, {k: v for k, v in kw.items() if v})
        if path in self.dirs:
            h = self.nxt; self.nxt += 1; self.h[h] = path
            return h, Stat("dir")
        if kw["directory"] or kw["folder_only"]:
            return Errno.ENOENT
        if path in self.files:
            if kw["create"] and kw["exclusive"]:
                return Errno.EEXIST
            if kw["truncate"]:
                self.files[path] = bytearray()
        elif kw["create"]:
            self.files[path] = bytearray()
        else:
            return Errno.ENOENT
        h = self.nxt; self.nxt += 1; self.h[h] = path
        return h, Stat("file", len(self.files[path]))

    async def read_at(self, h, off, n):
        self.rec("read_at", h, off, n)
        return bytes(self.files[self.h[h]][off:off + n])

    async def write(self, h, data, *, offset=None, append=False):
        self.rec("write", h, len(data), offset, append)
        b = self.files[self.h[h]]
        if append or offset is None:
            off = len(b) if append else 0
        else:
            off = offset
        if off > len(b):
            b.extend(b"\0" * (off - len(b)))
        b[off:off + len(data)] = data
        return len(data)

    async def set_size(self, h, size):
        self.rec("set_size", h, size)
        b = self.files[self.h[h]]
        del b[size:]
        b.extend(b"\0" * (size - len(b)))

    async def set_flags(self, h, *, append=False, nonblock=False):
        self.rec("set_flags", h, append)

    async def stat_handle(self, h):
        p = self.h[h]
        self.rec("stat_handle", h)
        return Stat("dir") if p in self.dirs else Stat("file", len(self.files[p]))

    async def sync(self, h, *, data_only=False):
        self.rec("sync", h, data_only)

    async def close(self, h, *, commit=True):
        self.rec("close", h, commit)
        self.h.pop(h, None)

    async def readdir_page(self, h, cursor=None, max_entries=256):
        p = self.h[h]
        pre = "/" if p == "/" else p + "/"
        names = sorted({k[len(pre):].split("/")[0] for k in [*self.files, *self.dirs] if k.startswith(pre) and k != p})
        return [(n, "dir" if pre + n in self.dirs else "file") for n in names], None

    async def stat_path(self, path, *, follow_symlinks=True):
        self.rec("stat_path", path)
        if path in self.dirs:
            return Stat("dir")
        if path in self.files:
            return Stat("file", len(self.files[path]))
        return Errno.ENOENT

    async def mkdir(self, p):
        self.rec("mkdir", p)
        if p in self.dirs or p in self.files:
            return Errno.EEXIST
        self.dirs.add(p)

    async def unlink(self, p):
        self.rec("unlink", p)
        if p in self.dirs:
            return Errno.EISDIR
        if self.files.pop(p, None) is None:
            return Errno.ENOENT

    async def rmdir(self, p):
        self.rec("rmdir", p)
        if any(k.startswith(p + "/") for k in [*self.files, *self.dirs]):
            return Errno.ENOTEMPTY
        self.dirs.discard(p)

    async def rename(self, a, b):
        self.rec("rename", a, b)
        if a in self.files:
            self.files[b] = self.files.pop(a)
        elif a in self.dirs:
            for k in [k for k in [*self.files] if k.startswith(a + "/")]:
                self.files[b + k[len(a):]] = self.files.pop(k)
            self.dirs = {b + d[len(a):] if d == a or d.startswith(a + "/") else d for d in self.dirs}
        else:
            return Errno.ENOENT


class SW(W):
    """The same provider with plain methods, for run_wasm."""


for _n in ("open", "read_at", "write", "set_size", "set_flags", "stat_handle", "sync", "close",
           "readdir_page", "stat_path", "mkdir", "unlink", "rmdir", "rename"):
    def _mk(name):
        coro = getattr(W, name)

        def f(self, *a, **k):
            c = coro(self, *a, **k)
            try:
                c.send(None)
            except StopIteration as e:
                return e.value
        return f
    setattr(SW, _n, _mk(_n))


def show(label, d, p, limit=24):
    calls = [s for s in p.seen if not (s[0] == "stat_path" and not s[1].startswith("/work"))
             and not (s[0] == "open" and not s[1].startswith("/work"))]
    print(f"--- {label}")
    print(f"exit {d.exit_code} trapped {d.trapped!r} stdout {d.stdout[-160:]!r}")
    if d.stderr:
        print(f"stderr {d.stderr[-300:]!r}")
    print(f"files.calls {dict(d.files.calls)} refused {d.files.refused_total} faults {len(d.files.faults)}")
    groups = []
    for s in calls:
        if groups and groups[-1][0][0] == s[0] and s[0] in ("write", "read_at"):
            groups[-1].append(s)
        else:
            groups.append([s])
    lines = []
    for g in groups:
        if len(g) > 3:
            lines.append(f"    {g[0]} ... {len(g)} calls, {sum(x[2] for x in g) if g[0][0] == 'write' else ''} bytes ... {g[-1]}")
        else:
            lines.extend(f"    {x}" for x in g)
    print("\n".join(lines[:limit]) + (f"\n    ... {len(lines) - limit} more" if len(lines) > limit else ""))
    tree = {k: len(v) for k, v in sorted(p.files.items()) if k.startswith("/work")}
    print(f"    tree after: {tree} dirs {sorted(x for x in p.dirs if x.startswith('/work'))}")


async def py(label, code, **kw):
    p = W()
    d = await wasiverse.run_async(["-c", code], program="python", mounts=[HandleMount(p, "/", writable=True)],
                                  deadline_s=300, **kw)
    show(label, d, p)
    return p


async def pl(label, argv, **kw):
    p = W()
    d = await wasiverse.run_async(argv, program="perl", mounts=[HandleMount(p, "/", writable=True)], deadline_s=120, **kw)
    show(label, d, p)


def ut(label, argv):
    p = SW()
    d = wasiverse.run_wasm(UTILS, argv, mounts=[HandleMount(p, "/", writable=True)], deadline_s=60)
    show(label, d, p)


async def main():
    await py("python: create", "open('/work/new.txt','w').write('hello')")
    await py("python: overwrite", "open('/work/a.txt','w').write('new')")
    await py("python: exclusive create of an existing file", "open('/work/a.txt','x')")
    await py("python: append", "open('/work/a.txt','a').write('more')")
    await py("python: partial write in the middle", "f=open('/work/a.txt','r+b'); f.seek(2); f.write(b'XY'); f.close()")
    await py("python: truncate through a handle", "f=open('/work/a.txt','r+b'); f.truncate(3); f.close()")
    await py("python: os.truncate by path", "import os; os.truncate('/work/a.txt', 2)")
    await py("python: 1,000 unbuffered writes of 10 bytes", "f=open('/work/n.txt','wb',buffering=0)\nfor i in range(1000): f.write(b'x'*10)\nf.close()")
    await py("python: 1,000 buffered writes of 10 bytes", "f=open('/work/n.txt','w')\nfor i in range(1000): f.write('x'*10)\nf.close()")
    await py("python: mkdir and makedirs", "import os; os.mkdir('/work/d'); os.makedirs('/work/e/f/g')")
    await py("python: mkdir of an existing directory", "import os; os.mkdir('/work')")
    await py("python: unlink", "import os; os.remove('/work/a.txt')")
    await py("python: rmdir of an empty and a full directory", "import os; os.mkdir('/work/d'); os.rmdir('/work/d')\ntry: os.rmdir('/work/full')\nexcept OSError as e: print('full', e.errno)")
    await py("python: rename a file, and replace onto an existing file", "import os; os.rename('/work/a.txt','/work/c.txt'); os.replace('/work/c.txt','/work/b.txt')")
    await py("python: rename a directory", "import os; os.rename('/work/full','/work/moved')")
    await py("python: fsync", "import os; f=open('/work/s.txt','w'); f.write('one'); f.flush(); os.fsync(f.fileno()); f.write('two'); f.close()")
    await py("python: close without writing", "open('/work/empty.txt','w').close()")
    await py("python: open to write, then stat the path and read it back before close", "import os; f=open('/work/p.txt','w'); f.write('abc'); f.flush(); print(os.stat('/work/p.txt').st_size, open('/work/p.txt').read()); f.close()")
    await py("python: write then exit 3", "import sys; f=open('/work/c.txt','w'); f.write('x'); f.flush(); sys.exit(3)")
    await py("python: write, no close, exit 0", "import os; f=open('/work/c.txt','w'); f.write('x'); f.flush(); os._exit(0)")
    await py("python: write then an uncaught exception", "f=open('/work/c.txt','w'); f.write('x'); f.flush(); raise ValueError('boom')")
    await py("python: write then out of fuel", "f=open('/work/c.txt','w'); f.write('x'); f.flush()\nwhile True: pass", fuel=2_000_000_000)
    await py("python: two handles on one path", "f=open('/work/a.txt','r+b'); g=open('/work/a.txt','r+b'); f.write(b'11'); f.flush(); g.write(b'2'); g.flush(); f.close(); g.close(); print(open('/work/a.txt','rb').read())")
    await py("python: read, then rewrite by a second open (read-modify-write)", "s=open('/work/a.txt').read(); open('/work/a.txt','w').write(s.upper())")
    await py("python: utime and shutil.copy2", "import os, shutil\ntry: os.utime('/work/a.txt', (1, 2))\nexcept OSError as e: print('utime', e.errno)\ntry: shutil.copy2('/work/a.txt', '/work/copy.txt')\nexcept OSError as e: print('copy2', e.errno)")
    await py("python: chmod", "import os\ntry: os.chmod('/work/a.txt', 0o755)\nexcept OSError as e: print('chmod', e.errno)")
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    p = await py("python: a 100 MiB write", "open('/work/big.bin','wb').write(b'x' * (100 << 20))", max_file_calls=100_000, memory_bytes=1 << 30)
    after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    sizes = sorted({s[2] for s in p.seen if s[0] == "write"})
    print(f"    100 MiB: write calls {sum(1 for s in p.seen if s[0] == 'write')}, distinct sizes {sizes[:4]}..{sizes[-2:]}, maxrss grew {(after - before) // 1024} MiB")
    await pl("perl: open '>' and print", ["-e", "open(my $f, '>', '/work/new.txt') or die $!; print $f 'hi'; close $f or die $!"])
    await pl("perl: -pi in-place edit", ["-pi", "-e", "s/b/B/", "/work/a.txt"])
    await pl("perl: unlink, mkdir, rename", ["-e", "unlink('/work/b.txt') or die; mkdir('/work/d') or die; rename('/work/a.txt','/work/d/a.txt') or die $!"])
    ut("utils: ln -s", ["ln", "-s", "/work/a.txt", "/work/l"])
    ut("utils: ln", ["ln", "/work/a.txt", "/work/l"])


asyncio.run(main())
