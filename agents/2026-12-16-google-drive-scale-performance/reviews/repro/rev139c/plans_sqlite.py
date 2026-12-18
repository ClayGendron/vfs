"""EXPLAIN QUERY PLAN of the head's two-arm hop against the base's two hop statements on the SQLite world."""

import asyncio
import importlib.util
import os
import sqlite3
import sys

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import backend
from vfs.storage.backends.sqlite import SQLiteStorage

spec = importlib.util.spec_from_file_location("traverse_base", os.path.join(os.path.dirname(__file__), "traverse_base.py"))
BASE = importlib.util.module_from_spec(spec)
sys.modules["traverse_base"] = BASE
spec.loader.exec_module(BASE)
HEAD = backend.traverse_rows
DB = sys.argv[1]


def eqp(q, p):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return [row[3] for row in con.execute("EXPLAIN QUERY PLAN " + q, p).fetchall()]
    finally:
        con.close()


async def main():
    st = SQLiteStorage(path=DB)
    stmts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append((s, p)))
    try:
        for cname, auth in (("system", Authority.system()), ("g250", Authority.of(Principal("g250"))), ("g10k", Authority.of(Principal("g10k")))):
            for sname in ("leaf", "n10", "hub"):
                out = {}
                for which, impl in (("union", HEAD), ("two", BASE.traverse_rows)):
                    backend.traverse_rows = impl
                    stmts.clear()
                    await st.traverse(method="neighborhood", path=Path(f"/p/{sname}.md"), depth=1, limit=128, authority=auth)
                    backend.traverse_rows = HEAD
                    hops = [(q, p) for q, p in stmts if "vfs_edges" in q and "vfs_entries" in q and "JOIN" in q.upper()]
                    hops = hops[:1] if which == "union" else hops[:2]
                    lines = []
                    for q, p in hops:
                        lines += [x for x in eqp(q, p) if x.startswith(("SEARCH", "SCAN"))]
                    out[which] = sorted(lines)
                same = out["union"] == out["two"]
                print(cname, sname, "same-scans" if same else "DIFF", out["union"] if not same else out["union"][:6], flush=True)
                if not same:
                    print("   two:", out["two"])
    finally:
        await st.close()


asyncio.run(main())
