"""Write N control files, reset pg_stat_statements for the db, refresh, print top statements by blocks.

usage: refresh_blocks.py <db> <files>
"""
import asyncio
import random
import sys

import asyncpg

from vfs import Authority, Entry, Path
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.postgres import PostgresStorage

db, files = sys.argv[1], int(sys.argv[2])
ALPHA = "abcdefghijklmnopqrst"
TOKENS = (2 * 1024 * 1024 - 1024) // 9


def bodies(call, n):
    rng = random.Random(call)
    return [" ".join("".join(rng.choices(ALPHA, k=8)) for _ in range(TOKENS)) for _ in range(n)]


async def main():
    s = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}", embedder=HashEmbeddingProvider(dimension=64), posture="none")
    sysauth = Authority.system()
    await s.refresh()
    entries = [Entry(path=Path(f"/shapes/hostile/control_000/f{i}.txt"), content=b) for i, b in enumerate(bodies(0, files))]
    out = await s.write(entries=entries, parents=True, authority=sysauth)
    assert out.success, out.errors
    a = await asyncpg.connect("postgresql://vfs:vfs@127.0.0.1:15416/vfs")
    dbid = await a.fetchval("select oid from pg_database where datname=$1", db)
    await a.execute("select pg_stat_statements_reset(0, $1, 0)", dbid)
    await s.refresh()
    rows = await a.fetch(
        "select calls, shared_blks_hit+shared_blks_read b, rows, temp_blks_written t, left(regexp_replace(query,'\\s+',' ','g'),150) q "
        "from pg_stat_statements where dbid=$1 order by 2 desc limit 8", dbid)
    tot = await a.fetchval("select sum(shared_blks_hit+shared_blks_read) from pg_stat_statements where dbid=$1", dbid)
    print("TOTAL blocks", tot)
    for r in rows:
        print(dict(r))
    await a.close()
    await s.close()


asyncio.run(main())
