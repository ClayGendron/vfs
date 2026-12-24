"""What each candidate bound keeps of the uncapped answers: the regions, their bytes, and the files the MCP reply still names."""
import asyncio
import functools; print = functools.partial(print, flush=True)
from common import *
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import DatabaseStorage

def total(answer, most, size=lambda r: 1):
    """Every file keeps its best region; the room left goes to the best-scored regions of the whole answer."""
    left = most - sum(size(row.regions[0]) for row in answer.rows)
    rest = sorted(((-r.score, i, j, r) for i, row in enumerate(answer.rows) for j, r in enumerate(row.regions) if j), key=lambda x: x[:3])
    keep = {(i, 0) for i in range(len(answer.rows))}
    for _, i, j, r in rest:
        if left < size(r): break
        left -= size(r); keep.add((i, j))
    rows = [row.model_copy(update={"regions": tuple(r for j, r in enumerate(row.regions) if (i, j) in keep)}) for i, row in enumerate(answer.rows)]
    return answer.model_copy(update={"rows": rows})

class Nothing:
    sql = []; wanted = fetched = fetched_bytes = 0
    def chunk_reads(self): return 0

async def run(name, embedder):
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/repo.sqlite", embedder=embedder)
    with arm(storage, 5):
        held, sm.TOP_CHUNKS = sm.TOP_CHUNKS, 3
        found = [max(len(r.regions) for r in (await storage.search(query=q)).rows) for q in COMMON]
        print(name, "MaxP(5) with the constant at 3, the most regions a file:", max(found))
        sm.TOP_CHUNKS = held
    with arm(storage, NO_CAP):
        answers = [await storage.search(query=q, limit=10) for q in queries().values()]
    text = lambda r: len((r.content or "").encode())
    drawn = lambda r: len(r.preview or "") + 120
    bounds = {"no bound": lambda a: a}
    for n in (30, 50, 64, 100, 128): bounds[f"{n} regions an answer"] = functools.partial(total, most=n)
    for n in (64, 128, 256): bounds[f"{n} KiB of region text an answer"] = functools.partial(total, most=n * 1024, size=text)
    for n in (24, 28): bounds[f"{n},000 characters drawn an answer"] = functools.partial(total, most=n * 1000, size=drawn)
    for n in (3, 5, 10, 20): bounds[f"(for comparison) {n} a file"] = lambda a, n=n: a.model_copy(update={"rows": [r.model_copy(update={"regions": r.regions[:n]}) for r in a.rows]})
    whole = [[len(r.regions) for r in a.rows] for a in answers]
    for label, bound in bounds.items():
        m = [measured(bound(a), Nothing()) for a in answers]
        kept = sum(k == w for x, ws in zip(m, whole) for k, w in zip(x["per_file"], ws))
        print(f"{name:8}{label:38} regions median {pct([x['regions'] for x in m], .5):4} max {max(x['regions'] for x in m):4} | text KiB median {pct([x['content_bytes'] for x in m], .5) // 1024:4} max {max(x['content_bytes'] for x in m) // 1024:4} | answers cut by the bound {sum(x['regions'] < sum(w) for x, w in zip(m, whole)):3} | files with every region {kept:4}/{sum(map(len, whole))} | replies cut {sum(x['mcp_rows'] < x['files'] for x in m):3} files lost {sum(x['files'] - x['mcp_rows'] for x in m):3} | reply regions {sum(len(r) for r in ([] if 0 else [x['per_file'][:x['mcp_rows']] for x in m]) for r in [r] for _ in r) if 0 else sum(sum(x['per_file'][:x['mcp_rows']]) for x in m)}")
    await storage.close()

async def main():
    await run("lexical", None)
    await run("hybrid", HashEmbeddingProvider(64))
asyncio.run(main())
