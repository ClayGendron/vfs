"""Measure one-hop traverse calls on Postgres 16: statements, round trips, bytes each way, blocks; statement against walk.

Usage: perf_measure.py <db> <out.tsv> [explain]
Counts are of the second (warm) call. Round trips are ReadyForQuery messages read off the wire by a proxy.
"""

import asyncio
import struct
import sys

import asyncpg
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.postgres import PostgresStorage

PORT = 15416


class Meter:
    def __init__(self):
        self.up = self.down = self.rfq = 0


M = Meter()


async def pipe(reader, writer, up):
    buf = b""
    try:
        while data := await reader.read(65536):
            if up:
                M.up += len(data)
            else:
                M.down += len(data)
                buf += data
                while len(buf) >= 5:
                    (n,) = struct.unpack("!I", buf[1:5])
                    if len(buf) < 1 + n:
                        break
                    if buf[:1] == b"Z":
                        M.rfq += 1
                    buf = buf[1 + n:]
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def handle(cr, cw):
    sr, sw = await asyncio.open_connection("127.0.0.1", PORT)
    await asyncio.gather(pipe(cr, sw, True), pipe(sr, cw, False))


def nb(i):
    return f"/p/nb/d{i // 1000:03d}/x{i:06d}.md"


async def main(db, out, explain):
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    pport = server.sockets[0].getsockname()[1]
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{pport}/{db}?ssl=disable", schema="s")
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORT}/{db}")
    dbid = await admin.fetchval("SELECT oid FROM pg_database WHERE datname = $1", db)
    stmts = []

    def rec(conn, cursor, statement, parameters, context, executemany):
        stmts.append((statement, parameters))

    event.listen(st._host.engine.sync_engine, "before_cursor_execute", rec)
    callers = {"system": Authority.system(), "g250": Authority.of(Principal("g250")), "g10k": Authority.of(Principal("g10k"))}
    seedsets = {
        "leaf": ["/p/leaf.md"],
        "n10": ["/p/n10.md"],
        "n1k": ["/p/n1k.md"],
        "hub": ["/p/hub.md"],
        "64roots": [f"/p/r/r{i:03d}.md" for i in range(64)],
        "256roots": [f"/p/r/r{i:03d}.md" for i in range(256)],
    }
    rows = []
    orig = tm._can_use_recursive_cte
    for cname, auth in callers.items():
        for sname, seeds in seedsets.items():
            if cname == "g250" and sname.endswith("roots"):
                continue
            for method in ("outbound", "inbound", "neighborhood"):
                if method == "inbound" and sname not in ("leaf", "hub"):
                    continue
                for limit in (10, 128, None):
                    for mode in ("stmt", "walk"):
                        tm._can_use_recursive_cte = orig if mode == "stmt" else (lambda *a: False)
                        kw = dict(method=method, paths=[Path(p) for p in seeds], depth=1, limit=limit, authority=auth)
                        r = await st.traverse(**kw)
                        assert r.success, r.errors
                        await admin.execute("SELECT pg_stat_statements_reset(0, $1, 0)", dbid)
                        stmts.clear()
                        M.up = M.down = M.rfq = 0
                        r = await st.traverse(**kw)
                        await asyncio.sleep(0.05)
                        up, down, rfq = M.up, M.down, M.rfq
                        s = await admin.fetchrow(
                            "SELECT coalesce(sum(calls),0) c, coalesce(sum(shared_blks_hit+shared_blks_read),0) b,"
                            " coalesce(sum(temp_blks_written),0) t, coalesce(sum(rows),0) r FROM pg_stat_statements"
                            " WHERE dbid = $1 AND query NOT LIKE '%pg_stat_statements%'",
                            dbid,
                        )
                        used = any("RECURSIVE" in q for q, _ in stmts)
                        line = (cname, sname, method, limit, mode, used, len(stmts), rfq, up, down, int(s["b"]), int(s["t"]), len(r.nodes), len(r.edges))
                        rows.append(line)
                        print(*line, sep="\t", flush=True)
                        if explain and used and mode == "stmt":
                            q, params = next((q, p) for q, p in stmts if "RECURSIVE" in q)
                            async with admin.transaction():
                                await admin.execute("SET LOCAL search_path = s, public")
                                await admin.execute("SELECT set_config('jit', 'off', true), set_config('plan_cache_mode', 'force_custom_plan', true)")
                                plan = await admin.fetch("EXPLAIN (ANALYZE, BUFFERS) " + q, *params)
                            with open(out + f".plan_{cname}_{sname}_{method}_{limit}.txt", "w") as f:
                                f.write("\n".join(p[0] for p in plan))
    tm._can_use_recursive_cte = orig
    with open(out, "w") as f:
        f.write("caller\tseeds\tmethod\tlimit\tmode\tcte\tstatements\troundtrips\tbytes_up\tbytes_down\tblocks\ttemp\tnodes\tedges\n")
        for line in rows:
            f.write("\t".join(map(str, line)) + "\n")
    await admin.close()
    await st.close()
    server.close()


asyncio.run(main(sys.argv[1], sys.argv[2], len(sys.argv) > 3))
