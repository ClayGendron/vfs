"""Whether the walk's settings, sent before anything has loaded pgvector on a connection, stand once it is loaded."""

from __future__ import annotations

import asyncio

import asyncpg

URL = "postgresql://vfs:vfs@localhost:15416/vfs"
SENT = {"hnsw.iterative_scan": "relaxed_order", "hnsw.ef_search": "400", "hnsw.max_scan_tuples": "40000"}


async def main() -> None:
    conn = await asyncpg.connect(URL)
    try:
        before = "SELECT count(*) FROM pg_settings WHERE name LIKE 'hnsw%'"
        print(f"- settings of the extension known to a new connection: {await conn.fetchval(before)}")
        async with conn.transaction():
            sets = ", ".join(f"set_config('{name}', '{value}', true)" for name, value in SENT.items())
            multiple = (
                "set_config('hnsw.scan_mem_multiplier', CAST(least(1000, greatest(1, ceil(CAST(20480000 AS numeric) "
                "/ pg_size_bytes(current_setting('work_mem'))))) AS text), true)"
            )
            await conn.execute(f"SELECT {sets}, {multiple}")
            print(f"- known after they are sent: {await conn.fetchval(before)}")
            await conn.fetchval("SELECT '[1,2]'::vector <=> '[2,1]'::vector")
            shown = {name: await conn.fetchval(f"SHOW {name}") for name in (*SENT, "hnsw.scan_mem_multiplier")}
            print(f"- after the first distance loads the extension: {shown}")
        shown = {name: await conn.fetchval(f"SHOW {name}") for name in (*SENT, "hnsw.scan_mem_multiplier")}
        print(f"- after the transaction: {shown}")
    finally:
        await conn.close()


asyncio.run(main())
