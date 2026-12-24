"""What a call costs a storage: statements, rows, bytes, write-ahead log and time, by phase.

    meter = Meter(storage)
    async with meter.call() as cost: ...
    cost.report()

Statements come from ``after_cursor_execute`` and from the one path that skips it, asyncpg's binary COPY.
Rows and body bytes fetched are read off the driver adapter's buffered rows. WAL is the ``-wal`` file's growth
on SQLite with checkpoints held off, and the storage's own backends' WAL counters on Postgres, so another
session's writes on a shared server are not counted.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import sqlite3
import time
from collections import Counter
from functools import wraps

from sqlalchemy import event, text

from vfs.storage.backends.database import bulk, indexing, maintenance

CONTROL = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA", "ANALYZE", "SET")
TABLE = re.compile(r"^\s*(INSERT INTO|UPDATE|DELETE FROM)\s+(\S+)", re.IGNORECASE)
POOL = 3


class Cost:
    def __init__(self) -> None:
        self.statements = self.control = self.rows_read = self.bytes_read = 0
        self.executemany_rows: Counter[str] = Counter()  # parameter sets of a driver executemany: a send each
        self.rows_written: Counter[str] = Counter()
        self.phase_statements: Counter[str] = Counter()
        self.phase_seconds: Counter[str] = Counter()
        self.log: list[str] = []
        self.seconds = 0.0
        self.wal: dict[str, int] = {}

    def report(self, *, log: bool = False) -> dict:
        out = {
            "statements": self.statements,
            "control_statements": self.control,
            "rows_read": self.rows_read,
            "text_bytes_read": self.bytes_read,
            "executemany_rows": dict(self.executemany_rows),
            "rows_written": sum(self.rows_written.values()),
            "rows_written_by_table": dict(self.rows_written),
            "seconds": round(self.seconds, 4),
            "wal": self.wal,
        }
        if self.phase_seconds:
            out["phases"] = {
                name: {"statements": self.phase_statements[name], "seconds": round(seconds, 3)}
                for name, seconds in self.phase_seconds.items()
            }
        if log:
            out["statement_log"] = self.log
        return out


class Meter:
    def __init__(self, storage, sqlite_path: str | None = None) -> None:
        self.engine, self.sqlite_path = storage.engine, sqlite_path
        self.cost: Cost | None = None
        self.deep = True
        self.stack: list[list] = []
        event.listen(self.engine.sync_engine, "after_cursor_execute", self._after)
        if sqlite_path is not None:
            event.listen(self.engine.sync_engine, "connect", _hold_checkpoints)
        self._wrap_copy()
        for module, names in (
            (maintenance, ("chunk_dirty", "build_epoch", "build_delta", "publish_epoch", "publish_delta",
                           "reclaim_epochs", "collect_segment_drift", "collect_edge_drift", "collect_flag_drift",
                           "_embed_step", "claim_index_lease")),
            (indexing, ("build_lexical_epoch", "build_lexical_delta")),
        ):  # fmt: skip
            for name in names:
                self._wrap_phase(module, name)

    # -- the listeners ------------------------------------------------------

    def _count(self, sql: str, rows: int) -> None:
        cost = self.cost
        cost.statements += 1
        cost.log.append(" ".join(sql.split())[:160])
        if self.stack:
            cost.phase_statements[self.stack[-1][0]] += 1
        written = TABLE.match(sql)
        if written:
            verb = written[1].split()[0].lower()
            cost.rows_written[f"{verb} {written[2].split('.')[-1]}"] += max(rows, 0)

    def _after(self, _conn, cursor, statement, parameters, _context, executemany) -> None:
        if self.cost is None:
            return
        if statement.lstrip().upper().startswith(CONTROL):
            self.cost.control += 1
            return
        if executemany:
            self.cost.executemany_rows[" ".join(statement.split()[:3])] += len(parameters)
        returned = len(getattr(cursor, "_rows", ()))  # an INSERT ... RETURNING answers rows and no rowcount
        self._count(statement, max(cursor.rowcount or 0, returned if "RETURNING" in statement else 0))
        if self.deep and statement.lstrip().upper().startswith(("SELECT", "WITH")):
            rows = getattr(cursor, "_rows", ())
            self.cost.rows_read += len(rows)
            self.cost.bytes_read += sum(len(v) for row in rows for v in row if isinstance(v, (str, bytes)))

    def _wrap_copy(self) -> None:
        inner = bulk._exec_copy

        async def copied(session, table, statement, records, page):
            if self.cost is not None and session.get_bind() is self.engine.sync_engine:
                for start in range(0, len(records), page):
                    self._count(f"INSERT INTO {table.name} (COPY)", min(page, len(records) - start))
            await inner(session, table, statement, records, page)

        bulk._exec_copy = copied

    def _wrap_phase(self, module, name: str) -> None:
        inner = getattr(module, name)

        @wraps(inner)
        async def timed(*args, **kwargs):
            if self.cost is None:
                return await inner(*args, **kwargs)
            frame, began = [name, 0.0], time.perf_counter()  # the second slot is the time its own callees took
            self.stack.append(frame)
            try:
                return await inner(*args, **kwargs)
            finally:
                spent = time.perf_counter() - began
                self.stack.pop()
                self.cost.phase_seconds[name] += spent - frame[1]
                if self.stack:
                    self.stack[-1][1] += spent

        setattr(module, name, timed)

    # -- one call -----------------------------------------------------------

    @contextlib.asynccontextmanager
    async def call(self, *, deep: bool = True, wal: bool = True):
        before = await self._wal(reset=True) if wal else {}
        cost, self.deep = Cost(), deep
        self.cost = cost
        began = time.perf_counter()
        try:
            yield cost
        finally:
            cost.seconds = time.perf_counter() - began
            self.cost = None
        if wal:
            after = await self._wal(reset=False)
            cost.wal = {name: value - before[name] for name, value in after.items()}

    async def _wal(self, *, reset: bool) -> dict[str, int]:
        if self.sqlite_path is not None:
            if reset:
                with contextlib.closing(sqlite3.connect(self.sqlite_path, timeout=30)) as side:
                    side.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            name = self.sqlite_path + "-wal"
            return {"wal_bytes": os.path.getsize(name) if os.path.exists(name) else 0}
        # Hold every pooled connection at once, so each backend flushes its own counters.
        conns = [await self.engine.connect() for _ in range(POOL)]
        try:
            pids = []
            for conn in conns:
                pids.append((await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one())
                await conn.execute(text("SELECT pg_stat_force_next_flush()"))
                await conn.commit()
            await asyncio.sleep(0.02)
            total = {"wal_bytes": 0, "wal_fpi_bytes": 0, "wal_records": 0}
            for pid in pids:
                row = (
                    await conns[0].execute(
                        text("SELECT wal_bytes, wal_fpi_bytes, wal_records FROM pg_stat_get_backend_wal(:pid)"),
                        {"pid": pid},
                    )
                ).one()
                for name, value in zip(total, row, strict=True):
                    total[name] += int(value or 0)
            await conns[0].commit()
            return total
        finally:
            for conn in conns:
                await conn.close()


def _hold_checkpoints(connection, _record) -> None:
    cursor = connection.cursor()
    cursor.execute("PRAGMA wal_autocheckpoint = 0")
    cursor.close()
