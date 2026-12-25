"""nDCG@10 of the golden set: the word ranking, and the fused one per hash width, as built and under part 3's rule.

Part 3's rule is patched in memory: an entry only the vector leg found is dropped before the join. SQLite reads the
vector leg exactly; the Postgres line is the product's own path on a fresh store.
"""

from __future__ import annotations

import asyncio
import secrets
import tempfile

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.ranking.corpora import vfs_native
from tests.ranking.driver import load_corpus, search_run
from tests.ranking.metrics import evaluate
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import search as module
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.ranking import Convex, Ranker

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SHIPPED = module._fuse


def ruled(ranker, hits, vector_hits):
    return SHIPPED(ranker, hits, {key: hit for key, hit in vector_hits.items() if key in hits})


async def scored(storage: DatabaseStorage, label: str) -> None:
    loaded = await load_corpus(storage, vfs_native())
    storage.ranker = Ranker(fusion=Convex({"lexical": 1.0}))
    words = evaluate(loaded.corpus.qrels, await search_run(loaded))["ndcg@10"]
    storage.ranker = Ranker()
    built = evaluate(loaded.corpus.qrels, await search_run(loaded))["ndcg@10"]
    module._fuse = ruled
    rule = evaluate(loaded.corpus.qrels, await search_run(loaded))["ndcg@10"]
    module._fuse = SHIPPED
    print(f"- {label}: words {words:.4f}, fused as built {built:.4f}, fused under part 3's rule {rule:.4f}")


async def main() -> None:
    print(f"- {len(vfs_native().docs)} documents, {len(vfs_native().queries)} queries, the default ranker {Ranker()!r}")
    for width in (64, 256):
        with tempfile.TemporaryDirectory() as folder:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/s.db", embedder=HashEmbeddingProvider(width))
            try:
                await scored(storage, f"SQLite, hash:{width}")
            finally:
                await storage.close()
        schema = f"vfs_p_{secrets.token_hex(4)}"
        server = PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider(width))
        try:
            await scored(server, f"Postgres, hash:{width}")
        finally:
            await server.close()
            engine = create_async_engine(URL)
            async with engine.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await engine.dispose()


asyncio.run(main())
