"""Run traverse calls and count statements, rows, bytes; optionally EXPLAIN the CTE.

usage: probe.py <pg|sqlite> <schema-or-path> <url-port-or-0> <spec...>
spec = seedindex:method:depth:limit[:who]   (limit 'none' allowed; who = system|bob|carol)
env EXPLAIN=1 runs EXPLAIN (ANALYZE, BUFFERS) / EXPLAIN QUERY PLAN on the largest statement.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import json
import subprocess

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

WHO = {"system": Authority.system(), "bob": Authority.of(Principal("bob")), "carol": Authority.of(Principal("carol")), "dave": Authority.of(Principal("dave"))}


def fpath(i: int) -> str:
    return f"/g/d{i // 100:05d}/f{i:07d}.md"


async def main() -> None:
    engine, where, port, *specs = sys.argv[1:]
    if engine == "pg":
        url = f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{port}/rv_travscale139"
        storage = PostgresStorage(url=url, schema=where)
    else:
        storage = SQLiteStorage(path=where)
    stmts: list[tuple[str, object]] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        stmts.append((statement, parameters))

    # warm up first touch
    await storage.traverse(method="outbound", path=Path(fpath(70000)), depth=1, authority=WHO["system"])
    eng = storage._host.engine.sync_engine
    event.listen(eng, "before_cursor_execute", record)
    for spec in specs:
        parts = spec.split(":")
        seed, method, depth, limit = int(parts[0]), parts[1], int(parts[2]), parts[3]
        who = parts[4] if len(parts) > 4 else "system"
        lim = None if limit == "none" else int(limit)
        stmts.clear()
        if os.environ.get('STATS'):
            subprocess.run(['python3','/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py','--query',os.environ['STATS'],'--reset'],capture_output=True)
        t = time.time()
        kw = {"paths": [Path(fpath(seed)), Path(fpath(seed + 1))]} if method == "meet" else {"path": Path(fpath(seed))}
        g = await storage.traverse(method=method, depth=depth, limit=lim, authority=WHO[who], **kw)
        dt = time.time() - t
        wire = ''
        if os.environ.get('STATS'):
            st = json.loads(subprocess.run(['python3','/tmp/claude-0/s/369549116152/scratchpad/tools/latency_proxy.py','--query',os.environ['STATS']],capture_output=True,text=True).stdout)
            wire = f" rt={st['round_trips']} s2c={st['s2c_bytes']} c2s={st['c2s_bytes']} conns={st['connections']}"
        edge_stmts = [s for s, _ in stmts if "vfs_edges" in s]
        cte = [s for s, _ in stmts if "RECURSIVE" in s]
        print(
            f"{spec:32s} nodes={len(g.nodes):6d} edges={len(g.edges):7d} stmts={len(stmts):4d} "
            f"edge_stmts={len(edge_stmts):4d} cte={len(cte)} errs={[e.kind for e in g.errors]} {dt * 1000:.0f}ms{wire}",
            flush=True,
        )
        if os.environ.get("EXPLAIN") and cte:
            s, p = next((s, p) for s, p in stmts if "RECURSIVE" in s)
            async with storage._host.engine.connect() as conn:
                if engine == "pg":
                    await conn.exec_driver_sql("set max_parallel_workers_per_gather=0")
                    res = await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS) " + s, p)
                else:
                    res = await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + s, p)
                out = "\n".join(str(r[-1]) if engine != "pg" else r[0] for r in res)
            with open(os.environ["EXPLAIN"] + f".{spec.replace(':', '_')}.txt", "w") as fh:
                fh.write(s + "\n\n" + repr(p) + "\n\n" + out)
            print("   plan ->", os.environ["EXPLAIN"] + f".{spec.replace(':', '_')}.txt")
    event.remove(eng, "before_cursor_execute", record)
    await storage.close()


if __name__ == "__main__":
    asyncio.run(main())
