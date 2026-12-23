import asyncio, cProfile, pstats, sys
from vfs import Authority, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
eng, where, who = sys.argv[1], sys.argv[2], sys.argv[3]
emb = None if "lex" in sys.argv[4:] else HashEmbeddingProvider(dimension=64)
async def main():
    s = SQLiteStorage(path=where, embedder=emb, posture="none") if eng == "sqlite" else PostgresStorage(url=where, embedder=emb, posture="none")
    a = Authority.of(Principal(who))
    await s.search(query="zephyr quartz beacon", limit=10, authority=a)
    pr = cProfile.Profile(); pr.enable()
    await s.search(query="zephyr quartz beacon", limit=10, authority=a)
    pr.disable()
    pstats.Stats(pr).sort_stats("cumulative").print_stats(28)
    await s.close()
asyncio.run(main())
