"""One small async face over the two engines, each on the driver and the settings vfs itself uses.

SQLite: the standard driver, 16 KB pages, WAL, synchronous FULL, `executemany`. Postgres: asyncpg, binary
COPY for inserts, REPEATABLE READ for reads. Every call adds to `stats`: statements, bind parameters, rows and bytes.
"""

from __future__ import annotations

import os
import sqlite3
from collections import Counter
from pathlib import Path

import asyncpg

SCRATCH = Path("/tmp/claude-0/s/006390282487/scratchpad/03")
DSN = "postgresql://vfs:vfs@localhost:15419/"
DATABASE = "spike_03"
SQLITE_BINDS = 32_700
COPY_PAGE = 20_000


def weight(row: tuple) -> int:
    """The payload bytes of one row as read or sent: a blob or a text by its length, a number as 8."""
    return sum(len(v) if isinstance(v, bytes | str) else 8 for v in row)


class Lite:
    name = "sqlite"

    def __init__(self, label: str) -> None:
        self.path = SCRATCH / f"{label}.db"
        self.drop()
        self.db = self.connect()
        self.stats: Counter[str] = Counter()

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, isolation_level=None)
        for pragma in ("page_size=16384", "journal_mode=WAL", "synchronous=FULL", "mmap_size=8589934592"):
            db.execute(f"PRAGMA {pragma}")
        db.execute("PRAGMA cache_size=-262144")
        db.execute("PRAGMA busy_timeout=20000")
        return db

    def drop(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            Path(f"{self.path}{suffix}").unlink(missing_ok=True)

    async def run(self, sql: str) -> None:
        self.db.execute(sql)

    async def begin(self) -> None:
        self.db.execute("BEGIN IMMEDIATE")

    async def commit(self) -> None:
        self.db.execute("COMMIT")

    async def insert(self, table: str, columns: tuple[str, ...], rows: list[tuple]) -> None:
        if not rows:
            return
        marks = ",".join("?" * len(columns))
        self.db.executemany(f"INSERT INTO {table}({','.join(columns)}) VALUES ({marks})", rows)
        self.stats.update(statements=1, binds=len(columns), rows=len(rows))

    async def fetch(self, sql: str, args: tuple = ()) -> list[tuple]:
        rows = self.db.execute(sql, args).fetchall()
        self.stats.update(statements=1, binds=len(args), rows=len(rows), bytes=sum(map(weight, rows)))
        return rows

    async def fetch_in(self, sql: str, keys: list[int], tail: str = "") -> list[tuple]:
        """`sql` ends with a column name; the keys are bound as an IN list, a chunk at a time."""
        out: list[tuple] = []
        for at in range(0, len(keys), SQLITE_BINDS):
            part = keys[at : at + SQLITE_BINDS]
            out += await self.fetch(f"{sql} IN ({','.join('?' * len(part))}) {tail}", tuple(part))
        return out

    async def execute_in(self, sql: str, keys: list[int]) -> None:
        for at in range(0, len(keys), SQLITE_BINDS):
            part = keys[at : at + SQLITE_BINDS]
            self.db.execute(f"{sql} IN ({','.join('?' * len(part))})", part)
            self.stats.update(statements=1, binds=len(part))

    async def size(self, tables: list[str]) -> int:
        marks = ",".join("?" * len(tables))
        named = f"SELECT name FROM sqlite_schema WHERE tbl_name IN ({marks})"
        got = self.db.execute(f"SELECT sum(pgsize) FROM dbstat WHERE aggregate = TRUE AND name IN ({named})", tables)
        return got.fetchone()[0] or 0

    async def settle(self) -> None:
        self.db.execute("PRAGMA wal_autocheckpoint=0")
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    async def log_mark(self) -> tuple[int, int]:
        """The write-ahead log's length; the second number is Postgres's alone."""
        wal = Path(f"{self.path}-wal")
        return (os.path.getsize(wal) if wal.exists() else 0), 0

    async def close(self) -> None:
        self.db.close()
        self.drop()


class Pg:
    name = "postgres"

    def __init__(self) -> None:
        self.stats: Counter[str] = Counter()

    @classmethod
    async def open(cls, *, fresh: bool = True) -> Pg:
        if fresh:
            admin = await asyncpg.connect(DSN + "vfs")
            await admin.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
            await admin.execute(f"CREATE DATABASE {DATABASE}")
            await admin.close()
        self = cls()
        self.db = await asyncpg.connect(DSN + DATABASE, command_timeout=300)
        self.txn = None
        return self

    async def run(self, sql: str) -> None:
        await self.db.execute(sql)

    async def begin(self) -> None:
        self.txn = self.db.transaction()
        await self.txn.start()

    async def commit(self) -> None:
        await self.txn.commit()

    async def insert(self, table: str, columns: tuple[str, ...], rows: list[tuple]) -> None:
        for at in range(0, len(rows), COPY_PAGE):
            await self.db.copy_records_to_table(table, records=rows[at : at + COPY_PAGE], columns=columns)
            self.stats.update(statements=1)
        self.stats.update(rows=len(rows))

    async def fetch(self, sql: str, args: tuple = ()) -> list[tuple]:
        rows = [tuple(r) for r in await self.db.fetch(sql, *args)]
        self.stats.update(statements=1, binds=len(args), rows=len(rows), bytes=sum(map(weight, rows)))
        return rows

    async def fetch_in(self, sql: str, keys: list[int], tail: str = "") -> list[tuple]:
        rows = [tuple(r) for r in await self.db.fetch(f"{sql} = ANY($1::bigint[]) {tail}", keys)]
        self.stats.update(statements=1, binds=len(keys), rows=len(rows), bytes=sum(map(weight, rows)))
        return rows

    async def execute_in(self, sql: str, keys: list[int]) -> None:
        await self.db.execute(f"{sql} = ANY($1::bigint[])", keys)
        self.stats.update(statements=1, binds=len(keys))

    async def size(self, tables: list[str]) -> int:
        return sum([await self.db.fetchval("SELECT pg_total_relation_size($1::regclass)", t) for t in tables])

    async def settle(self) -> None:
        """A checkpoint, so the next touch of each page logs its full image."""
        await self.db.execute("CHECKPOINT")

    async def log_mark(self) -> tuple[int, int]:
        """This connection's own log bytes, and those of them that are full page images: neighbours do not count."""
        await self.db.execute("SELECT pg_stat_force_next_flush()")
        await self.db.execute("SELECT 1")
        row = await self.db.fetchrow("SELECT wal_bytes, wal_fpi_bytes FROM pg_stat_get_backend_wal(pg_backend_pid())")
        return int(row[0]), int(row[1])

    async def close(self) -> None:
        await self.db.close()
        admin = await asyncpg.connect(DSN + "vfs")
        await admin.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        await admin.close()
