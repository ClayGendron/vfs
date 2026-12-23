"""Owner arm and moved-directory reconcile cost per search. usage: owner_scale.py sqlite|postgres N"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections import Counter

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import lexical as lx

SYSTEM = Authority.system()
DAVE = Authority.of(Principal("dave"))
BOB = Authority.of(Principal("bob"))
PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/"
SCR = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev140"

captured: list = []
_orig = lx._base_visible_stmt


def _cap(tables, profile, base, view):
    stmt = _orig(tables, profile, base, view)
    captured.append(stmt)
    return stmt


lx._base_visible_stmt = _cap
recon: Counter = Counter()
_orig_rec = lx._reconcile_drift


async def _rec(session, tables, profile, mb, base, ids, intervals, n, dl, view):
    recon["ids"] += len(ids)
    return await _orig_rec(session, tables, profile, mb, base, ids, intervals, n, dl, view)


lx._reconcile_drift = _rec


async def make_url(engine):
    if engine == "sqlite":
        p = f"{SCR}/owner.sqlite"
        for s in ("", "-wal", "-shm"):
            if os.path.exists(p + s):
                os.remove(p + s)
        return f"sqlite+aiosqlite:///{p}"
    admin = create_async_engine(PG + "vfs", isolation_level="AUTOCOMMIT")
    async with admin.connect() as c:
        await c.execute(text("DROP DATABASE IF EXISTS rv140_owner WITH (FORCE)"))
        await c.execute(text("CREATE DATABASE rv140_owner"))
    await admin.dispose()
    e = create_async_engine(PG + "rv140_owner", isolation_level="AUTOCOMMIT")
    async with e.connect() as c:
        await c.execute(text("CREATE EXTENSION vector"))
    await e.dispose()
    return PG + "rv140_owner"


async def probe(st, who, label):
    captured.clear()
    recon.clear()
    stmts = []
    se = st._host.engine.sync_engine
    fn = lambda *a: stmts.append(a[2])  # noqa: E731
    event.listen(se, "before_cursor_execute", fn)
    t0 = time.perf_counter()
    res = await st.search(query="zebra", limit=5, authority=who)
    dt = time.perf_counter() - t0
    event.remove(se, "before_cursor_execute", fn)
    arms: Counter = Counter()
    if captured:
        async with st._host.session_factory() as s:
            for row in await s.execute(captured[-1]):
                arms[int(row.arm)] += 1
    print(f"  {label}: ok={res.success} hits={len(res.rows)} stmts={len(stmts)} base_visible_rows_by_arm={dict(arms)} "
          f"reconciled_ids={recon['ids']} n_docs={(res.lexical_stats or {}).get('n_docs')} ms={dt*1000:.0f}", flush=True)


async def main(engine, n):
    st = DatabaseStorage(url=await make_url(engine))
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/dave"), principal="dave", level="read_write", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/g"), principal="dave", level="read", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/g"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await st.write(entries=[Entry(path=Path(f"/g/x{i}.txt"), content=f"zebra g {i}\n") for i in range(10)], parents=True, authority=SYSTEM)).success
        for s0 in range(0, n, 5000):
            es = [Entry(path=Path(f"/dave/d{i // 500:03}/f{i:06}.txt"), content=f"zebra dave {i}\n") for i in range(s0, min(n, s0 + 5000))]
            r = await st.write(entries=es, parents=True, authority=DAVE)
            assert r.success, r.errors
        for s0 in range(0, n, 5000):
            es = [Entry(path=Path(f"/sys/d{i // 500:03}/f{i:06}.txt"), content=f"zebra sys {i}\n") for i in range(s0, min(n, s0 + 5000))]
            assert (await st.write(entries=es, parents=True, authority=SYSTEM)).success
        assert (await st.revoke(path=Path("/dave"), principal="dave", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        print(f"{engine} N={n}: dave owns {n} files under /dave (grant revoked) and holds one grant on /g")
        await probe(st, DAVE, "dave warmup")
        await probe(st, DAVE, "dave (owner arm)")
        await probe(st, BOB, "bob (no owner rows)")
        # Move a directory of n system files (hidden to bob) to another hidden place: every one becomes drift
        assert (await st.move(operations=[ResolvedPair(Path("/sys"), Path("/sys2"))], authority=SYSTEM)).success
        print(f"{engine}: after moving a hidden {n}-file directory once")
        await probe(st, BOB, "bob warmup")
        await probe(st, BOB, "bob (1 grant, 10 visible files)")
    finally:
        await st.close()
        if engine == "postgres":
            admin = create_async_engine(PG + "vfs", isolation_level="AUTOCOMMIT")
            async with admin.connect() as c:
                await c.execute(text("DROP DATABASE IF EXISTS rv140_owner WITH (FORCE)"))
            await admin.dispose()


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
