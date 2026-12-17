"""One embed page (4,096 dense 1,536-float vectors) landed by PR 137's two-bind unnest UPDATE, through the proxy.

uv run --no-sync python unnest_probe.py <proxy-url> <stats-port> <nrows> <mode: unnest|executemany>
"""

from __future__ import annotations

import asyncio
import json
import random
import resource
import socket
import sys
import time
import tracemalloc

from sqlalchemy import bindparam, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from vfs.models.rows import build_vfs_tables
from vfs.models.vector import NativeEmbeddingConfig
from vfs.storage.backends.database.embed import _write_vectors_unnest_stmt


def stats(port: int, reset: bool) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(b"reset\n" if reset else b"get\n")
        return json.loads(sock.makefile().readline())


async def main(url: str, port: int, n: int, mode: str) -> None:
    tables = build_vfs_tables(native_embedding=NativeEmbeddingConfig(dimension=1536))
    chunks = tables.chunks
    import os
    st = os.environ.get("STMT_TIMEOUT")
    engine = create_async_engine(url, connect_args={"server_settings": {"statement_timeout": st}} if st else {})
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE vfs_chunks SET embedding = NULL"))
        ids = [r[0] for r in await conn.execute(text(f"SELECT id FROM vfs_chunks ORDER BY id LIMIT {n}"))]
    rng = random.Random(1)
    pairs = [(i, [rng.gauss(0, 1) / 39.19 for _ in range(1536)]) for i in ids]
    tracemalloc.start()
    stats(port, True)
    t = time.perf_counter()
    async with AsyncSession(engine) as session, session.begin():
        if mode == "unnest":
            await session.execute(_write_vectors_unnest_stmt(chunks, pairs, session.get_bind().dialect))
        else:
            stmt = (
                update(chunks)
                .where(chunks.c.id == bindparam("b_id"), chunks.c.embedding.is_(None))
                .values(embedding=bindparam("b_vec"))
            )
            await session.execute(stmt, [{"b_id": i, "b_vec": v} for i, v in pairs])
    took = time.perf_counter() - t
    s = stats(port, False)
    _cur, peak = tracemalloc.get_traced_memory()
    async with engine.connect() as conn:
        landed = (await conn.execute(text("SELECT count(embedding) FROM vfs_chunks"))).scalar_one()
    await engine.dispose()
    print(json.dumps({"mode": mode, "rows": len(pairs), "landed": landed, "seconds": round(took, 2),
                      "round_trips": s["round_trips"], "c2s_MB": round(s["c2s_bytes"] / 1e6, 1),
                      "py_traced_peak_MB": round(peak / 1e6, 1),
                      "maxrss_MB": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}))


asyncio.run(main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]))
