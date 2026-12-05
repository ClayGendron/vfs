"""Probes for the action log spec: what the built kernel store does with a row for each call.

Run from the repository root, against the tree as it stands:

    PYTHONPATH=src python agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-thirty-days/probes/probe_call_rows.py

It builds a stand-in for the table the spec decides, registers it on the real
``KernelStore`` of a file system on a SQLite file, and prints:

1. the statements a ``read`` issues on the mount's engine and on the store's
   engine, with and without a row put behind inside the call;
2. the statements and bind parameters of a flush of 1, of 1,024 and of 1,025 rows;
3. what a flush sent twice leaves;
4. bytes a row at 150,000 rows, from SQLite's own page accounting;
5. the query plans of the destroy statement and of three operator queries;
6. the time one destroy chunk and three operator queries take (a memo figure, never a test);
7. the upsert compiled for Postgres, with its bind count (no server is contacted);
8. what building and putting one row costs in the interpreter.

How long each way of writing a flush holds the event loop is ``probe_flush_forms.py``.

Nothing under ``src/`` is changed. Every wall time printed is a memo figure.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import sqlite3
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    bindparam,
    event,
    func,
    select,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from ulid import ULID

from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.kernel_store import DESTROY_CHUNK, FLUSH_ROWS, BehindKind

DAY_ROWS = 150_000
LOG_PATHS = 16

metadata = MetaData()
calls = Table(
    "vfs_calls",
    metadata,
    Column("call_id", String(26), primary_key=True),
    Column("parent_call_id", String(26)),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("elapsed_ns", BigInteger, nullable=False),
    Column("verb", String(32), nullable=False),
    Column("status", String(16), nullable=False),
    Column("error_kind", String(64)),
    Column("exit_code", Integer),
    Column("rows", Integer, nullable=False),
    Column("rows_changed", Integer, nullable=False),
    Column("actor", String(255), nullable=False),
    Column("actor_kind", String(16), nullable=False),
    Column("provenance", String(16), nullable=False),
    Column("subjects", Text, nullable=False),
    Column("owner_key", String(64), nullable=False),
    Column("source_identity", String(255)),
    Column("mount", String(1024)),
    Column("mounts", Integer, nullable=False),
    Column("path", String(1024)),
    Column("target", String(1024)),
    Column("path_count", Integer, nullable=False),
    Column("paths", Text),
    Column("session_id", String(255)),
    Column("turn_id", String(255)),
    Column("job_id", String(32)),
    Column("request_key", String(255)),
    Index("ix_vfs_calls_started_at", "started_at"),
)

VERBS = ("read", "read", "ls", "glob", "grep", "stat", "read", "grep", "ls", "write", "edit", "write", "search")


def owner_key(actor: str, subjects: list[str]) -> str:
    payload = json.dumps(["vfs.owner.v1", actor, subjects], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def row(rng: random.Random, at: datetime, *, in_line: str | None = None) -> dict[str, object]:
    """One row shaped like the reference deployment's mix: three reads for each change, most calls of one path."""
    verb = rng.choice(VERBS)
    user = f"user-{rng.randrange(1000):04d}@example.com"
    service = rng.random() < 0.8
    actor = "runner" if service else user
    subjects = [user]
    directory = f"/teams/team-{rng.randrange(40):02d}/projects/project-{rng.randrange(400):03d}/docs"
    path = f"{directory}/note-{rng.randrange(10_000):05d}.md"
    many = verb in ("grep", "glob", "search") and rng.random() < 0.3
    count = rng.randrange(2, 41) if many else 1
    listed = [f"{directory}/part-{n:02d}" for n in range(min(count, LOG_PATHS))] if many else None
    failed = rng.random() < 0.05
    return {
        "call_id": str(ULID.from_datetime(at)),
        "parent_call_id": in_line,
        "started_at": at,
        "elapsed_ns": rng.randrange(1_000_000, 400_000_000),
        "verb": verb,
        "status": "error" if failed else "ok",
        "error_kind": rng.choice(("vfs.not_found", "vfs.conflict", "vfs.permission_denied")) if failed else None,
        "exit_code": None,
        "rows": 0 if failed else rng.randrange(1, 60),
        "rows_changed": 1 if verb in ("write", "edit") and not failed else 0,
        "actor": actor,
        "actor_kind": "service" if service else "user",
        "provenance": "edge",
        "subjects": json.dumps(subjects, ensure_ascii=True, separators=(",", ":")),
        "owner_key": owner_key(actor, subjects),
        "source_identity": user,
        "mount": "/",
        "mounts": 1,
        "path": listed[0] if listed else path,
        "target": None,
        "path_count": count,
        "paths": json.dumps(listed, ensure_ascii=True, separators=(",", ":")) if listed else None,
        "session_id": f"conv_{rng.randrange(5000):05d}" if rng.random() < 0.6 else None,
        "turn_id": f"turn_{rng.randrange(40):03d}" if rng.random() < 0.6 else None,
        "job_id": None,
        "request_key": None,
    }


ONE_ROW = sqlite_insert(calls).values({column.name: bindparam(column.name) for column in calls.c})
ONE_ROW = ONE_ROW.on_conflict_do_nothing(index_elements=["call_id"])


async def write_calls(store, transaction, rows) -> None:  # noqa: ANN001 - the kind's write, as the spec decides it
    await transaction.execute(ONE_ROW, list(rows))


CALLS = BehindKind("calls", write_calls, key=("call_id",))


class Counter:
    """The statements one engine was sent, with the bind count of each."""

    def __init__(self, engine) -> None:  # noqa: ANN001
        self.sent: list[tuple[str, str]] = []
        event.listen(engine.sync_engine, "before_cursor_execute", self._record)

    def _record(self, _conn, _cursor, statement, parameters, _context, many) -> None:  # noqa: ANN001
        sized = isinstance(parameters, (tuple, list, dict))
        if many:
            shown = f"{len(parameters)} rows of {len(parameters[0])} binds"
        else:
            shown = f"{len(parameters) if sized else 0} binds"
        self.sent.append((" ".join(statement.split())[:44], shown))

    def take(self) -> list[tuple[str, str]]:
        sent, self.sent = self.sent, []
        return sent


async def main() -> None:
    rng = random.Random(20261205)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "knowledge.db"
        storage = SQLiteStorage(path=str(path))
        fs = AsyncVirtualFileSystem(storage=storage)
        store = fs._kernel_store
        assert (await fs.write(path="/a.txt", content="kept")).success
        store.register_behind(CALLS)

        async def make(transaction) -> None:  # noqa: ANN001
            connection = await transaction.connection()
            await connection.run_sync(metadata.create_all)

        await store.commit(make)
        mount = Counter(storage._host.engine)
        kernel = Counter(store.engine)
        now = datetime.now(UTC)

        print("== 1. a read, with and without a row put behind inside the call")
        await fs.read("/a.txt")
        mount.take(), kernel.take()
        await fs.read("/a.txt")
        bare = (len(mount.take()), len(kernel.take()))

        async def logged_read() -> tuple[int, int]:
            result = await fs.read("/a.txt")
            assert result.success
            store.put_behind(CALLS, [row(rng, now)])
            return len(mount.sent), len(kernel.sent)

        inside = await logged_read()
        mount.take()
        print(f"   a read alone: {bare[0]} statements on the mount's engine, {bare[1]} on the store's")
        print(f"   a read that puts a row behind, counted before it returns: {inside[0]} and {inside[1]}")

        print("== 2. flushes")
        await store.drain()
        print(f"   a flush of 1 row: {kernel.take()}")
        store.put_behind(CALLS, [row(rng, now) for _ in range(FLUSH_ROWS)])
        await store.drain()
        print(f"   a flush of {FLUSH_ROWS} rows: {kernel.take()}")
        store.put_behind(CALLS, [row(rng, now) for _ in range(FLUSH_ROWS + 1)])
        await store.drain()
        print(f"   {FLUSH_ROWS + 1} rows put at once: {kernel.take()}")

        print("== 3. a flush sent twice")
        twice = [row(rng, now) for _ in range(3)]
        before = await count_rows(store)
        for _ in range(2):
            store.put_behind(CALLS, twice)
            await store.drain()
        print(f"   3 rows put and flushed twice add {await count_rows(store) - before} rows; dropped {store.dropped}")
        kernel.take()

        print(f"== 4. one day, {DAY_ROWS:,} rows")
        start = now - timedelta(days=1)
        step = timedelta(days=1) / DAY_ROWS
        day = [row(rng, start + step * n) for n in range(DAY_ROWS)]
        for n in range(0, DAY_ROWS, 5 * FLUSH_ROWS):
            chunk = day[n : n + 5 * FLUSH_ROWS]

            async def fill(transaction, chunk=chunk) -> None:  # noqa: ANN001
                await store.upsert_rows(transaction, calls, chunk, key=("call_id",), update=())

            await store.commit(fill)
        sent = kernel.take()
        print(f"   filled by upsert_rows in {sum(text.startswith('INSERT') for text, _ in sent)} insert statements")
        total = await count_rows(store)
        sizes = table_bytes(path)
        heap = sizes.get("vfs_calls", 0)
        index = sum(size for name, size in sizes.items() if name != "vfs_calls")
        print(f"   {total:,} rows; table {heap:,} bytes, indexes {index:,} bytes: {sizes}")
        print(f"   bytes a row: {(heap + index) / total:.0f} ({heap / total:.0f} table, {index / total:.0f} indexes)")
        print(f"   30 days of 150,000: {(heap + index) / total * 4_500_000 / 2**30:.2f} GiB")
        print(f"   30 days of 200,000: {(heap + index) / total * 6_000_000 / 2**30:.2f} GiB")

        print("== 5. plans")
        cutoff = (start + timedelta(hours=1)).isoformat(sep=" ")
        day_start = start.isoformat(sep=" ")
        a_line = day[DAY_ROWS // 2]
        queries = {
            "destroy chunk": (
                "DELETE FROM vfs_calls WHERE call_id IN (SELECT call_id FROM vfs_calls "
                "WHERE started_at <= ? ORDER BY started_at LIMIT ?)",
                (cutoff, DESTROY_CHUNK),
            ),
            "calls per actor in a day": (
                "SELECT actor, count(*), sum(rows) FROM vfs_calls WHERE started_at >= ? GROUP BY actor",
                (day_start,),
            ),
            "one caller's calls in a day": (
                "SELECT call_id, verb, path, status FROM vfs_calls WHERE started_at >= ? AND subjects = ?",
                (day_start, a_line["subjects"]),
            ),
            "the calls of one line, by its window": (
                "SELECT call_id, verb, path FROM vfs_calls WHERE started_at BETWEEN ? AND ? AND parent_call_id = ?",
                (day_start, cutoff, "01JE0000000000000000000000"),
            ),
            "the calls of one line, with no window": (
                "SELECT call_id, verb, path FROM vfs_calls WHERE parent_call_id = ?",
                ("01JE0000000000000000000000",),
            ),
        }
        connection = sqlite3.connect(path)
        try:
            for name, (text, binds) in queries.items():
                plan = [line[3] for line in connection.execute(f"EXPLAIN QUERY PLAN {text}", binds)]
                print(f"   {name}: {plan}")
            print("== 6. times (memo figures)")
            for name, (text, binds) in queries.items():
                if name == "destroy chunk":
                    continue
                began = time.perf_counter()
                found = len(connection.execute(text, binds).fetchall())
                print(f"   {name}: {found} rows in {(time.perf_counter() - began) * 1000:.1f} ms")
        finally:
            connection.close()

        async def destroy(transaction) -> int:  # noqa: ANN001
            return await store.delete_where(
                transaction,
                calls,
                key=calls.c.call_id,
                where=calls.c.started_at <= start + timedelta(hours=6),
                limit=DESTROY_CHUNK,
                order_by=calls.c.started_at,
            )

        kernel.take()
        began = time.perf_counter()
        removed = await store.commit(destroy)
        took = (time.perf_counter() - began) * 1000
        print(f"   one destroy chunk removed {removed} rows in {took:.1f} ms with {kernel.take()}")

        print("== 7. the flush statement compiled for Postgres (no server)")
        sample = [row(rng, now) for _ in range(FLUSH_ROWS)]
        statement = pg_insert(calls).values(sample).on_conflict_do_nothing(index_elements=["call_id"])
        compiled = statement.compile(dialect=postgresql.dialect())
        text = " ".join(str(compiled).split())
        print(f"   {text[:70]} ... {text[-45:]}")
        print(f"   as upsert_rows would send it: {len(compiled.params):,} binds for {FLUSH_ROWS} rows")
        one = pg_insert(calls).values({column.name: bindparam(column.name) for column in calls.c})
        one = one.on_conflict_do_nothing(index_elements=["call_id"]).compile(dialect=postgresql.dialect())
        text = " ".join(str(one).split())
        print(f"   as the spec decides it: {text[:58]} ... {text[-66:]}")
        print(f"   {len(one.params)} binds, executed for each row of the flush by the driver")

        print("== 8. the interpreter's cost of one row (memo figure)")
        mount.take(), kernel.take()
        repeats = 20_000
        began = time.perf_counter()
        made = [row(rng, now) for _ in range(repeats)]
        built = (time.perf_counter() - began) / repeats * 1e6
        began = time.perf_counter()
        for one in made[:8_000]:
            store.put_behind(CALLS, [one])
        put = (time.perf_counter() - began) / 8_000 * 1e6
        print(f"   building a row: {built:.1f} microseconds (the stand-in also draws random values)")
        print(f"   put_behind of one row: {put:.1f} microseconds; statements sent meanwhile: {len(kernel.sent)}")
        await store.drain()

        await fs.close()


async def count_rows(store) -> int:  # noqa: ANN001
    async def count(transaction) -> int:  # noqa: ANN001
        return (await transaction.execute(select(func.count()).select_from(calls))).scalar_one()

    return await store.query(count)


def table_bytes(path: Path) -> dict[str, int]:
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        found = connection.execute(
            "SELECT name, sum(pgsize) FROM dbstat WHERE name LIKE '%vfs_calls%' GROUP BY name"
        ).fetchall()
    finally:
        connection.close()
    return {name: size for name, size in found}


if __name__ == "__main__":
    asyncio.run(main())
