"""What `path > after`, an order and a limit cost beside a fetch by ids, on SQLite and Postgres 16.

12,000 files are written and 5,000 of their ids are the candidates. The same fetch is explained as `dev` sends it and
with a key and a limit, for a key near the start and one near the end. SQLite: the plan, and the virtual-machine steps
in hundreds. Postgres: the plan's nodes with the rows each one read, from EXPLAIN (ANALYZE), and the buffers hit.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
import tempfile
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import Authority, Entry, PostgresStorage, SQLiteStorage

SYSTEM = Authority.system()
FILES, TAKEN = 12_000, 5_000
KEYS = {"no key": None, "a key at a tenth": "/d/012/", "a key at nine tenths": "/d/108/"}


async def fill(storage: Any) -> None:
    for start in range(0, FILES, 4_000):
        batch = [Entry(path=f"/d/{n // 100:03}/f{n:05}.md", content="x\n") for n in range(start, start + 4_000)]
        assert (await storage.write(entries=batch, parents=True, authority=SYSTEM)).success


def statement(table: str, ids: str, key: str | None, spelling: str, limit: int | None) -> str:
    where = f"id IN ({ids})" + ("" if key is None else f" AND {spelling} > '{key}'")
    tail = "" if limit is None else f" ORDER BY {spelling} LIMIT {limit}"
    return f"SELECT entry_id, path, kind, size_bytes FROM {table} WHERE {where}{tail}"


async def sqlite() -> None:
    path = tempfile.mkdtemp() + "/v.db"
    storage = SQLiteStorage(path=path)
    await fill(storage)
    await storage.close()
    conn = sqlite3.connect(path)
    conn.execute("ANALYZE")
    ids = [row[0] for row in conn.execute("SELECT id FROM vfs_entries WHERE kind = 'file' ORDER BY id")]
    listed = ",".join(map(str, ids[:: FILES // TAKEN][:TAKEN]))
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    conn.set_progress_handler(tick, 100)
    for spelling in ("path", "path || ''"):
        for name, key in KEYS.items():
            for limit in (None, 101):
                sql = statement("vfs_entries", listed, key, spelling, limit)
                plan = "; ".join(row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql))
                plan = plan if len(plan) < 200 else plan[:200]
                ticks[0] = 0
                rows = len(conn.execute(sql).fetchall())
                print(f"- `{spelling}`, {name}, limit {limit}: {rows} rows, {ticks[0]} hundred steps; {plan}")
    conn.close()


async def postgres() -> None:
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    url = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        storage = PostgresStorage(url=url, schema=schema)
        await fill(storage)
        await storage.close()
        async with engine.begin() as conn:
            table = f"{schema}.vfs_entries"
            await conn.execute(text(f"ANALYZE {table}"))
            found = await conn.execute(text(f"SELECT id FROM {table} WHERE kind = 'file' ORDER BY id"))
            listed = ",".join(str(one) for one in list(found.scalars())[:: FILES // TAKEN][:TAKEN])
            for spelling in ("path", "path || ''"):
                for name, key in KEYS.items():
                    for limit in (None, 101):
                        sql = statement(table, listed, key, spelling, limit)
                        explained = await conn.execute(text("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) " + sql))
                        lines = [str(one) for one in explained.scalars()]
                        nodes = [re.sub(r"\(cost.*?\) ", "", one.strip(" ->")) for one in lines if "actual" in one]
                        nodes = [re.sub(rf"{schema}\.| on vfs_entries", "", node)[:110] for node in nodes]
                        hit = next(one.strip() for one in lines if "Buffers" in one)
                        print(f"- `{spelling}`, {name}, limit {limit}: {' < '.join(nodes)}; {hit}")
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


async def main() -> None:
    print(f"# What a key costs beside ids\n\n{FILES:,} files, {TAKEN:,} candidate ids.\n\n## SQLite\n")
    await sqlite()
    print("\n## Postgres 16\n")
    await postgres()


asyncio.run(main())
