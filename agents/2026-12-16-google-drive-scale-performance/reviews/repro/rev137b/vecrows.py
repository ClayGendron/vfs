import asyncio, sys
import vfs.storage.backends.database.search as sm
from vfs import Authority, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
eng, where, who, q = sys.argv[1:5]
orig = sm._nearest
calls = []
def spy(rows, depth):
    out = orig(rows, depth)
    calls.append((len(rows), depth, [(m["chunk_id"], m["path"].rsplit("/",1)[-1], round(float(m["distance"]),7)) for m in out]))
    return out
sm._nearest = spy
async def main():
    s = SQLiteStorage(path=where, embedder=HashEmbeddingProvider(dimension=64), posture="none") if eng == "sqlite" else PostgresStorage(url=where, embedder=HashEmbeddingProvider(dimension=64), posture="none")
    out = await s.search(query=q, limit=10, authority=Authority.of(Principal(who)))
    for n, d, top in calls:
        print("input", n, "depth", d, "out", len(top)); print(top)
    await s.close()
asyncio.run(main())
