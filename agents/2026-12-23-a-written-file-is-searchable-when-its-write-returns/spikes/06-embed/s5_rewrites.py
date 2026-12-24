"""One file edited many times with its chunks and vectors written each time: ids spent, vectors carried, WAL, dead rows.

    uv run python s5_rewrites.py sqlite|postgres

Each edit changes one line in the middle of a 100 KB file. ``carry`` keeps the vector of every chunk whose text did
not change; ``no carry`` leaves every fresh row NULL. The hashing provider at 384 components stands in for the model.
"""

from __future__ import annotations

import asyncio
import sys
import time

from common import ChunkOnWrite, Meter, body_of, entries_of, flush_stats, save, storage_on, summary, wal_bytes
from s4_embed_placement import land
from sqlalchemy import func, select, text

from vfs.embedding import HashEmbeddingProvider

EDITS = 50


async def run(engine: str, ext: str, *, carry: bool) -> dict:
    provider = HashEmbeddingProvider(dimension=384)
    async with storage_on(engine, embedder=provider) as storage:
        meter = Meter(storage)
        chunks = storage._host.tables.chunks
        lines = body_of(100 * 1024, ext).splitlines(keepends=True)
        path = f"/w/f{ext}"
        with ChunkOnWrite(storage, carry=carry, links=False) as guard:

            async def write(body: str) -> float:
                entries = entries_of([(path, body)])
                guard.prepare(entries)
                began = time.perf_counter()
                answer = await storage.write(entries=entries, parents=True)
                assert answer.success, answer.errors
                return time.perf_counter() - began

            async def fill() -> int:
                async with storage._host.session_factory() as session:
                    stmt = select(chunks.c.entry_id, chunks.c.content_hash, chunks.c.content)
                    rows = (await session.execute(stmt.where(chunks.c.embedding.is_(None)))).all()
                if rows:
                    vectors = provider.embed_batch([row.content for row in rows])
                    await land(storage, [(r.entry_id, r.content_hash, v) for r, v in zip(rows, vectors, strict=True)])
                return len(rows)

            await write("".join(lines))
            first = await fill()
            if engine == "postgres":
                await flush_stats(storage)
                wal = await wal_bytes()
            meter.reset()
            times, embedded = [], []
            for i in range(EDITS):
                lines[len(lines) // 2 + i] = f"edit number {i} changes this one line of the file\n"
                times.append(await write("".join(lines)))
                embedded.append(await fill())
        async with storage._host.session_factory() as session:
            count, low, high = (
                await session.execute(select(func.count(), func.min(chunks.c.id), func.max(chunks.c.id)))
            ).one()
            out = {
                "chunks": count,
                "first_embedded": first,
                "embedded_per_edit": sum(embedded) / EDITS,
                "write_txn": summary(times),
                "highest_id": high,
                "lowest_id": low,
                "statements_per_edit_with_the_fill": round(len(meter.statements) / EDITS, 1),
            }
            if engine == "postgres":
                out["dead_rows"] = None
        if engine == "postgres":
            await flush_stats(storage)
            out["wal_bytes_per_edit"] = (await wal_bytes() - wal) // EDITS
            async with storage.engine.connect() as conn:
                for relation in ("ix_vfs_chunks_embedding", "vfs_chunks"):
                    size = await conn.execute(text(f"SELECT pg_total_relation_size('{relation}')"))
                    out[f"{relation}_bytes"] = size.scalar_one()
                dead = await conn.execute(
                    text("SELECT n_dead_tup, n_tup_ins, n_tup_upd, n_tup_hot_upd, n_tup_del FROM pg_stat_user_tables WHERE relname='vfs_chunks'")
                )
                out["dead_rows"] = dict(dead.mappings().one())
        return out


async def main() -> None:
    engine = sys.argv[1]
    out = {}
    for ext in (".py", ".md"):
        for carry in (True, False):
            out[f"{ext} carry={carry}"] = await run(engine, ext, carry=carry)
    save(f"s5_rewrites_{engine}", out)


if __name__ == "__main__":
    asyncio.run(main())
