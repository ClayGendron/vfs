"""What wasiverse 0.1.0 sends a writable handle provider for each way a real program writes, removes and renames.

Run against wasiverse 0.1.0 from the package index, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 120 python <this file>

An async provider serves a tree in memory at `/`, applies each change faithfully, and records every call. The last
case serves the same tree by path, for the write of 0 bytes the path protocol makes. The probe asserts nothing.
"""

from __future__ import annotations

import asyncio

import wasiverse
from wasiverse import Errno, Mount, Stat

QUIET = ("stat_handle", "set_flags")


class Handles:
    """A writable handle provider over a tree in memory that records each call."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.open_paths: dict[int, str] = {}
        self.files = {"/work/a.txt": bytearray(b"abcdefgh\n"), "/work/b.txt": bytearray(b"bee\n")}
        self.files["/work/full/x"] = bytearray(b"x")
        self.files["/work/d.json"] = bytearray(b'{"a": 41}')
        self.dirs = {"/", "/work", "/work/full", "/tmp"}

    async def open(self, path: str, **flags: object) -> object:
        shown = {name: value for name, value in flags.items() if value and name != "follow_symlinks"}
        self.calls.append(("open", path, shown))
        if path in self.dirs:
            return self._handle(path), Stat("dir")
        if flags["folder_only"]:
            return Errno.ENOENT
        if path in self.files:
            if flags["create"] and flags["exclusive"]:
                return Errno.EEXIST
            if flags["truncate"]:
                self.files[path] = bytearray()
        elif flags["create"]:
            self.files[path] = bytearray()
        else:
            return Errno.ENOENT
        return self._handle(path), Stat("file", len(self.files[path]))

    def _handle(self, path: str) -> int:
        number = len(self.open_paths) + 1
        self.open_paths[number] = path
        return number

    async def read_at(self, handle: int, offset: int, max_bytes: int) -> bytes:
        self.calls.append(("read_at", handle, offset, max_bytes))
        return bytes(self.files[self.open_paths[handle]][offset : offset + max_bytes])

    async def write(self, handle: int, data: bytes, *, offset: int | None = None, append: bool = False) -> int:
        self.calls.append(("write", handle, len(data), offset, "append" if append else ""))
        body = self.files.setdefault(self.open_paths[handle], bytearray())
        at = len(body) if append or offset is None else offset
        body.extend(b"\0" * (at - len(body)))
        body[at : at + len(data)] = data
        return len(data)

    async def set_size(self, handle: int, size: int) -> None:
        self.calls.append(("set_size", handle, size))
        body = self.files[self.open_paths[handle]]
        del body[size:]
        body.extend(b"\0" * (size - len(body)))

    async def set_flags(self, handle: int, *, append: bool = False, nonblock: bool = False) -> None:
        self.calls.append(("set_flags", handle, append))

    async def stat_handle(self, handle: int) -> Stat:
        self.calls.append(("stat_handle", handle))
        path = self.open_paths[handle]
        return Stat("dir") if path in self.dirs else Stat("file", len(self.files.get(path, b"")))

    async def sync(self, handle: int, *, data_only: bool = False) -> None:
        self.calls.append(("sync", handle))

    async def close(self, handle: int, *, commit: bool = True) -> None:
        self.calls.append(("close", handle, f"commit={commit}"))

    async def readdir_page(self, handle: int, cursor: str | None = None, max_entries: int = 256) -> object:
        path = self.open_paths[handle].rstrip("/") + "/"
        names = {p[len(path) :].split("/")[0] for p in [*self.files, *self.dirs] if p.startswith(path) and p != path}
        return [(n, "dir" if path + n in self.dirs else "file") for n in sorted(names - {""})], None

    async def stat_path(self, path: str, *, follow_symlinks: bool = True) -> object:
        self.calls.append(("stat_path", path))
        if path in self.dirs:
            return Stat("dir")
        return Stat("file", len(self.files[path])) if path in self.files else Errno.ENOENT

    async def mkdir(self, path: str) -> object:
        self.calls.append(("mkdir", path))
        if path in self.dirs or path in self.files:
            return Errno.EEXIST
        self.dirs.add(path)
        return None

    async def remove(self, path: str) -> object:
        self.calls.append(("remove", path))
        if path in self.dirs:
            return Errno.EISDIR
        return None if self.files.pop(path, None) is not None else Errno.ENOENT

    async def rmdir(self, path: str) -> object:
        self.calls.append(("rmdir", path))
        if any(p.startswith(path + "/") for p in [*self.files, *self.dirs]):
            return Errno.ENOTEMPTY
        self.dirs.discard(path)
        return None

    async def rename(self, old_path: str, new_path: str) -> object:
        self.calls.append(("rename", old_path, new_path))
        if old_path in self.dirs:
            self.dirs = {new_path if p == old_path else p for p in self.dirs}
            return None
        if old_path not in self.files:
            return Errno.ENOENT
        self.files[new_path] = self.files.pop(old_path)
        return None

    async def set_times(self, request: dict) -> None:
        self.calls.append(("set_times", str(sorted(request.items()))))


class Paths:
    """The same tree by path, enough for one open to write."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.files = {"/work/a.txt": b"abcdefgh\n"}

    async def stat(self, path: str) -> Stat:
        if path in self.files:
            return Stat("file", len(self.files[path]))
        if path in ("/", "/work"):
            return Stat("dir")
        raise FileNotFoundError(path)

    async def list(self, path: str) -> list:
        return []

    async def read(self, path: str) -> bytes:
        return self.files[path]

    async def write(self, path: str, data: bytes) -> None:
        self.calls.append(("write", path, len(data)))
        self.files[path] = data

    async def mkdir(self, path: str) -> None: ...

    async def remove(self, path: str) -> None: ...

    async def rmdir(self, path: str) -> None: ...

    async def rename(self, old_path: str, new_path: str) -> None: ...


def show(label: str, done: wasiverse.Completed, calls: list[tuple]) -> None:
    """Print one run: its end, and each call beneath `/work` in order, a row of like calls as one."""
    print(f"--- {label}")
    print(f"    exit {done.exit_code} stopped {done.stopped!r} stdout {done.stdout[-120:]!r} stderr {done.stderr[-160:]!r}")
    print(f"    file calls {({k: v for k, v in done.files.calls.items() if v})} refused {done.files.refused}")
    rows: list[list] = []
    for call in calls:
        outside = call[0] in ("open", "stat_path") and not str(call[1]).startswith(("/work", "/tmp/"))
        if call[0] in QUIET or outside:
            continue
        if rows and rows[-1][0][0] == call[0] == "write":
            rows[-1].append(call)
        else:
            rows.append([call])
    for row in rows[:40]:
        total = f"  ... {len(row)} writes, {sum(c[2] for c in row)} bytes, last {row[-1]}" if len(row) > 1 else ""
        print(f"      {row[0]}{total}")
    if len(rows) > 40:
        print(f"      ... {len(rows) - 40} more")


async def case(label: str, program: str, args: list[str], *, stdin: bytes | None = None, **limits: object) -> None:
    files = Handles()
    done = await wasiverse.run_async(
        program, args, mounts=[Mount(files, "/", writable=True)], stdin=stdin, cwd="/work", **limits
    )
    show(label, done, files.calls)


async def python(label: str, code: str, **limits: object) -> None:
    await case(f"python: {label}", "python", ["-c", code], **limits)


async def main() -> None:
    await python("create, by open(path, 'w')", "open('new.txt','w').write('hello')")
    await python("truncate and rewrite", "open('a.txt','w').write('new')")
    await python("open to write and write nothing", "open('a.txt','w').close()")
    await python("append", "open('a.txt','a').write('more')")
    await python("write in the middle", "f=open('a.txt','r+b'); f.seek(2); f.write(b'XY'); f.close()")
    await python("exclusive create of a file that is there", "try: open('a.txt','x')\nexcept OSError as e: print(e.errno)")
    await python("truncate", "import os; f=open('a.txt','r+'); f.truncate(3); f.close(); os.truncate('b.txt', 1)")
    await python("a 1 MiB body in one write", "open('big','wb').write(b'x'*(1<<20))")
    await python("1,000 prints", "f=open('n.txt','w')\nfor i in range(1000): print('x'*99, file=f)\nf.close()")
    await python("flush, fsync, more, close", "import os; f=open('s','w'); f.write('1'); f.flush(); os.fsync(f.fileno()); f.write('2'); f.close()")
    await python("rename, replace, remove, mkdir, makedirs, rmdir",
                 "import os; os.rename('a.txt','c.txt'); os.replace('c.txt','b.txt'); os.remove('b.txt'); os.mkdir('d'); "
                 "os.makedirs('e/f'); os.rmdir('d')\ntry: os.rmdir('full')\nexcept OSError as e: print(e.errno)")
    await python("write, rename while open, write, close", "import os; f=open('t','w'); f.write('1'); f.flush(); os.rename('t','u'); f.write('2'); f.close()")
    await python("write, remove while open, write, close", "import os; f=open('t','w'); f.write('1'); f.flush(); os.remove('t'); f.write('2'); f.close()")
    await python("shutil.copy2, chmod and a link", "import os, shutil; shutil.copy2('a.txt','c.txt'); os.chmod('c.txt', 0o755)\ntry: os.symlink('a.txt','l')\nexcept OSError as e: print(e.errno)")
    await python("a name with a colon, and one that ends in a dot", "for n in ('a:b.txt', 'end.', 'con.txt'):\n  try: open(n,'w')\n  except OSError as e: print(n, e.errno)")
    await python("exit 3 with a file open", "import sys; f=open('t','w'); f.write('x'); sys.exit(3)")
    await python("an uncaught exception with a file open", "f=open('t','w'); f.write('x'); f.flush(); raise ValueError")
    await python("out of fuel with a file open", "open('kept','w').write('k'); f=open('t','w'); f.write('x'); f.flush()\nwhile True: pass", max_fuel=2_000_000_000)
    await python("out of time with a file open", "f=open('t','w'); f.write('x'); f.flush()\nwhile True: pass", timeout_s=2)
    await python("out of file calls with a file open", "f=open('t','w',buffering=1)\nwhile True: print('x', file=f)", max_file_calls=60)
    await case("awk: print > file, print >> file", "awk", ['BEGIN { print "x" > "out.txt"; print "y" > "out.txt"; print "z" >> "a.txt" }'])
    await case("jq: a filter, which writes no file", "jq", [".a", "d.json"])
    await case("sed: -i", "sed", ["-i", "s/abc/ABC/", "a.txt"])
    await case("perl: -pi", "perl", ["-pi", "-e", "s/abc/ABC/", "a.txt"])
    await case("perl: -pi.bak", "perl", ["-pi.bak", "-e", "s/abc/ABC/", "a.txt"])
    await case("ln (utils): a hard link and a symbolic link", "ln", ["a.txt", "l"])
    await case("ln -s (utils)", "ln", ["-s", "a.txt", "l"])
    await case("node: writeFileSync, appendFileSync, renameSync, rmSync", "node",
               ["-e", "const fs=require('fs'); fs.writeFileSync('n','1'); fs.appendFileSync('n','2'); fs.renameSync('n','m'); fs.rmSync('m')"])
    await case("sqlite3: create a table and a row", "sqlite3", ["x.db", "create table t(a); insert into t values (1);"])
    paths = Paths()
    done = await wasiverse.run_async(
        "python", ["-c", "open('/work/a.txt','w').write('new')"], mounts=[Mount(paths, "/", writable=True)]
    )
    show("python, over a provider that answers by path: truncate and rewrite", done, paths.calls)


asyncio.run(main())
