"""The bytes an entry takes in each live index of the amended schema on Postgres, at 20,000 files of six levels.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio

from amended import amended_schema

import world

world.decided_schema = amended_schema
from world import SYSTEM, bulk, ok, store

from vfs.paths import Path


async def main() -> None:
    print("| index | bytes a live row |\n|---|---|")
    async with store("pg", decided=True) as storage:
        folder = "/projects/alpha-team/planning/drafts"
        ok(await storage.mkdir(path=Path(folder), parents=True, authority=SYSTEM))
        for quarter in range(20):
            deep = f"{folder}/quarter-{quarter:02d}"
            ok(await storage.mkdir(path=Path(deep), authority=SYSTEM))
            await bulk(storage, deep, [f"meeting-notes-{at:05d}.txt" for at in range(1_000)])
        table = storage._host.tables.entry
        async with storage._host.engine.connect() as connection:
            for index in sorted(i.name for i in table.indexes if "live" in i.name or i.name.endswith(("everyone_path", "owner_id"))):
                found = await connection.exec_driver_sql(f"SELECT pg_relation_size('{table.schema}.{index}')")
                print(f"| {index} | {found.scalar_one() // 20_000} |")


asyncio.run(main())
