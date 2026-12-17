"""Capture a search's vector statements for one caller, then EXPLAIN (ANALYZE, BUFFERS) each on Postgres.

usage: explain_vec.py <db> <principal> [full]
Env RV_VEC=1 forces a single joined statement; RV_FENCE='MATERIALIZED' fences the visible CTE (mutant only).
"""
import asyncio
import json
import re
import sys

import asyncpg
from sqlalchemy import event

from vfs import Authority, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage

db, who = sys.argv[1], sys.argv[2]
full = len(sys.argv) > 3
URL = f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}"
caught = []


def before(conn, cursor, statement, parameters, context, executemany):
    if statement.lstrip().startswith("SELECT vfs_chunks.id AS chunk_id") or ("AS distance" in statement and "vfs_chunks.embedding <=>" in statement):
        caught.append((statement, parameters))


async def main():
    s = PostgresStorage(url=URL, embedder=HashEmbeddingProvider(dimension=64), posture="none")
    event.listen(s.engine.sync_engine, "before_cursor_execute", before)
    out = await s.search(query="zephyr quartz beacon", limit=10, authority=Authority.of(Principal(who)))
    print("rows", [str(h.path) for h in out.rows][:10], "errors", [str(e)[:80] for e in out.errors])
    await s.close()
    import os, pickle
    if os.environ.get("DUMP"):
        pickle.dump([(q, [p if not hasattr(p, "tolist") else p.tolist() for p in ps]) for q, ps in caught], open(os.environ["DUMP"], "wb"))
    conn = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:15416/{db}")
    await conn.set_type_codec("vector", encoder=str, decoder=str, schema="public", format="text") if False else None
    tot = {"stmts": len(caught), "buffers": 0, "temp": 0, "ms": 0.0}
    for i, (sql, params) in enumerate(caught):
        params = [p if not hasattr(p, "tolist") else p.tolist() for p in params]
        async with conn.transaction():
            await conn.execute("SELECT set_config('jit','off',true), set_config('plan_cache_mode','force_custom_plan',true)")
            await conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
            try:
                plan = await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *params)
            except Exception as exc:  # noqa: BLE001
                print("ERR", type(exc).__name__, str(exc)[:200])
                continue
        p = json.loads(plan)[0]
        root = p["Plan"]
        b = root.get("Shared Hit Blocks", 0) + root.get("Shared Read Blocks", 0)
        t = root.get("Temp Written Blocks", 0)
        tot["buffers"] += b
        tot["temp"] += t
        tot["ms"] += p["Execution Time"]
        if full or i == 0:
            lines = []

            def walk(n, d=0):
                lines.append("  " * d + f"{n['Node Type']} {n.get('Relation Name', '') or n.get('CTE Name', '') or n.get('Index Name', '')} rows={n.get('Actual Rows')} loops={n.get('Actual Loops')} buf={n.get('Shared Hit Blocks', 0) + n.get('Shared Read Blocks', 0)} temp={n.get('Temp Written Blocks', 0)} sort={n.get('Sort Method', '')}")
                for c in n.get("Plans", []):
                    walk(c, d + 1)

            walk(root)
            print(f"-- stmt {i}: {len(sql)} chars, {len(params)} params, buf={b} temp={t} ms={p['Execution Time']:.1f}")
            print("\n".join(lines[:40]))
    print("TOTAL", tot)
    await conn.close()


asyncio.run(main())
