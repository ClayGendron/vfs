"""Concurrent load: N callers, each its own task, at a target aggregate rate, for a duration.

uv run --no-sync python conc.py <url> <n_callers> <rate_per_s> <seconds> <shared|own> [rights_change]
shared: one storage (one pool) for all callers, as one app host would run; own: a storage per caller.
Callers are c1000-like principals p000..pNNN created on first run with 40 dir grants each (so each materializes).
"""

from __future__ import annotations

import asyncio
import collections
import json
import random
import sys
import time

import asyncpg

sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/remote-pg")
import drive  # noqa: E402
from vfs import Authority, Path, Principal  # noqa: E402


async def ensure_principals(st, n: int) -> None:  # noqa: ANN001
    res = await st.grants(path=Path("/teams/t00/d00"), authority=drive.SYS)
    have = {g.principal_id for g in getattr(res, "grants", ()) or ()}
    rng = random.Random(3)
    dirs = [f"/teams/t{t:02d}/d{d:02d}" for t in range(drive.TEAMS) for d in range(drive.DIRS)]
    for i in range(n):
        p = f"p{i:03d}"
        if p in have:
            continue
        chosen = ["/teams/t00/d00", *rng.sample(dirs[1:], 39)]
        for dp in chosen:
            r = await st.grant(path=Path(dp), principal=p, level="read", authority=drive.SYS)
            assert r.success, r.errors
        r = await st.add_member(group="group:all", member=p, authority=drive.SYS)
        assert r.success, r.errors


async def sampler(dsn: str, db: str, stop: asyncio.Event, out: dict) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        while not stop.is_set():
            rows = await conn.fetch(
                "select state, wait_event_type, count(*) n from pg_stat_activity where datname=$1 group by 1,2", db
            )
            tot = sum(r["n"] for r in rows)
            out["peak"] = max(out.get("peak", 0), tot)
            act = sum(r["n"] for r in rows if r["state"] == "active")
            out["peak_active"] = max(out.get("peak_active", 0), act)
            lockw = sum(r["n"] for r in rows if r["wait_event_type"] == "Lock")
            out["peak_lockwait"] = max(out.get("peak_lockwait", 0), lockw)
            await asyncio.sleep(0.05)
    finally:
        await conn.close()


async def main(url: str, n: int, rate: float, seconds: float, mode: str, change: bool) -> None:
    db = url.rsplit("/", 1)[1]
    admin = drive.storage(url.replace("15612", "15416").replace("15611", "15416").replace("15613", "15416"))
    await ensure_principals(admin, n)
    if change:
        r = await admin.grant(path=Path("/teams/t19/d08"), principal="group:all", level="read", authority=drive.SYS)
        assert r.success, r.errors
        r = await admin.revoke(path=Path("/teams/t19/d08"), principal="group:all", authority=drive.SYS)
        assert r.success, r.errors
    await admin.close()
    shared = drive.storage(url) if mode == "shared" else None
    stores = [shared or drive.storage(url) for _ in range(n)]
    ops = ["read", "ls", "stat", "glob", "search", "traverse", "edit_like"]
    lat: dict[str, list[float]] = collections.defaultdict(list)
    errs: collections.Counter = collections.Counter()
    done = collections.Counter()
    stop = asyncio.Event()
    sample: dict = {}
    smp = asyncio.create_task(sampler("postgresql://vfs:vfs@127.0.0.1:15416/" + db, db, stop, sample))
    per_caller = rate / n
    t_end = time.perf_counter() + seconds

    async def caller(i: int) -> None:
        st = stores[i]
        a = Authority.of(Principal(f"p{i:03d}"))
        rng = random.Random(i)
        nxt = time.perf_counter() + rng.random() / per_caller
        while True:
            now = time.perf_counter()
            if now >= t_end:
                return
            if nxt > now:
                await asyncio.sleep(nxt - now)
            nxt += 1 / per_caller
            op = rng.choice(ops)
            t0 = time.perf_counter()
            try:
                if op == "read":
                    r = await st.read(path=Path("/teams/t00/d00/f03.c"), authority=a)
                elif op == "ls":
                    r = await st.ls(path=Path("/teams/t00"), authority=a)
                elif op == "stat":
                    r = await st.stat(path=Path("/teams/t00/d00/f04.c"), authority=a)
                elif op == "glob":
                    r = await st.glob(patterns=("/teams/t0*/**/*.c",), limit=50, authority=a)
                elif op == "search":
                    r = await st.search(query="widget handler", limit=10, authority=a)
                elif op == "traverse":
                    r = await st.traverse(method="outbound", path=Path("/teams/t00/d00/f00.c"), depth=4, limit=50, authority=a)
                else:
                    r = await st.read(paths=[Path(f"/teams/t00/d00/f0{k}.c") for k in range(5)], authority=a)
                if not drive.ok(r):
                    errs[f"{op}:{str(r.errors[0])[:90]}"] += 1
                done[op] += 1
            except Exception as exc:  # noqa: BLE001
                errs[f"{op}:EXC {type(exc).__name__}: {str(exc)[:90]}"] += 1
            lat[op].append((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    await asyncio.gather(*(caller(i) for i in range(n)))
    wall = time.perf_counter() - t0
    for st in ({id(s): s for s in stores}).values():
        await drive.settle(st)
    stop.set()
    await smp
    pool_status = shared._host._engine.pool.status() if shared is not None and hasattr(shared._host, "_engine") else "n/a"
    for st in ({id(s): s for s in stores}).values():
        await st.close()
    allv = sorted(x for v in lat.values() for x in v)

    def pct(xs, q):  # noqa: ANN001, ANN202
        return round(xs[min(len(xs) - 1, int(q * len(xs)))], 1) if xs else None

    print(json.dumps({
        "calls": sum(done.values()), "throughput_per_s": round(sum(done.values()) / wall, 1), "wall_s": round(wall, 1),
        "p50_ms": pct(allv, 0.5), "p95_ms": pct(allv, 0.95), "p99_ms": pct(allv, 0.99), "max_ms": pct(allv, 1.0),
        "per_op_p95": {k: pct(sorted(v), 0.95) for k, v in lat.items()},
        "errors": dict(errs.most_common(8)), "server": sample, "pool": str(pool_status),
    }, indent=1))


if __name__ == "__main__":
    a = sys.argv
    asyncio.run(main(a[1], int(a[2]), float(a[3]), float(a[4]), a[5], len(a) > 6 and a[6] == "change"))
