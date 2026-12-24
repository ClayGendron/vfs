"""The golden set ranked by best chunk and by sums of a file's top chunks, over the lexical chunk ranking."""
import asyncio
import functools; print = functools.partial(print, flush=True)
from common import *
from tests.ranking.corpora import vfs_native
from tests.ranking.driver import FUSION_K, chunk_ranking, load_corpus
from tests.ranking.metrics import compare, evaluate
from vfs.storage.backends.database import DatabaseStorage

async def main():
    for f in HERE.glob("golden.sqlite*"): f.unlink()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/golden.sqlite")
    loaded = await load_corpus(storage, vfs_native())
    doc_of = loaded.corpus.doc_of
    laws = {"best": lambda s: s[0], "sum of 2": lambda s: sum(s[:2]), "sum of 3": lambda s: sum(s[:3]), "sum of 5": lambda s: sum(s[:5]), "sum of all": sum,
            "best + half the 2nd, quarter the 3rd...": lambda s: sum(x / 2**i for i, x in enumerate(s)), "mean of 3": lambda s: sum(s[:3]) / 3}
    runs = {name: {} for name in laws}
    for qid, query in loaded.corpus.queries.items():
        held = {}
        for chunk, score in await chunk_ranking(loaded, query, FUSION_K): held.setdefault(loaded.path_of[chunk], []).append(score)
        for name, law in laws.items():
            top = sorted(((round(law(s), 9), p) for p, s in held.items()), key=lambda x: (-x[0], x[1]))[:50]
            runs[name][qid] = {doc_of[p]: s for s, p in top}
    print("documents", len(loaded.corpus.docs), "chunks", len(loaded.path_of), "queries", len(runs["best"]))
    for name, run in runs.items(): print(f"{name:42}", {k: round(v, 4) for k, v in evaluate(loaded.corpus.qrels, run).items()})
    print(compare(loaded.corpus.qrels, {k.replace(" ", "_"): v for k, v in runs.items()}))
    await storage.close()
asyncio.run(main())
