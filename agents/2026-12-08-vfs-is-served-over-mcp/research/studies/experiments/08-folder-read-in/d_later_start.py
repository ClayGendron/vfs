"""Probe D: what a later start costs: a stat of every file merged against one record a file.

Run: uv run python d_later_start.py <tree-root> <records-db> [mutate]

A sketch of the comparing pass's read side, on the standard library's
sqlite3 alone. The record table holds, for each path last seen on the
disk, its kind, size, modification time, change time, inode and content
hash. The walk yields paths in the byte order of the full path, the
table is read in pages of 10,000 rows in the same order, and the two
streams are merged. With "mutate", 100 files are rewritten, 10 deleted
and 10 added first, and the pass must find exactly those.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
import time
import tracemalloc
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).parent))
from b_walk import drop_caches, ordered  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Iterator

PAGE = 10_000
DDL = """
CREATE TABLE IF NOT EXISTS vfs_local_files (
    path TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    size INTEGER,
    mtime_ns INTEGER,
    ctime_ns INTEGER,
    inode INTEGER,
    executable INTEGER,
    content_hash BLOB,
    looked_ns INTEGER
) WITHOUT ROWID
"""


def record_of(root: str, path: str, found: os.stat_result | None, looked_ns: int) -> tuple:
    if found is None:
        return (path, "d", None, None, None, None, None, None, looked_ns)
    with open(root + path, "rb") as handle:
        digest = hashlib.sha256(handle.read()).digest()
    return (path, "f", found.st_size, found.st_mtime_ns, found.st_ctime_ns, found.st_ino,
            int(bool(found.st_mode & 0o111)), digest, looked_ns)


def fill(root: str, db: sqlite3.Connection) -> int:
    looked_ns = time.time_ns()
    batch: list[tuple] = []
    total = 0
    for path, found in ordered(root):
        batch.append(record_of(root, path, found, looked_ns))
        if len(batch) == PAGE:
            db.executemany("INSERT INTO vfs_local_files VALUES (?,?,?,?,?,?,?,?,?)", batch)
            db.commit()
            total += len(batch)
            batch = []
    if batch:
        db.executemany("INSERT INTO vfs_local_files VALUES (?,?,?,?,?,?,?,?,?)", batch)
        db.commit()
        total += len(batch)
    return total


def records(db: sqlite3.Connection, counter: dict[str, int]) -> Iterator[tuple]:
    after = ""
    while True:
        counter["selects"] += 1
        page = db.execute(
            "SELECT path, kind, size, mtime_ns, ctime_ns, inode FROM vfs_local_files WHERE path > ? ORDER BY path LIMIT ?",
            (after, PAGE),
        ).fetchall()
        yield from page
        if len(page) < PAGE:
            return
        after = page[-1][0]


def compare(root: str, db: sqlite3.Connection) -> dict[str, int]:
    """Merge the walk with the records; count what a pass would have to bring in. Nothing is written."""
    counts = {"selects": 0, "seen_files": 0, "seen_directories": 0, "unchanged": 0, "stat_differs": 0, "new": 0, "gone": 0}
    disk = ordered(root)
    kept = records(db, counts)
    here = next(disk, None)
    there = next(kept, None)
    while here is not None or there is not None:
        key_here = here[0].encode("utf-8", "surrogateescape") if here is not None else None
        key_there = there[0].encode() if there is not None else None
        if key_there is None or (key_here is not None and key_here < key_there):
            counts["new"] += 1
            counts["seen_files" if here[1] is not None else "seen_directories"] += 1
            here = next(disk, None)
        elif key_here is None or key_there < key_here:
            counts["gone"] += 1
            there = next(kept, None)
        else:
            found = here[1]
            if found is None:
                counts["seen_directories"] += 1
                counts["unchanged"] += there[1] == "d"
            else:
                counts["seen_files"] += 1
                same = (there[1], there[2], there[3], there[4], there[5]) == (
                    "f", found.st_size, found.st_mtime_ns, found.st_ctime_ns, found.st_ino)
                counts["unchanged" if same else "stat_differs"] += 1
            here = next(disk, None)
            there = next(kept, None)
    return counts


def mutate(root: str) -> tuple[int, int, int]:
    """Rewrite 100 files in place at the same size, delete 10, add 10; return the three counts done."""
    files = [path for path, found in ordered(root) if found is not None]
    rewritten = files[500::1000][:100]
    for path in rewritten:
        with open(root + path, "r+b") as handle:
            handle.write(b"# changed\n")
    deleted = files[250::10_000][:10]
    for path in deleted:
        os.unlink(root + path)
    stamp = time.time_ns()
    for index in range(10):
        with open(f"{root}/added-{stamp}-{index}.md", "wb") as handle:
            handle.write(b"new\n")
    return len(rewritten), len(deleted), 10


def main(root: str, database: str, do_mutate: bool) -> None:
    fresh = not os.path.exists(database)
    db = sqlite3.connect(database)
    db.execute("PRAGMA journal_mode = WAL")
    db.execute(DDL)
    if fresh:
        began = time.perf_counter()
        total = fill(root, db)
        print(f"filled {total} records in {time.perf_counter() - began:.2f}s (every file read and hashed); "
              f"table bytes {os.path.getsize(database)}")
    if do_mutate:
        rewritten, deleted, added = mutate(root)
        print(f"mutated: {rewritten} rewritten in place at the same size, {deleted} deleted, {added} added")

    db.set_trace_callback(None)
    writes_before = db.total_changes
    began = time.perf_counter()
    counts = compare(root, db)
    print(f"later start, warm: {time.perf_counter() - began:.2f}s {counts} rows changed by the pass {db.total_changes - writes_before}")

    if os.geteuid() == 0 and not do_mutate:
        db.close()
        drop_caches()
        db = sqlite3.connect(database)
        began = time.perf_counter()
        counts = compare(root, db)
        print(f"later start, cold (page cache dropped, table and tree): {time.perf_counter() - began:.2f}s {counts}")

    tracemalloc.start()
    compare(root, db)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print("peak traced memory of the pass, bytes", peak)
    db.close()


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), sys.argv[2], len(sys.argv) > 3 and sys.argv[3] == "mutate")
