"""Timeouts and partial failure, as the app role through the 50 ms proxy.

timeouts.py <proxy_url_app> <db> long|kill
"""

from __future__ import annotations

import asyncio
import sys
import time

import asyncpg

sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
from lockprobe import named  # noqa: E402
from vfs import Authority, Entry, Path, Principal  # noqa: E402

ADMIN = "postgresql://vfs:vfs@127.0.0.1:15416/"
C1000 = Authority.of(Principal("c1000"))


def show(label: str, t0: float, r) -> None:  # noqa: ANN001
    errs = [str(getattr(e, "message", e))[:200] for e in getattr(r, "errors", [])][:2]
    print(f"{label:28} ms={(time.perf_counter() - t0) * 1000:9.1f} ok={drive.ok(r)} {errs}", flush=True)


async def long(url: str) -> None:
    st = named(url, "victim")
    t0 = time.perf_counter()
    r = await st.write(entries=[Entry(path=Path(f"/tlong/b{int(t0)}/d{i // 500}/e{i}.txt"), content=f"x {i} widget") for i in range(10000)], parents=True, authority=drive.SYS)
    show("batch10k", t0, r)
    t0 = time.perf_counter(); r = await st.refresh(); show("refresh(10k dirty)", t0, r)
    for depth in (20, 100):
        for c, a in (("system", drive.SYS), ("c1000", C1000)):
            t0 = time.perf_counter()
            r = await st.traverse(method="outbound", path=Path("/teams/t00/d00/f00.c"), depth=depth, limit=5000, authority=a)
            show(f"traverse d{depth} {c} n={len(r.nodes or []) if hasattr(r, 'nodes') else '?'}", t0, r)
    t0 = time.perf_counter(); r = await st.rebuild(); show("rebuild", t0, r)
    await st.close()


async def killer(db: str, needle: str, done: asyncio.Event, rec: list) -> None:
    conn = await asyncpg.connect(ADMIN + db)
    try:
        while not done.is_set():
            pids = await conn.fetch(
                "select pid, left(query,60) q from pg_stat_activity where datname=$1 and application_name='victim' and state<>'idle' and query like $2",
                db, f"%{needle}%",
            )
            for p in pids:
                await conn.execute("select pg_terminate_backend($1)", p["pid"])
                rec.append(p["q"])
                done.set()
            await asyncio.sleep(0.002)
    finally:
        await conn.close()


async def closure_drift(db: str) -> int:
    conn = await asyncpg.connect(ADMIN + db)
    try:
        return await conn.fetchval(
            """with recursive walk(member_id, ancestor_id) as (
                 select principal_id, group_id from vfs_memberships
                 union select w.member_id, m.group_id from walk w join vfs_memberships m on m.principal_id = w.ancestor_id)
               select (select count(*) from (select * from walk except select member_id, ancestor_id from vfs_principal_closure) a)
                    + (select count(*) from (select member_id, ancestor_id from vfs_principal_closure except select * from walk) b)"""
        )
    finally:
        await conn.close()


async def kill(url: str, db: str) -> None:
    adm = drive.storage(url.replace("15613", "15416").replace("rv_remote_app:app", "vfs:vfs"))
    for i in range(300):
        await adm.add_member(group="group:big", member=f"m{i:03d}", authority=drive.SYS)
    await adm.add_member(group="group:org", member="group:big", authority=drive.SYS)
    print("closure drift before:", await closure_drift(db))
    # 1. kill the closure rebuild of remove_member
    st = named(url, "victim")
    await st.stat(path=Path("/teams"), authority=drive.SYS)
    done, rec = asyncio.Event(), []
    k = asyncio.create_task(killer(db, "vfs_principal_closure", done, rec))
    t0 = time.perf_counter()
    try:
        r = await st.remove_member(group="group:org", member="group:big", authority=drive.SYS)
        show("remove_member (killed)", t0, r)
    except Exception as exc:  # noqa: BLE001
        print("remove_member raised", type(exc).__name__, str(exc)[:200])
    done.set(); await k
    print("killed at:", rec)
    print("closure drift after kill:", await closure_drift(db))
    conn = await asyncpg.connect(ADMIN + db)
    print("membership row still present:", await conn.fetchval("select count(*) from vfs_memberships where principal_id='group:big' and group_id='group:org'"))
    await conn.close()
    t0 = time.perf_counter(); r = await st.remove_member(group="group:org", member="group:big", authority=drive.SYS); show("remove_member retry", t0, r)
    print("closure drift after retry:", await closure_drift(db))
    # 2. kill a background materialization
    await adm.grant(path=Path("/teams/t19/d05"), principal="c1000", level="read", authority=drive.SYS)
    done, rec = asyncio.Event(), []
    k = asyncio.create_task(killer(db, "vfs_rights_materialization", done, rec))
    t0 = time.perf_counter(); r = await st.read(path=Path("/teams/t00/d00/f01.c"), authority=C1000); show("read c1000 (queues mat)", t0, r)
    await st._host.settle_rights_materialization()
    done.set(); await k
    print("killed at:", rec)
    conn = await asyncpg.connect(ADMIN + db)
    print("span_state rows:", [tuple(x) for x in await conn.fetch("select principal_id, stamp from vfs_rights_span_state where principal_id='c1000' order by stamp")])
    print("orphan span stamps (spans with no state):", [tuple(x) for x in await conn.fetch("select principal_id, stamp, count(*) from vfs_rights_spans s where not exists (select 1 from vfs_rights_span_state t where t.principal_id=s.principal_id and t.stamp=s.stamp) group by 1,2")])
    await conn.close()
    for i in range(3):
        t0 = time.perf_counter(); r = await st.read(path=Path("/teams/t19/d05/f01.c"), authority=C1000); show(f"read granted file c1000 #{i}", t0, r)
        await st._host.settle_rights_materialization()
    t0 = time.perf_counter(); r = await st.read(path=Path("/users/u0001/n1.txt"), authority=C1000); show("read ungranted c1000", t0, r)
    await st.close(); await adm.close()


if __name__ == "__main__":
    if sys.argv[3] == "long":
        asyncio.run(long(sys.argv[1]))
    else:
        asyncio.run(kill(sys.argv[1], sys.argv[2]))
