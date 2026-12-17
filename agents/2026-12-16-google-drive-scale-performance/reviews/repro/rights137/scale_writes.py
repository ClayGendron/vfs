"""Cost of a caller's verb calls versus how many grants the caller holds, through the latency proxy.

Usage: scale_grants.py <checkout-label> <url> <stats_port|0> N [N ...]
Schema rs<label> holds 2,000 files; for each N a fresh mount (cold cache) serves 'ann' holding N grants
(80% file shares, 20% directory shares, a tenth of them on paths that do not exist).
"""

from __future__ import annotations

import asyncio
import json
import random
import subprocess
import sys
import time

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

PROXY = "/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py"
SYS = Authority.system()
ANN = Authority.of(Principal("ann"))
label, URL, STATS = sys.argv[1], sys.argv[2], int(sys.argv[3])
NS = [int(x) for x in sys.argv[4:]]
SCHEMA = f"rs{label}"
DIRECT = URL.replace(":15601/", ":15416/").replace(":15602/", ":15416/")


def stats(reset: bool = True) -> dict:
    if not STATS:
        return {}
    args = ["python3", PROXY, "--query", str(STATS)] + (["--reset"] if reset else [])
    return json.loads(subprocess.run(args, capture_output=True, text=True, timeout=30).stdout)


async def seed() -> None:
    eng = create_async_engine(DIRECT)
    async with eng.begin() as c:
        await c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await c.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    await eng.dispose()
    s = PostgresStorage(url=DIRECT, schema=SCHEMA)
    files = [Entry(path=Path(f"/team{t:03d}/d{d:02d}/file-{i}.txt"), content="x") for t in range(20) for d in range(10) for i in range(10)]
    assert (await s.write(entries=files, parents=True, authority=SYS)).success
    assert (await s.set_posture(path=Path("/"), posture="none", authority=SYS)).success
    await s.close()


async def put_grants(n: int) -> None:
    random.seed(n)
    rows = []
    for i in range(n):
        t, d = random.randrange(20), random.randrange(10)
        if i % 10 == 9:
            p = f"/ghost{i}/nowhere/file-{i}.txt"
        elif i % 5 == 0:
            p = f"/team{t:03d}/d{d:02d}" if i < 1000 else f"/team{t:03d}/d{d:02d}/sub{i}"
        else:
            p = f"/team{t:03d}/d{d:02d}/file-{i % 10}.txt" if i < 1600 else f"/team{t:03d}/d{d:02d}/file-{i}.txt"
        rows.append({"p": p})
    eng = create_async_engine(DIRECT)
    async with eng.begin() as c:
        await c.execute(text(f"DELETE FROM {SCHEMA}.vfs_grants WHERE principal_id='ann'"))
        await c.execute(
            text(
                f"INSERT INTO {SCHEMA}.vfs_grants (principal_id, path_prefix, level, granted_by, granted_at, revision) "
                "VALUES ('ann', :p, 'read', 'system', now(), 1) ON CONFLICT DO NOTHING"
            ),
            rows,
        )
        await c.execute(
            text(
                f"INSERT INTO {SCHEMA}.vfs_principal_revisions VALUES ('ann', :r) "
                "ON CONFLICT (principal_id) DO UPDATE SET revision = EXCLUDED.revision"
            ),
            {"r": 1000 + n},
        )
    await eng.dispose()


async def measure(n: int) -> None:
    await put_grants(n)
    s = PostgresStorage(url=URL, schema=SCHEMA)
    count = {"stmts": 0, "param_bytes": 0, "max_params": 0, "max_text": 0}

    @event.listens_for(s._host.engine.sync_engine, "before_cursor_execute")
    def rec(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        count["stmts"] += 1
        size = len(repr(parameters))
        count["param_bytes"] += size
        count["max_params"] = max(count["max_params"], len(parameters) if hasattr(parameters, "__len__") else 0)
        count["max_text"] = max(count["max_text"], len(statement))

    try:
        await s.stat(path=Path("/team000"), authority=SYS)  # open the pool off the books
        stats()
        assert (await s.grant(path=Path("/team001"), principal="ann", level="read_write", authority=SYS)).success
        await s.stat(path=Path("/team001/d01/file-1.txt"), authority=ANN)
        stats()
        for verb, call in (
            ("warm overwrite", lambda: s.write(entries=[Entry(path=Path("/team001/d01/file-1.txt"), content="y")], authority=ANN)),
            ("warm create", lambda: s.write(entries=[Entry(path=Path(f"/team001/d01/new-{n}.txt"), content="y")], authority=ANN)),
            ("warm create deep", lambda: s.write(entries=[Entry(path=Path(f"/team001/x{n}/y/new.txt"), content="y")], parents=True, authority=ANN)),
            ("warm ls /team001", lambda: s.ls(path=Path("/team001"), authority=ANN)),
            ("warm ls /", lambda: s.ls(path=Path("/"), authority=ANN)),
            ("warm glob", lambda: s.glob(patterns=["/team00*/**/*.txt"], authority=ANN)),
        ):
            for k in count:
                count[k] = 0
            t0 = time.perf_counter()
            r = await call()
            dt = time.perf_counter() - t0
            st = stats()
            rows = len(getattr(r, "rows", []) or [])
            print(
                f"{label} N={n:>6} {verb:<18} ok={r.success!s:<5} rows={rows:>5} stmts={count['stmts']:>3} "
                f"rt={st.get('round_trips', '-')!s:>3} c2s={st.get('c2s_bytes', '-')!s:>9} s2c={st.get('s2c_bytes', '-')!s:>8} "
                f"maxtext={count['max_text']:>6} {dt * 1000:8.1f}ms",
                flush=True,
            )
    finally:
        await s.close()


async def main() -> None:
    await seed()
    for n in NS:
        try:
            await measure(n)
        except Exception as exc:  # noqa: BLE001
            print(f"{label} N={n} FAILED {type(exc).__name__}: {str(exc)[:300]}", flush=True)


asyncio.run(main())
