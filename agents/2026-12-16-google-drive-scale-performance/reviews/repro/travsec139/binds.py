"""Compare _can_use_recursive_cte's bind estimate with the compiled statement's real bind count."""

from __future__ import annotations

import itertools

from sqlalchemy.dialects import postgresql, sqlite

from tests.support.vids import TEST_MINT
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.database.dialects import PROFILES, membership_budget
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.backends.database.rights_materialization import MaterializedSpans
from vfs.storage.grants import OwnerArm, Rights, cover, cover_all, union

tables = build_vfs_tables()
MAT = MaterializedSpans("bob", 1, 0, (("list", 1), ("read", 2), ("add", 0), ("contribute", 0), ("read_write", 0)))


def rights_variants():
    files = [f"/d{i}/f.md" for i in range(40)]
    yield "points40", Rights("list", cover_all(files))
    yield "subtrees", Rights("list", union(cover("/a"), cover("/b")))
    for k in (1, 3, 8, 9):
        arms = tuple(OwnerArm(f"o{j}", tuple(f"/o{j}/p{i}" for i in range(k))) for j in range(3))
        yield f"arms3x{k}", Rights("list", union(cover("/a"), cover_all(files)), arms)
    yield "holes", Rights("list", union(cover("/a"), cover_all(files)), holes=union(cover("/a/h"), cover("/z")))
    yield "sealed", Rights("list", union(cover("/a"), cover_all(files)), sealed=union(cover("/tmp"), cover("/x/y")))
    arms = tuple(OwnerArm(f"o{j}", tuple(f"/o{j}/p{i}" for i in range(8))) for j in range(3))
    yield "sealed_arms", Rights("list", union(cover("/a"), cover_all(files)), arms, sealed=cover("/tmp"))
    yield "sealed_points", Rights("list", cover_all(files), sealed=cover_all([f"/tmp/s{i}" for i in range(9)]))


def estimate(site, req, roots, view):
    if view is None or view.rights.whole:
        view_binds = 0
    elif view.materialized is not None:
        view_binds = 18 + 25 * len(view.rights.owner_road_pieces())
    else:
        _, view_binds = tm._cte_view_filter(site, view)
    type_binds = (len(req.edge_types) or 1) + len(req.edge_types_not)
    if site.profile.name == "postgresql":
        type_copies = 7 if req.method == "meet" else (5 if len(req.directions) == 2 else 3)
    else:
        type_copies = 4 if req.method == "meet" else 3
    seed_binds = 3 * len(roots) if req.method == "meet" and len(roots) == 2 else len(roots)
    view_copies = 2 if req.method == "meet" else 1
    return seed_binds + view_copies * view_binds + type_copies * type_binds + tm._CTE_FIXED_BINDS


worst = {}
rows = 0
for name, dialect in (("sqlite", sqlite.dialect()), ("postgresql", postgresql.dialect())):
    profile = PROFILES[name]
    cap = 32_700
    mb = membership_budget(profile, cap)
    site = Site = tm.Site(tables, profile, mb, mint=TEST_MINT)
    print(name, "membership_budget", mb)
    for (rname, rights), mat, road in itertools.product(list(rights_variants()), (None, MAT), (True, False)):
        res = Resolution({rights.level: rights})
        if mat is not None:
            res = res.with_materialization(1, mat)
        view = Visibility(res, "list", tables, profile, mb, cap, road=road)
        for method, nroots, ntypes, nnot in itertools.product(
            ("outbound", "neighborhood", "meet"), (1, 2, 3, 8), (0, 1, 5), (0, 2)
        ):
            if method == "meet" and nroots < 2:
                continue
            req = tm.GraphRequest(
                method,
                3,
                tuple(f"t{i}" for i in range(ntypes)),
                tuple(f"n{i}" for i in range(nnot)),
                False,
                100,
                frozenset({"path", "kind"}),
            )
            roots = [tm.WalkNode(f"{i:026d}", f"/s{i}.md", "file", 0, True, None) for i in range(nroots)]
            est = estimate(site, req, roots, view)
            stmt, params = tm._cached_cte_exec(site, req, [r.entry_id for r in roots], view, 2048)
            bound = stmt.params(**params) if params is not None else stmt
            actual = len(bound.compile(dialect=dialect, compile_kwargs={"render_postcompile": True}).params)
            rows += 1
            key = (name, rname, mat is not None, road, method)
            d = actual - est
            if key not in worst or d > worst[key][0]:
                worst[key] = (d, actual, est, nroots, ntypes, nnot)
print("configs", rows)
under = {k: v for k, v in worst.items() if v[0] > 0}
print("underestimates:", len(under))
for k, v in sorted(under.items(), key=lambda kv: -kv[1][0])[:40]:
    print(k, "actual-est=%d actual=%d est=%d roots=%d types=%d not=%d" % v)
print("closest non-under (max diff):", max(v[0] for v in worst.values()))
