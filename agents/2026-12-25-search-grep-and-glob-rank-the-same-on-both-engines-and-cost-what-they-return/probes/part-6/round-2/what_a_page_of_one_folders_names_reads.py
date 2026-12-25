"""What a page of 10 of `/src/comp*` reads: the path's `LIKE` as on `dev`, the folder and the name's range, the head's span.

One folder holds 500 names that begin with `compa`, 4,000 that begin with `compb` and 4,000 others, beside
6,000 files elsewhere. The first page and a page near the end are read. The same is asked of the floating
`compa*` and `compb*`. SQLite answers hundreds of virtual-machine steps, with `case_sensitive_like` on as a mount
sets it, and one line for the public `glob` of `dev`. Postgres 16, in a schema of its own
and at three sizes of the store outside the folder, answers the rows each
scan visited and whether it sorted, on the seventh execution and with a generic plan forced. The limit is a bound value, as the product sends it. Never a clock.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path as DiskPath
from uuid import uuid4

import asyncpg
from sqlalchemy import event, text

from vfs import Authority, Entry, SQLiteStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
DSN = "postgresql://vfs:vfs@localhost:15416/vfs"
FILES = [Entry(path=f"/src/compa{i:04}.txt", content="x\n") for i in range(500)]
FILES += [Entry(path=f"/src/compb{i:04}.txt", content="x\n") for i in range(4_000)]
FILES += [Entry(path=f"/src/zed{i:04}.txt", content="x\n") for i in range(4_000)]
FILES += [Entry(path=f"/lib/d{i % 60}/f{i}.txt", content="x\n") for i in range(6_000)]
OWN = {"id", "entry_id", "path", "parent_id"}


def shapes(head: str, after: str | None, *, postgres: bool) -> dict[str, tuple[str, list[str | int]]]:
    """Each statement as `pattern_arm` and a stream write it: every value bound, the limit among them."""
    above = head[:-1] + chr(ord(head[-1]) + 1)
    low, high = ("~>=~", "~<~") if postgres else (">=", "<")
    path_like, name_like = f"/src/{head}%", f"{head}%"
    made = {
        "one folder, LIKE (dev)": ("path LIKE ? ESCAPE '\\'", [path_like]),
        "one folder, folder and name range": (
            "parent_id = (SELECT p.entry_id FROM vfs_entries p WHERE p.path = ? AND p.deleted_at IS NULL) "
            "AND name >= ? AND name < ? AND path LIKE ? ESCAPE '\\'",
            ["/src", head, above, path_like],
        ),
        "one folder, span of the head": (
            "path >= ? AND path < ? AND path LIKE ? ESCAPE '\\'",
            [f"/src/{head}", f"/src/{above}", path_like],
        ),
        "floating, LIKE (dev)": ("name LIKE ? ESCAPE '\\'", [name_like]),
        "floating, name range": (
            f"name {low} ? AND name {high} ? AND name LIKE ? ESCAPE '\\'",
            [head, above, name_like],
        ),
    }
    out = {}
    for name, (where, values) in made.items():
        key = "" if after is None else " AND path > ?"
        bound = [*values, *([] if after is None else [after]), "/", "/.vfs", "/.vfs/", "/.vfs0", 11]
        sql = (
            f"SELECT path, kind FROM vfs_entries WHERE {where}{key} AND path <> ? AND deleted_at IS NULL "
            "AND path <> ? AND NOT (path > ? AND path < ?) ORDER BY path LIMIT ?"
        )
        if postgres:
            for at in range(1, len(bound) + 1):
                sql = sql.replace("?", f"${at}", 1)
        out[name] = (sql, bound)
    return out


CASES = [
    ("compa", None, "500 names, first page"),
    ("compb", None, "4,000 names, first page"),
    ("compb", "/src/compb3900.txt", "4,000 names, a late page"),
]


# Copies of `/lib` added before each reading on Postgres: none, 14, then 50 more.
CLONES = [(1, 0), (1, 14), (15, 64)]


def steps(database: str, sql: str, values: tuple[object, ...]) -> tuple[int, int, str]:
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    with closing(sqlite3.connect(database, timeout=30)) as conn:
        conn.execute("PRAGMA case_sensitive_like = ON")
        plan = "; ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, values))
        conn.set_progress_handler(tick, 100)
        rows = len(conn.execute(sql, values).fetchall())
    return rows, ticks[0], plan


async def fill(storage: SQLiteStorage | PostgresStorage) -> None:
    for at in range(0, len(FILES), 5_000):
        assert (await storage.write(entries=FILES[at : at + 5_000], parents=True, authority=SYSTEM)).success


async def on_sqlite() -> None:
    print("\n## SQLite\n")
    with tempfile.TemporaryDirectory() as home:
        database = str(DiskPath(home) / "a.db")
        lite = SQLiteStorage(path=DiskPath(database))
        await fill(lite)
        sent: list[tuple[str, tuple[object, ...]]] = []

        @event.listens_for(lite._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, sql, parameters, context, many) -> None:  # noqa: ANN001
            if "LIKE" in sql and "ORDER BY" in sql:
                sent.append((sql, tuple(parameters)))

        for head, after, label in CASES:
            for spelled in (f"/src/{head}*", f"{head}*"):
                sent.clear()
                got = await lite.glob(patterns=(spelled,), after=after, limit=10, authority=SYSTEM)
                assert got.success and len(got.rows) == 10
                told = [steps(database, sql, values) for sql, values in sent]
                print(f"- the glob of dev, `{spelled}`, {label}: {[t[1] for t in told]} hundred steps; {told[0][2]}")
        await lite.close()
        for head, after, label in CASES:
            for name, (sql, values) in shapes(head, after, postgres=False).items():
                rows, count, plan = steps(database, sql, tuple(values))
                print(f"- {name}, {label}: {rows} rows, {count} hundred steps; {plan}")


def walk(node: dict, found: list[str]) -> list[str]:
    if "Relation Name" in node:
        seen = round((node["Actual Rows"] + node.get("Rows Removed by Filter", 0)) * node["Actual Loops"])
        if seen > 1:
            found.append(f"{node['Node Type']} {node.get('Index Name', '')} visits {seen:,}")
    elif "Sort" in node["Node Type"]:
        found.append("a sort")
    for child in node.get("Plans", []):
        walk(child, found)
    return found


async def on_postgres() -> None:
    print("\n## Postgres 16\n")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN.replace("postgresql://", "postgresql+asyncpg://"), schema=schema)
    try:
        await fill(storage)
        conn = await asyncpg.connect(DSN, statement_cache_size=0)
        await conn.execute(f"SET search_path = {schema}, public")
        kinds = {
            r[0]: r[1]
            for r in await conn.fetch(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = $1 AND table_name = 'vfs_entries'",
                schema,
            )
        }
        rest = ", ".join(name for name in kinds if name not in OWN)
        minted = {"uuid": "md5(k || ':' || id || '{}')::uuid", "bytea": "decode(md5(k || ':' || id || '{}'), 'hex')"}
        mint = minted[kinds["entry_id"]]
        for low, up in CLONES:
            await conn.execute(
                f"INSERT INTO vfs_entries (entry_id, parent_id, path, {rest}) "
                f"SELECT {mint.format('e')}, {mint.format('p')}, '/top' || k || path, {rest} "
                f"FROM generate_series({low}, {up}) AS k CROSS JOIN vfs_entries WHERE path LIKE '/lib/%'",
                timeout=900,
            )
            await conn.execute("VACUUM ANALYZE vfs_entries", timeout=600)
            print(f"\n### {await conn.fetchval('SELECT count(*) FROM vfs_entries'):,} rows\n")
            for head, after, label in CASES:
                for name, (sql, values) in shapes(head, after, postgres=True).items():
                    args = ", ".join(str(v) if isinstance(v, int) else f"'{v}'" for v in values)
                    types = ", ".join("int" if isinstance(v, int) else "text" for v in values)
                    for mode in ("auto", "force_generic_plan"):
                        await conn.execute(f"SET plan_cache_mode = {mode}")
                        await conn.execute(f"PREPARE p({types}) AS {sql}")
                        for _ in range(6):
                            await conn.execute(f"EXECUTE p({args})")
                        raw = await conn.fetchval(
                            f"EXPLAIN (ANALYZE, TIMING OFF, SUMMARY OFF, FORMAT JSON) EXECUTE p({args})"
                        )
                        await conn.execute("DEALLOCATE p")
                        print(f"- {name}, {label} [{mode}]: {', '.join(walk(json.loads(raw)[0]['Plan'], []))}")
        await conn.close()
    finally:
        async with storage._host.engine.begin() as own:
            await own.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await storage.close()


async def main() -> None:
    print("# What a page of one folder's names reads")
    await on_sqlite()
    await on_postgres()


asyncio.run(main())
