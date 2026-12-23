"""What a chunk row with a vector costs to land: with and without the HNSW index, in one step or in two.

    uv run python s3_vector_insert.py postgres|sqlite

The table is vfs's own ``vfs_chunks``, provisioned by first touch, holding 10,000 embedded chunks before each measure.
Vectors are the hashing provider's, over real chunk text. Every measure is one transaction on one connection.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
import uuid

import asyncpg
from common import PG, corpus, fresh_pg, pg_admin, save, storage_on

from vfs.embedding import HashEmbeddingProvider
from vfs.models.chunk import Chunk
from vfs.models.vector import pack_vector
from vfs.native import extension
from vfs.paths import Path

PRELOAD = 10_000
# 1,000 is the largest set at 1,536 dimensions: 10,000 rows there pass the spike's time budget.
COUNTS = (1, 100, 1_000) if sys.argv[2:] == ["1536"] else (1, 100, 10_000)
COLUMNS = ["entry_id", "chunk_index", "line_start", "line_end", "content_hash", "encoded", "content"]


def texts(count: int) -> list[str]:
    out: list[str] = []
    for path, body in corpus(6_000, seed=3):
        out.extend(piece.content for piece in Chunk.split(file=Path(path), content=body, ext=path.rsplit(".", 1)[-1]))
        if len(out) >= count:
            return out[:count]
    return out


def key(i: int, *, native: bool) -> object:
    """An entry id as the engine stores it: a uuid on Postgres, 26 characters on SQLite."""
    return uuid.UUID(int=i) if native else f"{i:026d}"


def row(i: int, body: str, *, native: bool = True) -> tuple:
    return (key(i, native=native), 0, 1, 9, hashlib.sha256(f"{i}{body}".encode()).hexdigest(), False, body)


async def pg(dimension: int, bodies: list[str]) -> dict:
    await fresh_pg()
    from vfs.storage.backends.database import DatabaseStorage

    storage = DatabaseStorage(
        url=f"postgresql+asyncpg://{PG}/spike_06", embedder=HashEmbeddingProvider(dimension=dimension)
    )
    assert (await storage.refresh()).errors  # first touch provisions the tables; no base is published
    await storage.close()
    conn = await asyncpg.connect(f"postgresql://{PG}/spike_06")
    await conn.set_type_codec(
        "vector", encoder=lambda v: v, decoder=bytes, format="binary", schema="public"
    )  # the vector's own wire form, packed below
    import struct

    def wire(vector) -> bytes:
        return struct.pack(f">HH{len(vector)}f", len(vector), 0, *vector)

    vectors = [wire(v) for v in extension().hash_embedding_batch(bodies, dimension)]
    indexes = [r["indexname"] for r in await conn.fetch("SELECT indexname FROM pg_indexes WHERE tablename = 'vfs_chunks'")]
    out: dict = {"indexes": indexes, "sql": await conn.fetchval("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_vfs_chunks_embedding'")}
    at = 0

    async def insert(count: int, *, with_vector: bool) -> list[tuple]:
        nonlocal at
        rows = [row(at + i, bodies[(at + i) % len(bodies)]) for i in range(count)]
        columns = COLUMNS + (["embedding"] if with_vector else [])
        records = [r + ((vectors[(at + i) % len(bodies)],) if with_vector else ()) for i, r in enumerate(rows)]
        await conn.copy_records_to_table("vfs_chunks", records=records, columns=columns)
        at += count
        return rows

    async def one_step(count):
        await insert(count, with_vector=True)

    async def text_only(count):
        await insert(count, with_vector=False)

    async def two_step(count, *, per_row: bool):
        first = at
        await insert(count, with_vector=False)
        pairs = [(key(first + i, native=True), vectors[(first + i) % len(bodies)]) for i in range(count)]
        ids = {r["entry_id"]: r["id"] for r in await conn.fetch("SELECT id, entry_id FROM vfs_chunks WHERE entry_id = ANY($1::uuid[])", [p[0] for p in pairs])}
        if per_row:
            await conn.executemany(
                "UPDATE vfs_chunks SET embedding = $2 WHERE id = $1 AND embedding IS NULL",
                [(ids[e], v) for e, v in pairs],
            )
        else:
            for page in range(0, count, 1_000):
                cut = pairs[page : page + 1_000]
                await conn.execute(
                    "UPDATE vfs_chunks c SET embedding = u.v FROM unnest($1::bigint[], $2::vector[]) AS u(id, v) "
                    "WHERE c.id = u.id AND c.embedding IS NULL",
                    [ids[e] for e, _ in cut], [v for _, v in cut],
                )  # fmt: skip

    async def wal() -> int:
        await conn.execute("SELECT pg_stat_force_next_flush()")
        return int(await conn.fetchval("SELECT wal_bytes FROM pg_stat_get_backend_wal(pg_backend_pid())"))

    async def measured(fn, count) -> dict:
        reps = 5 if count <= 100 else 1
        times = []
        await conn.execute("CHECKPOINT")
        async with conn.transaction():
            await fn(1)  # the first touch of a page after a checkpoint carries its full image
        before = await wal()
        for _ in range(reps):
            began = time.perf_counter()
            async with conn.transaction():
                await fn(count)
            times.append(time.perf_counter() - began)
        spent = (await wal() - before) // reps
        return {"ms": round(sorted(times)[len(times) // 2] * 1e3, 2), "wal_bytes": spent, "wal_per_row": spent // count}

    modes = {
        "text_only": text_only,
        "vector_in_the_copy": one_step,
        "then_update_a_row": lambda n: two_step(n, per_row=True),
        "then_update_set_based": lambda n: two_step(n, per_row=False),
    }
    await insert(PRELOAD, with_vector=True)
    for name, fn in modes.items():
        out[f"hnsw {name}"] = {str(count): await measured(fn, count) for count in COUNTS}
        await conn.execute("DELETE FROM vfs_chunks WHERE id > (SELECT min(id) + $1 FROM vfs_chunks)", PRELOAD)
        await conn.execute("VACUUM vfs_chunks")
    out["index_bytes"] = await conn.fetchval("SELECT pg_relation_size('ix_vfs_chunks_embedding')")
    out["table_bytes"] = await conn.fetchval("SELECT pg_table_size('vfs_chunks')")
    plan = await conn.fetch(
        "EXPLAIN (ANALYZE, BUFFERS) SELECT id FROM vfs_chunks WHERE embedding IS NOT NULL ORDER BY embedding <=> $1 LIMIT 10",
        vectors[5],
    )
    out["plan"] = [r[0][:120] for r in plan][:4]
    # A row inserted and committed is read back by the index walk at once.
    async with conn.transaction():
        await conn.copy_records_to_table(
            "vfs_chunks", records=[(*row(9_999_999, "fresh"), wire([1.0] + [0.0] * (dimension - 1)))], columns=[*COLUMNS, "embedding"]
        )
    await conn.execute("SET enable_seqscan = off")
    out["fresh_row_is_nearest"] = await conn.fetchval(
        "SELECT entry_id FROM vfs_chunks ORDER BY embedding <=> $1 LIMIT 1", wire([1.0] + [0.0] * (dimension - 1))
    ) == key(9_999_999, native=True)
    await conn.execute("DROP INDEX ix_vfs_chunks_embedding")
    for name in ("vector_in_the_copy", "then_update_set_based"):
        out[f"no_ann {name}"] = {str(count): await measured(modes[name], count) for count in COUNTS}
    await conn.close()
    return out


async def lite(dimension: int, bodies: list[str]) -> dict:
    async with storage_on("sqlite", embedder=HashEmbeddingProvider(dimension=dimension)) as storage:
        await storage.refresh()
        vectors = [pack_vector(v) for v in extension().hash_embedding_batch(bodies, dimension)]
        at = 0
        out: dict = {}
        async with storage.engine.connect() as conn:
            found = await conn.exec_driver_sql("SELECT type, name, sql FROM sqlite_master WHERE tbl_name = 'vfs_chunks'")
            out["schema"] = [r[1] for r in found]
            await conn.commit()  # a read transaction that turns writer is refused once another connection has written
            await conn.execution_options(vfs_writer=True)
            marks = {True: "(?,?,?,?,?,?,?,?)", False: "(?,?,?,?,?,?,?)"}

            async def insert(count, with_vector):
                nonlocal at
                rows = [
                    row(at + i, bodies[(at + i) % len(bodies)], native=False) + ((vectors[(at + i) % len(bodies)],) if with_vector else ())
                    for i in range(count)
                ]
                names = ",".join(COLUMNS + (["embedding"] if with_vector else []))
                await conn.exec_driver_sql(f"INSERT INTO vfs_chunks ({names}) VALUES {marks[with_vector]}", rows)
                at += count
                return rows

            async def one_step(count):
                await insert(count, True)

            async def text_only(count):
                await insert(count, False)

            async def two_step(count):
                first = at
                await insert(count, False)
                await conn.exec_driver_sql(
                    "UPDATE vfs_chunks SET embedding = ? WHERE entry_id = ? AND embedding IS NULL",
                    [(vectors[(first + i) % len(bodies)], f"{first + i:026d}") for i in range(count)],
                )

            await insert(PRELOAD, True)
            await conn.commit()
            for name, fn in (("text_only", text_only), ("vector_in_the_insert", one_step), ("then_update_a_row", two_step)):
                out[name] = {}
                for count in COUNTS:
                    times = []
                    for _ in range(5 if count <= 100 else 1):
                        began = time.perf_counter()
                        await fn(count)
                        await conn.commit()
                        times.append(time.perf_counter() - began)
                    out[name][str(count)] = {"ms": round(sorted(times)[len(times) // 2] * 1e3, 2)}
            out["bytes_per_vector"] = len(vectors[0])
        return out


async def main() -> None:
    engine = sys.argv[1]
    bodies = texts(12_000)
    out = {}
    dimensions = [int(sys.argv[2])] if len(sys.argv) > 2 else [256, 384, 1536]
    for dimension in dimensions:
        out[str(dimension)] = await (pg if engine == "postgres" else lite)(dimension, bodies)
        print(dimension, json.dumps(out[str(dimension)], indent=1), flush=True)
    if engine == "postgres":
        await pg_admin("DROP DATABASE IF EXISTS spike_06 WITH (FORCE)")
    save(f"s3_vector_insert_{engine}" + (f"_{dimensions[0]}" if len(sys.argv) > 2 else ""), out)


asyncio.run(main())
