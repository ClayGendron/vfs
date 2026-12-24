"""What wasiverse's sed asks a writable handle provider for, on the built wasiverse at b79f2eb.

Run from /home/user/wasi-python with `uv run --no-sync python`, after the build probe, which puts
sed.wasm at its pinned digest in a store of its own. `run_async(program="sed")` finds and verifies it
there. A recording provider serves an in-memory tree at "/", writable, applies each change so the
program goes on, and prints every call (data as its length). Paths are absolute: the built wheel has
no `cwd=`. It counts; it times nothing.
"""
import asyncio, os, pathlib, sys

SCRATCH = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad")
os.environ["WASIVERSE_ARTIFACTS"] = str(SCRATCH / "sedart")
os.environ["WASIVERSE_CACHE"] = "/home/user/wasi-python/build/wasiverse-test-cache"
import wasiverse
from wasiverse import Errno, HandleMount, Stat


# The recording provider of part 4's probe, copied unchanged.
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




async def sed(label, argv, stdin=None, files=None):
    p = W()
    if files is not None:
        p.files = {k: bytearray(v) for k, v in files.items()}
    d = await wasiverse.run_async(argv, program="sed", mounts=[HandleMount(p, "/", writable=True)], stdin=stdin,
                                  deadline_s=60)
    show(label, d, p, limit=40)
    print(f"    fuel_used {d.fuel_used}")
    return d


async def main():
    body = b"a TODO\nb\nc TODO\n"
    await sed("A. sed -i s/TODO/FIXME/ /work/a.txt", ["-i", "s/TODO/FIXME/", "/work/a.txt"], files={"/work/a.txt": body})
    await sed("B. sed -i.bak s/TODO/FIXME/ /work/a.txt", ["-i.bak", "s/TODO/FIXME/", "/work/a.txt"], files={"/work/a.txt": body})
    await sed("C. sed -i '' s/b/B/ /work/a.txt /work/b.txt (BSD spelling, two files)", ["-i", "", "s/b/B/", "/work/a.txt", "/work/b.txt"],
              files={"/work/a.txt": body, "/work/b.txt": b"bee\n"})
    await sed("D. piped input: sed s/x/X/ with stdin", ["s/x/X/"], stdin=b"x1\nx2\n")
    await sed("E. sed -n /TODO/p /work/a.txt (a read alone)", ["-n", "/TODO/p", "/work/a.txt"], files={"/work/a.txt": body})
    await sed("F. a w target: sed -n 'w /work/out.txt' /work/a.txt", ["-n", "w /work/out.txt", "/work/a.txt"], files={"/work/a.txt": body})
    await sed("G. the e command and the e flag are refused", ["e date"], stdin=b"x\n")
    await sed("G2.", ["s/x/date/e"], stdin=b"x\n")
    await sed("H. a 1 MiB body through sed -i", ["-i", "s/a/b/g", "/work/big.txt"], files={"/work/big.txt": b"a" * 63 + b"\n" * 1 and (b"a" * 63 + b"\n") * 16384})
    await sed("I. sed --version and --help", ["--version"], stdin=b"")
    await sed("I2.", ["--help"], stdin=b"")
    await sed("K. multibyte text: s/./x/ over 'é1'", ["s/./x/"], stdin="é1\n".encode())
    await sed("K2. y/é/e/ over 'aé'", ["y/é/e/"], stdin="aé\n".encode())
    await sed("K3. the l command", ["-n", "l"], stdin=b"a\tb\n")
    s0 = wasiverse.stats()
    for _ in range(5):
        await wasiverse.run_async(["s/x/y/"], program="sed", stdin=b"x\n")
    print(f"--- J. stats before five more runs {s0}, after {wasiverse.stats()}")


asyncio.run(main())
