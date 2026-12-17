"""EXPLAIN variants of the single joined vector statement. usage: variants.py <dump.pkl>"""
import asyncio
import json
import pickle
import sys

import asyncpg

q, params = pickle.load(open(sys.argv[1], "rb"))[0]
head, rest = q.split("\n SELECT vfs_chunks.id AS chunk_id", 1)
body = " SELECT vfs_chunks.id AS chunk_id" + rest
sel, tail = body.split(" ORDER BY distance NULLS LAST, vfs_chunks.id", 1)
variants = {
    "V1 visible MATERIALIZED, joined, ordered": q,
    "V2 + candidates MATERIALIZED then ordered": head + ",\ncand AS MATERIALIZED (" + sel + ")\n SELECT * FROM cand ORDER BY distance NULLS LAST, chunk_id" + tail,
    "V3 + OFFSET 0 subquery then ordered": head + "\n SELECT * FROM (" + sel + " OFFSET 0) AS cand ORDER BY distance NULLS LAST, chunk_id" + tail,
    "V4 plain visible (no fence) + cand MATERIALIZED": head.replace("AS MATERIALIZED", "AS NOT MATERIALIZED") + ",\ncand AS MATERIALIZED (" + sel + ")\n SELECT * FROM cand ORDER BY distance NULLS LAST, chunk_id" + tail,
    "V5 LATERAL per visible entry": head + "\n SELECT vfs_chunks.id AS chunk_id, vfs_chunks.embedding <=> $1 AS distance, e.* FROM visible CROSS JOIN LATERAL (SELECT * FROM vfs_entries WHERE vfs_entries.entry_id = visible.entry_id AND vfs_entries.chunked AND vfs_entries.kind IN ($15::VARCHAR, $16::VARCHAR, $17::VARCHAR) AND vfs_entries.deleted_at IS NULL AND vfs_entries.path != $11::VARCHAR AND NOT (vfs_entries.path > $12::VARCHAR AND vfs_entries.path < $13::VARCHAR) OFFSET 0) AS e CROSS JOIN LATERAL (SELECT * FROM vfs_chunks WHERE vfs_chunks.entry_id = e.entry_id AND vfs_chunks.embedding IS NOT NULL OFFSET 0) AS vfs_chunks ORDER BY distance NULLS LAST, chunk_id" + tail,
}


async def main():
    conn = await asyncpg.connect(sys.argv[2] if len(sys.argv) > 2 else "postgresql://vfs:vfs@127.0.0.1:15416/rv137b_pg")
    ref = None
    for name, sql in variants.items():
        async with conn.transaction():
            await conn.execute("SELECT set_config('jit','off',true), set_config('plan_cache_mode','force_custom_plan',true)")
            plan = json.loads(await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *params))[0]
            rows = await conn.fetch(sql, *params)
        ids = [(r["chunk_id"], round(float(r["distance"]), 9)) for r in rows]
        ref = ref or ids
        root = plan["Plan"]
        sorts = []

        def walk(n):
            if n.get("Sort Method"):
                sorts.append(f"{n['Sort Method']}/{n.get('Actual Rows')}x{n.get('Actual Loops')}")
            if n["Node Type"] == "Seq Scan":
                sorts.append(f"SeqScan {n.get('Relation Name')} {n.get('Actual Rows')}x{n.get('Actual Loops')}")
            for c in n.get("Plans", []):
                walk(c)

        walk(root)
        print(f"{name}: buf={root.get('Shared Hit Blocks', 0) + root.get('Shared Read Blocks', 0)} temp={root.get('Temp Written Blocks', 0)} ms={plan['Execution Time']:.1f} rows={len(rows)} same={ids == ref} nodes={sorts}")
    await conn.close()


asyncio.run(main())
