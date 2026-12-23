"""What it costs on Postgres to touch a kept chunk row that sits in a vector index.

    uv run python run_moves.py

10,000 chunk rows of 1.5 KB with 256-dimension vectors under pgvector's HNSW index, in a table with the indexes of
``vfs_chunks``. Each case updates 58 neighbouring rows, as a line inserted near the top of a 100 KB file asks: the
lines alone, the lines and the indexed chunk number, a words column set to NULL, and a map row beside the table.
"""

from __future__ import annotations

import asyncio
import json
import random
import statistics
import time

from data import RESULTS
from kit import Pg

ROWS, DIM, MOVED = 10_000, 256, 58
CASES = {
    "lines alone": "UPDATE c SET first = first + 1, last = last + 1 WHERE id BETWEEN $1 AND $2",
    "lines and chunk number": "UPDATE c SET no = no + 1000000, first = first + 1, last = last + 1 WHERE id BETWEEN $1 AND $2",
    "words set to NULL": "UPDATE c SET terms = NULL WHERE id BETWEEN $1 AND $2",
    "one map row": "UPDATE m SET map = map || $3 WHERE entry = $1 / 58 AND $2 > 0",
}


async def main() -> None:
    db = await Pg.open()
    out = {}
    try:
        await db.run("CREATE EXTENSION IF NOT EXISTS vector")
        rng = random.Random(8)
        for indexed in (True, False):
            await db.run("DROP TABLE IF EXISTS c, m")
            await db.run(
                "CREATE TABLE c (id bigint PRIMARY KEY, entry bigint, no int, first int, last int, hash text,"
                f" embedding vector({DIM}), terms bytea, content text)"
            )
            await db.run("CREATE TABLE m (entry bigint PRIMARY KEY, map bytea)")
            await db.run(f"INSERT INTO m SELECT g, repeat('x', 700)::bytea FROM generate_series(0, {ROWS // 58 + 1}) g")
            for at in range(0, ROWS, 500):
                rows = [
                    (i, i // 58, i % 58, i, i + 9, f"{i:064}", "[" + ",".join(f"{rng.gauss(0, 1):.4f}" for _ in range(DIM)) + "]",
                     rng.randbytes(500), rng.randbytes(700).hex())
                    for i in range(at, at + 500)
                ]  # fmt: skip
                await db.db.executemany("INSERT INTO c VALUES ($1,$2,$3,$4,$5,$6,$7::text::vector,$8,$9)", rows)
            for sql in ("(entry)", "(entry, no)", "(hash)"):
                await db.run(f"CREATE INDEX ON c {sql}")
            if indexed:
                await db.run("CREATE INDEX ON c USING hnsw (embedding vector_cosine_ops)")
            await db.run("VACUUM ANALYZE c")
            for name, sql in CASES.items():
                took, logged = [], []
                for turn in range(7):
                    low = 58 * (3 + turn * 7 + 53 * list(CASES).index(name) % 90)
                    extra = (b"y",) if "$3" in sql else ()
                    mark = await db.log_mark()
                    start = time.perf_counter()
                    await db.db.execute(sql, low, low + MOVED - 1, *extra)
                    took.append((time.perf_counter() - start) * 1e3)
                    after = await db.log_mark()
                    logged.append(after[0] - mark[0] - (after[1] - mark[1]))
                here = {"ms": round(statistics.median(took), 2), "wal_without_images": round(statistics.median(logged))}
                out[f"{name}, {'with' if indexed else 'without'} a vector index"] = here
                print(name, indexed, here, flush=True)
    finally:
        await db.close()
    (RESULTS / "moves.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
