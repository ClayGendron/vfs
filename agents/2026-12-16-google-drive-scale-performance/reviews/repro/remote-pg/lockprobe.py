"""Hold a write-side transaction through the proxy and watch locks and concurrent callers from direct connections.

uv run --no-sync python lockprobe.py <proxy_url> <direct_url> <op>
ops: add_member_big, remove_member_big, materialize, batch10k, rebuild, grant
"""

from __future__ import annotations

import asyncio
import collections
import json
import sys
import time

import asyncpg

sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
from vfs import Authority, EditOperation, Entry, Path, Principal  # noqa: E402
from vfs.storage.backends.postgres import PostgresStorage  # noqa: E402
from vfs.embedding.hashing import HashEmbeddingProvider  # noqa: E402


def named(url: str, app: str) -> PostgresStorage:
    return PostgresStorage(
        url=url,
        embedder=HashEmbeddingProvider(dimension=64),
        posture="none",
        engine_arguments={"connect_args": {"server_settings": {"application_name": app}}},
    )


async def sampler(dsn: str, db: str, stop: asyncio.Event, rec: dict) -> None:
    conn = await asyncpg.connect(dsn)
    xacts: dict = {}
    locks: set = set()
    waits: collections.Counter = collections.Counter()
    try:
        while not stop.is_set():
            now = time.time()
            rows = await conn.fetch(
                """select a.pid, a.application_name app, a.xact_start, a.state, a.wait_event_type, left(a.query, 70) q
                   from pg_stat_activity a where a.datname=$1 and a.xact_start is not null and a.pid<>pg_backend_pid()""",
                db,
            )
            for r in rows:
                key = (r["pid"], r["xact_start"])
                x = xacts.setdefault(key, {"app": r["app"], "first": now, "last": now, "states": set(), "q": set()})
                x["last"] = now
                x["states"].add(r["state"])
                if r["app"] == "writer":
                    x["q"].add(r["q"])
                if r["wait_event_type"] == "Lock":
                    waits[(r["app"], r["q"])] += 1
            lrows = await conn.fetch(
                """select a.application_name app, l.locktype, coalesce(l.relation::regclass::text, '') rel, l.mode, l.granted
                   from pg_locks l join pg_stat_activity a on a.pid=l.pid
                   where a.datname=$1 and a.application_name='writer' and l.mode not in ('AccessShareLock')
                     and l.locktype in ('relation','tuple','advisory','object','page')""",
                db,
            )
            for r in lrows:
                locks.add((r["locktype"], r["rel"], r["mode"], r["granted"]))
            await asyncio.sleep(0.01)
    finally:
        await conn.close()
    wx = [
        {"secs": round(v["last"] - v["first"], 3), "states": sorted(v["states"]), "q": sorted(v["q"])[:6]}
        for k, v in xacts.items() if v["app"] == "writer"
    ]
    rec["writer_xacts"] = sorted(wx, key=lambda d: -d["secs"])[:6]
    rec["writer_locks"] = sorted(locks)
    rec["lock_waits"] = {f"{a}|{q}": n for (a, q), n in waits.items()}


async def prober(url: str, stop: asyncio.Event, rec: dict) -> None:
    st = named(url, "prober")
    a = Authority.of(Principal("c50"))
    lat: dict = collections.defaultdict(list)
    n = 0
    while not stop.is_set():
        for op in ("read", "ls", "search", "edit"):
            t0 = time.perf_counter()
            if op == "read":
                r = await st.read(path=Path("/teams/t00/d00/f05.c"), authority=a)
            elif op == "ls":
                r = await st.ls(path=Path("/teams/t00"), authority=a)
            elif op == "search":
                r = await st.search(query="widget", limit=5, authority=a)
            else:
                n += 1
                ed = [EditOperation(old="int x;", new="int y;")] if n % 2 else [EditOperation(old="int y;", new="int x;")]
                r = await st.edit(path=Path("/users/c50/h1.txt"), edits=ed, authority=a)
            lat[op].append(round((time.perf_counter() - t0) * 1000, 1))
            if not drive.ok(r):
                rec.setdefault("probe_errors", []).append(str(r.errors[0])[:120])
    await st.close()
    rec["probe_max_ms"] = {k: max(v) for k, v in lat.items()}
    rec["probe_n"] = {k: len(v) for k, v in lat.items()}


async def setup_big_groups(direct: str) -> None:
    st = drive.storage(direct)
    for i in range(300):
        r = await st.add_member(group="group:big", member=f"m{i:03d}", authority=drive.SYS)
        assert r.success, r.errors
    await st.close()


async def main(proxy: str, direct: str, op: str) -> None:
    db = direct.rsplit("/", 1)[1]
    if op in ("add_member_big", "remove_member_big"):
        chk = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:15416/{db}")
        have = await chk.fetchval("select count(*) from vfs_memberships where group_id='group:big'")
        await chk.close()
        if have < 300:
            await setup_big_groups(direct)
    w = named(proxy, "writer")
    await w.stat(path=Path("/teams"), authority=drive.SYS)  # warm the writer's connection
    if op == "materialize":
        a = Authority.of(Principal("c1000"))
        # a rights change re-stamps c1000 so its next read queues a fresh materialization
        adm = drive.storage(direct)
        await adm.grant(path=Path("/teams/t19/d07"), principal="c1000", level="read", authority=drive.SYS)
        await adm.revoke(path=Path("/teams/t19/d07"), principal="c1000", authority=drive.SYS)
        await adm.close()
    stop = asyncio.Event()
    rec: dict = {"op": op}
    smp = asyncio.create_task(sampler(f"postgresql://vfs:vfs@127.0.0.1:15416/{db}", db, stop, rec))
    prb = asyncio.create_task(prober(direct, stop, rec))
    await asyncio.sleep(1.0)
    t0 = time.perf_counter()
    if op == "add_member_big":
        r = await w.add_member(group="group:org", member="group:big", authority=drive.SYS)
    elif op == "remove_member_big":
        r = await w.remove_member(group="group:org", member="group:big", authority=drive.SYS)
    elif op == "materialize":
        r = await w.read(path=Path("/teams/t00/d00/f01.c"), authority=a)
        rec["verb_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        await w._host.settle_rights_materialization()
    elif op == "batch10k":
        k = int(time.time())
        r = await w.write(entries=[Entry(path=Path(f"/lock/b{k}/d{i // 500}/e{i}.txt"), content=f"x {i}") for i in range(10000)], parents=True, authority=drive.SYS)
    elif op == "rebuild":
        r = await w.rebuild()
    elif op == "grant":
        r = await w.grant(path=Path("/teams/t19/d06"), principal="group:big", level="read", authority=drive.SYS)
    rec["op_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    rec["op_ok"] = drive.ok(r)
    await asyncio.sleep(1.0)
    stop.set()
    await asyncio.gather(smp, prb)
    await w.close()
    print(json.dumps(rec, indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3]))
