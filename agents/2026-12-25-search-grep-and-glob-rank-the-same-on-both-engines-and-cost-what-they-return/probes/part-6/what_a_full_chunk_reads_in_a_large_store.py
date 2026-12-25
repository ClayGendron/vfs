"""What one full membership chunk, a fenced range and a page of branches read in a store far larger than they are.

400,000 live rows: 1,000 files written through vfs and cloned in SQL under 400 folders, on SQLite and
on Postgres in a schema of its own, statistics gathered. SQLite answers its plan and hundreds of
virtual-machine steps; Postgres answers `EXPLAIN (ANALYZE, BUFFERS)` of a prepared statement on its
seventh execution, and with a generic plan forced. Counts and plans, never a clock.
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
CLONES = 400
SEED = [Entry(path=f"/seed/f{i}.txt", content="refund words in a row here\n") for i in range(1_000)]
FULL = 32_668
OWN = {"id", "entry_id", "path", "encoded"}


def marks(count: int, start: int) -> str:
    return ", ".join(f"${start + i}" for i in range(count))


def shapes(ids: list[int], *, postgres: bool) -> list[tuple[str, str, list[object]]]:
    listed: list[object] = [f"/c{i % CLONES}/f{i % 1000}.txt" for i in range(0, FULL * 7, 7)][:FULL]
    listed = [f"/c{(i * 7) % CLONES}/f{i // CLONES}.txt" for i in range(FULL)]
    waiting = "NOT encoded" if postgres else "encoded = 0"
    done = "encoded" if postgres else "encoded = 1"
    entry = "SELECT entry_id FROM vfs_entries WHERE deleted_at IS NULL AND "
    one = "SELECT id FROM (SELECT id FROM vfs_entries WHERE path > ${} AND path < ${} AND deleted_at IS NULL "
    one += "ORDER BY path LIMIT 100001) AS b{}"
    many = " UNION ALL ".join(one.format(2 * i + 1, 2 * i + 2, i) for i in range(200)) + " LIMIT 100001"
    return [
        (
            "keys, one full chunk",
            f"SELECT id, path, kind, owner_id, everyone_level FROM vfs_entries WHERE path IN ({marks(FULL, 1)}) "
            "AND deleted_at IS NULL",
            listed,
        ),
        (
            "keys, one full chunk, the rows awaiting the index",
            f"{entry} {waiting} AND path IN ({marks(FULL, 1)}) ORDER BY path LIMIT 25001",
            listed,
        ),
        (
            "one page of ids, a range beside it",
            f"{entry} {done} AND id IN ({marks(FULL - 2, 3)}) AND path > $1 AND path < $2",
            ["/c1", "/c2", *ids[: FULL - 2]],
        ),
        (
            "one page of ids, a fenced range beside it",
            f"{entry} {done} AND id IN ({marks(FULL - 2, 3)}) AND path || '' > $1 AND path || '' < $2",
            ["/c1", "/c2", *ids[: FULL - 2]],
        ),
        ("ids of 200 folders, limit 100,001", many, [b for i in range(200) for b in (f"/c{i}/", f"/c{i}0")]),
    ]


def short(line: str) -> str:
    return " ".join(re.sub(r"\(cost=[^)]*\)|'\{[^']{60,}\}'|ARRAY\[[^\]]{60,}\]", "", line).split())[:180]


async def on_sqlite() -> None:
    print("\n## SQLite\n")
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        assert (await storage.write(entries=SEED, parents=True, authority=SYSTEM)).success
        async with storage._host.engine.connect() as conn:
            info = (await conn.exec_driver_sql("PRAGMA table_info(vfs_entries)")).all()
            rest = ", ".join(row[1] for row in info if row[1] not in OWN | {"parent_id"})
            await conn.exec_driver_sql(
                f"INSERT INTO vfs_entries (entry_id, parent_id, path, encoded, {rest}) "
                f"WITH RECURSIVE n(k) AS (SELECT 0 UNION ALL SELECT k + 1 FROM n WHERE k < {CLONES - 1}) "
                "SELECT randomblob(16), k || 'p', '/c' || k || substr(path, 6), (k * 7 + id) % 100 <> 0, "
                f"{rest} FROM n CROSS JOIN vfs_entries WHERE path LIKE '/seed/%'"
            )
            await conn.exec_driver_sql("ANALYZE")
            await conn.commit()
            raw = (await conn.get_raw_connection()).driver_connection
            raw = getattr(raw, "_conn", raw)
            ids = [r[0] for r in await conn.exec_driver_sql("SELECT id FROM vfs_entries WHERE id % 11 = 0")]
            for name, sql, values in shapes(ids, postgres=False):
                spelled = re.sub(r"\$(\d+)", r"?\1", sql)
                plan = [r[3] for r in await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + spelled, tuple(values))]
                ticks = [0]

                def tick(ticks: list[int] = ticks) -> int:
                    ticks[0] += 1
                    return 0

                raw.set_progress_handler(tick, 100)
                rows = len((await conn.exec_driver_sql(spelled, tuple(values))).all())
                raw.set_progress_handler(None, 100)
                read = list(dict.fromkeys(p for p in plan if "vfs_entries" in p or "TEMP" in p))[:3]
                print(f"- {name}: {rows} rows, {ticks[0]} hundred steps; {'; '.join(read)}")
        await storage.close()


async def on_postgres() -> None:
    print("\n## Postgres 16\n")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN.replace("postgresql://", "postgresql+asyncpg://"), schema=schema)
    conn = None
    try:
        assert (await storage.write(entries=SEED, parents=True, authority=SYSTEM)).success
        conn = await asyncpg.connect(DSN, statement_cache_size=0)
        await conn.execute(f"SET search_path = {schema}, public")
        info = await conn.fetch(
            "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = $1 "
            "AND table_name = 'vfs_entries'",
            schema,
        )
        kinds = {r[0]: r[1] for r in info}
        rest = ", ".join(name for name in kinds if name not in OWN | {"parent_id"})
        minted = {
            "uuid": "md5(k || ':' || id || '{}')::uuid",
            "bytea": "decode(md5(k || ':' || id || '{}'), 'hex')",
        }[kinds["entry_id"]]
        await conn.execute(
            f"INSERT INTO vfs_entries (entry_id, parent_id, path, encoded, {rest}) "
            f"SELECT {minted.format('e')}, {minted.format('p')}, '/c' || k || substr(path, 6), (k * 7 + id) % 100 <> 0, "
            f"{rest} FROM generate_series(0, {CLONES - 1}) AS k CROSS JOIN vfs_entries WHERE path LIKE '/seed/%'",
            timeout=300,
        )
        await conn.execute("VACUUM ANALYZE vfs_entries", timeout=300)
        ids = [r[0] for r in await conn.fetch("SELECT id FROM vfs_entries WHERE id % 11 = 0")]
        for name, sql, values in shapes(ids, postgres=True):
            types = ", ".join("bigint" if isinstance(v, int) else "text" for v in values)
            args = ", ".join(str(v) if isinstance(v, int) else f"'{v}'" for v in values)
            for mode in ("auto", "force_generic_plan"):
                await conn.execute(f"SET plan_cache_mode = {mode}")
                await conn.execute(f"PREPARE p({types}) AS {sql}")
                for _ in range(6 if mode == "auto" else 0):
                    await conn.execute(f"EXECUTE p({args})")
                lines = await conn.fetch(f"EXPLAIN (ANALYZE, TIMING OFF, SUMMARY OFF, BUFFERS) EXECUTE p({args})")
                await conn.execute("DEALLOCATE p")
                kept = [short(r[0]) for r in lines if re.search(r"Scan (using|on) (?!b\d)|Removed|Buffers", r[0])]
                print(f"- {name} [{mode}]: " + "; ".join(kept[:5]))
    finally:
        if conn is not None:
            await conn.close()
        async with storage._host.engine.begin() as own:
            await own.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await storage.close()


async def main() -> None:
    print(f"# What a full chunk reads in a store of {CLONES * 1000:,} rows")
    await on_sqlite()
    await on_postgres()


asyncio.run(main())
