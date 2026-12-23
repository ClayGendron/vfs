"""Load a graph corpus through the vfs API (files) and direct SQL (edges).

usage: load.py <pg|sqlite> <schema-or-sqlite-path> <nfiles>

Files: /g/dNNNN/fNNNNNN.md, 100 per directory.
Edges (type 'imports'), by file index ranges:
  hub:      file 0 is the hub; files 1..50000 each import the hub (50,000 in-edges).
  cluster:  files 50000..51999 (2,000 nodes), each imports 50 others in the cluster (100,000 edges).
  chain:    files 52000..61999 chain 52000->52001->... (10,000 nodes).
  cycle:    files 62000..62999 ring (1,000 nodes).
  random:   every file in 63000..nfiles imports 8 random files in 63000..nfiles.
"""

from __future__ import annotations

import asyncio
import random
import sqlite3
import sys
import time
import uuid

import asyncpg

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
PG = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv_travscale139"


def fpath(i: int) -> str:
    return f"/g/d{i // 100:05d}/f{i:07d}.md"


def gen_edges(n: int):
    rnd = random.Random(7)
    for i in range(1, 50_000):
        yield i, 0
    base = 50_000
    for i in range(2_000):
        for j in rnd.sample(range(2_000), 51):
            if j != i:
                yield base + i, base + j
    for i in range(52_000, 61_999):
        yield i, i + 1
    for i in range(62_000, 63_000):
        yield i, 62_000 + ((i - 62_000 + 1) % 1_000)
    for i in range(63_000, n):
        seen = set()
        for _ in range(8):
            j = rnd.randrange(63_000, n)
            if j != i and j not in seen:
                seen.add(j)
                yield i, j


async def main() -> None:
    engine, where, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    storage = PostgresStorage(url=PG, schema=where) if engine == "pg" else SQLiteStorage(path=where)
    t = time.time()
    for start in range(0, n, 10_000):
        entries = [Entry(path=Path(fpath(i)), content=f"file {i}") for i in range(start, min(n, start + 10_000))]
        res = await storage.write(entries=entries, parents=True, authority=SYSTEM)
        assert res.success, res.errors[:3]
        print("wrote", start + len(entries), round(time.time() - t, 1), flush=True)
    await storage.close()
    if engine == "pg":
        conn = await asyncpg.connect("postgresql://vfs:vfs@127.0.0.1:15416/rv_travscale139")
        rows = await conn.fetch(f"select path, entry_id from {where}.vfs_entries where kind='file' and deleted_at is null")
        ids = {r["path"]: r["entry_id"] for r in rows}
        idx = [ids[fpath(i)] for i in range(n)]
        recs = [(idx[a], idx[b], "imports", None, None, "agent") for a, b in gen_edges(n)]
        await conn.copy_records_to_table(
            "vfs_edges",
            schema_name=where,
            records=recs,
            columns=["source_id", "target_id", "edge_type", "weight", "distance", "provenance"],
        )
        await conn.execute(f"analyze {where}.vfs_edges; analyze {where}.vfs_entries")
        print("edges", len(recs), await conn.fetchval(f"select count(*) from {where}.vfs_edges"))
        await conn.close()
    else:
        db = sqlite3.connect(where)
        ids = dict(db.execute("select path, entry_id from vfs_entries where kind='file' and deleted_at is null"))
        idx = [ids[fpath(i)] for i in range(n)]
        recs = [(idx[a], idx[b], "imports", "agent") for a, b in gen_edges(n)]
        db.executemany("insert into vfs_edges(source_id,target_id,edge_type,provenance) values (?,?,?,?)", recs)
        db.commit()
        db.execute("analyze")
        db.commit()
        print("edges", len(recs), db.execute("select count(*) from vfs_edges").fetchone())
    print("done", round(time.time() - t, 1))


if __name__ == "__main__":
    _ = uuid
    asyncio.run(main())
