"""Two mounts, each half the golden corpus: does lifting the cap move the merged order, and what does the merge read?"""
import asyncio
import functools; print = functools.partial(print, flush=True)
from common import *
from tests.ranking.corpora import vfs_native
from tests.ranking.driver import load_corpus
from tests.ranking.merge import halves
from tests.ranking.metrics import evaluate
from tests.support.base_doubles import NO_TOOLS
from vfs import rerank as rr
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import DatabaseStorage

async def main():
    corpus = vfs_native()
    parts = halves(corpus)
    for name, embedder in (("lexical", None), ("hybrid", HashEmbeddingProvider(64))):
        fs, stores, doc_of = AsyncVirtualFileSystem(), [], {}
        for mount, half in zip(("/a", "/b"), parts):
            for f in HERE.glob(f"merge{mount[1:]}.sqlite*"): f.unlink()
            s = DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/merge{mount[1:]}.sqlite", embedder=embedder)
            await load_corpus(s, half); stores.append(s)
            await fs.add_mount(s, mount)
            doc_of |= {mount + p: d for p, d in half.doc_of.items()}
        got, tokens = {}, {}
        real = rr._bm25
        for label, cap in (("cap 3", 3), ("no cap", NO_CAP)):
            count = [0, 0]
            def spy(text, weights, avg):
                count[0] += 1; count[1] += len(text); return real(text, weights, avg)
            rr._bm25 = spy
            sm.TOP_CHUNKS = cap
            for s in stores: s.ranker = Ranker(aggregate=MaxP(cap))
            got[label] = {q: await fs.search(t, limit=10, globs_not=NO_TOOLS) for q, t in corpus.queries.items()}
            unordered = sum(any(p.score < n.score for p, n in zip(r.regions, r.regions[1:])) for a in got[label].values() for r in a.rows)
            rows = sum(len(a.rows) for a in got[label].values())
            run = {q: {doc_of[str(r.path)]: 1 / (i + 1) for i, r in enumerate(a.rows)} for q, a in got[label].items()}
            print(name, label, f"regions rescored a call {count[0] / len(run):.0f}, characters tokenized a call {count[1] / len(run):.0f}; hits whose regions are not best first {unordered}/{rows}; nDCG@10 {evaluate(corpus.qrels, run)['ndcg@10']:.4f}")
        rr._bm25 = real
        a, b = got.values()
        print(name, "merged order same", sum([r.path for r in a[q].rows] == [r.path for r in b[q].rows] for q in a), "scores same", sum([r.score for r in a[q].rows] == [r.score for r in b[q].rows] for q in a), "of", len(a))
        for s in stores: await s.close()
asyncio.run(main())
