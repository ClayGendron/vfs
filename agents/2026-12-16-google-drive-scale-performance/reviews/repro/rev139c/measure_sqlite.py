"""Traverse on SQLite: statements, rows fetched, bytes fetched (repr), VM steps (x100), answer digest.

Usage: measure_sqlite.py <db file> <out.tsv> [build]
"""

import asyncio
import hashlib
import json
import sys

from sqlalchemy import event
from sqlalchemy.util import await_only

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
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


def digest(r):
    body = {
        "nodes": [(str(n.path), n.depth, sorted(n.populated or ())) for n in r.nodes],
        "edges": sorted((str(e.source), e.type, str(e.target), e.weight, e.distance) for e in r.edges),
        "errors": [(e.kind, e.data) for e in r.errors],
    }
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:10]


async def build(st):
    hubs = ["/p/leaf.md", "/p/n10.md", "/p/n1k.md", "/p/hub.md"]
    assert (await st.write(entries=[Entry(path=Path(p), content=p) for p in hubs], parents=True, authority=SYSTEM)).success
    for s in range(0, HUB_N, 10_000):
        batch = [Entry(path=Path(nb(i)), content="x") for i in range(s, s + 10_000)]
        assert (await st.write(entries=batch, parents=True, authority=SYSTEM)).success
    edges = [Edge(source=Path("/p/n1k.md"), target=Path("/p/leaf.md"), edge_type="refs")]
    edges += [Edge(source=Path("/p/n10.md"), target=Path(nb(i * 7919 % HUB_N)), edge_type="refs", weight=1.0, distance=0.5) for i in range(10)]
    edges += [Edge(source=Path("/p/n1k.md"), target=Path(nb(i * 97 % HUB_N)), edge_type="refs", weight=1.0, distance=0.5) for i in range(1000)]
    for s in range(0, HUB_N, 10_000):
        batch = [Edge(source=Path("/p/hub.md"), target=Path(nb(i)), edge_type="refs", weight=0.5, distance=0.25) for i in range(s, s + 10_000)]
        assert (await st.mkedge(edges=batch, authority=SYSTEM)).success
    assert (await st.mkedge(edges=edges, authority=SYSTEM)).success
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    for p in hubs:
        assert (await st.grant(path=Path(p), principal="g250", level="read", authority=SYSTEM)).success
        assert (await st.grant(path=Path(p), principal="g10k", level="read", authority=SYSTEM)).success
    for i in range(246):
        assert (await st.grant(path=Path(nb(i * 401 % HUB_N)), principal="g250", level="read", authority=SYSTEM)).success
    for i in range(10_000):
        assert (await st.grant(path=Path(nb(i * 10 % HUB_N)), principal="g10k", level="read", authority=SYSTEM)).success
    await st._host.settle_statistics()


async def main(path, out, do_build):
    st = SQLiteStorage(path=path)
    steps = Steps(st)
    shipped = []

    def after(conn, cursor, statement, parameters, context, many):
        rows = getattr(cursor, "_rows", None) or ()
        shipped.append((statement, len(rows), sum(len(repr(tuple(r))) for r in rows)))

    event.listen(st._host.engine.sync_engine, "after_cursor_execute", after)
    try:
        if do_build:
            await build(st)
            return
        lines = []
        callers = (("system", SYSTEM), ("g250", Authority.of(Principal("g250"))), ("g10k", Authority.of(Principal("g10k"))))
        for cname, auth in callers:
            for sname in ("leaf", "n10", "n1k", "hub"):
                for method in ("outbound", "inbound", "neighborhood"):
                    for depth in (1, 2, 3):
                        kw = dict(method=method, path=Path(f"/p/{sname}.md"), depth=depth, limit=128, authority=auth)
                        await st.traverse(**kw)
                        shipped.clear()
                        steps.ticks = 0
                        r = await st.traverse(**kw)
                        own = [x for x in shipped if x[0].lstrip().upper().startswith(("SELECT", "WITH"))]
                        line = (cname, sname, method, depth, len(own), sum(x[1] for x in own), sum(x[2] for x in own), steps.ticks, len(r.nodes), len(r.edges), digest(r))
                        lines.append(line)
                        print(*line, sep="\t", flush=True)
        with open(out, "w") as f:
            f.write("caller\tseed\tmethod\tdepth\tselects\trows\tbytes\tvm_steps_x100\tnodes\tedges\tanswer\n")
            for line in lines:
                f.write("\t".join(map(str, line)) + "\n")
    finally:
        await st.close()


asyncio.run(main(sys.argv[1], sys.argv[2], len(sys.argv) > 3))
