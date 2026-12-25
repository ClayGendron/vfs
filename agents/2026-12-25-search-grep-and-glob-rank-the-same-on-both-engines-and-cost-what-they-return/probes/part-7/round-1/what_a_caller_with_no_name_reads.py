"""What step 5 reads for a caller with no name, on Postgres 16 and SQLite, beside the statistics of the same call.

12,000 files: `/big/shut` holds 9,000 that everyone may not read, `/big/open` 200 that everyone may, `/mine` 2,800 that
everyone may. Asked for the readable ids of `/big` with a ceiling of 1,000. Rows and pages on Postgres, before and
after ANALYZE; hundreds of virtual-machine steps on SQLite. No clock.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path as DiskPath
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(__file__))
import the_amended_rule_in_memory as rule

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, SQLiteStorage

SYSTEM, ANON = Authority.system(), Authority.anonymous()
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
rule.install(rule)


def nodes(plan: dict[str, Any]) -> list[str]:
    name = f"{plan['Node Type']} {plan.get('Index Name') or plan.get('Relation Name') or ''}".strip()
    rows = plan["Actual Rows"] * plan["Actual Loops"]
    out = []
    if plan.get("Relation Name") and plan["Actual Loops"]:
        out = [f"{name}: {rows:.0f} rows kept, {plan.get('Rows Removed by Filter', 0) * plan['Actual Loops']:.0f} dropped"]
    for child in plan.get("Plans", ()):
        out += nodes(child)
    return out


async def run(kind: str, home: str) -> None:
    print(f"\n## {kind}\n")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    if kind == "Postgres 16":
        admin = create_async_engine(PG)
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        storage: Any = PostgresStorage(url=PG, schema=schema, search_wall_seconds=600)
    else:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db", search_wall_seconds=600)
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(storage=storage, path="/m", authority=SYSTEM)
    paths = [f"/big/shut/f{i}.txt" for i in range(9_000)] + [f"/big/open/f{i}.txt" for i in range(200)]
    paths += [f"/mine/f{i}.txt" for i in range(2_800)]
    for at in range(0, len(paths), 5_000):
        entries = [Entry(path=f"/m{p}", content="refund words\n") for p in paths[at : at + 5_000]]
        assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/m", "read", authority=SYSTEM)).success
    assert (await fs.set_posture("/m/big/shut", "none", authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    rule.FLOOR, rule.Scope.folders = 1_000, ["/big"]
    sent: list[tuple[str, Any, int]] = []
    ticks = [0]
    engine = storage._host.engine.sync_engine

    def tick() -> int:
        ticks[0] += 1
        return 0

    def before(conn: Any, cursor: Any, sql: str, parameters: Any, *_: Any) -> None:
        if kind == "SQLite":
            raw = conn.connection.driver_connection
            getattr(raw, "_conn", raw).set_progress_handler(tick, 100)
        ticks[0] = 0

    def after(conn: Any, cursor: Any, sql: str, parameters: Any, *_: Any) -> None:
        sent.append((sql, parameters, ticks[0]))

    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    result = await fs.search("refund", paths=["/m/big"], authority=ANON)
    event.remove(engine, "before_cursor_execute", before)
    event.remove(engine, "after_cursor_execute", after)
    assert not [e for e in result.errors if str(e.severity) != "info"], result.errors
    print(f"- no name in /big: {len(result.rows)} rows, rung {rule.COUNTS.rung}, {len(sent)} statements")
    (sql, parameters, steps) = next(s for s in sent if "|| " in s[0])
    corpus = [s for s in sent if "count(" in s[0] and "vfs_lex_docs" in s[0] and "vfs_entries" in s[0]]
    if kind == "SQLite":
        print(f"- the readable ids: {steps} hundred steps; the statistics of the same call: {[s[2] for s in corpus]}")
        async with storage._host.engine.connect() as conn:
            plan = [r[3] for r in await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, parameters)]
        print(f"- plan: {plan}")
        await fs.close()
        return
    async with admin.connect() as conn:
        for gathered in (False, True):
            if gathered:
                await conn.exec_driver_sql(f"ANALYZE {schema}.vfs_entries")
                await conn.exec_driver_sql(f"ANALYZE {schema}.vfs_lex_docs")
                await conn.commit()
            for label, (what, given, _) in (("readable ids", (sql, parameters, 0)), ("statistics", corpus[0])):
                await conn.exec_driver_sql("SET LOCAL jit = off")
                found = await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON, TIMING OFF) " + what, given)
                raw = found.scalar_one()
                plan = (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
                pages = plan["Shared Hit Blocks"] + plan["Shared Read Blocks"]
                state = "after" if gathered else "before"
                print(f"- {label}, {state} ANALYZE: {pages} pages")
                for line in nodes(plan):
                    print(f"  - {line}")
                await conn.rollback()
    await fs.close()
    async with admin.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    await admin.dispose()


async def main() -> None:
    print("# What the readable ids of a wide scope read for a caller with no name\n\nOutput of [what_a_caller_with_no_name_reads.py](what_a_caller_with_no_name_reads.py) at `0b0dbfda`, run on 2026-12-25.")
    with tempfile.TemporaryDirectory() as home:
        await run("SQLite", home)
        await run("Postgres 16", home)


asyncio.run(main())
