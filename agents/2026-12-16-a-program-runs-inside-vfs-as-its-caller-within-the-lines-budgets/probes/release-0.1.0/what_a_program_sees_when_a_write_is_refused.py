"""What a program and its caller see on wasiverse 0.1.0 when a handle provider refuses a write, or a run is cancelled.

Run against wasiverse 0.1.0 from the package index, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 120 python <this file>

One async provider holds `/work/a.txt` in memory and answers ESTALE at the one method each case names. The last
cases cancel the run's task while a file is open and while a `close` is being answered. The probe asserts nothing.
"""

from __future__ import annotations

import asyncio

import wasiverse
from wasiverse import Errno, Mount, Stat


class Refusing:
    """A provider that answers ESTALE at each method in `at`, and may hold a commit until it is cancelled."""

    def __init__(self, at: set[str], *, hold: bool = False) -> None:
        self.at, self.hold, self.calls = at, hold, []
        self.paths: dict[int, str] = {}
        self.sizes = {"/work/a.txt": 9}
        self.holding = asyncio.Event()

    def _answer(self, method: str) -> Errno | None:
        return Errno.ESTALE if method in self.at else None

    async def open(self, path: str, **flags: object) -> object:
        writes = flags["access"] != "ro"
        if writes and "open" in self.at:
            return Errno.ESTALE
        if path in ("/", "/work"):
            kind = "dir"
        elif path in self.sizes or flags["create"]:
            kind = "file"
        else:
            return Errno.ENOENT
        number = len(self.paths) + 1
        self.paths[number] = path if kind == "file" else ""
        if kind == "file" and (flags["truncate"] or path not in self.sizes):
            self.sizes[path] = 0
        return number, Stat(kind, self.sizes.get(path, 0))

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes:
        return b"abcdefgh\n"[offset : offset + max_bytes]

    async def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> object:
        self.calls.append("write")
        return self._answer("write") or len(data)

    async def set_size(self, handle: int, size: int) -> object:
        return self._answer("set_size")

    async def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> None: ...

    async def stat_handle(self, handle: int) -> Stat:
        return Stat("file" if self.paths[handle] else "dir", self.sizes.get(self.paths[handle], 0))

    async def sync(self, handle: int, *, data_only: bool = False) -> object:
        self.calls.append("sync")
        return self._answer("sync")

    async def close(self, handle: int, *, commit: bool = True) -> object:
        self.calls.append(f"close commit={commit}")
        if self.hold:
            self.holding.set()
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                self.calls.append("the close being answered was cancelled")
                raise
        return self._answer("close") if commit and self.paths[handle] else None

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> object:
        return [("a.txt", "file")], None

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> object:
        if path in ("/", "/work"):
            return Stat("dir")
        return Stat("file", self.sizes[path]) if path in self.sizes else Errno.ENOENT

    async def mkdir(self, path: str) -> object:
        return self._answer("mkdir")

    async def remove(self, path: str) -> object:
        return self._answer("remove")

    async def rmdir(self, path: str) -> object:
        return self._answer("rmdir")

    async def rename(self, old_path: str, new_path: str) -> object:
        return self._answer("rename")


def run(files: Refusing, program: str, args: list[str], **limits: object) -> object:
    return wasiverse.run_async(program, args, mounts=[Mount(files, "/", writable=True)], cwd="/work", **limits)


async def case(label: str, at: set[str], program: str, args: list[str]) -> None:
    done = await run(Refusing(at), program, args)
    print(f"--- {label}")
    print(f"    exit {done.exit_code} stdout {done.stdout!r}")
    print(f"    stderr {done.stderr[-260:]!r}")
    record = [(r.method, r.paths, r.errno.name, r.at, r.cause) for r in done.files.refused]
    print(f"    files.refused {record} faults {done.files.faults}")


async def cancelled(label: str, code: str, *, hold: bool) -> None:
    files = Refusing(set(), hold=hold)
    task = asyncio.ensure_future(run(files, "python", ["-c", code]))
    if hold:
        await files.holding.wait()
    else:
        while "write" not in files.calls:
            await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        print(f"--- {label}\n    CancelledError reached the caller; the provider saw {files.calls}")


CLOSE = "f=open('a.txt','w'); f.write('x')\ntry: f.close()\nexcept OSError as e: print(type(e).__name__, e)"


async def main() -> None:
    await case("python: refused at the open", {"open"}, "python", ["-c", "open('a.txt','w')"])
    await case("python: refused at an explicit close, caught", {"close"}, "python", ["-c", CLOSE])
    await case("python: refused at the close of a with block", {"close"}, "python",
               ["-c", "with open('a.txt','w') as f: f.write('x')"])
    await case("python: refused at the close of a file no name holds", {"close"}, "python",
               ["-c", "open('a.txt','w').write('x'); print('went on')"])
    await case("python: refused at the end, the file still open", {"close"}, "python",
               ["-c", "import os; f=open('a.txt','w'); f.write('x'); f.flush(); os._exit(0)"])
    await case("python: refused at a sync", {"sync"}, "python",
               ["-c", "import os; f=open('a.txt','w'); f.write('x'); f.flush(); os.fsync(f.fileno())"])
    await case("python: refused at a write", {"write"}, "python", ["-c", "with open('a.txt','w') as f: f.write('x')"])
    await case("python: refused at a rename", {"rename"}, "python", ["-c", "import os; os.replace('a.txt','b.txt')"])
    await case("pathlib: write_text, refused at the close", {"close"}, "python",
               ["-c", "import pathlib; pathlib.Path('a.txt').write_text('x')"])
    await case("awk: print > file, refused at the close", {"close"}, "awk", ['BEGIN { print "x" > "a.txt" }'])
    await case("awk: print > file, refused at the open", {"open"}, "awk", ['BEGIN { print "x" > "a.txt" }'])
    await case("sed -i, refused at the close", {"close"}, "sed", ["-i", "s/a/b/", "a.txt"])
    await case("sed -i, refused at the rename", {"rename"}, "sed", ["-i", "s/a/b/", "a.txt"])
    await case("perl -pi, refused at the rename", {"rename"}, "perl", ["-pi", "-e", "s/a/b/", "a.txt"])
    await case("perl: print and close or die, refused at the close", {"close"}, "perl",
               ["-e", "open(my $f,'>','a.txt') or die; print $f 'x'; close($f) or die \"close: $!\""])
    await case("node: writeFileSync, refused at the close", {"close"}, "node",
               ["-e", "require('fs').writeFileSync('a.txt','x')"])
    spin = "f=open('a.txt','w'); f.write('x'); f.flush()\nwhile True: pass"
    await cancelled("a cancel while the program computes with a file open", spin, hold=False)
    await cancelled("a cancel while a close that commits is being answered",
                    "f=open('a.txt','w'); f.write('x'); f.close()\nwhile True: pass", hold=True)


asyncio.run(main())
