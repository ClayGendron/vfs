"""Pages an exact read and a walk touch at real vector widths, and the rows a walk visits before its memory ends.

The vectors are random mixtures of 200 centres, so nothing here speaks of recall. Counts only.
"""

from __future__ import annotations

import asyncio
import json
import random
import secrets
from statistics import mean

import asyncpg

URL = "postgresql://vfs:vfs@localhost:15416/vfs"
ROWS = 10_000


async def explain(conn, sql, query, ef, memory):
    async with conn.transaction():
        if ef:
            await conn.execute(
                "SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), "
                f"set_config('hnsw.ef_search', '{ef}', true), set_config('hnsw.max_scan_tuples', '1000000', true), "
                f"set_config('work_mem', '{memory}', true), set_config('enable_sort', 'off', true), "
                "set_config('jit', 'off', true)"
            )
        raw = await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, query)
    root = json.loads(raw)[0]["Plan"]
    return root["Shared Hit Blocks"] + root["Shared Read Blocks"], root["Plans"][0].get("Rows Removed by Filter"), root


async def main() -> None:
    conn = await asyncpg.connect(URL)
    draw = random.Random(5)
    print(f"- PostgreSQL {conn.get_server_version().major}, {ROWS} rows a width, a text of 700 characters in each row\n")
    try:
        for width in (256, 1_536):
            schema = f"vfs_p_{secrets.token_hex(4)}"
            centres = [[draw.gauss(0, 1) for _ in range(width)] for _ in range(200)]

            def one() -> str:
                centre = draw.choice(centres)
                return "[" + ",".join(f"{x + draw.gauss(0, 0.6):.3f}" for x in centre) + "]"

            try:
                await conn.execute(f"CREATE SCHEMA {schema}; CREATE TABLE {schema}.t (id int, body text, e vector({width}))")
                await conn.execute("CREATE TEMP TABLE staged (id int, e text)")
                for start in range(0, ROWS, 1_000):
                    await conn.copy_records_to_table("staged", records=[(i, one()) for i in range(start, start + 1_000)])
                await conn.execute(
                    f"INSERT INTO {schema}.t SELECT id, repeat(md5(id::text), 22), e::vector FROM staged; DROP TABLE staged;"
                    "SET maintenance_work_mem = '512MB';"
                    f"CREATE INDEX ON {schema}.t USING hnsw (e vector_cosine_ops); ANALYZE {schema}.t"
                )
                queries = [one() for _ in range(10)]
                exact = f"SELECT id FROM {schema}.t ORDER BY (e <=> $1::text::vector) + 0, id LIMIT 100"
                walk = f"SELECT id FROM {schema}.t ORDER BY e <=> $1::text::vector LIMIT 100"
                never = f"SELECT id FROM {schema}.t WHERE id < 0 ORDER BY e <=> $1::text::vector LIMIT 100"
                pages = mean([(await explain(conn, exact, q, 0, ""))[0] for q in queries])
                print(f"- {width} numbers: exact {pages:.0f} pages")
                for ef in (200, 400):
                    pages = mean([(await explain(conn, walk, q, ef, "64MB"))[0] for q in queries])
                    print(f"- {width} numbers: walk at ef_search {ef}, {pages:.0f} pages")
                for memory in ("256kB", "512kB", "1MB", "2MB"):
                    seen = [(await explain(conn, never, q, 400, memory))[1] for q in queries[:3]]
                    print(f"- {width} numbers: {memory} ends a walk at ef_search 400 after {seen} rows of {ROWS}")
            finally:
                await conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    finally:
        await conn.close()


asyncio.run(main())
