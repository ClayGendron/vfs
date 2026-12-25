"""Which read verbs of a whole-rights caller are served a generic plan on Postgres, and what sending the settings changes.

A server plans a named prepared statement with its values five times and may then keep one plan made without them.
Each verb is called eight times on one pooled connection, and ``pg_prepared_statements`` on that connection then says
how often each statement over the entries was run by a generic plan. The second half sends ``dev``'s own settings of
a partial read at the head of every read transaction, which is what the part decides.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio

from sqlalchemy import event, text
from world import SYSTEM, analyze, bulk, ok, store

from vfs.models import Entry
from vfs.paths import Path

KEPT = text(
    "SELECT count(*) FILTER (WHERE generic_plans > 0), count(*), coalesce(sum(generic_plans), 0) "
    "FROM pg_prepared_statements WHERE statement LIKE '%vfs_%' AND statement ILIKE '%select%' "
    "AND statement NOT LIKE '%pg_%'"
)


async def rows_read(storage) -> int:
    """The entry rows every scan has fetched so far, the connection's own counts flushed first."""
    table = storage._host.tables.entry
    async with storage._host.engine.connect() as connection:
        await connection.exec_driver_sql("SELECT pg_stat_force_next_flush()")
        await connection.commit()
        await connection.exec_driver_sql("SELECT 1")
        await connection.commit()
        return (
            await connection.exec_driver_sql(
                "SELECT seq_tup_read + idx_tup_fetch FROM pg_stat_user_tables "
                f"WHERE schemaname = '{table.schema}' AND relname = '{table.name}'"
            )
        ).scalar_one()


async def main() -> None:
    print("statistics | settings sent | verb | statements served generically | statements kept | generic runs | entry rows read by call 1, by call 8")
    for statistics in (False, True):
        for sent in (False, True):
            async with store("pg") as storage:
                ok(await storage.mkdir(path=Path("/p"), authority=SYSTEM))
                files = [Entry(path=Path(f"/p/d{i:02d}/f.txt"), content="alpha beta") for i in range(40)]
                ok(await storage.write(entries=files, parents=True, authority=SYSTEM))
                await bulk(storage, "/p", [f"g{i:05d}.txt" for i in range(2_000)])
                if statistics:
                    await analyze(storage)
                if sent:
                    settings = storage._host.profile.range_settings[0]

                    @event.listens_for(storage._host.engine.sync_engine, "begin")
                    def head(connection, settings=settings):
                        connection.exec_driver_sql(settings)

                calls = {
                    "tree": lambda: storage.tree(path=Path("/p"), limit=10, authority=SYSTEM),
                    "ls": lambda: storage.ls(path=Path("/p"), limit=10, authority=SYSTEM),
                    "stat": lambda: storage.stat(path=Path("/p/d01/f.txt"), authority=SYSTEM),
                    "read": lambda: storage.read(path=Path("/p/d01/f.txt"), authority=SYSTEM),
                    "glob": lambda: storage.glob(patterns=["/p/**/f.txt"], authority=SYSTEM),
                    "grep": lambda: storage.grep(pattern="alpha b.ta", authority=SYSTEM),
                }
                for verb, call in calls.items():
                    await storage._host.engine.dispose()
                    marks = [await rows_read(storage)]
                    for _ in range(8):
                        ok(await call())
                        marks.append(await rows_read(storage))
                    async with storage._host.engine.connect() as connection:
                        found = (await connection.execute(KEPT)).one()
                    print(statistics, sent, verb, *found, f"{marks[1] - marks[0]}, {marks[8] - marks[7]}", sep=" | ", flush=True)


asyncio.run(main())
