"""What a repair of plainly stamped files leaves on the side a grep scans, and whether a rebuild sees it.

``PYTHONPATH=CHECKOUT CHECKOUT/.venv/bin/python mark.py [FILES]``. Three ways: the pass as it stands, `encoded` cleared, and the
rebuild's own check widened to a live row that is encoded and has no `indexed_epoch`.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from functools import partial

from sqlalchemy import func, literal, select, update

import vfs.storage.backends.database.indexing as indexing
from tests.support.database_helpers import writer_engine
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.backend import DatabaseStorage
from vfs.storage.backends.database.seams import installed

STOCK = indexing._work_pending
FILES = int(sys.argv[1]) if len(sys.argv) > 1 else 300


def unindexed(entry: object) -> tuple:
    return entry.c.encoded, entry.c.chunked, entry.c.indexable, entry.c.indexed_epoch.is_(None), entry.c.deleted_at.is_(None)


async def widened(session, tables, current, index_bounds=()) -> bool:  # noqa: ANN001
    if await STOCK(session, tables, current, index_bounds):
        return True
    probe = select(literal(1)).where(*unindexed(tables.entry), *index_bounds).limit(1)
    return (await session.execute(probe)).first() is not None


async def main(way: str) -> None:
    indexing._work_pending = widened if way == "mark" else STOCK
    with tempfile.TemporaryDirectory() as made:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{made}/a.db")
        body = "def f():\n    return 1\n\n\n" * 200
        entries = [Entry(path=Path(f"/f{n}.py"), content=f"# word{n}\n{body}") for n in range(FILES)]
        assert (await storage.write(entries=entries)).success
        assert (await storage.rebuild()).success
        t = storage._host.tables

        async def counts() -> tuple[int, int, int]:
            async with storage._host.engine.connect() as conn:
                scanned = select(func.count()).where(~t.entry.c.encoded, t.entry.c.content_hash.isnot(None))
                marked = select(func.count()).where(*unindexed(t.entry))
                dead = select(func.count()).where(t.lex_docs.c.chunk_id.notin_(select(t.chunks.c.id)))
                return tuple([(await conn.execute(q)).scalar_one() for q in (scanned, marked, dead)])

        before = await counts()
        async with writer_engine(storage._host.engine).begin() as conn:
            fields = {"chunk_generation": "rust:2:plain"} | ({"encoded": False} if way == "clear" else {})
            await conn.execute(update(t.entry).values(**fields))
        during: list = []

        async def look(at: str) -> None:
            during.append((at, await counts(), len((await storage.search(query="word7")).rows), len((await storage.grep(pattern="word7$")).rows)))

        with installed("rebuild:before-publish", partial(look, "before the publish")):
            again = await storage.rebuild()
        after = await counts()
        third: list = []
        with installed("rebuild:before-publish", partial(_note, third)):
            assert (await storage.rebuild()).success
        print(f"{way}: (scanned, marked, dead chunk ids) {before} -> {during} -> {after}; rebuild {again.success}; a third rebuild publishes: {bool(third)}")
        await storage.close()


async def _note(seen: list) -> None:
    seen.append(1)


for one in ("as it stands", "clear", "mark"):
    asyncio.run(main(one))
