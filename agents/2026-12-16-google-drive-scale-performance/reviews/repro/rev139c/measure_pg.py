"""Measure traverse calls on a Postgres server: statements, round trips, bytes each way, blocks, and an answer digest.

Usage: measure_pg.py <port> <db> <out.tsv>
Counts are of the second (warm) call. Round trips are ReadyForQuery messages read off the wire by a proxy.
"""

import asyncio
import hashlib
import json
import struct
import sys

import asyncpg
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage


class Meter:
    def __init__(self):
        self.up = self.down = self.rfq = 0


M = Meter()
PORT = int(sys.argv[1])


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
                    buf = buf[1 + n :]
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def handle(cr, cw):
    sr, sw = await asyncio.open_connection("127.0.0.1", PORT)
    await asyncio.gather(pipe(cr, sw, True), pipe(sr, cw, False))


def digest(r):
    body = {
        "nodes": [(str(n.path), n.depth, sorted(n.populated or ())) for n in r.nodes],
        "edges": sorted((str(e.source), e.type, str(e.target), e.weight, e.distance) for e in r.edges),
        "errors": [(e.kind, e.data) for e in r.errors],
    }
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:10]


async def main(db, out):
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    pport = server.sockets[0].getsockname()[1]
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{pport}/{db}?ssl=disable", schema="s")
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:{PORT}/{db}")
    dbid = await admin.fetchval("SELECT oid FROM pg_database WHERE datname = $1", db)
    stmts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append(s))
    callers = {
        "system": Authority.system(),
        "g250": Authority.of(Principal("g250")),
        "g10k": Authority.of(Principal("g10k")),
    }
    rows = []
    for cname, auth in callers.items():
        for sname in ("leaf", "n10", "n1k", "hub"):
            for method in ("outbound", "inbound", "neighborhood"):
                for depth in (1, 2, 3):
                    kw = dict(method=method, path=Path(f"/p/{sname}.md"), depth=depth, limit=128, authority=auth)
                    await st._host.engine.dispose()
                    r = await st.traverse(**kw)
                    assert r.success, r.errors
                    await admin.execute("SELECT pg_stat_statements_reset(0, $1, 0)", dbid)
                    stmts.clear()
                    M.up = M.down = M.rfq = 0
                    r = await st.traverse(**kw)
                    await asyncio.sleep(0.05)
                    up, down, rfq = M.up, M.down, M.rfq
                    s = await admin.fetchrow(
                        "SELECT coalesce(sum(shared_blks_hit+shared_blks_read),0) b FROM pg_stat_statements"
                        " WHERE dbid = $1 AND query NOT LIKE '%pg_stat_statements%'",
                        dbid,
                    )
                    own = [q for q in stmts if q.lstrip().upper().startswith(("SELECT", "WITH"))]
                    line = (cname, sname, method, depth, len(own), rfq, up, down, int(s["b"]), len(r.nodes), len(r.edges), digest(r))
                    rows.append(line)
                    print(*line, sep="\t", flush=True)
    with open(out, "w") as f:
        f.write("caller\tseed\tmethod\tdepth\tselects\troundtrips\tbytes_up\tbytes_down\tblocks\tnodes\tedges\tanswer\n")
        for line in rows:
            f.write("\t".join(map(str, line)) + "\n")
    await admin.close()
    await st.close()
    server.close()


asyncio.run(main(sys.argv[2], sys.argv[3]))
