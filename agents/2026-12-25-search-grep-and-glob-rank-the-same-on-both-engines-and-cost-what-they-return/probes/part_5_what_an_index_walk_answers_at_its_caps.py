"""What pgvector's index walk answers inside a filter when it stops at one of its own caps. Counts only."""

from __future__ import annotations

import asyncio
import json
import random
import secrets

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.storage.backends.database.dialects import PGVECTOR_ITERATIVE_SCAN

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
ROWS, DIMS = 40_000, 8
QUERY = "[" + ",".join(["1"] * DIMS) + "]"
FARTHEST = "[" + ",".join(["-1"] * DIMS) + "]"


async def main() -> None:
    schema = f"vfs_p_{secrets.token_hex(4)}"
    engine = create_async_engine(URL)
    draw = random.Random(7)
    try:
        async with engine.begin() as conn:
            version = (
                await conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
            ).scalar()
            print(f"- pgvector {version}, {ROWS} rows; one row is inside the filter and ranks last")
            for name in ("hnsw.max_scan_tuples", "hnsw.scan_mem_multiplier", "work_mem", "hnsw.ef_search"):
                await conn.execute(text("SELECT '[1]'::vector"))
                print(f"- default {name}: {(await conn.execute(text(f'SHOW {name}'))).scalar()}")
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"CREATE TABLE {schema}.t (id int PRIMARY KEY, inside bool, e vector({DIMS}))"))
            vectors = [
                {"i": i, "e": "[" + ",".join(f"{draw.uniform(-0.2, 1):.4f}" for _ in range(DIMS)) + "]"}
                for i in range(1, ROWS)
            ]
            put = text(f"INSERT INTO {schema}.t VALUES (:i, false, CAST(CAST(:e AS text) AS vector))")
            for start in range(0, len(vectors), 5_000):
                await conn.execute(put, vectors[start : start + 5_000])
            await conn.execute(
                text(f"INSERT INTO {schema}.t VALUES (0, true, CAST(CAST(:e AS text) AS vector))"), {"e": FARTHEST}
            )
            await conn.execute(text(f"CREATE INDEX ON {schema}.t USING hnsw (e vector_cosine_ops)"))
        cases = [(cap, mem, window) for cap in (20_000, 200_000) for mem in ("64MB", "4MB", "64kB") for window in (100, 400)]
        for cap, mem, window in cases:
            async with engine.begin() as conn:
                await conn.execute(text(PGVECTOR_ITERATIVE_SCAN))
                await conn.execute(text("SET LOCAL enable_seqscan = off"))
                await conn.execute(text("SET LOCAL enable_sort = on"))
                await conn.execute(text(f"SET LOCAL hnsw.max_scan_tuples = {cap}"))
                await conn.execute(text(f"SET LOCAL work_mem = '{mem}'"))
                body = (
                    f"SELECT id FROM {schema}.t WHERE inside ORDER BY e <=> '{QUERY}' "
                    f"FETCH FIRST {window} ROWS WITH TIES"
                )
                found = (await conn.execute(text(body))).all()
                raw = (await conn.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {body}"))).scalar()
                node = (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
                while "Plans" in node:
                    node = node["Plans"][0]
                print(
                    f"- cap {cap}, work_mem {mem}, window {window}: rows={len(found)} "
                    f"removed by the filter={node.get('Rows Removed by Filter')} node={node['Node Type']}"
                )
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
