"""What a rebuild does with one file whose stamp is of another generation while the index's options are unchanged."""

import asyncio
import tempfile

from sqlalchemy import select, update

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.backend import DatabaseStorage
from tests.support.database_helpers import writer_engine


async def main(also_encoded: bool) -> None:
    with tempfile.TemporaryDirectory() as made:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{made}/a.db")
        body = "def f():\n    return 1\n\n\n" * 200
        assert (await storage.write(entries=[Entry(path=Path("/a.py"), content=body)])).success
        assert (await storage.rebuild()).success
        t = storage._host.tables

        async def ids() -> tuple[set[int], set[int], set[int]]:
            async with storage._host.engine.connect() as conn:
                docs = set((await conn.execute(select(t.lex_docs.c.chunk_id))).scalars())
                kept = set((await conn.execute(select(t.chunks.c.id))).scalars())
                epoch = set((await conn.execute(select(t.index_state.c.current_gram_epoch))).scalars())
            return docs, kept, epoch

        before = await ids()
        async with writer_engine(storage._host.engine).begin() as conn:
            fields = {"chunk_generation": "rust:2:plain"} | ({"encoded": False} if also_encoded else {})
            await conn.execute(update(t.entry).values(**fields))
        again = await storage.rebuild()
        docs, kept, epoch = await ids()
        print(f"encoded cleared: {also_encoded}; rebuild ok {again.success}; epoch {before[2]} -> {epoch}; "
              f"index names live chunks before: {before[0] == before[1]}, after: {docs == kept}")
        await storage.close()


for flag in (False, True):
    asyncio.run(main(flag))
