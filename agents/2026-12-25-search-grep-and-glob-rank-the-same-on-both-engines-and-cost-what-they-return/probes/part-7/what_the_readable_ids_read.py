"""The statement that finds the readable entries of a scope past its ceiling, on Postgres 16 and SQLite.

40,000 files: `/big/shut` holds 30,000 that bob may not read, `/big/open` 200 that he may, `/mine` 9,800 that he
may. The wall is raised, since the machine is loaded. Asked for the readable ids of `/big` with a ceiling of 1,000. Rows and pages on Postgres, before and after
ANALYZE; hundreds of virtual-machine steps on SQLite. No clock.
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

from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(__file__))
import the_rule_in_memory as rule

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, Principal, SQLiteStorage
from vfs.storage.backends.database import search as sm

rule = sys.modules.setdefault("the_rule_in_memory", rule)
SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
rule.install()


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
    fs = AsyncVirtualFileSystem(storage=storage)
    paths = [f"/big/shut/f{i}.txt" for i in range(30_000)] + [f"/big/open/f{i}.txt" for i in range(200)]
    paths += [f"/mine/f{i}.txt" for i in range(9_800)]
    for at in range(0, len(paths), 5_000):
        entries = [Entry(path=p, content="refund words\n") for p in paths[at : at + 5_000]]
        assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
    await fs.set_posture("/", "none", authority=SYSTEM)
    for folder in ("/big/open", "/mine"):
        assert (await fs.grant(folder, "bob", "read", authority=SYSTEM)).success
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
    result = await fs.search("refund", paths=["/big"], authority=BOB)
    event.remove(engine, "before_cursor_execute", before)
    event.remove(engine, "after_cursor_execute", after)
    assert not [e for e in result.errors if str(e.severity) != "info"], result.errors
    print(f"- bob in /big: {len(result.rows)} rows, rung {rule.COUNTS.rung}, {len(sent)} statements")
    [(sql, parameters, steps)] = [s for s in sent if "visible" in s[0] and "count(" not in s[0] and "|| " in s[0]]
    corpus = [s for s in sent if "count(" in s[0] and "visible" in s[0]]
    if kind == "SQLite":
        print(f"- the readable ids: {steps} hundred steps; the visible corpus of the same call: {[s[2] for s in corpus]}")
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
            for label, (what, given, _) in (("readable ids", (sql, parameters, 0)), ("visible corpus", corpus[0])):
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
    print("# What the readable ids of a wide scope read\n\nOutput of [what_the_readable_ids_read.py](what_the_readable_ids_read.py) at `0b0dbfda`, run on 2026-12-25.")
    with tempfile.TemporaryDirectory() as home:
        await run("SQLite", home)
        await run("Postgres 16", home)


asyncio.run(main())
