"""`grep` in 60 folders with `globs=["**/src/**"]`: what `dev` answers, and what the tested filter of the scope sends.

100 matching files stand before the 60 packages and one in each, with the candidate budget set to 80. `dev` holds
the list; the list is then declined, as a filter too wide to ride would leave it. After that the filter of the
60 arms is written two ways beside every id of the store: an `EXISTS` for each term of each arm, and the spans in
one `OR` beside one `EXISTS`. SQLite answers rows and hundreds of steps; Postgres 16, in a schema of its own, the
rows and loops of each scan of the segment table, on the seventh execution and with a generic plan forced. Counts,
never a clock.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path as DiskPath
from unittest.mock import patch
from uuid import uuid4

import asyncpg
from sqlalchemy import text

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
DSN = "postgresql://vfs:vfs@localhost:15416/vfs"
BODY = "refund words in a row here\n"
FOLDERS = [f"/mono/p{i:02}" for i in range(60)]
FILES = [Entry(path=f"/aaa/src/f{i:03}.txt", content=BODY) for i in range(100)]
FILES += [Entry(path=f"{root}/lib/src/main.txt", content=BODY) for root in FOLDERS]
FILES += [Entry(path=f"{root}/lib/doc/main.txt", content=BODY) for root in FOLDERS]


def term(name: str) -> str:
    return (
        f"EXISTS (SELECT 1 FROM vfs_segments s WHERE s.segment = '{name}' "
        "AND s.entry_id = vfs_entries.entry_id LIMIT 1 OFFSET 0)"
    )


def span(root: str) -> str:
    return f"(path || '' > '{root}/' AND path || '' < '{root}0')"


def filters() -> dict[str, str]:
    each = " OR ".join(f"({span(root)} AND {term('mono')} AND {term(root[6:])} AND {term('src')})" for root in FOLDERS)
    shared = f"(({' OR '.join(map(span, FOLDERS))}) AND {term('src')})"
    return {"every term of every arm, 180 `EXISTS`": f"({each})", "the spans, then one `EXISTS`": shared}


def statement(bound: str, ids: list[int], *, postgres: bool) -> str:
    marks = ", ".join(f"${i + 1}" if postgres else "?" for i in range(len(ids)))
    return f"SELECT path FROM vfs_entries WHERE id IN ({marks}) AND deleted_at IS NULL AND {bound}"


async def on_sqlite() -> None:
    print("\n## SQLite\n")
    with tempfile.TemporaryDirectory() as home:
        database = str(DiskPath(home) / "a.db")
        storage = SQLiteStorage(path=DiskPath(database))
        fs = AsyncVirtualFileSystem(storage=storage)
        assert (await fs.write(FILES, parents=True, authority=SYSTEM)).success
        await storage.rebuild()

        async def declined(*_: object, **__: object) -> None:
            return None

        held = grep_module.allow_list_ids
        for name, listed in (("dev, the list held", held), ("the list declined, no walk", declined)):
            with patch.object(grep_module, "SCAN_TIER_BUDGET", 80), patch.object(grep_module, "allow_list_ids", listed):
                got = await fs.grep("refund", paths=FOLDERS, globs=["**/src/**"], authority=SYSTEM)
            print(f"- {name}: {len(got.rows)} rows, records {[error.kind.value for error in got.errors]}")
        await fs.close()
        with closing(sqlite3.connect(database)) as conn:
            ids = [row[0] for row in conn.execute("SELECT id FROM vfs_entries ORDER BY id")]
            for name, bound in filters().items():
                ticks = [0]

                def tick(ticks: list[int] = ticks) -> int:
                    ticks[0] += 1
                    return 0

                conn.set_progress_handler(tick, 100)
                rows = conn.execute(statement(bound, ids, postgres=False), ids).fetchall()
                conn.set_progress_handler(None, 0)
                files = [row[0] for row in rows if row[0].endswith(".txt")]
                print(f"- {name}, {len(ids)} ids: {len(files)} files of the scope, {ticks[0]} hundred steps")


def scans(node: dict, found: list[tuple[str, int, int]]) -> list[tuple[str, int, int]]:
    if node.get("Relation Name") == "vfs_segments":
        found.append((node["Node Type"], round(node["Actual Rows"] * node["Actual Loops"]), node["Actual Loops"]))
    for child in node.get("Plans", []):
        scans(child, found)
    return found


async def on_postgres() -> None:
    print("\n## Postgres 16\n")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN.replace("postgresql://", "postgresql+asyncpg://"), schema=schema)
    try:
        assert (await storage.write(entries=FILES, parents=True, authority=SYSTEM)).success
        conn = await asyncpg.connect(DSN, statement_cache_size=0)
        await conn.execute(f"SET search_path = {schema}, public")
        await conn.execute("VACUUM ANALYZE vfs_entries")
        await conn.execute("VACUUM ANALYZE vfs_segments")
        ids = [row[0] for row in await conn.fetch("SELECT id FROM vfs_entries ORDER BY id")]
        args, types = ", ".join(map(str, ids)), ", ".join(["bigint"] * len(ids))
        for name, bound in filters().items():
            for mode in ("auto", "force_generic_plan"):
                await conn.execute(f"SET plan_cache_mode = {mode}")
                await conn.execute(f"PREPARE p({types}) AS {statement(bound, ids, postgres=True)}")
                for _ in range(6):
                    await conn.execute(f"EXECUTE p({args})")
                raw = await conn.fetchval(f"EXPLAIN (ANALYZE, TIMING OFF, SUMMARY OFF, FORMAT JSON) EXECUTE p({args})")
                await conn.execute("DEALLOCATE p")
                plan = json.loads(raw)[0]["Plan"]
                seen = scans(plan, [])
                kinds = dict(Counter(kind for kind, _, _ in seen))
                print(
                    f"- {name} [{mode}], {len(ids)} ids: answers {plan['Actual Rows']}; {kinds}, "
                    f"{sum(loops for _, _, loops in seen):,} probes, {sum(rows for _, rows, _ in seen):,} rows"
                )
        await conn.close()
    finally:
        async with storage._host.engine.begin() as own:
            await own.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await storage.close()


async def main() -> None:
    print("# What many folders beside a floating glob ask")
    await on_sqlite()
    await on_postgres()


asyncio.run(main())
