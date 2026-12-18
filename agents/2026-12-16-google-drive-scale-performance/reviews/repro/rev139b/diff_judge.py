"""Differential check of the one-hop statement against the walk and an independent judge.

Usage: diff_judge.py <engine: sqlite|pg> <seed> <calls-per-caller>
"""

from __future__ import annotations

import asyncio
import os
import random
import sys
from collections import Counter

from sqlalchemy import select, text

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
TYPES = ("refs", "imports", "cites")
CTE_USED = Counter()
_orig_cte = tm._cte_frontier_walk


async def _spy(*a, **k):
    CTE_USED["cte"] += 1
    return await _orig_cte(*a, **k)


tm._cte_frontier_walk = _spy


def world(rng: random.Random):
    files, dirs = [], set()
    for d in range(4):
        for s in range(3):
            dirs.add(f"/d{d}")
            dirs.add(f"/d{d}/s{s}")
            for f in range(5):
                files.append(f"/d{d}/s{s}/f{f}.md")
    for f in range(4):
        files.append(f"/tmp/u9/sess1/t{f}.md")
        files.append(f"/tmp/other/x/t{f}.md")
    dirs |= {"/tmp", "/tmp/u9", "/tmp/u9/sess1", "/tmp/other", "/tmp/other/x"}
    pads = [f"/pad/p{i:03d}.md" for i in range(260)]
    nodes = files + sorted(dirs - {"/tmp"})
    edges = set()
    for _ in range(260):
        a, b = rng.choice(nodes), rng.choice(nodes)
        if rng.random() < 0.05:
            b = a
        for t in rng.sample(TYPES, rng.choice((1, 1, 2, 3))):
            edges.add((a, b, t))
        if rng.random() < 0.2:
            edges.add((b, a, rng.choice(TYPES)))
    hub = files[0]
    for b in rng.sample(nodes, 40):
        edges.add((hub, b, "refs"))
        edges.add((b, hub, "imports"))
    return files, sorted(dirs), pads, sorted(edges)


async def build(storage, rng):
    files, dirs, pads, edges = world(rng)
    ok = await storage.write(entries=[Entry(path=Path(p), content=p) for p in files + pads], parents=True, authority=SYSTEM)
    assert ok.success, ok.errors
    r = await storage.mkedge(edges=[Edge(source=Path(a), target=Path(b), edge_type=t, weight=rng.random(), distance=rng.random()) for a, b, t in edges], authority=SYSTEM)
    assert r.success, r.errors
    # trash some neighbours after the edges exist
    trashed = rng.sample(files[1:], 6)
    for p in trashed:
        assert (await storage.delete(path=Path(p), authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    global POSTURED
    POSTURED = []
    for d in rng.sample([x for x in dirs if not x.startswith("/tmp")], 4):
        POSTURED.append(d)
        assert (await storage.set_posture(path=Path(d), posture=rng.choice(("list", "read")), authority=SYSTEM)).success
    live_files = [f for f in files if f not in trashed]
    world_targets = [p for p in live_files + dirs if not p.startswith("/tmp")]

    async def g(principal, n_world, n_pad):
        for p in rng.sample(world_targets, n_world):
            assert (await storage.grant(path=Path(p), principal=principal, level=rng.choice(("list", "read")), authority=SYSTEM)).success
        for p in pads[:n_pad]:
            assert (await storage.grant(path=Path(p), principal=principal, level="read", authority=SYSTEM)).success

    assert (await storage.grant(path=Path("/"), principal="boss", level="read", authority=SYSTEM)).success
    await g("u1", 1, 0)
    await g("u8", 8, 0)
    await g("u9", 9, 0)
    await g("u250", 10, 240)
    await g("group:grp", 6, 0)
    await g("carol", 4, 0)
    assert (await storage.add_member(group="group:grp", member="carol", authority=SYSTEM)).success
    # u9 owns some rows: grant read_write on a dir and write there as u9
    owned_dir = "/d3/s2"
    assert (await storage.grant(path=Path(owned_dir), principal="u9", level="read_write", authority=SYSTEM)).success
    u9 = Authority.of(Principal("u9"))
    w = await storage.write(entries=[Entry(path=Path(f"{owned_dir}/own{i}.md"), content="o") for i in range(3)], authority=u9)
    assert w.success, w.errors
    assert (await storage.revoke(path=Path(owned_dir), principal="u9", authority=SYSTEM)).success
    extra_edges = [Edge(source=Path(f"{owned_dir}/own{i}.md"), target=Path(rng.choice(live_files)), edge_type="refs") for i in range(3)]
    extra_edges += [Edge(source=Path(rng.choice(live_files)), target=Path(f"{owned_dir}/own{i}.md"), edge_type="cites") for i in range(3)]
    assert (await storage.mkedge(edges=extra_edges, authority=SYSTEM)).success
    allp = live_files + dirs + [f"{owned_dir}/own{i}.md" for i in range(3)]
    return allp, dirs, trashed


def callers():
    P = Principal
    return {
        "system": SYSTEM,
        "anon": Authority.anonymous(),
        "boss": Authority.of(P("boss")),
        "u1": Authority.of(P("u1")),
        "u8": Authority.of(P("u8")),
        "u9": Authority.of(P("u9")),
        "u250": Authority.of(P("u250")),
        "carol": Authority.of(P("carol")),
        "acting": Authority.on_behalf_of({P("u8"), P("carol")}, actor=P("agent")),
        "u9sess": Authority.of(P("u9")).in_session("/tmp/u9/sess1"),
    }


async def raw_edges(storage):
    t = storage._host.tables
    a, b, x = t.entry.alias("a"), t.entry.alias("b"), t.edges
    stmt = select(a.c.path, b.c.path, x.c.edge_type, x.c.weight, x.c.distance).select_from(
        x.join(a, a.c.entry_id == x.c.source_id).join(b, b.c.entry_id == x.c.target_id)
    ).where(a.c.deleted_at.is_(None), b.c.deleted_at.is_(None))
    async with storage._host.session_factory() as s:
        rows = (await s.execute(stmt)).all()
    return [tuple(r) for r in rows]


async def live_entries(storage):
    e = storage._host.tables.entry
    async with storage._host.session_factory() as s:
        return (await s.execute(select(e.c.path, e.c.kind).where(e.c.deleted_at.is_(None), ~e.c.path.like("/.vfs%")))).all()


def dump(res):
    nodes = [n.model_dump(mode="json") for n in res.nodes]
    edges = [e.model_dump(mode="json") for e in res.edges]
    errs = [e.model_dump(mode="json") for e in res.errors]
    return nodes, edges, errs, res.success


async def run(engine: str, seed: int, ncalls: int):
    rng = random.Random(seed)
    if engine == "sqlite":
        storage = InMemoryStorage()
    else:
        storage = PostgresStorage(url=os.environ["PGURL"], schema=f"rv139b_s{seed}")
    try:
        allp, dirs, trashed = await build(storage, rng)
        edges = await raw_edges(storage)
        ents = await live_entries(storage)
        allp = [r[0] for r in ents]
        kind_sql = {r[0]: r[1] for r in ents}
        sel_edges = [e for e in edges if e[2] != "fs"]
        diffs = 0
        jdiffs = 0
        calls = 0
        for cname, auth in callers().items():
            # judge facts per caller
            name_ok, read_ok = {}, {}
            for p in allp + trashed:
                st = await storage.stat(path=Path(p), authority=auth)
                name_ok[p] = bool(st.success) and p not in trashed
                if kind_sql.get(p) == "file":
                    h = await storage.read(path=Path(p), authority=auth)
                else:
                    h = await storage.holds(path=Path(p), level="read", authority=auth)
                read_ok[p] = bool(h.success) and p not in trashed
            live = set(allp)
            kind = kind_sql

            def road(d):
                return any(q.startswith(d + "/") and name_ok[q] for q in allp)

            for _ in range(ncalls):
                method = rng.choice(("outbound", "inbound", "neighborhood"))
                nroots = rng.choice((1, 1, 2, 3, 50, 64, 65))
                pool = [q for q in allp if not q.startswith("/pad/")] + allp[:0] + ["/pad/p001.md", "/pad/p250.md"] + trashed + ["/nope.md"]
                if cname == "anon":
                    pool = [q for q in pool if any(q == d or q.startswith(d + "/") for d in POSTURED)] or pool
                seeds = rng.sample(pool, min(nroots, len(pool)))
                if rng.random() < 0.3 and sel_edges:
                    a, b, *_ = rng.choice(sel_edges)
                    seeds = list(dict.fromkeys([a, b] + seeds[: max(0, nroots - 2)]))
                et = tuple(rng.sample(TYPES, rng.choice((1, 2)))) if rng.random() < 0.25 else ()
                en = tuple(rng.sample(TYPES, 1)) if rng.random() < 0.2 else ()
                # judge
                sel = lambda t: t != "fs" and (not et or t in et) and t not in en  # noqa: E731
                roots = {}
                for p in dict.fromkeys(seeds):
                    if p in live and name_ok[p]:
                        roots[p] = (0, read_ok[p])
                    elif p in live and kind[p] == "directory" and cname != "anon" and road(p):
                        roots[p] = (0, False)
                dirs_ = {"outbound": (0,), "inbound": (1,), "neighborhood": (0, 1)}[method]
                reached = dict(roots)
                for a, b, t, *_ in edges:
                    if not sel(t):
                        continue
                    for d in dirs_:
                        near, far = (a, b) if d == 0 else (b, a)
                        if near in roots and far not in reached:
                            if name_ok.get(far):
                                reached[far] = (1, read_ok[far])
                            elif kind.get(far) == "directory" and cname != "anon" and road(far):
                                reached[far] = (1, False)
                order = sorted(reached, key=lambda p: (reached[p][0], p))
                cnt = len(order)
                limit = rng.choice((None, 1, 2, cnt, max(1, cnt - 1), cnt + 1, 128))
                if limit == 0:
                    limit = 1
                shown = order[:limit] if limit is not None else order
                jedges = sorted({(a, t, b) for a, b, t, *_ in edges if sel(t) and a in shown and b in shown})
                kw = dict(method=method, paths=[Path(p) for p in seeds], depth=1, limit=limit, edge_types=et, edge_types_not=en, authority=auth)
                before = CTE_USED["cte"]
                r1 = await storage.traverse(**kw)
                used = CTE_USED["cte"] > before
                orig = tm._can_use_recursive_cte
                tm._can_use_recursive_cte = lambda *a: False
                try:
                    r2 = await storage.traverse(**kw)
                finally:
                    tm._can_use_recursive_cte = orig
                calls += 1
                d1, d2 = dump(r1), dump(r2)
                if d1 != d2:
                    diffs += 1
                    print("WALK-DIFF", engine, cname, used, kw["method"], seeds[:5], len(seeds), limit, et, en)
                    for a_, b_ in zip(d1, d2):
                        if a_ != b_:
                            print("   cte :", str(a_)[:600])
                            print("   walk:", str(b_)[:600])
                    continue
                if not r1.success:
                    if roots:
                        print("FAIL", cname, r1.errors)
                    continue
                got = [(str(n.path), n.depth, n.depth is not None and n.size_bytes is not None or (n.kind == "directory" and "owner_id" in (n.populated or ()))) for n in r1.nodes]
                exp_nodes = [(p, reached[p][0]) for p in shown]
                got_nodes = [(p, d) for p, d, _ in got]
                got_edges = sorted((str(e.source), e.type, str(e.target)) for e in r1.edges)
                bare_got = {str(n.path): (n.populated == frozenset({"path", "kind", "depth"}) or set(n.populated) == {"path", "kind", "depth"}) for n in r1.nodes}
                bare_exp = {p: not reached[p][1] for p in shown}
                nf = [e.data.get("nodes_found") for e in r1.errors if e.data and "nodes_found" in e.data]
                exp_nf = [cnt] if limit is not None and cnt > limit else []
                if got_nodes != exp_nodes or got_edges != jedges or nf != exp_nf or bare_got != bare_exp:
                    jdiffs += 1
                    print("JUDGE-DIFF", engine, cname, used, method, len(seeds), limit, et, en)
                    if got_nodes != exp_nodes:
                        print("   nodes got-exp", set(got_nodes) - set(exp_nodes), "| exp-got", set(exp_nodes) - set(got_nodes))
                    if got_edges != jedges:
                        print("   edges got-exp", set(got_edges) - set(jedges), "| exp-got", set(jedges) - set(got_edges))
                    if nf != exp_nf:
                        print("   nodes_found", nf, exp_nf)
                    if bare_got != bare_exp:
                        print("   bare", {k: (bare_got.get(k), bare_exp.get(k)) for k in set(bare_got) | set(bare_exp) if bare_got.get(k) != bare_exp.get(k)})
        print(f"engine={engine} seed={seed} calls={calls} cte_used={CTE_USED['cte']} walk_diffs={diffs} judge_diffs={jdiffs}")
    finally:
        await storage.close()


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3])))
