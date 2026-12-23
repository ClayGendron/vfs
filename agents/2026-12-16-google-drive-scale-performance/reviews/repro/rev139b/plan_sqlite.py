"""EXPLAIN QUERY PLAN of the one-hop statement and of the walk's hop on SQLite, whole and for a caller of 250 grants."""

import asyncio
import sys

from sqlalchemy import event, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.expression import ClauseElement, Executable

from vfs.authority import Authority, Principal
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.database.rights import Visibility
from vfs.storage.backends.sqlite import SQLiteStorage


class _Explain(Executable, ClauseElement):
    inherit_cache = False

    def __init__(self, element):
        self.element = element


@compiles(_Explain, "sqlite")
def _c(element, compiler, **kw):
    return "EXPLAIN QUERY PLAN " + str(compiler.process(element.element, **kw))


async def main(path):
    st = SQLiteStorage(path=path)
    try:
        await st.first_touch()
        async with st._host.session_factory() as session:
            res = await st._resolution(session, Authority.of(Principal("g250")))
            view = Visibility(res, "list", st._host.tables, st._host.profile, st._host.membership_budget, st._host.parameter_budget, owner="g250")
            site = tm.Site(st._host.tables, st._host.profile, st._host.membership_budget, st._host.mint)
            e = st._host.tables.entry; from sqlalchemy import select as _s; hub_id = (await session.execute(_s(e.c.entry_id).where(e.c.path == "/p/hub.md"))).scalar_one()
            for method in ("outbound", "neighborhood"):
                for v in (None, view):
                    req = tm.GraphRequest(method, 1, (), (), False, 10, frozenset({"path", "kind"}))
                    stmt = tm.cte_frontier_statement(site, req, [hub_id], v)
                    plan = (await session.execute(_Explain(stmt))).all()
                    print("PLAN", method, "view" if v else "whole")
                    for row in plan:
                        print("   ", row[3])
    finally:
        await st.close()


asyncio.run(main(sys.argv[1]))
