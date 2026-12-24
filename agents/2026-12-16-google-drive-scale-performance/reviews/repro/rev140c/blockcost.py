"""Blocks and rows a partial caller's search reads on PostgreSQL, by files renamed or overwritten inside its own folder.

usage: blockcost.py <head|base> <rename|overwrite> <n...>
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
PG = "postgresql://vfs:vfs@127.0.0.1:5432"


async def measure(db: str, run) -> tuple[int, int, int]:
    c = await asyncpg.connect(f"{PG}/{db}")
    await c.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
    await c.execute("SELECT pg_stat_statements_reset()")
    await run()
    row = await c.fetchrow(
        "SELECT coalesce(sum(shared_blks_hit+shared_blks_read),0) b, coalesce(sum(rows),0) r, coalesce(sum(calls),0) n "
        "FROM pg_stat_statements s JOIN pg_database d ON d.oid = s.dbid WHERE d.datname = $1 AND query NOT LIKE '%pg_stat_statements%'",
        db,
    )
    await c.close()
    return int(row["b"]), int(row["r"]), int(row["n"])


async def one(kind: str, n: int):
    st, db = await store("pg", f"bc{n}")
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.grant(path=Path("/team"), principal="bob", level="read", authority=SYSTEM)).success
        files = [Entry(path=Path("/team/v.txt"), content="alpha beta\n"), Entry(path=Path("/team/archive/keep.txt"), content="k\n")]
        files += [Entry(path=Path(f"/team/proj/f{i:05}.txt"), content=f"gamma {i}\n") for i in range(max(n, 1))]
        files += [Entry(path=Path(f"/other/f{i:05}.txt"), content=f"alpha {i}\n") for i in range(2000)]
        for i in range(0, len(files), 5000):
            assert (await st.write(entries=files[i : i + 5000], parents=True, authority=SYSTEM)).success
        assert (await st.rebuild()).success
        if n and kind == "rename":
            r = await st.move(operations=[ResolvedPair(Path("/team/proj"), Path("/team/archive/proj"))], authority=SYSTEM)
            assert r.success, r.errors
        if n and kind == "overwrite":
            ents = [Entry(path=Path(f"/team/proj/f{i:05}.txt"), content=f"gamma delta {i}\n") for i in range(n)]
            for i in range(0, len(ents), 5000):
                assert (await st.write(entries=ents[i : i + 5000], authority=SYSTEM)).success
            assert (await st.refresh()).success
        c = await asyncpg.connect(f"{PG}/{db}")
        await c.execute("ANALYZE")
        drift = await c.fetchval("select count(*) from vfs_lex_drift") if await c.fetchval("select to_regclass('vfs_lex_drift')") else None
        await c.close()
        await st.search(query="alpha", limit=10, authority=BOB)
        res = {}

        async def run():
            res["r"] = await st.search(query="alpha", limit=10, authority=BOB)

        b, rows, calls = await measure(db, run)
        print(kind, n, "drift rows", drift, "bob blocks", b, "engine rows", rows, "stmts", calls, "answer", len(res["r"].rows))
    finally:
        await st.close()
        await drop("pg", db)


async def main(kind, ns):
    for n in ns:
        await one(kind, n)


asyncio.run(main(sys.argv[2], [int(x) for x in sys.argv[3:]]))
