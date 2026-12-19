"""What a search by an owner of N files scattered among N hidden ones costs: statements, rows received, blocks.

usage: ownerscale.py <sqlite|pg> <n...>
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
PG = os.environ.get("PGBASE", "postgresql://vfs:vfs@127.0.0.1:5432")
WEAK = "alpha " + " ".join(f"filler{i}" for i in range(20)) + "\n"
STRONG = "alpha alpha alpha\n"
FOLDER = 2000
RECEIVED = [0, 0]
_orig = AsyncSession.execute


async def _counted(self, *a, **k):
    result = await _orig(self, *a, **k)
    if not getattr(result, "returns_rows", False):
        return result
    frozen = result.freeze()
    RECEIVED[0] += len(frozen.data)
    RECEIVED[1] += sum(len(repr(tuple(r))) for r in frozen.data)
    return frozen()


AsyncSession.execute = _counted


async def one(engine: str, n: int):
    st, handle = await store(engine, f"os{n}")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/"), principal="bob", level="read_write", authority=SYSTEM)).success
        mine = [Entry(path=Path(f"/p{i // FOLDER:03}/f{i:07}a.txt"), content=WEAK) for i in range(n)]
        hide = [Entry(path=Path(f"/p{i // FOLDER:03}/f{i:07}b.txt"), content=STRONG) for i in range(n)]
        for i in range(0, n, 5000):
            assert (await st.write(entries=mine[i : i + 5000], parents=True, authority=BOB)).success
            assert (await st.write(entries=hide[i : i + 5000], parents=True, authority=SYSTEM)).success
        assert (await st.revoke(path=Path("/"), principal="bob", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        if engine == "pg":
            c = await asyncpg.connect(f"{PG}/{handle}")
            await c.execute("ANALYZE")
            await c.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
        await st.search(query="alpha", limit=10, authority=BOB)
        stmts: list[str] = []
        sync_engine = st._host.engine.sync_engine

        def before(conn, cursor, statement, parameters, context, executemany):
            stmts.append(statement)

        event.listen(sync_engine, "before_cursor_execute", before)
        if engine == "pg":
            await c.execute("SELECT pg_stat_statements_reset()")
        RECEIVED[:] = [0, 0]
        res = await st.search(query="alpha", limit=10, authority=BOB)
        event.remove(sync_engine, "before_cursor_execute", before)
        trunc = [e.data for e in res.errors if "trunc" in str(e.kind)]
        line = f"{engine} owned={n} answer={len(res.rows)} trunc={trunc} stmts={len(stmts)} received_rows={RECEIVED[0]} received_reprbytes={RECEIVED[1]}"
        if engine == "pg":
            rows = await c.fetch(
                "SELECT shared_blks_hit+shared_blks_read b, rows r, calls, left(regexp_replace(query, '\\s+', ' ', 'g'), 60) q, "
                "(query like '%owner_id%') own FROM pg_stat_statements s JOIN pg_database d ON d.oid = s.dbid "
                "WHERE d.datname = $1 AND query NOT LIKE '%pg_stat_statements%'",
                handle,
            )
            await c.close()
            own = [(int(r["b"]), int(r["r"])) for r in rows if r["own"]]
            line += f" blocks={sum(int(r['b']) for r in rows)} rows={sum(int(r['r']) for r in rows)} owner_stmt(blocks,rows)={own}"
        else:
            line += f" owner_stmts={sum('owner_id' in s for s in stmts)}"
        maxbind = max((s.count("?") + s.count("$") for s in stmts), default=0)
        print(line, "max_placeholders~", maxbind, flush=True)
    finally:
        await st.close()
        await drop(engine, handle)


async def main(engine, ns):
    for n in ns:
        await one(engine, n)


asyncio.run(main(sys.argv[1], [int(x) for x in sys.argv[2:]]))
