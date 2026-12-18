import asyncio, sys, hashlib
import vfs.storage.backends.database.search as sm
from vfs import Authority, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
eng, where, who, q = sys.argv[1:5]
orig = sm._fuse
def spy(ranker, hits, vhits):
    def summ(h):
        items = sorted((str(k), round(float(getattr(v, "score", v) if not isinstance(v, tuple) else v[0]), 6)) for k, v in h.items())
        return len(items), hashlib.sha256(repr(items).encode()).hexdigest()[:8], sorted(items, key=lambda x: -x[1])[:3]
    print("lexical/overlay hits", summ(hits)); print("vector hits", summ(vhits))
    r = orig(ranker, hits, vhits); print("fused", sorted(((str(k), round(v,6)) for k, v in r.entries.items()), key=lambda x: -x[1])[:3]); return r
sm._fuse = spy
async def main():
    s = SQLiteStorage(path=where, embedder=HashEmbeddingProvider(dimension=64), posture="none") if eng == "sqlite" else PostgresStorage(url=where, embedder=HashEmbeddingProvider(dimension=64), posture="none")
    out = await s.search(query=q, limit=10, authority=Authority.of(Principal(who)))
    print([str(e)[:80] for e in out.errors]); print([(str(h.path).rsplit("/",1)[-1], h.score) for h in out.rows][:3])
    await s.close()
asyncio.run(main())
