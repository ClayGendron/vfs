"""The stale rows a store holds after a folder of N files moves, and after each of two rebuilds with nothing else to do.

uv run python movesrebuild.py 3000
"""

from __future__ import annotations

import asyncio
import sys
import tempfile

from sqlalchemy import func, select

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()


async def main(files: int) -> None:
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tempfile.mkdtemp()}/store.db")
    drift = storage._host.tables.lex_drift

    async def show(when: str) -> None:
        async with storage._host.engine.connect() as connection:
            by_epoch = select(drift.c.epoch, func.count()).group_by(drift.c.epoch)
            rows = [tuple(row) for row in await connection.execute(by_epoch)]
        print(f"{when}: (epoch, stale rows) {rows}", flush=True)

    try:
        entries = [Entry(path=Path(f"/team/d/f{n:05}.txt"), content=f"gamma {n}\n") for n in range(files)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        assert (await storage.rebuild()).success
        await show("at rest")
        pair = [ResolvedPair(Path("/team/d"), Path("/team/e"))]
        assert (await storage.move(operations=pair, authority=SYSTEM)).success
        await show("after the move")
        for rebuild in ("first", "second"):
            assert (await storage.rebuild()).success
            await show(f"after the {rebuild} rebuild")
    finally:
        await storage.close()


asyncio.run(main(int(sys.argv[1])))
