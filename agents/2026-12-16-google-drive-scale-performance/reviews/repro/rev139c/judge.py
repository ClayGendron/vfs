"""Own judge for traverse at the head: BFS from raw SQL edges and public stat, edge completeness, diff vs base.

Usage: judge.py <sqlite|pg> <seed> <calls-per-caller>
Each call runs with a membership budget drawn from (real, 3, 5, 9, 40) so frontier chunks, the
two-arm share and the induced fallback are all reached; head and base see the same budget.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))
import world as W  # noqa: E402

from vfs.paths import Path  # noqa: E402
from vfs.storage.backends.database import backend  # noqa: E402
from vfs.storage.backends.memory import InMemoryStorage  # noqa: E402
from vfs.storage.backends.postgres import PostgresStorage  # noqa: E402

spec = importlib.util.spec_from_file_location("traverse_base", os.path.join(os.path.dirname(__file__), "traverse_base.py"))
BASE_MOD = importlib.util.module_from_spec(spec)
sys.modules["traverse_base"] = BASE_MOD
spec.loader.exec_module(BASE_MOD)
HEAD = backend.traverse_rows
BASE = BASE_MOD.traverse_rows
BUDGET = [None]


def with_budget(impl):
    async def run(session, site, request, seeds, view):
        if BUDGET[0] is not None:
            site = site._replace(membership_budget=BUDGET[0])
        return await impl(session, site, request, seeds, view)

    return run


def dump(res):
    return (
        [n.model_dump(mode="json") for n in res.nodes],
        [e.model_dump(mode="json") for e in res.edges],
        [e.model_dump(mode="json") for e in res.errors],
        res.success,
    )


def bfs(roots, edges, dirs_, admitted, depth, limit):
    reached = dict(roots)  # path -> depth
    frontier = list(roots)
    level = 0
    more = False
    while frontier and (depth is None or level < depth):
        fset = set(frontier)
        new = []
        for a, b, t in edges:
            for d in dirs_:
                near, far = (a, b) if d == 0 else (b, a)
                if near in fset and far not in reached and far in admitted:
                    reached[far] = level + 1
                    new.append(far)
        frontier = new
        level += 1
        if limit is not None and len(reached) >= limit:
            more = bool(new) and (depth is None or level < depth)
            break
    return reached, more


async def run(engine: str, seed: int, ncalls: int) -> None:
    rng = random.Random(seed)
    storage = InMemoryStorage() if engine == "sqlite" else PostgresStorage(url=os.environ["PGURL"], schema=f"rv139c_j{seed}")
    stats = Counter()
    try:
        _allp, _dirs, trashed = await W.build(storage, rng)
        ents = await W.live_entries(storage)
        allp = [r[0] for r in ents]
        kind = {r[0]: r[1] for r in ents}
        raw = [e for e in await W.raw_edges(storage) if e[2] != "fs"]
        for cname, auth in W.callers().items():
            name_ok, read_ok = {}, {}
            for p in allp:
                st = await storage.stat(path=Path(p), authority=auth)
                name_ok[p] = bool(st.success)
                if kind[p] == "file":
                    h = await storage.read(path=Path(p), authority=auth)
                else:
                    h = await storage.holds(path=Path(p), level="read", authority=auth)
                read_ok[p] = bool(h.success)

            def road(d):
                return any(q.startswith(d + "/") and name_ok[q] for q in allp)

            admitted = {p for p in allp if name_ok[p] or (kind[p] == "directory" and cname != "anon" and road(p))}
            for _ in range(ncalls):
                method = rng.choice(("outbound", "inbound", "neighborhood", "neighborhood", "meet", "meet"))
                minimal = method == "meet" and rng.random() < 0.5
                nroots = rng.choice((1, 1, 1, 2, 2, 3, 5, 50, 300))
                pool = allp + trashed + ["/nope.md"]
                seeds = rng.sample(pool, min(nroots, len(pool)))
                if rng.random() < 0.4 and raw:
                    a, b, _t, *_ = rng.choice(raw)
                    seeds = list(dict.fromkeys([a, b] + seeds[: max(0, nroots - 2)]))
                et = tuple(rng.sample(W.TYPES, rng.choice((1, 2)))) if rng.random() < 0.25 else ()
                en = tuple(rng.sample(W.TYPES, 1)) if rng.random() < 0.2 else ()
                depth = rng.choice((1, 2, 3, 4, None))
                limit = rng.choice((None, 1, 2, 10, 128))
                BUDGET[0] = rng.choice((None, None, 3, 5, 9, 40))
                kw = dict(method=method, paths=[Path(p) for p in seeds], depth=depth, limit=limit,
                          edge_types=et, edge_types_not=en, minimal=minimal, authority=auth)
                backend.traverse_rows = with_budget(HEAD)
                try:
                    head = await storage.traverse(**kw)
                    backend.traverse_rows = with_budget(BASE)
                    base = await storage.traverse(**kw)
                finally:
                    backend.traverse_rows = HEAD
                stats["calls"] += 1
                stats[method] += 1
                if dump(head) != dump(base):
                    stats["base_diff"] += 1
                    print("BASE-DIFF", engine, cname, method, minimal, depth, limit, BUDGET[0], len(seeds), et, en, flush=True)
                    for x, y in zip(dump(head), dump(base)):
                        if x != y:
                            print("   head:", str(x)[:400]); print("   base:", str(y)[:400])
                if not head.success:
                    stats["unsuccessful"] += 1
                    continue
                sel = lambda t: (not et or t in et) and t not in en  # noqa: E731
                sel_edges = [(a, b, t) for a, b, t, *_ in raw if sel(t)]
                shown = [str(n.path) for n in head.nodes]
                sset = set(shown)
                got_edges = sorted((str(e.source), e.type, str(e.target)) for e in head.edges)
                exp_edges = sorted({(a, t, b) for a, b, t in sel_edges if a in sset and b in sset})
                bad = []
                if got_edges != exp_edges:
                    bad.append(("edges", set(got_edges) ^ set(exp_edges)))
                if not sset <= admitted:
                    bad.append(("leak", sset - admitted))
                for n in head.nodes:
                    bare = set(n.populated or ()) == {"path", "kind", "depth"}
                    if bare == read_ok[str(n.path)] and kind[str(n.path)] == "file":
                        bad.append(("bare", str(n.path), bare))
                roots = {}
                for p in dict.fromkeys(seeds):
                    if p in admitted:
                        roots[p] = 0
                if method != "meet":
                    dirs_ = {"outbound": (0,), "inbound": (1,), "neighborhood": (0, 1)}[method]
                    reached, more = bfs(roots, sel_edges, dirs_, admitted, depth, limit)
                    order = sorted(reached, key=lambda p: (reached[p], p))
                    exp_shown = order[:limit] if limit is not None else order
                    got_nodes = [(str(n.path), n.depth) for n in head.nodes]
                    if got_nodes != [(p, reached[p]) for p in exp_shown]:
                        bad.append(("nodes", set(got_nodes) ^ {(p, reached[p]) for p in exp_shown}))
                    nf = [e.data.get("nodes_found") for e in head.errors if e.data and "nodes_found" in e.data]
                    cut = limit is not None and len(order) > limit
                    exp_nf = [len(order)] if (cut or more) else []
                    if nf != exp_nf:
                        bad.append(("nodes_found", nf, exp_nf))
                else:
                    if limit is None and roots and not set(roots) <= sset:
                        bad.append(("meet-roots", len(set(roots) - sset), len(sset), [e.detail for e in head.errors]))
                if bad:
                    stats["judge_diff"] += 1
                    print("JUDGE", engine, cname, method, minimal, depth, limit, BUDGET[0], len(seeds), et, en, bad, flush=True)
        print(f"engine={engine} seed={seed} {dict(stats)}", flush=True)
    finally:
        await storage.close()


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3])))
