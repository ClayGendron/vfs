"""Why twenty first landings on Postgres failed in s4: the recorded space claimed under a share lock, or before it.

    uv run python s10_first_landings.py sqlite|postgres

``upgrade`` is s4's ``land``: it shares the meta row, then updates it when no space is recorded. ``claim first`` runs the
guarded update before the share. ``already recorded`` is s4's ``land`` once one earlier write has recorded the space.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections import Counter

from common import ChunkOnWrite, body_of, entries_of, save, storage_on
from s4_embed_placement import DIMENSION, entry_ids, land, pending
from sqlalchemy import update

from vfs.embedding import HashEmbeddingProvider

WRITERS = 20


async def claim(storage) -> None:
    """The space recorded once, by a guarded update in a transaction of its own that later landings find done."""
    meta = storage._host.tables.meta
    async with storage._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        row = update(meta).where(meta.c.id == 1, meta.c.embedding_model.is_(None))
        await session.execute(row.values(embedding_model=storage.embedder.model_id, embedding_dimension=storage.embedder.dimension))
        await session.commit()


async def run(engine: str, mode: str) -> dict:
    async with storage_on(engine, embedder=HashEmbeddingProvider(dimension=DIMENSION)) as storage:
        files = [(f"/w/n{i}.md", f"token{i}\n" + body_of(4096, ".md", i * 3)) for i in range(WRITERS)]
        with ChunkOnWrite(storage, links=False) as guard:
            entries = entries_of(files)
            guard.prepare(entries)
            assert (await storage.write(entries=entries, parents=True)).success
        ids = await entry_ids(storage, [path for path, _ in files])
        groups = []
        for path, held in guard.work.items():
            texts = [row["content"] for row in held[1]]
            vectors = storage.embedder.embed_batch(texts)
            groups.append([(ids[path], row["content_hash"], v) for row, v in zip(held[1], vectors, strict=True)])
        if mode == "already recorded":
            await claim(storage)

        async def one(pairs) -> None:
            if mode == "claim first":
                await claim(storage)
            await land(storage, pairs)

        began = time.perf_counter()
        got = await asyncio.gather(*(one(group) for group in groups), return_exceptions=True)
        failed = Counter(str(getattr(e, "orig", e)).splitlines()[0][:160] for e in got if isinstance(e, BaseException))
        return {
            "landings": WRITERS,
            "failed": sum(failed.values()),
            "errors": dict(failed),
            "seconds": round(time.perf_counter() - began, 2),
            "chunks still without a vector": await pending(storage),
        }


async def main() -> None:
    engine = sys.argv[1]
    save(f"s10_first_landings_{engine}", {mode: await run(engine, mode) for mode in ("upgrade", "claim first", "already recorded")})


if __name__ == "__main__":
    asyncio.run(main())
