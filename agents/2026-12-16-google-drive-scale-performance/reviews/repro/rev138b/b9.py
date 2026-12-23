"""Rev138b B.9/B.10: per verb, a stored caller against the same caller inline, at 1,000 and 10,000 grants, Postgres.
Each SELECT the verb sends is re-run under EXPLAIN (ANALYZE, BUFFERS); root buffers, temp blocks, binds, statements.

usage: b9.py seed | b9.py run
"""

from __future__ import annotations

import asyncio
import os
import re
import sys

from sqlalchemy import event, text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seed import SYSTEM, grant_direct, grant_paths, who  # noqa: E402

from vfs import Entry, Path  # noqa: E402
from vfs.embedding import HashEmbeddingProvider  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv138b_scale"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plans")
COMMON = [f"/common/c{i}.txt" for i in range(10)]


def make():
    return DatabaseStorage(url=URL, schema="b9", embedder=HashEmbeddingProvider(16))


def binds(p):
    if isinstance(p, dict):
        return sum(binds(v) for v in p.values())
    if isinstance(p, (list, tuple)):
        return sum(binds(v) for v in p)
    if isinstance(p, str):
        return len(p)
    return 8


async def seed():
    st = make()
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    paths = grant_paths(10000)
    for s in range(0, 10000, 2000):
        r = await st.write(entries=[Entry(path=Path(p), content=f"needle body {p}") for p in paths[s:s + 2000]], parents=True, authority=SYSTEM)
        assert r.success, r.errors
    for s in range(0, 40000, 5000):
        r = await st.write(entries=[Entry(path=Path(f"/fill/f{s // 5000}/x{i}.txt"), content="needle filler hay") for i in range(s, s + 5000)], parents=True, authority=SYSTEM)
        assert r.success, r.errors
    r = await st.write(entries=[Entry(path=Path(p), content="needle common alpha") for p in COMMON], parents=True, authority=SYSTEM)
    assert r.success
    await grant_direct(st, "g1k", grant_paths(1000) + COMMON)
    await grant_direct(st, "g10k", grant_paths(10000) + COMMON)
    assert (await st.rebuild()).success
    async with st._host.engine.connect() as c:
        await c.execute(text("ANALYZE"))
    await st.close()


VERBS = {
    "grep": lambda st, w: st.grep(pattern="needle", globs=("/common/**",), authority=w),
    "ls": lambda st, w: st.ls(path=Path("/common"), authority=w),
    "glob": lambda st, w: st.glob(patterns=("/common/*",), authority=w),
    "stat": lambda st, w: st.stat(path=Path("/common/c1.txt"), authority=w),
    "search": lambda st, w: st.search(query="needle common alpha", limit=10, authority=w),
}


def root_buffers(lines):
    hit = read = temp = 0
    for ln in lines:
        if "Buffers:" in ln:
            m = re.search(r"shared hit=(\d+)", ln)
            hit = int(m.group(1)) if m else 0
            m = re.search(r"read=(\d+)", ln)
            read = int(m.group(1)) if m else 0
            m = re.search(r"temp read=(\d+) written=(\d+)", ln)
            temp = int(m.group(2)) if m else 0
            break
    return hit + read, temp


async def measure(st, w, name):
    rec = []
    eng = st._host.engine.sync_engine

    def h(conn, cur, s, p, ctx, many):
        if "vfs_rights_materialization" not in s:
            rec.append((s, p))

    await VERBS[name](st, w)
    event.listen(eng, "before_cursor_execute", h)
    res = await VERBS[name](st, w)
    event.remove(eng, "before_cursor_execute", h)
    sel = [(s, p) for s, p in rec if s.lstrip().upper().startswith(("SELECT", "WITH"))]
    tot_blocks = tot_temp = 0
    plans = []
    async with st._host.engine.connect() as conn:
        drv = (await conn.get_raw_connection()).driver_connection
        for s, p in sel:
            plan = [r[0] for r in await drv.fetch("EXPLAIN (ANALYZE, BUFFERS) " + s, *p)]
            b, t = root_buffers(plan)
            tot_blocks += b
            tot_temp += t
            plans.append((b, s, plan))
    return dict(rows=len(res.rows), stmts=len(rec), binds=sum(binds(p) for _, p in rec), blocks=tot_blocks, temp=tot_temp,
                paths=sorted(str(getattr(x, "path", "")) for x in res.rows)), plans


async def run():
    os.makedirs(OUT, exist_ok=True)
    st = make()
    host = st._host
    orig = host.request_rights_materialization
    t = host.tables
    for caller in ("g1k", "g10k"):
        w = who(caller)
        host.request_rights_materialization = lambda *a, **k: None
        async with host.session_factory() as s, s.begin():
            for tab in (t.caller_spans, t.caller_roads, t.caller_span_state):
                await s.execute(tab.delete().where(tab.c.principal_id == caller))
        inline = {v: await measure(st, w, v) for v in VERBS}
        host.request_rights_materialization = orig
        await st.ls(path=Path("/common"), authority=w)
        await host.settle_rights_materialization()
        stored = {v: await measure(st, w, v) for v in VERBS}
        for v in VERBS:
            a, b = inline[v][0], stored[v][0]
            same = "same rows" if a["paths"] == b["paths"] else "DIFFERENT ROWS"
            print(f"{caller:5} {v:6} inline stmts={a['stmts']:3} binds={a['binds']:8}B blocks={a['blocks']:7} temp={a['temp']:5}"
                  f" | stored stmts={b['stmts']:3} binds={b['binds']:7}B blocks={b['blocks']:7} temp={b['temp']:5} | {same}", flush=True)
            for mode, (_, plans) in (("inline", inline[v]), ("stored", stored[v])):
                with open(os.path.join(OUT, f"{caller}_{v}_{mode}.txt"), "w") as fh:
                    for blk, s, plan in sorted(plans, key=lambda x: -x[0]):
                        fh.write(f"### blocks={blk}\n{s}\n" + "\n".join(plan) + "\n\n")
    await st.close()


if sys.argv[1] in ("seed", "run"):
    asyncio.run(seed() if sys.argv[1] == "seed" else run())


async def newstamp():
    st = make()
    host = st._host
    for caller in ("g1k", "g10k"):
        w = who(caller)
        assert (await st.grant(path=Path("/fill/f0/x1.txt"), principal=caller, level="read", authority=SYSTEM)).success
        await st.ls(path=Path("/common"), authority=w)
        await host.settle_rights_materialization()
        for v in ("grep", "ls", "glob", "search"):
            b, plans = await measure(st, w, v)
            print(f"{caller:5} {v:6} stored at a stamp the statistics have not seen: stmts={b['stmts']:3} blocks={b['blocks']:7} rows={b['rows']}", flush=True)
            with open(os.path.join(OUT, f"{caller}_{v}_newstamp.txt"), "w") as fh:
                for blk, s, plan in sorted(plans, key=lambda x: -x[0]):
                    fh.write(f"### blocks={blk}\n{s}\n" + "\n".join(plan) + "\n\n")
    await st.close()

if sys.argv[1] == "newstamp":
    asyncio.run(newstamp())
