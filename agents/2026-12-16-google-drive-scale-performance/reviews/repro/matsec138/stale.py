"""Staleness: caller A holds a materialized projection; admin B (second EngineHost, own connections) changes rights
or topology; A's very next ls/glob must equal oracle C's (same DB, no cache, so never a projection).
usage: stale.py <sqlite|pg> <tag>
"""

from __future__ import annotations

import asyncio
import collections
import os
import sys

from sqlalchemy import func, select, update

import vfs.storage.backends.database.listings as L
import vfs.storage.backends.database.reads as R
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
FAST = collections.Counter()
for mod in (L, R):
    _o = mod.visible_children_select

    def _w(*a, _o=_o, **k):
        FAST["n"] += 1
        return _o(*a, **k)

    mod.visible_children_select = _w

engine, tag = sys.argv[1], sys.argv[2]


def make():
    if engine == "pg":
        return PostgresStorage(url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema=f"st_{tag}")
    return SQLiteStorage(path=f"/tmp/claude-0/s/369549116152/scratchpad/agents/matsec138/st_{tag}.db")


DIRS = ["/", "/shares", "/shares/s000", "/shares/s050", "/shares/s051", "/shares/s052", "/mine", "/pub", "/moved", "/hidden"]


async def answers(st, who):
    out = {}
    for d in DIRS:
        r = await st.ls(path=Path(d), authority=who)
        out["ls " + d] = (r.success, sorted(str(x.path) for x in r.rows))
        g = await st.glob(patterns=("/*" if d == "/" else d + "/*",), authority=who)
        out["glob " + d] = (g.success, sorted(str(x.path) for x in g.rows))
    return out


async def main() -> None:
    a, b, c = make(), make(), make()
    c._rights = None
    c._host.request_rights_materialization = lambda *x, **k: None
    files = [f"/shares/s{i:03d}/doc.txt" for i in range(60)] + [f"/shares/s{i:03d}/sub/x.txt" for i in range(60)]
    files += ["/mine/m.txt", "/pub/p.txt", "/hidden/h.txt", "/hidden/deep/k.txt", "/moved/.keep"]
    assert (await b.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await b.write(entries=[Entry(path=Path(f), content="x") for f in files], parents=True, authority=SYSTEM)).success
    for i in range(40):
        assert (await b.grant(path=Path(f"/shares/s{i:03d}/doc.txt"), principal="u", level="read", authority=SYSTEM)).success
    assert (await b.add_member(group="group:g1", member="u", authority=SYSTEM)).success
    assert (await b.add_member(group="group:g2", member="group:g1", authority=SYSTEM)).success
    assert (await b.grant(path=Path("/shares/s050"), principal="group:g2", level="read", authority=SYSTEM)).success
    assert (await b.grant(path=Path("/shares/s051/doc.txt"), principal="group:g1", level="read", authority=SYSTEM)).success
    assert (await b.set_posture(path=Path("/pub"), posture="list", authority=SYSTEM)).success
    host = b._host
    async with host.session_factory() as s, s.begin():
        await s.execute(update(host.tables.entry).where(host.tables.entry.c.path == "/mine/m.txt").values(owner_id="u"))
    u = Authority.of(Principal("u"))

    async def warm():
        await answers(a, u)
        await a._host.settle_rights_materialization()
        await answers(a, u)

    async def check(label):
        FAST.clear()
        got = await answers(a, u)
        fast = FAST["n"]
        want = await answers(c, u)
        bad = {k: (got[k], want[k]) for k in want if got[k] != want[k]}
        async with a._host.session_factory() as s:
            n = (await s.execute(select(func.count()).select_from(a._host.tables.caller_span_state))).scalar_one()
        print(f"{label:55s} fast_calls={fast:3d} states={n} mismatches={len(bad)}")
        for k, (g, w) in list(bad.items())[:3]:
            print("    ", k, "\n      got ", g, "\n      want", w)
        await a._host.settle_rights_materialization()
        await answers(a, u)  # re-warm on the new stamp
        await a._host.settle_rights_materialization()

    await warm()
    await check("baseline")
    ev = [
        ("grant u /hidden/h.txt", lambda: b.grant(path=Path("/hidden/h.txt"), principal="u", level="read", authority=SYSTEM)),
        ("revoke u /shares/s000/doc.txt", lambda: b.revoke(path=Path("/shares/s000/doc.txt"), principal="u", authority=SYSTEM)),
        ("revoke g2 /shares/s050 (two hops up)", lambda: b.revoke(path=Path("/shares/s050"), principal="group:g2", authority=SYSTEM)),
        ("grant g2 /shares/s052", lambda: b.grant(path=Path("/shares/s052"), principal="group:g2", level="read", authority=SYSTEM)),
        ("remove_member g2<-g1 (chain)", lambda: b.remove_member(group="group:g2", member="group:g1", authority=SYSTEM)),
        ("remove_member g1<-u", lambda: b.remove_member(group="group:g1", member="u", authority=SYSTEM)),
        ("add_member g1<-u", lambda: b.add_member(group="group:g1", member="u", authority=SYSTEM)),
        ("set_posture /pub none", lambda: b.set_posture(path=Path("/pub"), posture="none", authority=SYSTEM)),
        ("set_posture /hidden list", lambda: b.set_posture(path=Path("/hidden"), posture="list", authority=SYSTEM)),
        ("set_posture /hidden none", lambda: b.set_posture(path=Path("/hidden"), posture="none", authority=SYSTEM)),
        ("move granted file s001/doc.txt -> /hidden/doc.txt", lambda: b.move(operations=[ResolvedPair(Path("/shares/s001/doc.txt"), Path("/hidden/doc1.txt"))], authority=SYSTEM)),
        ("move hidden file into granted? /hidden/deep -> /shares/s002/doc.txt/..", lambda: b.move(operations=[ResolvedPair(Path("/hidden/deep"), Path("/shares/s050/deep"))], authority=SYSTEM)),
        ("rename dir /shares/s003 -> /moved/s003", lambda: b.move(operations=[ResolvedPair(Path("/shares/s003"), Path("/moved/s003"))], authority=SYSTEM)),
        ("rename dir back /moved/s003 -> /shares/s003", lambda: b.move(operations=[ResolvedPair(Path("/moved/s003"), Path("/shares/s003"))], authority=SYSTEM)),
        ("trash sample root /shares/s004/doc.txt", lambda: b.delete(path=Path("/shares/s004/doc.txt"), authority=SYSTEM)),
        ("restore it", lambda: b.restore(path=Path("/shares/s004/doc.txt"), authority=SYSTEM)),
        ("trash dir /shares/s005", lambda: b.delete(path=Path("/shares/s005"), authority=SYSTEM)),
    ]
    for label, fn in ev:
        try:
            res = await fn()
            ok = getattr(res, "success", None)
        except Exception as exc:  # noqa: BLE001
            ok = f"raised {type(exc).__name__}: {exc}"[:120]
        if ok is not True:
            print(f"  (event {label!r} result {ok} {getattr(res, 'errors', '')})"[:300])
        await check(label)

    async def owner():
        async with host.session_factory() as s, s.begin():
            await s.execute(update(host.tables.entry).where(host.tables.entry.c.path == "/mine/m.txt").values(owner_id="v"))
            await s.execute(update(host.tables.entry).where(host.tables.entry.c.path == "/hidden/h.txt").values(owner_id="u"))

    await owner()
    await check("owner change (SQL) mine->v, hidden/h->u")
    for st in (a, b, c):
        await st.close()


asyncio.run(main())
