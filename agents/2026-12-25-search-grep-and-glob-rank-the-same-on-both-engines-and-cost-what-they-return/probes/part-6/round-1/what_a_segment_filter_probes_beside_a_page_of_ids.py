"""What the segment filter of a page of ids reads on Postgres: a plain `EXISTS` a term, and one fenced by `LIMIT 1 OFFSET 0`.

120,000 live rows beneath `/src/deep`, cloned in SQL from 1,000 files written through vfs, with their
segment postings, in a schema of its own; statistics gathered. A page of 8,000 ids is fetched beside one
arm, two arms, and two arms with a folder's range, on the seventh execution of a prepared statement and with a
generic plan forced. Printed: the ids tested, and the rows each scan of the segment table visited in all
(rows a loop times loops), and the loops. The last lines show the SQL that SQLAlchemy renders for the
fence, and SQLite's plan for it. Counts and plans, never a clock.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path as DiskPath
from uuid import uuid4

import asyncpg
from sqlalchemy import exists, literal_column, select, text
from sqlalchemy.dialects import postgresql

from vfs import Authority, Entry, SQLiteStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
DSN = "postgresql://vfs:vfs@localhost:15416/vfs"
CLONES = 120
PAGE = 8_000
SEED = [Entry(path=f"/src/deep/f{i}.txt", content="refund words in a row here\n") for i in range(1_000)]
OWN = {"id", "entry_id", "path", "parent_id"}


def term(name: str, fence: str) -> str:
    return (
        f"EXISTS (SELECT 1 FROM vfs_segments s WHERE s.segment = '{name}' AND s.entry_id = vfs_entries.entry_id{fence})"
    )


def statement(shape: str, fence: str) -> str:
    one = f"({term('src', fence)} AND {term('deep', fence)})"
    two = f"({term('absent', fence)} AND {term('src', fence)})"
    span = "(path || '' > '/nowhere/' AND path || '' < '/nowhere0')"
    bound = {"one arm": one, "two arms": f"({two} OR {one})", "two arms and a span": f"({span} OR {two} OR {one})"}
    marks = ", ".join(f"${i + 1}" for i in range(PAGE))
    return f"SELECT entry_id FROM vfs_entries WHERE id IN ({marks}) AND deleted_at IS NULL AND {bound[shape]}"


def scans(node: dict[str, object], table: str) -> list[dict[str, object]]:
    found = [node] if node.get("Relation Name") == table else []
    for child in node.get("Plans", []):  # type: ignore[union-attr]
        found += scans(child, table)
    return found


async def on_postgres() -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN.replace("postgresql://", "postgresql+asyncpg://"), schema=schema)
    conn = None
    try:
        assert (await storage.write(entries=SEED, parents=True, authority=SYSTEM)).success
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
        await conn.execute(
            f"INSERT INTO vfs_entries (entry_id, parent_id, path, {rest}) "
            f"SELECT {mint.format('e')}, {mint.format('p')}, '/src/deep/c' || k || substr(path, 10), {rest} "
            f"FROM generate_series(1, {CLONES}) AS k CROSS JOIN vfs_entries WHERE path LIKE '/src/deep/%'",
            timeout=600,
        )
        await conn.execute(
            "INSERT INTO vfs_segments (segment, entry_id) SELECT s.name, e.entry_id FROM vfs_entries e "
            "CROSS JOIN (VALUES ('src'), ('deep')) AS s(name) WHERE e.path LIKE '/src/deep/%' ON CONFLICT DO NOTHING",
            timeout=600,
        )
        await conn.execute("VACUUM ANALYZE vfs_entries", timeout=600)
        await conn.execute("VACUUM ANALYZE vfs_segments", timeout=600)
        posting = await conn.fetchval("SELECT count(*) FROM vfs_segments WHERE segment = 'src'")
        ids = [r[0] for r in await conn.fetch(f"SELECT id FROM vfs_entries ORDER BY md5(id::text) LIMIT {PAGE}")]
        print(f"\n## Postgres 16: {PAGE:,} ids, a posting of {posting:,}\n")
        types, args = ", ".join(["bigint"] * PAGE), ", ".join(map(str, ids))
        for shape in ("one arm", "two arms", "two arms and a span"):
            for label, fence in (("plain", ""), ("fenced", " LIMIT 1 OFFSET 0")):
                for mode in ("auto", "force_generic_plan"):
                    await conn.execute(f"SET plan_cache_mode = {mode}")
                    await conn.execute(f"PREPARE p({types}) AS {statement(shape, fence)}", timeout=300)
                    for _ in range(6 if mode == "auto" else 0):
                        await conn.execute(f"EXECUTE p({args})", timeout=300)
                    explain = "EXPLAIN (ANALYZE, TIMING OFF, SUMMARY OFF, BUFFERS, FORMAT JSON)"
                    raw = await conn.fetchval(f"{explain} EXECUTE p({args})", timeout=300)
                    await conn.execute("DEALLOCATE p")
                    plan = json.loads(raw)[0]["Plan"]
                    seen = [
                        f"{n['Node Type']} rows {round(n['Actual Rows'] * n['Actual Loops']):,} "  # type: ignore[operator]
                        f"loops {n['Actual Loops']:,}"
                        for n in scans(plan, "vfs_segments")
                    ]
                    pages = plan["Shared Hit Blocks"] + plan["Shared Read Blocks"]
                    print(
                        f"- {shape}, {label} [{mode}]: answers {plan['Actual Rows']:,}, {pages:,} pages; "
                        + "; ".join(seen)
                    )
    finally:
        if conn is not None:
            await conn.close()
        async with storage._host.engine.begin() as own:
            await own.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await storage.close()


async def on_sqlite() -> None:
    print("\n## The spelling\n")
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        assert (await storage.write(entries=SEED[:50], parents=True, authority=SYSTEM)).success
        entry, segments = storage._host.tables.entry, storage._host.tables.segments
        inner = select(literal_column("1")).where(segments.c.segment == "src", segments.c.entry_id == entry.c.entry_id)
        fenced = exists(inner.limit(literal_column("1")).offset(literal_column("0")).correlate(entry))
        stmt = select(entry.c.id).where(entry.c.id.in_([1, 2, 3]), fenced)
        for name, dialect in (("Postgres", postgresql.dialect()), ("SQLite", storage._host.engine.dialect)):
            compiled = select(entry.c.id).where(fenced).compile(dialect=dialect)
            print(f"- {name}: `{' '.join(str(compiled).split())}`, {len(compiled.params)} bind")
        async with storage._host.engine.connect() as conn:
            spelled = stmt.compile(dialect=conn.dialect, compile_kwargs={"literal_binds": True})
            plan = (await conn.exec_driver_sql(f"EXPLAIN QUERY PLAN {spelled}")).all()
            print(f"- SQLite's plan: {'; '.join(row[3] for row in plan)}")
            print(f"- SQLite answers {len((await conn.execute(stmt)).all())} rows")
        await storage.close()


async def main() -> None:
    print("# What a segment filter probes beside a page of ids")
    await on_postgres()
    await on_sqlite()


asyncio.run(main())
