"""What reclaiming 10,000 signature rows costs, and what re-walking rows that must stay costs. Slice tree only.

    sweep.py sqlite|postgres <scratch dir> <out.json>
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys

from corpus import document
from meter import Meter
from sqlalchemy import func, select

from vfs import Entry, Path, PostgresStorage, SQLiteStorage
from vfs.storage.backends.database.signatures import sweep_signatures

URL = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_10"


async def main() -> None:
    engine, scratch, out = sys.argv[1:4]
    path = f"{scratch}/sweep.db" if engine == "sqlite" else None
    if path:
        for old in pathlib.Path(scratch).glob("sweep.db*"):
            old.unlink()
    store = SQLiteStorage(path=path) if path else PostgresStorage(url=URL, schema="sweep")
    for at in range(0, 10_000, 2_000):
        batch = [Entry(path=Path(p), content=t[:3000]) for p, t in (document(i, 1) for i in range(at, at + 2_000))]
        assert (await store.write(entries=batch, parents=True)).success
    host, meter, result = store._host, Meter(store, path), {}
    entry, rows = host.tables.entry, host.tables.signatures

    async def walk(label: str) -> None:
        async with meter.call() as cost:
            after, slices = None, 0
            while True:
                async with store.engine.connect() as conn:
                    after = await sweep_signatures(conn, host.tables, host.profile, 30_000, after=after)
                    await conn.commit()
                slices += 1
                if after is None:
                    break
        async with store.engine.connect() as conn:
            left = (await conn.execute(select(func.count()).select_from(rows))).scalar_one()
        got = cost.report()
        result[label] = {"slices": slices, "left": left} | {k: got[k] for k in ("statements", "rows_written", "seconds", "wal")}
        print(engine, label, result[label], flush=True)

    await walk("nothing dead")
    async with store.engine.connect() as conn:
        await conn.execute(entry.update().values(encoded=True))
        await conn.commit()
    await walk("all dead")
    pathlib.Path(out).write_text(json.dumps(result, indent=1))
    await store.close()


asyncio.run(main())
