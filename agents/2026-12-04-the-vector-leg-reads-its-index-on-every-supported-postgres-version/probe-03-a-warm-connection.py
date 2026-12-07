"""Probe: a warm connection at a window of 4,000, the inner read against the two-key statement, per plan-cache mode.

One store of 5,000 random one-chunk files and 600 of one body, analyzed. For each shape (the
inner read as built, and the two-key statement forced) and each mode (the driver's default
statement cache, the cache off, plan_cache_mode forced custom, forced generic), a fresh handle
answers nine queries at limit=400 before and after 80 searches at limit=10, compared with an
exact handle (index scans off); then the two shapes' answers are compared with each other. Run from
the repository root with VFS_TEST_POSTGRES_URL set: PYTHONPATH=. uv run python agents/<this directory>/probe-03-a-warm-connection.py
"""
import asyncio, json, random, sys
from functools import partial
from tests.support.server_schemas import server_storage, sibling
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database import distance as distance_module
URL = "VFS_TEST_POSTGRES_URL"
WORDS = [f"w{n:03d}" for n in range(600)]
MODES = {
    "default": {},
    "cache0": {"connect_args": {"statement_cache_size": 0}},
    "custom": {"connect_args": {"server_settings": {"plan_cache_mode": "force_custom_plan"}}},
    "generic": {"connect_args": {"server_settings": {"plan_cache_mode": "force_generic_plan"}}},
}
EXACT = {"connect_args": {"server_settings": {"enable_indexscan": "off"}, "statement_cache_size": 0}}
real = distance_module.nearest
def old_shape(statement, distance, chunk_id, window, *, approximate):
    return real(statement, distance, chunk_id, window, approximate=False)
async def paths(h, q, limit):
    r = await h.search(query=q, limit=limit)
    return [str(o.path) for o in r.observations]
async def main():
    rng = random.Random(3)
    async with server_storage(URL, embedder=HashEmbeddingProvider()) as storage:
        es = [Entry(path=Path(f"/d{n%100:02d}/f{n}.txt"), content=" ".join(rng.choices(WORDS, k=12))+"\n") for n in range(5000)]
        es += [Entry(path=Path(f"/dup/c{n}.txt"), content="w001 w002 w003 w004 w005\n") for n in range(600)]
        for b in chunked(es, 5000):
            assert (await storage.write(entries=list(b), parents=True)).success
        assert (await storage.rebuild()).success
        async with storage._host.engine.begin() as c:
            await c.exec_driver_sql("ANALYZE")
        exact = sibling(URL, storage, embedder=HashEmbeddingProvider(), engine_arguments=EXACT)
        qr = random.Random(5)
        queries = [" ".join(qr.choices(WORDS, k=3)) for _ in range(9)]
        warm = [" ".join(qr.choices(WORDS, k=3)) for _ in range(80)]
        truth = [await paths(exact, q, 400) for q in queries]
        seen = {}
        for shape in ("new", "old"):
            search_module.nearest = real if shape == "new" else old_shape
            for mode, args in MODES.items():
                h = sibling(URL, storage, embedder=HashEmbeddingProvider(), engine_arguments=args)
                cold = sum([await paths(h, q, 400) == t for q, t in zip(queries, truth)])
                for q in warm:
                    await paths(h, q, 10)
                answers = [await paths(h, q, 400) for q in queries]
                seen[(shape, mode)] = answers
                hot = sum(a == t for a, t in zip(answers, truth))
                await h.close()
                print(json.dumps({"shape": shape, "mode": mode, "cold_equal_exact": cold, "after_80_equal_exact": hot, "of": 9}), flush=True)
        search_module.nearest = real
        for mode in MODES:
            print(json.dumps({"mode": mode, "new_equals_old_after_80": sum(a == b for a, b in zip(seen[("new", mode)], seen[("old", mode)]))}), flush=True)
        await exact.close()
asyncio.run(main())
