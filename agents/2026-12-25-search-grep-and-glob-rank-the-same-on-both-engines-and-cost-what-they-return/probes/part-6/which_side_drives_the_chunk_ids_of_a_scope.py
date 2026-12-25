"""Which side of the join drives `chunk_ids_for`, the read that turns a scope's entry ids into chunk ids.

SQLite, 6,000 indexed files, the ids of 400 of them. The statement as it stands on `dev` beside the
same join written from the entries, in SQLite's `CROSS JOIN`, which keeps the written order.
Hundreds of virtual-machine steps, never a clock.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as DiskPath

from vfs import Authority, Entry, SQLiteStorage

SYSTEM = Authority.system()


async def main() -> None:
    print("# Which side drives the chunk ids of a scope")
    for files in (3_000, 6_000, 12_000):
        with tempfile.TemporaryDirectory() as home:
            storage = SQLiteStorage(path=DiskPath(home) / "a.db")
            made = [Entry(path=f"/d{i % 50}/f{i}.txt", content="refund words in a row") for i in range(files)]
            for at in range(0, files, 10_000):
                await storage.write(entries=made[at : at + 10_000], parents=True, authority=SYSTEM)
            await storage.rebuild()
            async with storage._host.engine.connect() as conn:
                raw = (await conn.get_raw_connection()).driver_connection
                raw = getattr(raw, "_conn", raw)
                epoch = (await conn.exec_driver_sql("SELECT max(epoch) FROM vfs_lex_docs")).scalar_one()
                ids = [r[0] for r in await conn.exec_driver_sql("SELECT id FROM vfs_entries WHERE kind='file' LIMIT 400")]
                marks = ", ".join("?" * len(ids))
                today = (
                    "SELECT d.chunk_id FROM vfs_lex_docs d JOIN vfs_entries e ON e.entry_id = d.entry_id "
                    f"WHERE d.epoch IN (?) AND e.id IN ({marks})"
                )
                driven = (
                    "SELECT d.chunk_id FROM vfs_entries e CROSS JOIN vfs_lex_docs d ON e.entry_id = d.entry_id "
                    f"WHERE d.epoch IN (?) AND e.id IN ({marks})"
                )
                for name, sql in (("as on dev", today), ("driven by the ids", driven)):
                    ticks = [0]

                    def tick(ticks: list[int] = ticks) -> int:
                        ticks[0] += 1
                        return 0

                    plan = [r[3] for r in await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, (epoch, *ids))]
                    raw.set_progress_handler(tick, 100)
                    rows = len((await conn.exec_driver_sql(sql, (epoch, *ids))).all())
                    raw.set_progress_handler(None, 100)
                    print(f"- {files} files, {name}: {rows} rows, {ticks[0]} hundred steps; {'; '.join(plan)}")
            await storage.close()


asyncio.run(main())
