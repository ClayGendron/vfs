"""How each engine reads the statement shapes of a folder range, a prefix range, a key list and an id list.

One store of 40,000 files, written through vfs, on SQLite and on Postgres in a schema of its own,
with statistics gathered. SQLite answers a plan and the hundreds of virtual-machine steps; Postgres
answers `EXPLAIN (ANALYZE, TIMING OFF)`, for a prepared statement on its seventh execution and
again with a generic plan forced. Counts and plans, never a clock.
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
FILES = 40_000
LIVE = "deleted_at IS NULL AND path <> '/.vfs' AND NOT (path > '/.vfs/' AND path < '/.vfs0')"
KINDS = "kind IN ('file', 'tool', 'link')"


def corpus() -> list[Entry]:
    body = "refund words in a row here\n"
    made = [Entry(path=f"/other/d{i % 200}/f{i}.txt", content=body) for i in range(FILES)]
    made += [Entry(path=f"/src/comp{i}.txt", content=body) for i in range(10)]
    made += [Entry(path=f"/src/zed{i}.txt", content=body) for i in range(2_000)]
    return made


LISTED = [f"/other/d{i % 200}/f{i}.txt" for i in range(32_668)]


async def fill(storage: object) -> None:
    made = corpus()
    for at in range(0, len(made), 10_000):
        result = await storage.write(entries=made[at : at + 10_000], parents=True, authority=SYSTEM)
        assert result.success, result.errors


# name, SQL with $n markers, arguments
def shapes(ids: list[int], *, postgres: bool) -> list[tuple[str, str, list[object]]]:
    def marks(values: list[object], start: int) -> str:
        return ", ".join(f"${start + i}" for i in range(len(values)))

    out: list[tuple[str, str, list[object]]] = [
        (
            "prefix, LIKE alone (today)",
            f"SELECT path FROM vfs_entries WHERE path <> '/' AND path LIKE $1 ESCAPE '\\' AND {LIVE} ORDER BY path",
            ["/src/comp%"],
        ),
        (
            "prefix, range and LIKE",
            f"SELECT path FROM vfs_entries WHERE path >= $1 AND path < $2 AND path LIKE $3 ESCAPE '\\' AND {LIVE} "
            "ORDER BY path",
            ["/src/comp", "/src/comq", "/src/comp%"],
        ),
        (
            "name prefix, LIKE alone (today)",
            f"SELECT path FROM vfs_entries WHERE name LIKE $1 ESCAPE '\\' AND {LIVE} ORDER BY path",
            ["comp%"],
        ),
    ]
    if postgres:
        out += [
            (
                "name prefix, plain range and LIKE",
                f"SELECT path FROM vfs_entries WHERE name >= $1 AND name < $2 AND name LIKE $3 ESCAPE '\\' AND {LIVE} "
                "ORDER BY path",
                ["comp", "comq", "comp%"],
            ),
            (
                "name prefix, pattern-operator range and LIKE",
                f"SELECT path FROM vfs_entries WHERE name ~>=~ $1 AND name ~<~ $2 AND name LIKE $3 ESCAPE '\\' "
                f"AND {LIVE} ORDER BY path",
                ["comp", "comq", "comp%"],
            ),
        ]
    else:
        out.append(
            (
                "name prefix, plain range and LIKE",
                f"SELECT path FROM vfs_entries WHERE name >= $1 AND name < $2 AND name LIKE $3 ESCAPE '\\' AND {LIVE} "
                "ORDER BY path",
                ["comp", "comq", "comp%"],
            )
        )
    keyed = "SELECT id, path, kind, owner_id, everyone_level FROM vfs_entries WHERE path IN ({}) AND deleted_at IS NULL"
    pending = (
        f"SELECT entry_id, path FROM vfs_entries WHERE {KINDS} AND {{}} AND path IN ({{}}) AND {LIVE} "
        "ORDER BY path LIMIT 10001"
    )
    awaiting = "NOT encoded" if postgres else "encoded = 0"
    hinted = awaiting if postgres else "unlikely(encoded = 0)"
    walk = "SELECT entry_id FROM vfs_entries WHERE id IN ({}) AND path > $1 AND path < $2 AND encoded AND " + LIVE
    few = LISTED[:300]
    out += [
        ("key read, 300 paths", keyed.format(marks(few, 1)), list(few)),
        ("key read, 32,668 paths", keyed.format(marks(LISTED, 1)), list(LISTED)),
        ("pending rows of 300 listed paths", pending.format(awaiting, marks(few, 1)), list(few)),
        ("pending rows of 32,668 listed paths", pending.format(awaiting, marks(LISTED, 1)), list(LISTED)),
        (
            "ids of one folder, limit 5,001",
            "SELECT id FROM vfs_entries WHERE path > $1 AND path < $2 AND deleted_at IS NULL LIMIT 5001",
            ["/other/d1/", "/other/d10"],
        ),
        (
            "ids of a folder of 40,000, limit 5,001",
            "SELECT id FROM vfs_entries WHERE path > $1 AND path < $2 AND deleted_at IS NULL LIMIT 5001",
            ["/other/", "/other0"],
        ),
        (
            "ids of 200 folders, limit 5,001",
            "SELECT id FROM vfs_entries WHERE ("
            + " OR ".join(f"(path > ${2 * i + 1} AND path < ${2 * i + 2})" for i in range(200))
            + ") AND deleted_at IS NULL LIMIT 5001",
            [bound for i in range(200) for bound in (f"/other/d{i}/", f"/other/d{i}0")],
        ),
        (
            "30,000 ids met with a small folder",
            walk.format(marks(ids, 3)),
            ["/src/", "/src0", *ids],
        ),
        (
            "30,000 ids met with a large folder",
            walk.format(marks(ids, 3)),
            ["/other/", "/other0", *ids],
        ),
    ]
    def branches(count: int, limit: int) -> str:
        one = "SELECT id FROM (SELECT id FROM vfs_entries WHERE path > ${} AND path < ${} AND deleted_at IS NULL "
        one += f"ORDER BY path LIMIT {limit}) AS b{{}}"
        return " UNION ALL ".join(one.format(2 * i + 1, 2 * i + 2, i) for i in range(count)) + f" LIMIT {limit}"

    fenced = "SELECT entry_id FROM vfs_entries WHERE id IN ({}) AND path || '' > $1 AND path || '' < $2 AND encoded AND "
    listed_ids = ids[:300]
    out += [
        ("BRANCHES: ids of one folder", branches(1, 5001), ["/other/d1/", "/other/d10"]),
        ("BRANCHES: ids of a folder of 40,000", branches(1, 5001), ["/other/", "/other0"]),
        (
            "BRANCHES: ids of 200 folders",
            branches(200, 5001),
            [bound for i in range(200) for bound in (f"/other/d{i}/", f"/other/d{i}0")],
        ),
        ("FENCED: 30,000 ids met with a small folder", (fenced + LIVE).format(marks(ids, 3)), ["/src/", "/src0", *ids]),
        (
            "FENCED: 30,000 ids met with a large folder",
            (fenced + LIVE).format(marks(ids, 3)),
            ["/other/", "/other0", *ids],
        ),
        (
            "BY ID: pending rows of 300 ids",
            f"SELECT entry_id, path FROM vfs_entries WHERE {KINDS} AND {awaiting} AND id IN ({marks(listed_ids, 1)}) "
            f"AND {LIVE} ORDER BY path LIMIT 10001",
            list(listed_ids),
        ),
    ]
    if not postgres:
        out.append(("pending rows of 300 listed paths, hinted", pending.format(hinted, marks(few, 1)), list(few)))
    return out


def short(line: str) -> str:
    line = re.sub(r"'\{[^']{60,}\}'", "'{...}'", line)
    line = re.sub(r"ARRAY\[[^\]]{60,}\]", "ARRAY[...]", line)
    return " ".join(line.split())[:210]


async def on_sqlite() -> None:
    print("\n## SQLite\n")
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        await fill(storage)
        async with storage._host.engine.connect() as conn:
            raw = (await conn.get_raw_connection()).driver_connection
            raw = getattr(raw, "_conn", raw)
            for state in ("every file awaits the index", "no file awaits the index, statistics gathered"):
                if state.startswith("no"):
                    await conn.exec_driver_sql("UPDATE vfs_entries SET encoded = 1")
                    await conn.exec_driver_sql("ANALYZE")
                    await conn.commit()
                ids = [row[0] for row in await conn.exec_driver_sql("SELECT id FROM vfs_entries LIMIT 30000")]
                print(f"\n### {state}\n")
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
                    named = [p for p in plan if "vfs_entries" in p]
                    steps = list(dict.fromkeys(named))[:3]
                    print(f"- {name}: {rows} rows, {ticks[0]} hundred steps; {'; '.join(short(p) for p in steps)}")
        await storage.close()


async def on_postgres() -> None:
    print("\n## Postgres 16\n")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN.replace("postgresql://", "postgresql+asyncpg://"), schema=schema)
    try:
        await fill(storage)
        conn = await asyncpg.connect(DSN, statement_cache_size=0)
        await conn.execute(f"SET search_path = {schema}, public")
        for state in ("every file awaits the index", "no file awaits the index"):
            if state.startswith("no"):
                await conn.execute("UPDATE vfs_entries SET encoded = true")
            await conn.execute("VACUUM ANALYZE vfs_entries")
            ids = [row[0] for row in await conn.fetch("SELECT id FROM vfs_entries LIMIT 30000")]
            print(f"\n### {state}\n")
            for name, sql, values in shapes(ids, postgres=True):
                if state.startswith("no") and "pending" not in name and "FENCED" not in name:
                    continue
                types = ", ".join("bigint" if isinstance(v, int) else "text" for v in values)
                args = ", ".join(str(v) if isinstance(v, int) else "'" + v.replace("'", "''") + "'" for v in values)
                for mode in ("auto", "force_generic_plan"):
                    await conn.execute(f"SET plan_cache_mode = {mode}")
                    await conn.execute(f"PREPARE p({types}) AS {sql}")
                    for _ in range(6 if mode == "auto" else 0):
                        await conn.execute(f"EXECUTE p({args})")
                    lines = await conn.fetch(f"EXPLAIN (ANALYZE, TIMING OFF, SUMMARY OFF, BUFFERS) EXECUTE p({args})")
                    await conn.execute("DEALLOCATE p")
                    kept = [
                        short(r[0])
                        for r in lines
                        if re.search(r"Scan|Index Cond|Removed|Bitmap|Buffers: shared|Limit|Sort \(", r[0])
                    ][:6]
                    print(f"- {name} [{mode}]")
                    for line in kept:
                        print(f"  - `{line}`")
        await conn.close()
    finally:
        async with storage._host.engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await storage.close()


async def main() -> None:
    print("# What the new shapes read on each engine")
    await on_sqlite()
    await on_postgres()


asyncio.run(main())
