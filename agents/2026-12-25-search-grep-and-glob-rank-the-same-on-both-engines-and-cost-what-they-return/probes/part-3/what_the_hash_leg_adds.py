"""What the hash embedder's vector leg adds to a search today, and under each of two rules for what may join.

`today` joins every row of the vector leg. `files` keeps the rows of entries the word leg ranked.
`parts` keeps the ranked parts (chunks) the word leg ranked, and each entry's best kept part is its score.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.ranking.corpora import VFS_NATIVE, vfs_native
from tests.ranking.driver import load_corpus, search_run
from tests.ranking.metrics import evaluate
from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, PostgresStorage, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.models.lexical import tokenize
from vfs.storage.backends.database import search as module
from vfs.storage.ranking import Convex, Ranker

SYSTEM = Authority.system()
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
REAL = module._fuse
MODE = {"rule": "today"}


def ruled(ranker, lexical, vector):
    if MODE["rule"] == "files":
        vector = {entry: hit for entry, hit in vector.items() if entry in lexical}
    if MODE["rule"] == "parts":
        kept = {}
        for entry, hit in vector.items():
            named = {part for part, _ in lexical[entry].chunks} if entry in lexical else set()
            chunks = [(part, score) for part, score in hit.chunks if part in named]
            if chunks:
                kept[entry] = module._Hit(chunks[0][1], chunks)
        vector = kept
    return REAL(ranker, lexical, vector)


module._fuse = ruled


def strangers(result, query: str) -> tuple[int, int]:
    """Rows and regions of *result* that hold no word of *query*; a pending body's region holds no content."""
    terms = set(tokenize(query))
    rows = regions = 0
    for row in result.rows:
        shares = [bool(terms & set(tokenize(region.content or region.preview))) for region in row.regions]
        regions += shares.count(False)
        rows += not any(shares)
    return rows, regions


async def small() -> None:
    print("\n## Four files, two words of one of them, and two words of none")
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    docs = {
        "/pay.md": "refunds are paid within thirty days of the invoice",
        "/cats.md": "whiskers sleeps on the warm windowsill all afternoon",
        "/boats.md": "the harbour ferry leaves at dawn when the tide allows",
        "/rust.md": "a borrow checker rejects two mutable references",
    }
    await fs.write([Entry(path=p, content=c) for p, c in docs.items()], authority=SYSTEM)
    await storage.rebuild()
    for rule in ("today", "files", "parts"):
        MODE["rule"] = rule
        for query in ("refunds invoice", "zebra quagga"):
            found = await fs.search(query, authority=SYSTEM)
            print(f"- {rule}, {query!r}: {[(str(r.path), r.score) for r in found.rows]}")
    await fs.close()


async def golden(name: str, storage) -> dict[str, list[list[str]]]:
    corpus = vfs_native()
    loaded = await load_corpus(storage, corpus)
    pinned = json.loads((VFS_NATIVE / "top10_hybrid.json").read_text())
    orders = {}
    for rule in ("today", "files", "parts"):
        MODE["rule"] = rule
        run = await search_run(loaded)
        numbers = evaluate(corpus.qrels, run)
        alien = [0, 0]
        order = {}
        for qid, query in corpus.queries.items():
            result = await storage.search(query=query, limit=10)
            order[qid] = [str(row.path) for row in result.rows]
            alien = [a + b for a, b in zip(alien, strangers(result, query), strict=True)]
        orders[rule] = order
        moved = sum(order[qid] != pinned[qid] for qid in pinned)
        print(
            f"- {name}, {rule}: ndcg@10 {numbers['ndcg@10']:.4f}; of {len(pinned)} queries, {moved} differ from the"
            f" recorded hybrid pin; in the top tens, {alien[0]} files and {alien[1]} regions hold no word of the query"
        )
    storage.ranker = Ranker(fusion=Convex({"vector": 1.0}))
    for rule in ("today", "files", "parts"):
        MODE["rule"] = rule
        numbers = evaluate(corpus.qrels, await search_run(loaded))
        print(f"- {name}, {rule}, the vector leg's weight alone: ndcg@10 {numbers['ndcg@10']:.4f}")
    return orders


async def harness() -> None:
    """The arms the harness records, at its width of 256."""
    print("\n## The arms the ranking harness records, the 256-dimension hash embedder, SQLite")
    corpus = vfs_native()
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=os.path.join(folder, "a.db"), embedder=HashEmbeddingProvider(256))
        loaded = await load_corpus(storage, corpus)
        for arm, weights in (("vector", {"vector": 1.0}), ("fused", {"vector": 0.5, "lexical": 0.5})):
            storage.ranker = Ranker(fusion=Convex(weights))
            for rule in ("today", "files", "parts"):
                MODE["rule"] = rule
                numbers = evaluate(corpus.qrels, await search_run(loaded))
                print(f"- {arm}/hash, {rule}: " + ", ".join(f"{k} {v:.4f}" for k, v in numbers.items()))
        await storage.close()


async def main() -> None:
    if "--harness" in sys.argv:
        await harness()
        return
    await small()
    print("\n## The golden corpus, the 64-dimension hash embedder")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    engine = create_async_engine(PG)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        with tempfile.TemporaryDirectory() as folder:
            local = SQLiteStorage(path=os.path.join(folder, "a.db"), embedder=HashEmbeddingProvider())
            here = await golden("SQLite", local)
            await local.close()
            server = PostgresStorage(
                url=PG,
                schema=schema,
                embedder=HashEmbeddingProvider(),
                engine_arguments={"connect_args": {"server_settings": {"enable_indexscan": "off"}}},
            )
            there = await golden("Postgres 16", server)
            await server.close()
            for rule in here:
                print(f"- {rule}: the same ordered top ten on both engines: {here[rule] == there[rule]}")
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
