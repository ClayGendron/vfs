"""One-hop statement against walk on SQLite: statements, rows shipped, VM steps, and the statement's query plan."""

import asyncio
import sys

from sqlalchemy import event, text
from sqlalchemy.util import await_only
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.expression import ClauseElement, Executable


class _Explain(Executable, ClauseElement):
    inherit_cache = False

    def __init__(self, element):
        self.element = element


@compiles(_Explain, "sqlite")
def _c(element, compiler, **kw):
    return "EXPLAIN QUERY PLAN " + str(compiler.process(element.element, **kw))

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
HUB_N = 100_000


def nb(i):
    return f"/p/nb/d{i // 1000:03d}/x{i:06d}.md"


class Steps:
    def __init__(self, st):
        self.ticks = 0
        event.listen(st._host.engine.sync_engine, "connect", self._install)

    def _install(self, dbapi_connection, _record):
        await_only(dbapi_connection._connection.set_progress_handler(self._tick, 100))

    def _tick(self):
        self.ticks += 1
        return 0


async def main(path, build, plans_only=False):
    st = SQLiteStorage(path=path)
    steps = Steps(st)
    shipped = []

    def after(conn, cursor, statement, parameters, context, many):
        rows = getattr(cursor, "_rows", None) or ()
        shipped.append((statement, len(rows), sum(len(repr(tuple(r))) for r in rows)))

    event.listen(st._host.engine.sync_engine, "after_cursor_execute", after)
    try:
        if build:
            hubs = ["/p/leaf.md", "/p/n10.md", "/p/n1k.md", "/p/hub.md"] + [f"/p/r/r{i:03d}.md" for i in range(64)]
            assert (await st.write(entries=[Entry(path=Path(p), content=p) for p in hubs], parents=True, authority=SYSTEM)).success
            for s in range(0, HUB_N, 10_000):
                assert (await st.write(entries=[Entry(path=Path(nb(i)), content="x") for i in range(s, s + 10_000)], parents=True, authority=SYSTEM)).success
            edges = [Edge(source=Path("/p/n1k.md"), target=Path("/p/leaf.md"), edge_type="refs")]
            edges += [Edge(source=Path("/p/n10.md"), target=Path(nb(i * 7919 % HUB_N)), edge_type="refs") for i in range(10)]
            edges += [Edge(source=Path("/p/n1k.md"), target=Path(nb(i * 97 % HUB_N)), edge_type="refs") for i in range(1000)]
            edges += [Edge(source=Path(f"/p/r/r{k:03d}.md"), target=Path(nb((k * 10 + j) * 31 % HUB_N)), edge_type="imports") for k in range(64) for j in range(10)]
            for s in range(0, HUB_N, 10_000):
                assert (await st.mkedge(edges=[Edge(source=Path("/p/hub.md"), target=Path(nb(i)), edge_type="refs") for i in range(s, s + 10_000)], authority=SYSTEM)).success
            assert (await st.mkedge(edges=edges, authority=SYSTEM)).success
            assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            for p in hubs[:4]:
                assert (await st.grant(path=Path(p), principal="g250", level="read", authority=SYSTEM)).success
            for i in range(246):
                assert (await st.grant(path=Path(nb(i * 401 % HUB_N)), principal="g250", level="read", authority=SYSTEM)).success
            await st._host.settle_statistics()
            return
        orig = tm._can_use_recursive_cte
        import os
        if os.environ.get('PLANS_ONLY'):
            raise SystemExit(await plans(st))
        print("caller\tseeds\tmethod\tlimit\tmode\tstatements\trows\tbytes\tvm_steps(x100)\tnodes")
        for cname, auth in (("system", SYSTEM), ("g250", Authority.of(Principal("g250")))):
            for sname, seeds in (("leaf", ["/p/leaf.md"]), ("n10", ["/p/n10.md"]), ("n1k", ["/p/n1k.md"]), ("hub", ["/p/hub.md"]), ("64roots", [f"/p/r/r{i:03d}.md" for i in range(64)])):
                if cname == "g250" and sname == "64roots":
                    continue
                for method in ("outbound", "neighborhood"):
                    for limit in (10, 128, None):
                        for mode in ("stmt", "walk"):
                            tm._can_use_recursive_cte = orig if mode == "stmt" else (lambda *a: False)
                            kw = dict(method=method, paths=[Path(p) for p in seeds], depth=1, limit=limit, authority=auth)
                            await st.traverse(**kw)
                            shipped.clear()
                            steps.ticks = 0
                            r = await st.traverse(**kw)
                            print(cname, sname, method, limit, mode, len(shipped), sum(x[1] for x in shipped), sum(x[2] for x in shipped), steps.ticks, len(r.nodes), sep="\t", flush=True)
        tm._can_use_recursive_cte = orig
        # the statement's plan, neighborhood and outbound, for the g250 caller
        async with st._host.session_factory() as session:
            res = await st._resolution(session, Authority.of(Principal("g250")))
            from vfs.storage.backends.database.rights import Visibility  # noqa: PLC0415
            view = Visibility(res, "list", st._host.tables, st._host.profile, st._host.membership_budget, st._host.parameter_budget, owner="g250")
            site = tm.Site(st._host.tables, st._host.profile, st._host.membership_budget, st._host.mint)
            e = st._host.tables.entry
            hub_id = (await session.execute(text("SELECT entry_id FROM vfs_entries WHERE path = '/p/hub.md'"))).scalar_one()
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


asyncio.run(main(sys.argv[1], len(sys.argv) > 2))
