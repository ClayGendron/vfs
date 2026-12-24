"""What the design's locks are held for: rows, WAL bytes and, as an indication, milliseconds.

    uv run python <this directory>/costs.py     # needs database spike_05 on localhost:15419

1. Today's rebuild publish on the real vfs_entries table: every covered row updated in one transaction.
2. The registry publish in its place.
3. A refresh's flip slice of 256 entries.
4. A SQLite write's transaction with 0, 1 and 800 fresh rows a file.
5. A delta's BM25 bound under a mean length it was not built with.
"""

from __future__ import annotations

import math
import random
import sqlite3
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

import psycopg
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from vfs.models.rows import build_vfs_tables

URL = "postgresql://vfs:vfs@localhost:15419/spike_05"
ROWS = 100_000


def lsn(c):
    return c.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]


def timed(c, name, *statements):
    c.commit()
    before, begun = lsn(c), perf_counter()
    rows = sum(max(0, c.execute(sql).rowcount) for sql in statements)
    held = perf_counter() - begun
    c.commit()
    wal = c.execute("SELECT %s::pg_lsn - %s::pg_lsn", (lsn(c), before)).fetchone()[0]
    print(f"{name}: {rows:,} rows, {int(wal):,} WAL bytes, locks held {held * 1000:,.1f} ms before the commit")


def postgres() -> None:
    dialect = postgresql.dialect()
    entry = build_vfs_tables().entry
    with psycopg.connect(URL) as c:
        c.execute("DROP TABLE IF EXISTS vfs_entries CASCADE")
        c.execute("DROP TABLE IF EXISTS registry")
        c.execute(str(CreateTable(entry).compile(dialect=dialect)))
        for index in entry.indexes:
            c.execute(str(CreateIndex(index).compile(dialect=dialect)))
        print(f"vfs_entries carries {c.execute('SELECT count(*) FROM pg_indexes WHERE tablename = %s', ('vfs_entries',)).fetchone()[0]} indexes")
        key = "lpad(to_hex(n), 32, '0')::uuid"
        c.execute(
            f"INSERT INTO vfs_entries (entry_id, parent_id, path, name, kind, version, body_version, content_hash, ext, "
            f"lines, size_bytes, executable, chunked, encoded, indexable, source, everyone_level, owner_id, indexed_epoch) "
            f"SELECT {key}, {key}, '/d/' || n, n::text, 'file', 1, 1, md5(n::text), 'txt', 1, 4096, false, true, true, "
            f"true, 'text', 5, 'u', 1 FROM generate_series(1, {ROWS}) n"
        )
        c.execute("CREATE TABLE registry (epoch int PRIMARY KEY, folded_into int)")
        c.execute("INSERT INTO registry SELECT n FROM generate_series(1, 300) n")
        c.commit()
        c.autocommit = True
        c.execute("VACUUM ANALYZE vfs_entries")
        c.autocommit = False
        timed(c, "1. today's publish, stamps on rows already encoded",
              "UPDATE vfs_entries SET encoded = true, indexed_epoch = 9")  # fmt: skip
        with psycopg.connect(URL) as rival:
            c.execute("UPDATE vfs_entries SET indexed_epoch = 10")
            rival.execute("SET lock_timeout = '200ms'")
            rival.commit()
            try:
                rival.execute("UPDATE vfs_entries SET version = version + 1 WHERE path = '/d/5'")
                print("   an edit of one file during it: lands")
            except psycopg.errors.LockNotAvailable:
                print("   an edit of one file during it: waits for the publish to commit")
        c.rollback()
        timed(c, "2. the registry's publish, 300 segments folded",
              "UPDATE registry SET folded_into = 301 WHERE folded_into IS NULL", "INSERT INTO registry VALUES (301)")  # fmt: skip
        ids = ",".join(str(n) for n in range(100, 356))
        c.execute(f"UPDATE vfs_entries SET encoded = false, indexed_epoch = 0 WHERE id IN ({ids})")
        for k in range(3):
            timed(c, f"3. a flip slice of 256 ({k})",
                  f"UPDATE vfs_entries SET encoded = true, indexed_epoch = {20 + k} WHERE id IN (SELECT id FROM vfs_entries "
                  f"WHERE id IN ({ids}) AND version = 1 ORDER BY id FOR UPDATE SKIP LOCKED)")  # fmt: skip
        c.execute("DROP TABLE vfs_entries CASCADE")
        c.execute("DROP TABLE registry")


def sqlite() -> None:
    path = Path(tempfile.mkdtemp()) / "hold.db"
    c = sqlite3.connect(path, isolation_level=None)
    for pragma in ("journal_mode = WAL", "synchronous = FULL", "wal_autocheckpoint = 0"):
        c.execute(f"PRAGMA {pragma}")
    c.execute("CREATE TABLE content (id INTEGER PRIMARY KEY, body TEXT)")
    c.execute("CREATE TABLE one (entry INTEGER PRIMARY KEY, stamp INTEGER, grams BLOB)")
    c.execute("CREATE TABLE many (gram INTEGER, entry INTEGER, PRIMARY KEY (gram, entry)) WITHOUT ROWID")
    rng, wal = random.Random(0), Path(f"{path}-wal")
    for name in ("no fresh rows", "one row of 1,600 bytes", "800 rows, one a gram"):
        held, size = [], wal.stat().st_size if wal.exists() else 0
        for _ in range(200):
            e, body = rng.getrandbits(40), rng.randbytes(2048).hex()
            grams = sorted((rng.getrandbits(24), e) for _ in range(800))
            begun = perf_counter()
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT INTO content VALUES (?, ?)", (e, body))
            if name.startswith("one"):
                c.execute("INSERT INTO one VALUES (?, 1, ?)", (e, body[:1600].encode()))
            elif name.startswith("800"):
                c.executemany("INSERT OR IGNORE INTO many VALUES (?, ?)", grams)
            c.execute("COMMIT")
            held.append((perf_counter() - begun) * 1000)
        grew = (wal.stat().st_size - size) // 200
        print(f"4. SQLite, a 4 KB file with {name}: {grew:,} WAL bytes a write, writer held {statistics.median(held):.2f} ms at the median")


def bounds() -> None:
    rng, worst, over = random.Random(0), 0.0, 0
    for _ in range(1_000_000):
        tf, dl = rng.randint(1, 50), rng.randint(1, 2000)
        built, now = rng.uniform(20, 800), rng.uniform(20, 800)
        k1, b = 1.2, 0.75
        weight = lambda avg: tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avg))  # noqa: E731
        over += weight(now) > weight(built) * (1 + 1e-12)
        worst = max(worst, weight(now) / (weight(built) * max(1.0, now / built)))
    print(f"5. a stored bound is too low for {over:,} of 1,000,000 draws under another mean length; "
          f"lifted by max(1, now / built) it is never exceeded (worst ratio {worst:.6f}, {math.isclose(worst, 1) or worst < 1})")  # fmt: skip


if __name__ == "__main__":
    postgres()
    sqlite()
    bounds()
