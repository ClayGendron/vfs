"""Probe: what today's head gate answers, and what a label-only seek would answer under a relabel in flight."""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path

from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.authority import Authority, Principal

BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))
SYSTEM = Authority.system()


def seek(db: str) -> object:
    with sqlite3.connect(db) as con:
        found = con.execute("SELECT path, everyone_level FROM vfs_entries WHERE everyone_level < 5 LIMIT 1").fetchone()
        plan = con.execute("EXPLAIN QUERY PLAN SELECT 1 FROM vfs_entries WHERE everyone_level < 5 LIMIT 1").fetchall()
    return found, [row[-1] for row in plan]


async def part1(tmp: Path) -> None:
    db = str(tmp / "one.db")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db))
    assert (await fs.write(path="/a.txt", content="a")).success
    print("1a open posture, named caller no grant, sweep:", (await fs.sweep(authority=CAROL)).success)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/", "bob", "read_write", authority=SYSTEM)).success
    print("1b posture none, bob granted read_write on /, sweep:", (await fs.sweep(authority=BOB)).success)
    print("1c posture none, carol no grant, sweep:", [e.kind for e in (await fs.sweep(authority=CAROL)).errors])
    print("1d label seek:", seek(db))
    await fs.close()


async def part2(tmp: Path) -> None:
    db = str(tmp / "two.db")
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db))
    assert (await fs.write(path="/a.txt", content="a")).success
    assert (await fs.write(path="/closed/b.txt", content="b", parents=True)).success
    assert (await fs.set_posture("/closed", "none", authority=SYSTEM)).success
    print("2a settled closing posture, carol sweep:", [e.kind for e in (await fs.sweep(authority=CAROL)).errors])
    await fs.close()
    with sqlite3.connect(db) as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        relabel = next(t for t in tables if "relabel" in t)
        print("2b relabel table:", relabel, con.execute(f"SELECT * FROM {relabel}").fetchall())
        # A relabel that has not yet reached its rows: labels still read_write, the mark standing.
        con.execute("UPDATE vfs_entries SET everyone_level = 5")
        revision = con.execute("SELECT max(revision) FROM vfs_entries").fetchone() if False else None
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({relabel})")]
        print("2c relabel columns:", cols, revision)
        con.execute(f"INSERT INTO {relabel} (path_prefix, revision, cursor) VALUES ('/closed', 1, NULL)")
    print("2d label seek with the mark standing:", seek(db))
    fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db))
    print("2e today's gate, carol sweep with the mark standing:", [e.kind for e in (await fs.sweep(authority=CAROL)).errors])
    await fs.close()


async def main() -> None:
    with tempfile.TemporaryDirectory(dir=sys.argv[1]) as tmp:
        await part1(Path(tmp))
        await part2(Path(tmp))


asyncio.run(main())
