"""The combined write on both engines: vfs's own tables, a gram signature row, and one lexical shape beside them.

The entry, content, version, edge and chunk tables are built from ``build_vfs_tables``, every index included, so a
write pays today's index upkeep. The connection faces are study 03's (``engines.py``): sqlite3 with vfs's pragmas,
asyncpg with binary COPY. A write is one transaction and derives nothing inside it.
"""

from __future__ import annotations

import datetime
import importlib.util
import itertools
import random
import time
import uuid
from pathlib import Path
from typing import Any, NamedTuple

from data import SCRATCH, File
from shapes import Shape
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateIndex, CreateTable

from vfs.models.rows import build_vfs_tables

_spec = importlib.util.spec_from_file_location("engines03", Path(__file__).parents[1] / "03-gram-shapes" / "engines.py")
engines = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engines)
engines.DATABASE, engines.SCRATCH = "spike_08", SCRATCH
Lite, Pg, DSN = engines.Lite, engines.Pg, engines.DSN + "spike_08"

NOW = datetime.datetime(2026, 12, 23, 12, tzinfo=datetime.UTC)
ENTRY = (
    "id entry_id parent_id path name kind version body_version content_hash mime_type ext lines size_bytes executable"
    " chunked encoded indexable indexed_epoch chunk_source_hash chunk_generation source owner_id everyone_level"
    " created_at updated_at name_generation index_stamp chunk_count token_count"
).split()
VERSION = "entry_id version_number payload_kind content_hash lines size_bytes actor provenance grant_revision created_at source".split()
EDGE = "source_id target_id edge_type provenance".split()
CHUNK = "id entry_id chunk_index line_start line_end content_hash encoded content".split()
SIGNATURE = ("entry", "stamp", "lg", "bits")


class Write(NamedTuple):
    """One file as one write call sees it: its ids, its stamp, its first chunk id."""

    entry: int
    stamp: int
    first: int
    file: File


class Mint:
    """Hands out entry ids, stamps and chunk-id ranges, the same sequence for every shape."""

    def __init__(self, start: int = 1) -> None:
        self.entries, self.stamps, self.chunk = itertools.count(start), itertools.count(start), start * 10

    def new(self, file: File, entry: int | None = None) -> Write:
        first, self.chunk = self.chunk, self.chunk + len(file.pieces)
        return Write(next(self.entries) if entry is None else entry, next(self.stamps), first, file)


def ulid(n: int, engine: str) -> Any:
    """A time-ordered 128-bit id: a millisecond stamp from *n*, then random bits seeded by it."""
    value = ((1_766_000_000_000 + n) << 80) | random.Random(n).getrandbits(80)
    return uuid.UUID(int=value) if engine == "postgres" else value.to_bytes(16, "big")


async def schema(db: Any, shape: Shape) -> None:
    dialect = postgresql.dialect() if db.name == "postgres" else sqlite.dialect()
    tables = build_vfs_tables()
    for table in (tables.entry, tables.content, tables.versions, tables.edges, tables.chunks):
        await db.run(str(CreateTable(table).compile(dialect=dialect)))
        for index in sorted(table.indexes, key=lambda i: str(i.name)):
            await db.run(str(CreateIndex(index).compile(dialect=dialect)))
    big = "BIGINT" if db.name == "postgres" else "INTEGER"
    for column in ("index_stamp", "chunk_count", "token_count"):
        await db.run(f"ALTER TABLE vfs_entries ADD COLUMN {column} {big}")
    blob = "BYTEA" if db.name == "postgres" else "BLOB"
    if not shape.merged:
        await db.run(
            f"CREATE TABLE fresh_grams (entry {big} PRIMARY KEY, stamp {big} NOT NULL, lg SMALLINT NOT NULL,"
            f" bits {blob} NOT NULL)"
        )
    for sql in shape.ddl(db.name):
        await db.run(sql)


def body_rows(engine: str, w: Write) -> list[tuple[str, tuple, list[tuple]]]:
    f, eid = w.file, ulid(w.entry, engine)
    folder = ulid(500_000_000 + w.entry // 8, engine)
    name = f"{w.entry}-{f.path.rsplit('/', 1)[-1]}"
    path, ext = f"{f.path.rsplit('/', 1)[0]}/{name}", name.rsplit(".", 1)[-1]
    now = NOW + datetime.timedelta(milliseconds=w.entry)
    if engine == "sqlite":
        now = now.strftime("%Y-%m-%d %H:%M:%S.%f")
    lines, size = f.body.count("\n"), len(f.body.encode())
    tokens = sum(p.dl for p in f.pieces)
    entry = (w.entry, eid, folder, path, name, "file", 1, 1, f.digest, "text/plain", ext, lines, size, False, True,
             False, True, 0, f.digest, "g3:1f0c9a7be2d4", "text", f"user-{w.entry % 1000}", 5, now, now, 0, w.stamp,
             len(f.pieces), tokens)  # fmt: skip
    version = (eid, 1, "live", f.digest, lines, size, f"user-{w.entry % 1000}", "session", 7, now, "text")
    return [
        ("vfs_entries", tuple(ENTRY), [entry]),
        ("vfs_content", ("entry_id", "created_at", "content"), [(eid, now, f.body)]),
        ("vfs_versions", tuple(VERSION), [version]),
        ("vfs_edges", tuple(EDGE), [(folder, eid, "fs", "system")]),
    ]


def chunk_rows(engine: str, shape: Shape, w: Write) -> tuple[str, tuple, list[tuple]]:
    eid = ulid(w.entry, engine)
    rows = [
        (w.first + n, eid, n, p.first, p.last, p.digest, False, p.text, *shape.chunk_extra(p))
        for n, p in enumerate(w.file.pieces)
    ]
    return ("vfs_chunks", (*CHUNK, *shape.chunk_columns), rows)


def rows_of(engine: str, shape: Shape, w: Write, parts: str = "bcgl") -> list[tuple[str, tuple, list[tuple]]]:
    """Every row of the write by table: *parts* picks body, chunks, gram signature and lexical rows."""
    out = body_rows(engine, w) if "b" in parts else []
    if "c" in parts:
        out.append(chunk_rows(engine, shape, w))
    if "g" in parts and not shape.merged:
        out.append(("fresh_grams", SIGNATURE, [(w.entry, w.stamp, w.file.lg, w.file.bits)]))
    if "l" in parts:
        out += shape.rows(w)
    return [part for part in out if part[2]]


class Statements:
    """The insert text by engine: one prepared INSERT for a single row, COPY or executemany for more."""

    def __init__(self) -> None:
        self.sql: dict[tuple[str, tuple], str] = {}

    async def send(self, db: Any, conn: Any, rows: list[tuple[str, tuple, list[tuple]]]) -> None:
        for table, columns, records in rows:
            if db == "sqlite":
                sql = self.sql.get((table, columns)) or self.sql.setdefault(
                    (table, columns), f"INSERT INTO {table}({','.join(columns)}) VALUES ({','.join('?' * len(columns))})"
                )
                conn.executemany(sql, records)
            elif len(records) == 1:
                marks = ",".join(f"${i}" for i in range(1, len(columns) + 1))
                sql = self.sql.get((table, columns)) or self.sql.setdefault(
                    (table, columns), f"INSERT INTO {table}({','.join(columns)}) VALUES ({marks})"
                )
                await conn.execute(sql, *records[0])
            else:
                for at in range(0, len(records), 20_000):
                    await conn.copy_records_to_table(table, records=records[at : at + 20_000], columns=columns)


SEND = Statements()


async def commit_write(db: Any, rows: list[tuple[str, tuple, list[tuple]]]) -> float:
    """One transaction; the milliseconds from its start to its commit, which on SQLite is the writer's hold."""
    if db.name == "sqlite":
        db.db.execute("BEGIN IMMEDIATE")
        start = time.perf_counter()
        await SEND.send("sqlite", db.db, rows)
        db.db.execute("COMMIT")
        return (time.perf_counter() - start) * 1e3
    start = time.perf_counter()
    async with db.db.transaction():
        await SEND.send("postgres", db.db, rows)
    return (time.perf_counter() - start) * 1e3


async def fill(db: Any, shape: Shape, writes: list[Write]) -> None:
    """Many files loaded a hundred to a transaction, each stored as a write call of its own."""
    for at in range(0, len(writes), 100):
        held: dict[tuple[str, tuple], list[tuple]] = {}
        for w in writes[at : at + 100]:
            for table, columns, records in rows_of(db.name, shape, w):
                held.setdefault((table, columns), []).extend(records)
        await commit_write(db, [(t, c, r) for (t, c), r in held.items()])


async def settle(db: Any) -> None:
    if db.name == "postgres":
        await db.run("ANALYZE")
        await db.run("CHECKPOINT")
    else:
        await db.settle()


async def opened(engine: str, label: str = "combined") -> Any:
    if engine == "sqlite":
        return Lite(label)
    db = await Pg.open()
    await db.run("SET max_parallel_workers_per_gather = 0")
    return db
