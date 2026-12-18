"""Worst-case wire binds of the two-arm hop and the single induced statement, positional count, both engines."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import asyncpg as pg_asyncpg
from sqlalchemy.dialects.sqlite import aiosqlite as sq_aio

from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database import traverse as T
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE, membership_budget
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.grants import OwnerArm, Rights, cover
from tests.support.vids import TEST_MINT


def wire(stmt, dialect):
    c = stmt.compile(dialect=dialect, compile_kwargs={"render_postcompile": True})
    return len(c.positiontup) if c.positiontup is not None else len(c.params)


tables = build_vfs_tables()
cols = [tables.entry.c.entry_id, tables.entry.c.path, tables.entry.c.kind]
for profile, dialect, cap in ((SQLITE, sq_aio.dialect(), 32_766), (POSTGRESQL, pg_asyncpg.dialect(), 32_767)):
    mb = membership_budget(profile, cap)
    site = T.Site(tables, profile, mb, mint=TEST_MINT)
    views = {"whole": None}
    for nsub, nopen in ((1, 9), (64, 8), (100, 40), (1, 250)):
        arms = tuple(OwnerArm(f"g{s:02d}", tuple(f"/s{s:02d}/p{k}" for k in range(nopen))) for s in range(nsub))
        res = Resolution({"list": Rights("list", cover("/grant"), arms)})
        views[f"{nsub}x{nopen}"] = Visibility(res, "list", tables, profile, mb, cap)
    worst = 0
    for vname, view in views.items():
        extra = view.filter_binds(include_directories=True) if view else 0
        for ntypes in (0, 1, 7, max(0, mb // 2 - extra - 1), mb // 2 - extra, mb // 2):
            for split in (0, 1):
                types = tuple(f"t{i}" for i in range(ntypes))
                req = T.GraphRequest("neighborhood", 1, types if not split else types[: ntypes // 2],
                                     () if not split else types[ntypes // 2:], False, None, frozenset({"path", "kind"}))
                arms_n = T.arms_together(site, req, extra_binds=extra)
                chunk = T.frontier_budget(site, req, extra_binds=extra, arms=arms_n)
                dirs = req.directions if arms_n > 1 else ("outbound",)
                stmts, _ = T._hop_statements(site, req, dirs, [f"id{i}" for i in range(chunk)], cols, view)
                n = max(wire(s, dialect) for s in stmts)
                worst = max(worst, n)
                flag = "OVER" if n > cap else ""
                print(profile.name, vname, f"extra={extra}", f"types={ntypes}/{split}", f"arms={arms_n}", f"chunk={chunk}", f"wire={n}", flag)
    # induced single statement at the edge of the budget
    for ntypes in (0, 5):
        types = tuple(f"t{i}" for i in range(ntypes))
        for method in ("neighborhood", "outbound"):
            req = T.GraphRequest(method, 1, types, (), False, None, frozenset())
            room = mb - ntypes
            if method == "neighborhood":
                near = [f"n{i}" for i in range(room // 2)]
                far = near
            else:
                near = [f"n{i}" for i in range(room // 3)]
                far = near + [f"k{i}" for i in range(room - 2 * len(near))]
            assert ntypes + len(near) + len(far) <= mb
            e = tables.edges
            nr, fr = T._endpoints(site, req.directions[0])
            stmt = select(e.c.source_id).where(T.membership(nr, near, profile), T.membership(fr, far, profile), *T.type_filter(site, req))
            n = wire(stmt, dialect)
            print(profile.name, "induced", method, f"types={ntypes}", f"wire={n}", "OVER" if n > cap else "")
    print(profile.name, "membership_budget", mb, "worst hop wire", worst, "cap", cap)
