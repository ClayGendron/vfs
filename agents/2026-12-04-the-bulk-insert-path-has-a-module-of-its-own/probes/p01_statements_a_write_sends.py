"""The statements a one-file write and a 200-file write send, on SQLite and on Postgres, as JSON.

Run from the repository root, before and after the move, and compare the two outputs:

    PYTHONPATH=. uv run python agents/2026-12-04-the-bulk-insert-path-has-a-module-of-its-own/probes/p01_statements_a_write_sends.py OUT.json [POSTGRES_URL]

Each statement is recorded as its text, its executemany flag and its parameter count (rows for an
executemany), never its values. A ``COPY`` bypasses SQLAlchemy, so asyncpg's ``copy_records_to_table``
is wrapped and recorded as the table, the columns and the record count. The statistics step's
statements are left out, as the suite leaves them out.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path as FsPath
from uuid import uuid4

import asyncpg
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.statements import is_statistics_statement
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.postgres import PostgresStorage

SIZES = (1, 200)
LOG: list[list[object]] = []
_COPY = asyncpg.Connection.copy_records_to_table


async def _copy(self: asyncpg.Connection, table_name: str, **kwargs: object) -> object:
    LOG.append(["COPY", table_name, list(kwargs["columns"]), len(kwargs["records"])])
    return await _COPY(self, table_name, **kwargs)


def _listen(storage: DatabaseStorage) -> None:
    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if not is_statistics_statement(statement):
            LOG.append([statement, bool(executemany), len(parameters) if parameters is not None else 0])


async def _write(storage: DatabaseStorage, size: int) -> list[list[object]]:
    entries = [Entry(path=Path(f"/d/f{i:04d}.txt"), content=f"body {i}") for i in range(size)]
    _listen(storage)
    LOG.clear()
    written = await storage.write(entries=entries, parents=True)
    assert written.success, written
    return list(LOG)


async def _sqlite(size: int) -> list[list[object]]:
    with tempfile.TemporaryDirectory() as home:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{FsPath(home) / 'probe.db'}")
        try:
            await storage.mkdir(path=Path("/warm"))
            return await _write(storage, size)
        finally:
            await storage.close()


async def _schema(url: str, ddl: str) -> None:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(ddl))
    finally:
        await engine.dispose()


async def _postgres(url: str, size: int) -> list[list[object]]:
    schema = f"vfs_t_{uuid4().hex[:12]}"
    await _schema(url, f"CREATE SCHEMA {schema}")
    storage = PostgresStorage(url=url, schema=schema)
    try:
        await storage.mkdir(path=Path("/warm"))
        return [[str(cell).replace(schema, "<schema>") for cell in row] for row in await _write(storage, size)]
    finally:
        await storage.close()
        await _schema(url, f"DROP SCHEMA {schema} CASCADE")


async def main(out: str, url: str | None) -> None:
    asyncpg.Connection.copy_records_to_table = _copy
    report: dict[str, list[list[object]]] = {}
    for size in SIZES:
        report[f"sqlite/{size}"] = await _sqlite(size)
        if url:
            report[f"postgres/{size}"] = await _postgres(url, size)
    FsPath(out).write_text(json.dumps(report, indent=1))
    for key, rows in report.items():
        copies = [row for row in rows if row[0] == "COPY"]
        print(f"{key}: {len(rows) - len(copies)} statements, {len(copies)} COPY calls")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
