"""Find the largest admitted one-hop request per shape and count its compiled binds against the engine caps."""

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.dialects.postgresql import asyncpg as pg_asyncpg

from tests.support.vids import TEST_MINT
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.database.dialects import PROFILES, membership_budget
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.grants import OwnerArm, Rights, cover_all

tables = build_vfs_tables()
CAPS = {"sqlite": 32_766, "postgresql": 32_767}
worst = {}
for name in ("sqlite", "postgresql"):
    profile = PROFILES[name]
    dialect = sqlite.dialect() if name == "sqlite" else pg_asyncpg.dialect()
    param_budget = 32_700
    mb = membership_budget(profile, param_budget)
    site = tm.Site(tables, profile, mb, mint=TEST_MINT)
    for grants in (0, 1, 9, 300, 3_000, 9_000):
        for method in ("outbound", "inbound", "neighborhood"):
            for seeds in (1, 64):
                for limit in (None, 10):
                    for with_not in (False, True):
                        if grants:
                            rights = Rights("list", cover_all(f"/g{i:05d}" for i in range(grants)), (OwnerArm("bob", ("/",)),))
                            view = Visibility(Resolution({rights.level: rights}), "list", tables, profile, mb, param_budget)
                        else:
                            view = None
                        roots = [tm.WalkNode(f"{i:026d}", f"/s{i}.md", "file", 0, True, None) for i in range(seeds)]

                        def req(n):
                            types = tuple(f"t{i}" for i in range(n))
                            nots = ("x",) * 0 if not with_not else tuple(f"n{i}" for i in range(n // 2))
                            return tm.GraphRequest(method, 1, types, nots, False, limit, frozenset({"path", "kind"}))

                        lo, hi = 0, 40_000
                        if not tm._can_use_recursive_cte(site, req(0), roots, view):
                            worst[(name, grants, method, seeds, limit, with_not)] = "refused at 0 types"
                            continue
                        while lo < hi:
                            mid = (lo + hi + 1) // 2
                            if tm._can_use_recursive_cte(site, req(mid), roots, view):
                                lo = mid
                            else:
                                hi = mid - 1
                        stmt = tm.cte_frontier_statement(site, req(lo), [r.entry_id for r in roots], view)
                        c = stmt.compile(dialect=dialect, compile_kwargs={"render_postcompile": True})
                        n = len(c.positiontup) if getattr(c, "positiontup", None) else len(c.params)
                        est = len(roots) + (view.row_predicate()[1] if view else 0)
                        worst[(name, grants, method, seeds, limit, with_not)] = (lo, n, CAPS[name] - n, mb)
for k, v in worst.items():
    flag = "  OVER" if isinstance(v, tuple) and v[2] < 0 else ""
    print(k, v, flag)
