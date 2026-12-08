"""Probe F: the three orderings of the database commit and the file write, with a stop between the steps.

Run from the checkout: uv run python <this file> <scratch directory> <a 1 MiB tmpfs directory>
The database is a real SQLiteStorage. The "record" is the stat and hash last seen on the disk, kept
here in a dict, standing in for the per-file record a folder-backed storage would keep. A crash is a
raised Stop between the two steps: everything in memory is dropped, and the three facts that survive
(record, database row, file) are read back.
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import os
import shutil
import sys
import tempfile

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.storage.backends.sqlite import SQLiteStorage

ROOT, SMALL = sys.argv[1], sys.argv[2]
WHO = Authority.of(Principal("ada"))


class Stop(Exception):
    """The process died here."""


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()[:8]


def replace(path: str, body: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def disk_hash(path: str) -> str:
    try:
        with open(path, "rb") as handle:
            return digest(handle.read())
    except FileNotFoundError:
        return "absent"


async def db_hash(fs: AsyncVirtualFileSystem, path: str) -> str:
    row = await fs.stat(path, authority=WHO)
    return (row.rows[0].content_hash or "")[:8] if row.rows else "absent"


def verdict(record: str, database: str, disk: str) -> str:
    """The three-way reading a comparing pass can make: the record is the last state both sides agreed on."""
    if database == disk:
        return "agree (the record is refreshed)"
    if disk == record:
        return "only the database moved: write the file from the database"
    if database == record:
        return "only the disk moved: bring the file into the database, as a change made on the disk"
    return "both moved: a conflict"


async def setup(name: str) -> tuple[AsyncVirtualFileSystem, str, dict[str, str]]:
    folder = os.path.join(ROOT, name)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, ".vfs"))
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=os.path.join(folder, ".vfs", "storage.db")))
    await fs.write(path="/a.txt", content="v1\n", authority=WHO)
    replace(os.path.join(folder, "a.txt"), b"v1\n")
    return fs, folder, {"/a.txt": digest(b"v1\n")}


async def report(label: str, fs: AsyncVirtualFileSystem, folder: str, record: dict[str, str]) -> None:
    r, d, f = record["/a.txt"], await db_hash(fs, "/a.txt"), disk_hash(os.path.join(folder, "a.txt"))
    leftovers = [n for n in os.listdir(folder) if n.startswith(".vfs-tmp-")]
    print(f"  {label}\n    record={r} database={d} disk={f} temporary files={len(leftovers)} -> {verdict(r, d, f)}")
    await fs.close()


async def main() -> None:
    v1, v2 = digest(b"v1\n"), digest(b"v2\n")
    print(f"v1={v1} v2={v2}")

    print("# A. database first, then the file; stopped between the two")
    fs, folder, record = await setup("a")
    await fs.write(path="/a.txt", content="v2\n", authority=WHO)
    await report("after the stop", fs, folder, record)

    print("# B. the file first, then the database; stopped between the two")
    fs, folder, record = await setup("b")
    replace(os.path.join(folder, "a.txt"), b"v2\n")
    await report("after the stop", fs, folder, record)

    print("# C. the file first, then the database refuses (a stale precondition)")
    fs, folder, record = await setup("c")
    stale = (await fs.stat("/a.txt", authority=WHO)).rows[0].vid
    await fs.write(path="/a.txt", content="rival\n", authority=WHO)
    replace(os.path.join(folder, "a.txt"), b"rival\n")
    record["/a.txt"] = digest(b"rival\n")
    replace(os.path.join(folder, "a.txt"), b"v2\n")
    refused = await fs.write(path="/a.txt", content="v2\n", if_vid=stale, authority=WHO)
    print(f"    the database answered: {[str(e.kind) for e in refused.errors]}; the file already holds v2, and the body it replaced is gone from the disk")
    await report("after the refusal, before any repair", fs, folder, record)

    print("# D. a temporary file staged first, then the database, then the rename; stopped after the commit")
    fs, folder, record = await setup("d")
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=folder)
    with os.fdopen(fd, "wb") as handle:
        handle.write(b"v2\n")
        os.fsync(handle.fileno())
    await fs.write(path="/a.txt", content="v2\n", authority=WHO)
    await report("after the stop", fs, folder, record)

    print("# E. the same, stopped before the commit")
    fs, folder, record = await setup("e")
    fd, tmp = tempfile.mkstemp(prefix=".vfs-tmp-", dir=folder)
    with os.fdopen(fd, "wb") as handle:
        handle.write(b"v2\n")
    await report("after the stop", fs, folder, record)

    print("# F. database first, and another program writes the file between the commit and the file write")
    fs, folder, record = await setup("f")
    await fs.write(path="/a.txt", content="v2\n", authority=WHO)
    with open(os.path.join(folder, "a.txt"), "wb") as handle:
        handle.write(b"by another program\n")
    await report("before the file write runs", fs, folder, record)

    print("# G. the disk has no room: a 2 MiB body onto a 1 MiB file system")
    shutil.rmtree(os.path.join(SMALL, "g"), ignore_errors=True)
    os.makedirs(os.path.join(SMALL, "g"))
    target = os.path.join(SMALL, "g", "big.bin")
    replace(target, b"v1\n")
    try:
        replace(target, b"x" * (2 * 1024 * 1024))
    except OSError as exc:
        print(f"    {type(exc).__name__} errno={errno.errorcode[exc.errno]} raised by the write to the temporary file")
    print(f"    target still holds: {disk_hash(target) == v1}; temporary files left: {[n for n in os.listdir(os.path.dirname(target)) if n.startswith('.vfs-tmp-')]}")

    print("# H. the folder is read-only (the same tmpfs remounted ro by the caller of this probe is not done here);")
    print("#    a directory standing where the file is wanted")
    os.makedirs(os.path.join(ROOT, "h", "a.txt"), exist_ok=True)
    try:
        replace(os.path.join(ROOT, "h", "a.txt"), b"v2\n")
    except OSError as exc:
        print(f"    {type(exc).__name__} errno={errno.errorcode[exc.errno]} raised by the rename, after the temporary file was written and flushed")


asyncio.run(main())
