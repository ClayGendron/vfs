"""World, callers and raw readers, adapted from the earlier review's diff_judge (no recursive-statement spy)."""
from __future__ import annotations
import random
from sqlalchemy import select
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
POSTURED = []
SYSTEM = Authority.system()
TYPES = ("refs", "imports", "cites")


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


