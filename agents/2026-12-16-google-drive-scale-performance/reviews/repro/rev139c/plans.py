"""Plans of the head's two-arm hop against the base's two hop statements, same call, one server.

Usage: plans.py <port> <label> <stats|nostats>   (run from the head checkout; base module loaded from file)
Prints per caller and seed: blocks (top Buffers hit+read), temp written, the set of (node type, relation, index) of
scans in each, and whether the union's scan multiset equals the two statements' together.
"""

import asyncio
import importlib.util
import json
import os
import sys
from collections import Counter

import asyncpg
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import backend
from vfs.storage.backends.postgres import PostgresStorage

spec = importlib.util.spec_from_file_location("traverse_base", os.path.join(os.path.dirname(__file__), "traverse_base.py"))
BASE = importlib.util.module_from_spec(spec)
sys.modules["traverse_base"] = BASE
spec.loader.exec_module(BASE)
HEAD = backend.traverse_rows


def walk(node, out):
    if "Relation Name" in node or "Index Name" in node:
        out[(node["Node Type"], node.get("Relation Name"), node.get("Index Name"))] += 1
    for k in ("Hash Join", "Merge Join"):
        pass
    if node["Node Type"] in ("Hash Join", "Merge Join", "Nested Loop"):
        out[(node["Node Type"], None, None)] += 1
    for child in node.get("Plans", []):
        walk(child, out)


async def explain(admin, q, params):
    async with admin.transaction():
        await admin.execute("SET LOCAL search_path = s, public")
        await admin.execute("SET LOCAL jit = off")
        await admin.execute("SET LOCAL plan_cache_mode = force_custom_plan")
        raw = await admin.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q, *params)
    plan = json.loads(raw)[0]["Plan"]
    scans = Counter()
    walk(plan, scans)
    blocks = plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0)
    temp = plan.get("Temp Written Blocks", 0)
    return blocks, temp, scans


async def main(port, label, mode):
    db = "rv139c_perf"
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{port}/{db}", schema="s")
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:{port}/{db}")
    if mode == "nostats":
        await admin.execute("DELETE FROM pg_statistic WHERE starelid IN ('s.vfs_entries'::regclass, 's.vfs_edges'::regclass)")
    stmts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append((s, p)))
    callers = {"system": Authority.system(), "g250": Authority.of(Principal("g250")), "g10k": Authority.of(Principal("g10k"))}
    worst = 0.0
    try:
        for cname, auth in callers.items():
            for sname in ("leaf", "n10", "n1k", "hub"):
                res = {}
                for which, impl in (("union", HEAD), ("two", BASE.traverse_rows)):
                    backend.traverse_rows = impl
                    stmts.clear()
                    r = await st.traverse(method="neighborhood", path=Path(f"/p/{sname}.md"), depth=1, limit=128, authority=auth)
                    backend.traverse_rows = HEAD
                    assert r.success, r.errors
                    hops = [(q, p) for q, p in stmts if "vfs_edges" in q and "vfs_entries" in q and "JOIN" in q.upper()]
                    hops = hops[:1] if which == "union" else hops[:2]
                    tb, tt, sc = 0, 0, Counter()
                    for q, p in hops:
                        b, t, s = await explain(admin, q, p)
                        tb += b
                        tt += t
                        sc += s
                    res[which] = (len(hops), tb, tt, sc, ["UNION ALL" in q for q, _ in hops])
                u, w = res["union"], res["two"]
                same = u[3] == w[3]
                worst = max(worst, u[1] / max(1, w[1]))
                print(label, mode, cname, sname, f"union:{u[0]}st/{u[1]}blk/temp{u[2]}/{u[4]}", f"two:{w[0]}st/{w[1]}blk/temp{w[2]}",
                      "same-scans" if same else f"DIFF union={dict(u[3])} two={dict(w[3])}", sep="\t", flush=True)
        print(label, mode, "worst union/two block ratio", round(worst, 3), flush=True)
    finally:
        if mode == "nostats":
            await admin.execute("ANALYZE s.vfs_entries; ANALYZE s.vfs_edges")
        await admin.close()
        await st.close()


asyncio.run(main(int(sys.argv[1]), sys.argv[2], sys.argv[3]))
