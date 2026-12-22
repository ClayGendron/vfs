"""What a writable HandleMount's provider is sent when Python opens a file to write, and what fstat's inode is.

Run from /home/user/wasi-python with `uv run --no-sync`, after
part_3_what_each_program_asks_a_handle_provider_for.py has made the store under the scratch directory.
It shows the seam part 4 builds on: whether the handle protocol sends a write of 0 bytes for open(path, "w"),
as the path protocol does. It also prints whether importing the provider types loads wasiverse's engine, and the inode numbers a program sees. It counts; it times nothing.
"""
import asyncio, os, sys
os.environ["WASIVERSE_ARTIFACTS"] = "/tmp/claude-0/s/996450330415/scratchpad/p3store"
os.environ["WASIVERSE_CACHE"] = "/home/user/wasi-python/build/wasiverse-test-cache"
import wasiverse
from wasiverse import Errno, HandleMount, Stat
print('importing the provider types loads wasiverse._native:', 'wasiverse._native' in sys.modules)

class W:
    def __init__(self): self.seen, self.n, self.files = [], 0, {"/work/a.txt": b"abc\n", "/w2/a.txt": b"xyz\n"}
    async def open(self, path, **kw):
        self.seen.append(("open", path, {k: v for k, v in kw.items() if v}))
        self.n += 1
        if path in ("/", "/work", "/w2"): return self.n, Stat("dir")
        if path in self.files or kw["create"]:
            self.files.setdefault(path, b"")
            return self.n, Stat("file", len(self.files[path]))
        return Errno.ENOENT
    async def read_at(self, h, off, n): self.seen.append(("read_at", h, off, n)); return b""
    async def write(self, h, data, *, offset=None, append=False): self.seen.append(("write", h, len(data), offset, append)); return len(data)
    async def set_size(self, h, size): self.seen.append(("set_size", h, size))
    async def set_flags(self, h, *, append=False, nonblock=False): self.seen.append(("set_flags", h))
    async def stat_handle(self, h): self.seen.append(("stat_handle", h)); return Stat("file", 0)
    async def sync(self, h, *, data_only=False): self.seen.append(("sync", h))
    async def close(self, h, *, commit=True): self.seen.append(("close", h, commit))
    async def readdir_page(self, h, cursor=None, max_entries=256): return [("a.txt", "file")], None
    async def stat_path(self, path, *, follow_symlinks=True):
        self.seen.append(("stat_path", path))
        if path in ("/", "/work", "/w2"): return Stat("dir")
        return Stat("file", 4) if path in self.files else Errno.ENOENT
    async def mkdir(self, p): self.seen.append(("mkdir", p))
    async def unlink(self, p): self.seen.append(("unlink", p))
    async def rmdir(self, p): self.seen.append(("rmdir", p))
    async def rename(self, a, b): self.seen.append(("rename", a, b))

async def main():
    p = W()
    d = await wasiverse.run_async(["-c", "f=open('/work/new.txt','w'); f.write('hello'); f.close()"], program="python",
                                  mounts=[HandleMount(p, "/", writable=True)])
    print("open(path, 'w'), write, close: exit", d.exit_code, d.stderr[-200:])
    for s in p.seen: print("   ", s)
    p = W()
    code = ("import os\nf=open('/work/a.txt','rb')\nprint('fstat ino twice', os.fstat(f.fileno()).st_ino == os.fstat(f.fileno()).st_ino,"
            " 'stat ino stable', os.stat('/work/a.txt').st_ino == os.stat('/work/a.txt').st_ino,"
            " 'fstat == stat', os.fstat(f.fileno()).st_ino == os.stat('/work/a.txt').st_ino)\n"
            "a=[e.inode() for e in os.scandir('/work')]; b=[e.inode() for e in os.scandir('/w2')]\n"
            "print('readdir inode of a.txt in two folders equal', a == b, 'stat inodes equal', os.stat('/work/a.txt').st_ino == os.stat('/w2/a.txt').st_ino)")
    d = await wasiverse.run_async(["-c", code], program="python", mounts=[HandleMount(p, "/")])
    print("inodes:", d.stdout.decode().strip(), d.stderr[-200:])

asyncio.run(main())
