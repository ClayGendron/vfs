"""Retry a PostgreSQL pipeline interrupted while updating its vectors, in the same scratch schema."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import struct
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any

import asyncpg
from model2vec import StaticModel
from pipeline import Meter, instrument, pg_totals

from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.embed import unit_vector


async def state(conn: Any, schema: str) -> dict[str, Any]:
    row = await conn.fetchrow(
        f"""SELECT count(*) AS chunks, count(embedding) AS vectors,
        (SELECT count(*) FROM {schema}.vfs_entries
        WHERE kind='file' AND (NOT encoded OR NOT chunked)) AS dirty,
        (SELECT lease_holder IS NOT NULL FROM {schema}.vfs_index_state WHERE id=1) AS held
        FROM {schema}.vfs_chunks"""
    )
    return dict(row)


async def verify_repaired(conn: Any, schema: str, meter: Meter, ids: list[int]) -> int:
    checked = 0
    for i in range(0, len(ids), 512):
        rows = await conn.fetch(
            f"SELECT content, vector_send(embedding) AS value FROM {schema}.vfs_chunks WHERE id=ANY($1::bigint[])",
            ids[i : i + 512],
        )
        vectors = meter.embed_batch([row["content"] for row in rows])
        for row, vec in zip(rows, vectors, strict=True):
            assert row["value"] == struct.pack(">HH256f", 256, 0, *unit_vector(vec))
            checked += 1
    assert checked == len(ids)
    return checked


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schema")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--database", default="embed")
    parser.add_argument("--pending", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("night_[0-9a-f]{32}", args.schema):
        parser.error("use a disposable pipeline schema")
    conn = await asyncpg.connect(database=args.database)
    before = await state(conn, args.schema)
    assert before["dirty"] == 0 and before["chunks"] > before["vectors"]
    stats = await pg_totals(conn, args.schema)
    meter = Meter(StaticModel.from_pretrained(args.model))
    db = DatabaseStorage(url=f"postgresql+asyncpg:///{args.database}", schema=args.schema, embedder=meter)
    try:
        assert (await db.first_touch()).success
        ids = []
        if args.pending:
            missing = await conn.fetch(f"SELECT id FROM {args.schema}.vfs_chunks WHERE embedding IS NULL")
            ids = [r["id"] for r in missing]
        started = perf_counter()
        if args.pending:
            await conn.execute(f"CREATE INDEX missing ON {args.schema}.vfs_chunks(id) WHERE embedding IS NULL")
        counters: Counter = Counter()
        with instrument(args, asyncio.Event(), counters):
            result = await db.refresh()
        elapsed = perf_counter() - started
        after = await state(conn, args.schema)
        record = {
            "before": before,
            "after": after,
            "pg_updates_before": dict(stats) if stats else {},
            "success": result.success,
            "status": [getattr(e.kind, "name", str(e.kind)) for e in result.errors],
            "pending": args.pending,
            "elapsed_s": elapsed,
            "stages": dict(counters),
            "calls": meter.calls,
        }
        if result.success:
            if args.pending:
                assert sum(meter.calls) == before["chunks"] - before["vectors"]
                assert after["vectors"] == before["chunks"]
                record["verified"] = await verify_repaired(conn, args.schema, meter, ids)
            else:
                assert not meter.calls and after["vectors"] == before["vectors"]
        else:
            assert before["held"] and before == after and record["status"] == ["conflict"], result
        sys.stdout.write(json.dumps(record, sort_keys=True) + "\n")
    finally:
        await db.close()
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
