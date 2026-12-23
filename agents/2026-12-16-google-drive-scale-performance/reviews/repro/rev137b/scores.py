import asyncio, sys
from vfs import Authority, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
eng, where, who, q = sys.argv[1:5]
async def main():
    emb = None if "lex" in sys.argv[5:] else HashEmbeddingProvider(dimension=64)
    s = SQLiteStorage(path=where, embedder=emb, posture="none") if eng == "sqlite" else PostgresStorage(url=where, embedder=emb, posture="none")
    out = await s.search(query=q, limit=10, authority=Authority.of(Principal(who)))
    for h in out.rows: print(str(h.path).rsplit('/',1)[-1], repr(h.score))
    await s.close()
asyncio.run(main())
