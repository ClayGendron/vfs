"""What `/src/comp*` reads in a folder of 40,000 children, with a `LIKE` alone and with a range of the name.

SQLite and Postgres 16 in a schema of its own. SQLite answers its plan and hundreds of virtual-machine
steps; Postgres answers the prepared statement's seventh execution, and a generic plan forced.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
from pathlib import Path as DiskPath
from uuid import uuid4

import asyncpg
from sqlalchemy import text

from vfs import Authority, Entry, SQLiteStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
DSN = "postgresql://vfs:vfs@localhost:15416/vfs"
FILES = [Entry(path=f"/src/zed{i}.txt", content="x\n") for i in range(40_000)]
FILES += [Entry(path=f"/src/comp{i}.txt", content="x\n") for i in range(10)]
FILES += [Entry(path=f"/src/compiled/o{i}.txt", content="x\n") for i in range(5_000)]
HEAD = (
    "SELECT path FROM vfs_entries WHERE deleted_at IS NULL AND parent_id = (SELECT p.entry_id FROM vfs_entries p "
    "WHERE p.path = $1 AND p.deleted_at IS NULL) AND path LIKE $2 ESCAPE '\\'"
)
SHAPES = {
    "LIKE alone (today)": (HEAD, ["/src", "/src/comp%"]),
    "range of the name": (HEAD + " AND name >= $3 AND name < $4", ["/src", "/src/comp%", "comp", "comq"]),
}


async def fill(storage: SQLiteStorage | PostgresStorage) -> None:
    for at in range(0, len(FILES), 10_000):
        assert (await storage.write(entries=FILES[at : at + 10_000], parents=True, authority=SYSTEM)).success


async def main() -> None:
    print("# What a child name range reads\n")
    with tempfile.TemporaryDirectory() as home:
        lite = SQLiteStorage(path=DiskPath(home) / "a.db")
        await fill(lite)
        async with lite._host.engine.connect() as conn:
            raw = (await conn.get_raw_connection()).driver_connection
            raw = getattr(raw, "_conn", raw)
            for name, (sql, values) in SHAPES.items():
                spelled = re.sub(r"\$(\d+)", r"?\1", sql)
                plan = [r[3] for r in await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + spelled, tuple(values))]
                ticks = [0]

                def tick(ticks: list[int] = ticks) -> int:
                    ticks[0] += 1
                    return 0

                raw.set_progress_handler(tick, 100)
                rows = len((await conn.exec_driver_sql(spelled, tuple(values))).all())
                raw.set_progress_handler(None, 100)
                print(f"- SQLite, {name}: {rows} rows, {ticks[0]} hundred steps; {plan[0]}")
        await lite.close()
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN.replace("postgresql://", "postgresql+asyncpg://"), schema=schema)
    try:
        await fill(storage)
        conn = await asyncpg.connect(DSN, statement_cache_size=0)
        await conn.execute(f"SET search_path = {schema}, public")
        await conn.execute("VACUUM ANALYZE vfs_entries")
        for name, (sql, values) in SHAPES.items():
            args = ", ".join(f"'{v}'" for v in values)
            for mode in ("auto", "force_generic_plan"):
                await conn.execute(f"SET plan_cache_mode = {mode}")
                await conn.execute(f"PREPARE p({', '.join('text' for _ in values)}) AS {sql}")
                for _ in range(6):
                    await conn.execute(f"EXECUTE p({args})")
                lines = await conn.fetch(f"EXPLAIN (ANALYZE, TIMING OFF, SUMMARY OFF, COSTS OFF) EXECUTE p({args})")
                await conn.execute("DEALLOCATE p")
                kept = [" ".join(r[0].split()) for r in lines if re.search(r"Scan|Cond|Removed", r[0])]
                print(f"- Postgres, {name} [{mode}]: " + "; ".join(kept[:4]))
        await conn.close()
    finally:
        async with storage._host.engine.begin() as own:
            await own.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await storage.close()


asyncio.run(main())
