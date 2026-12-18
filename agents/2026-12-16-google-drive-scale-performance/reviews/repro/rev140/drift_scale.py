"""Measure one search's cost as drift grows: 0, 100, 1000, 10000 overwritten files + refresh, both engines.

usage: drift_scale.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from sqlalchemy import event, func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import lexical as lx

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
CAROL = Authority.of(Principal("carol"))
PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/"
SCR = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev140"
N_BULK = int(os.environ.get("N_BULK", "12000"))

spy: dict[str, int] = {}
_orig_reconcile = getattr(lx, "_reconcile_drift", None)


async def _spy_reconcile(session, tables, profile, mb, base, drifted_ids, *a, **k):
    spy["drift_ids"] = spy.get("drift_ids", 0) + len(drifted_ids)
    return await _orig_reconcile(session, tables, profile, mb, base, drifted_ids, *a, **k)


if _orig_reconcile is not None:
    lx._reconcile_drift = _spy_reconcile


async def make_url(engine: str) -> str:
    if engine == "sqlite":
        p = f"{SCR}/drift_scale.sqlite"
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(p + suf):
                os.remove(p + suf)
        return f"sqlite+aiosqlite:///{p}"
    admin = create_async_engine(PG + "vfs", isolation_level="AUTOCOMMIT")
    async with admin.connect() as c:
        await c.execute(text("DROP DATABASE IF EXISTS rv140_drift" + os.environ.get("TAG","") + ""))
        await c.execute(text("CREATE DATABASE rv140_drift" + os.environ.get("TAG","") + ""))
    await admin.dispose()
    e = create_async_engine(PG + "rv140_drift" + os.environ.get("TAG","") + "", isolation_level="AUTOCOMMIT")
    async with e.connect() as c:
        await c.execute(text("CREATE EXTENSION vector"))
        await c.execute(text("CREATE EXTENSION IF NOT EXISTS pg_stat_statements"))
    await e.dispose()
    return PG + "rv140_drift" + os.environ.get("TAG","") + ""


def body(i: int, gen: int) -> str:
    return f"zebra common filler {i} gen{gen} lorem ipsum dolor\n"


async def measure(storage: DatabaseStorage, who: Authority, label: str, engine: str) -> dict:
    stmts: list[str] = []
    rows_bytes = {"n": 0}
    sync_engine = storage._host.engine.sync_engine

    def before(conn, cursor, statement, parameters, context, executemany):
        stmts.append(statement)

    event.listen(sync_engine, "before_cursor_execute", before)
    spy.clear()
    if engine == "postgres":
        async with storage._host.engine.connect() as c:
            await c.execute(text("SELECT pg_stat_statements_reset()"))
            await c.commit()
    t0 = time.perf_counter()
    res = await storage.search(query="zebra secretword", limit=5, authority=who)
    dt = time.perf_counter() - t0
    event.remove(sync_engine, "before_cursor_execute", before)
    out = {
        "who": label,
        "ok": res.success,
        "hits": len(res.rows),
        "stmts": len(stmts),
        "drift_stmts": sum("vfs_lex_drift" in s for s in stmts),
        "range_stmts": sum("vfs_lex_entry_ranges" in s for s in stmts),
        "drift_ids_reconciled": spy.get("drift_ids", 0),
        "ms": round(dt * 1000, 1),
        "n_docs": (res.lexical_stats or {}).get("n_docs"),
    }
    if engine == "postgres":
        async with storage._host.engine.connect() as c:
            r = (
                await c.execute(
                    text(
                        "SELECT coalesce(sum(rows),0), coalesce(sum(shared_blks_hit+shared_blks_read),0) "
                        "FROM pg_stat_statements WHERE dbid=(SELECT oid FROM pg_database WHERE datname='rv140_drift" + os.environ.get("TAG","") + "') "
                        "AND query NOT ILIKE '%pg_stat_statements%'"
                    )
                )
            ).one()
        out["pg_rows"], out["pg_blocks"] = int(r[0]), int(r[1])
        if os.environ.get("TOPQ"):
            async with storage._host.engine.connect() as c:
                for q in (await c.execute(text("SELECT shared_blks_hit+shared_blks_read b, rows, left(regexp_replace(query, '\\s+', ' ', 'g'), 160) FROM pg_stat_statements WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database()) ORDER BY 1 DESC LIMIT 3"))).all():
                    print("     TOP", q, flush=True)
    return out


async def main(engine: str) -> None:
    url = await make_url(engine)
    storage = DatabaseStorage(url=url)
    try:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/other"), principal="carol", level="read", authority=SYSTEM)).success
        team = [Entry(path=Path(f"/team/t{i:03}.txt"), content=f"zebra secretword team {i}\n") for i in range(10)]
        other = [Entry(path=Path(f"/other/o{i:03}.txt"), content=f"zebra other {i}\n") for i in range(10)]
        assert (await storage.write(entries=team + other, parents=True, authority=SYSTEM)).success
        for start in range(0, N_BULK, 5000):
            es = [Entry(path=Path(f"/bulk/d{i // 500:03}/f{i:06}.txt"), content=body(i, 0)) for i in range(start, min(N_BULK, start + 5000))]
            r = await storage.write(entries=es, parents=True, authority=SYSTEM)
            assert r.success, r.errors
        t0 = time.perf_counter()
        assert (await storage.rebuild()).success
        print(f"# {engine} rebuild of {N_BULK + 20} files: {time.perf_counter() - t0:.1f}s", flush=True)
        done = 0
        for target in [int(x) for x in os.environ.get("STEPS","0,100,1000,10000").split(",")]:
            gen = target
            for start in range(done, target, 5000):
                es = [Entry(path=Path(f"/bulk/d{i // 500:03}/f{i:06}.txt"), content=body(i, gen)) for i in range(start, min(target, start + 5000))]
                r = await storage.write(entries=es, authority=SYSTEM)
                assert r.success, r.errors
            if target > done:
                r = await storage.refresh()
                assert r.success, r.errors
            done = target
            drift, ep = None, None
            if hasattr(storage._host.tables, "lex_drift"):
                async with storage._host.session_factory() as s:
                    drift = (await s.execute(select(func.count()).select_from(storage._host.tables.lex_drift))).scalar_one()
                    ep = (await s.execute(text("SELECT epoch, count(*) FROM vfs_lex_drift GROUP BY epoch"))).all()
            for who, label in ((BOB, "bob(1 grant)"), (CAROL, "carol(other grant)"), (SYSTEM, "system")):
                await measure(storage, who, label, engine)  # warm
                m = await measure(storage, who, label, engine)
                print(f"{engine} overwritten={target} drift_rows={drift} by_epoch={ep} {m}", flush=True)
    finally:
        await storage.close()
        if engine == "postgres":
            admin = create_async_engine(PG + "vfs", isolation_level="AUTOCOMMIT")
            async with admin.connect() as c:
                await c.execute(text("DROP DATABASE IF EXISTS rv140_drift" + os.environ.get("TAG","") + " WITH (FORCE)"))
            await admin.dispose()


asyncio.run(main(sys.argv[1]))
