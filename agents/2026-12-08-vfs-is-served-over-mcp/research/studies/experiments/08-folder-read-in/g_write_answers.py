"""Probe G: what the storage's own write and delete answer in the cases a comparing pass depends on.

Run from the project: uv run python g_write_answers.py <scratch-directory>

Each case is one call on a fresh SQLite storage, as the system actor.
The answer's success, the status of each row and the kind and path of
each error are printed. Nothing is timed.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

from sqlalchemy import text

from vfs import Authority, Entry
from vfs.paths import Path as VfsPath
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()


def shown(answer) -> str:  # noqa: ANN001
    rows = [(row.path, row.status) for row in answer]
    errors = [(error.kind, error.path, error.message[:90]) for error in answer.errors]
    return f"ok {answer.success} rows {rows} errors {errors}"


async def write(storage: SQLiteStorage, *entries: Entry) -> object:
    return await storage.write(entries=list(entries), parents=True, authority=SYSTEM)


async def hashes(storage: SQLiteStorage, *paths: str) -> dict[str, tuple]:
    async with storage.engine.connect() as connection:
        found = await connection.execute(
            text("SELECT path, content_hash, size_bytes, source, executable, version, owner_id, deleted_at FROM vfs_entries")
        )
        return {row[0]: tuple(row[1:]) for row in found if row[0] in paths}


async def main(scratch: str) -> None:
    os.makedirs(scratch, exist_ok=True)
    database = scratch + "/g.db"
    for suffix in ("", "-wal", "-shm"):
        Path(database + suffix).unlink(missing_ok=True)
    storage = SQLiteStorage(path=database)

    print("1 a directory and files under it, in one batch, in byte order")
    batch = [
        Entry(path="/docs", kind="directory"),
        Entry(path="/docs/a.md", content="alpha\n"),
        Entry(path="/docs/empty", kind="directory"),
        Entry(path="/LICENSE", content="text of a licence\n"),
        Entry(path="/Makefile", content=""),
    ]
    print("  first :", shown(await write(storage, *batch)))
    print("  second:", shown(await write(storage, *batch)))

    print("2 a directory entry for a directory that a file write already made as a parent")
    print("  ", shown(await write(storage, Entry(path="/made/by/parent.md", content="x\n"))))
    print("  ", shown(await write(storage, Entry(path="/made", kind="directory"), Entry(path="/made/by", kind="directory"))))

    print("3 a file where a directory row stands, with one good entry in the same batch")
    print("  ", shown(await write(storage, Entry(path="/docs", content="now a file\n"), Entry(path="/good.md", content="good\n"))))
    print("   /good.md written:", "/good.md" in await hashes(storage, "/good.md"))

    print("4 a file beneath a path that is a file, with one good entry in the same batch")
    print("  ", shown(await write(storage, Entry(path="/LICENSE/part.md", content="x\n"), Entry(path="/good.md", content="good\n"))))
    print("   /good.md written:", "/good.md" in await hashes(storage, "/good.md"))

    print("5 bytes that are not UTF-8, written twice; and text, against the sha256 of the same bytes")
    raw = b"\xff\xfe\x00binary\x00"
    words = "café ☃\n"
    print("  first :", shown(await write(storage, Entry(path="/blob.bin", data=raw), Entry(path="/words.txt", content=words))))
    print("  second:", shown(await write(storage, Entry(path="/blob.bin", data=raw), Entry(path="/words.txt", content=words))))
    kept = await hashes(storage, "/blob.bin", "/words.txt")
    print("   bytes row:", kept["/blob.bin"][1:4], "hash equals sha256 of the bytes:", kept["/blob.bin"][0] == hashlib.sha256(raw).hexdigest())
    print("   text row :", kept["/words.txt"][1:4], "hash equals sha256 of the UTF-8:", kept["/words.txt"][0] == hashlib.sha256(words.encode()).hexdigest())
    print("   owner of a row the system actor wrote:", kept["/words.txt"][5])

    print("6 the same body with the executable bit changed, then unchanged")
    print("  ", shown(await write(storage, Entry(path="/run.sh", content="#!/bin/sh\n", executable=False))))
    print("  ", shown(await write(storage, Entry(path="/run.sh", content="#!/bin/sh\n", executable=True))))
    print("  ", shown(await write(storage, Entry(path="/run.sh", content="#!/bin/sh\n", executable=True))))
    print("   row:", (await hashes(storage, "/run.sh"))["/run.sh"][3:5])

    print("7 a file's body replaced: the version table afterwards")
    print("  ", shown(await write(storage, Entry(path="/docs/a.md", content="alpha, changed\n"))))
    async with storage.engine.connect() as connection:
        found = await connection.execute(text("SELECT * FROM vfs_versions"))
        wanted = [name for name in found.keys() if name in {"version", "actor", "provenance", "source_identity", "size_bytes"}]
        versions = [{name: row._mapping[name] for name in wanted} for row in found]
    print("   version rows:", versions)

    print("8 a delete of one path that exists and one that does not")
    print("  ", shown(await storage.delete(paths=[VfsPath("/LICENSE"), VfsPath("/never-was.md")], cascade=True, authority=SYSTEM)))
    print("   /LICENSE deleted_at set:", (await hashes(storage, "/LICENSE")).get("/LICENSE", (None,) * 7)[6] is not None)
    print("  only the one that does not:", shown(await storage.delete(paths=[VfsPath("/never-was.md")], cascade=True, authority=SYSTEM)))
    print("  the one that exists, alone:", shown(await storage.delete(paths=[VfsPath("/LICENSE")], cascade=True, authority=SYSTEM)))
    print("  the same one again, now deleted:", shown(await storage.delete(paths=[VfsPath("/LICENSE")], cascade=True, authority=SYSTEM)))

    print("9 a delete of a directory with what is under it, then a write at a deleted path")
    print("  ", shown(await storage.delete(paths=[VfsPath("/docs")], cascade=True, authority=SYSTEM)))
    print("  ", shown(await write(storage, Entry(path="/docs/a.md", content="back again\n"))))

    print("10 a name the namespace does not take, with one good entry in the same batch")
    try:
        bad = Entry(path="/ends-with-space /x.md", content="x\n")
        print("   the entry was built with path", repr(bad.path))
        print("  ", shown(await write(storage, bad, Entry(path="/good2.md", content="good\n"))))
    except Exception as failure:  # noqa: BLE001
        print("   building the entry raised", type(failure).__name__, str(failure)[:160])
    try:
        Entry(path="/ctl\x07.md", content="x\n")
        print("   a control character was accepted")
    except Exception as failure:  # noqa: BLE001
        print("   a control character raised", type(failure).__name__, str(failure).splitlines()[0][:160])

    print("13 one refusal names every path of its class: two files where directories stand, then two paths the database does not hold")
    print("  ", shown(await write(storage, Entry(path="/dir-one", kind="directory"), Entry(path="/dir-two", kind="directory"))))
    print("  ", shown(await write(storage, Entry(path="/dir-one", content="x\n"), Entry(path="/ok.md", content="ok\n"), Entry(path="/dir-two", content="y\n"))))
    print("  ", shown(await storage.delete(paths=[VfsPath("/gone-one.md"), VfsPath("/run.sh"), VfsPath("/gone-two.md")], cascade=True, authority=SYSTEM)))
    print("   a write beneath a file and a file where a directory stands, together:")
    print("  ", shown(await write(storage, Entry(path="/run.sh/under.md", content="x\n"), Entry(path="/dir-one", content="x\n"))))

    print("11 the engine's cap on one stored value, read two ways")
    async with storage.engine.connect() as connection:
        options = [row[0] for row in await connection.execute(text("PRAGMA compile_options"))]
    plain = sqlite3.connect(":memory:")
    print("   PRAGMA compile_options on the storage's connection:", [option for option in options if option.startswith("MAX_LENGTH")])
    print("   getlimit(SQLITE_LIMIT_LENGTH) on a plain connection:", plain.getlimit(sqlite3.SQLITE_LIMIT_LENGTH), "sqlite", sqlite3.sqlite_version)
    plain.close()

    await storage.close()

    print("12 a table the storage does not know, made in the same file; then a second storage object on the file")
    plain = sqlite3.connect(database)
    plain.execute("CREATE TABLE vfs_local_files (path TEXT PRIMARY KEY, kind TEXT NOT NULL) WITHOUT ROWID")
    plain.execute("INSERT INTO vfs_local_files VALUES ('/words.txt', 'f')")
    plain.commit()
    plain.close()
    again = SQLiteStorage(path=database)
    touched = await again.first_touch()
    print("   first touch:", touched.success, [(error.kind, error.message[:120]) for error in touched.errors])
    print("   a write afterwards:", shown(await write(again, Entry(path="/after.md", content="after\n"))))
    rebuilt = await again.rebuild()
    print("   a full index pass afterwards:", rebuilt.success, [(error.kind, error.message[:120]) for error in rebuilt.errors])
    async with again.engine.connect() as connection:
        print("   the table's rows afterwards:", [tuple(row) for row in await connection.execute(text("SELECT * FROM vfs_local_files"))])
    await again.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
