"""The golden queries' exact ten nearest chunks, and how many a walk answers on each of five builds of the index.

A build draws the level of each row at random, so two builds over the same rows are two graphs.
"""

from __future__ import annotations

import asyncio
import secrets

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.ranking.corpora import vfs_native
from tests.ranking.driver import load_corpus
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database.embed import unit_vector
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


async def main() -> None:
    schema = f"vfs_p_{secrets.token_hex(4)}"
    provider = HashEmbeddingProvider()
    storage = PostgresStorage(url=URL, schema=schema, embedder=provider)
    try:
        loaded = await load_corpus(storage, vfs_native())
        table = storage._host.tables.chunks.fullname
        queries = [str(unit_vector(await provider.embed_query(q))) for q in loaded.corpus.queries.values()]
        near = f"SELECT id FROM {table} WHERE embedding IS NOT NULL ORDER BY (embedding <=> CAST(:q AS vector))"
        async with storage._host.engine.begin() as conn:
            rows = (await conn.execute(text(f"SELECT count(embedding) FROM {table}"))).scalar()
            print(f"- {rows} chunks, {len(queries)} queries, a window of 100, and the first ten of each answer compared")
            truth = [
                (await conn.execute(text(near + " + 0, id LIMIT 100"), {"q": q})).scalars().all() for q in queries
            ]
        for build in range(1, 6):
            async with storage._host.engine.begin() as conn:
                await conn.exec_driver_sql(f"REINDEX TABLE {table}")
            for ef in (40, 100, 200, 400):
                async with storage._host.engine.begin() as conn:
                    await conn.exec_driver_sql(
                        "SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), "
                        f"set_config('hnsw.ef_search', '{ef}', true), set_config('enable_sort', 'off', true)"
                    )
                    inner = near.replace("SELECT id", "SELECT id, embedding <=> CAST(:q AS vector) AS d")
                    walk = f"SELECT id FROM ({inner} FETCH FIRST 100 ROWS WITH TIES) n ORDER BY d, id LIMIT 100"
                    got = [(await conn.execute(text(walk), {"q": q})).scalars().all() for q in queries]
                ten = sum(len(set(a[:10]) & set(b[:10])) for a, b in zip(got, truth, strict=True))
                hundred = sum(len(set(a) & set(b)) for a, b in zip(got, truth, strict=True))
                print(f"- build {build}, ef_search {ef}: {ten} of 400 of the top tens, {hundred} of 4000 of the windows")
    finally:
        await storage.close()
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
