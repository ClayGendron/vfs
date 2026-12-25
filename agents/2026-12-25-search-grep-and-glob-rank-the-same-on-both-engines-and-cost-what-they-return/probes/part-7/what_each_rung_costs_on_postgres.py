"""Pages that one word search touches on Postgres 16, by rung and by the size of the scope. No embedder.

20,000 files of one chunk, each holding the word, ranked alike in and out of the scope. Every statement of the call
is explained again with its own values after an ANALYZE, and the pages are added up. No clock.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(__file__))
import the_rule_in_memory as rule

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage

SYSTEM = Authority.system()
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
COUNTS = rule.install()
SHARES = {"/s/half": 10_000, "/s/tenth": 2_000, "/s/hundredth": 200, "/s/thousandth": 20}


async def main() -> None:
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(PG)
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=PG, schema=schema, search_wall_seconds=600)
    fs = AsyncVirtualFileSystem(storage=storage)
    made: list[Entry] = []
    at = 0
    for folder, count in {**SHARES, "/rest": 20_000 - sum(SHARES.values())}.items():
        for i in range(count):
            at += 1
            made.append(Entry(path=f"{folder}/f{i}.txt", content=f"refund {'pad ' * ((at * 7_919) % 97)}{at}"))
    for start in range(0, 20_000, 5_000):
        assert (await fs.write(made[start : start + 5_000], parents=True, authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    async with admin.connect() as conn:
        for (name,) in (await conn.exec_driver_sql(f"SELECT tablename FROM pg_tables WHERE schemaname = '{schema}'")).all():
            await conn.exec_driver_sql(f'ANALYZE {schema}."{name}"')
        await conn.commit()
    sent: list[tuple[str, Any]] = []
    event.listen(
        storage._host.engine.sync_engine,
        "after_cursor_execute",
        lambda _c, _u, sql, given, _x, _m: sent.append((sql, given)),
    )
    print("# What each rung costs on Postgres 16\n")
    print("Output of [what_each_rung_costs_on_postgres.py](what_each_rung_costs_on_postgres.py) at `0b0dbfda`, run on 2026-12-25.\n")
    print("| Files in the scope | Rung | Depths | Ranks resolved | Statements | Pages touched |")
    print("|---|---|---|---|---|---|")
    for folder, count in SHARES.items():
        rule.Scope.folders = [folder]
        for floor in (20_000, 0):
            rule.FLOOR = floor
            COUNTS.reset()
            sent.clear()
            result = await fs.search("refund", paths=[folder], authority=SYSTEM)
            assert len(result.rows) == 10
            reads = [(sql, given) for sql, given in sent if sql.lstrip().upper().startswith(("SELECT", "WITH"))]
            pages = 0
            async with admin.connect() as conn:
                for sql, given in reads:
                    found = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, given)).scalar_one()
                    plan = (json.loads(found) if isinstance(found, str) else found)[0]["Plan"]
                    pages += plan["Shared Hit Blocks"] + plan["Shared Read Blocks"]
            print(f"| {count:,} of 20,000 | {COUNTS.rung} | {COUNTS.depths} | {COUNTS.ranks:,} | {len(reads)} | {pages:,} |")
    await fs.close()
    async with admin.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    await admin.dispose()


asyncio.run(main())
