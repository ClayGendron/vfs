"""Who finds the vectors and links a write left behind: today's refresh, today's rebuild, and an index of the waiting rows.

    uv run python s8_who_fills.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import sys

from common import ChunkOnWrite, corpus, entries_of, save, storage_on
from sqlalchemy import func, select, text

from vfs.embedding import HashEmbeddingProvider

PENDING_INDEX = "CREATE INDEX ix_spike_unembedded ON vfs_chunks (id) WHERE embedding IS NULL"
WAITING = "SELECT id, entry_id FROM vfs_chunks WHERE embedding IS NULL AND id > 0 ORDER BY id LIMIT 4096"


async def state(storage) -> dict:
    tables = storage._host.tables
    entry, chunks, edges = tables.entry, tables.chunks, tables.edges
    async with storage._host.session_factory() as session:

        async def count(stmt):
            return (await session.execute(stmt)).scalar_one()

        mine = entry.c.path.like("/new/%")
        return {
            "chunk rows": await count(select(func.count()).select_from(chunks)),
            "without a vector": await count(select(func.count()).select_from(chunks).where(chunks.c.embedding.is_(None))),
            "new files not encoded": await count(select(func.count()).select_from(entry).where(mine, ~entry.c.encoded)),
            "extracted links": await count(select(func.count()).select_from(edges).where(edges.c.edge_type == "links")),
        }


async def plan(storage, engine) -> list[str]:
    head = "EXPLAIN QUERY PLAN " if engine == "sqlite" else "EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) "
    async with storage.engine.connect() as conn:
        return [str(row[-1]) for row in await conn.execute(text(head + WAITING))][:8]


async def main() -> None:
    engine, out = sys.argv[1], {}
    async with storage_on(engine, embedder=HashEmbeddingProvider(dimension=64)) as storage:
        await storage.write(entries=entries_of(corpus(1_500, seed=5)), parents=True)
        made = await storage.rebuild()
        assert made.success, made.errors
        out["after the first rebuild"] = await state(storage)
        old = corpus(1, seed=5).__next__()[0]
        files = [(f"/new/n{i}.md", f"A new file, see [the old one]({old}).\n\nzqword{i} here.\n") for i in range(5)]
        with ChunkOnWrite(storage, links=False) as guard:
            entries = entries_of(files)
            guard.prepare(entries)
            assert (await storage.write(entries=entries, parents=True)).success
        out["after a write that chunked and left the vectors"] = await state(storage)
        done = await storage.refresh()
        out["after refresh"] = await state(storage) | {"embedding report": done.embedding, "errors": [e.message for e in done.errors]}
        found = await storage.search(query="zqword3")
        out["search after refresh"] = {"paths": [str(r.path) for r in found.rows][:2], "vector hits": found.legs["vector"]["hits"]}
        out["the waiting rows' plan today"] = await plan(storage, engine)
        async with storage.engine.begin() as conn:
            await conn.execute(text(PENDING_INDEX))
        out["the waiting rows' plan with a partial index"] = await plan(storage, engine)
        done = await storage.rebuild()
        out["after rebuild"] = await state(storage) | {"embedding report": done.embedding}
    save(f"s8_who_fills_{engine}", out)


if __name__ == "__main__":
    asyncio.run(main())
