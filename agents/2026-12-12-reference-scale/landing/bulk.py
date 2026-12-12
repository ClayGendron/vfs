"""Compare set-based and current per-row vector writes inside the real ingest and refresh loop.

Only synthetic complete pages for an already stamped 256-dimensional model. Run with PYTHONPATH set
to the sibling embedding directory. PostgreSQL uses binary COPY into a session-local staging table.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import struct
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import pipeline

VECTOR = struct.Struct("<256f")
ROW = struct.Struct("!hiqihh256f")
HEADER = b"PGCOPY\n\xff\r\n\0" + bytes(8)


async def transfer(session, tables, pairs, counts):
    connection = await session.connection()
    name = tables.chunks.fullname
    landed = []
    if connection.dialect.name == "postgresql":
        await connection.exec_driver_sql(
            "create temporary table if not exists to_land(i bigint, v vector(256)) on commit delete rows"
        )
        await connection.exec_driver_sql("truncate pg_temp.to_land")
        data = io.BytesIO()
        data.write(HEADER)
        for ident, vec in pairs:
            data.write(ROW.pack(2, 8, ident, 1028, 256, 0, *vec))
        data.write(b"\xff\xff")
        counts["copy_bytes"] += data.tell()
        data.seek(0)
        raw = await connection.get_raw_connection()
        driver = raw.driver_connection
        assert driver.is_in_transaction()
        status = await driver.copy_to_table("to_land", source=data, format="binary")
        assert status == f"COPY {len(pairs)}"
        cursor = await connection.exec_driver_sql(
            f"update {name} c set embedding=s.v from pg_temp.to_land s where c.id=s.i and c.embedding is null returning c.id"
        )
        landed.extend(row[0] for row in cursor)
        counts.update(ddl=2, copies=1, updates=1)
    else:
        for start in range(0, len(pairs), 400):
            page = pairs[start : start + 400]
            values = ",".join("(?,?)" for _ in page)
            args = tuple(v for ident, vec in page for v in (ident, VECTOR.pack(*vec)))
            statement = f"with src(i,v) as (values {values}) update {name} as c set embedding=s.v from src s where c.id=s.i and c.embedding is null returning id"
            cursor = await connection.exec_driver_sql(statement, args)
            landed.extend(row[0] for row in cursor)
            counts["updates"] += 1
    return sorted(landed)


async def run(args):
    counts = Counter()
    mount = pipeline.mount
    original = pipeline.m.write_vectors
    digest = None

    @asynccontextmanager
    async def witness(*a, **kw):
        nonlocal digest
        async with mount(*a, **kw) as result:
            yield result
            digest = await pipeline.digest(result[0])

    async def measured(session, tables, pairs, stamp, **kwargs):
        if stamp is not None or not pairs:
            return await original(session, tables, pairs, stamp, **kwargs)
        assert not kwargs["refused"]
        counts["pages"] += 1
        counts["rows"] += len(pairs)
        if args.mode == "original":
            counts["updates"] += len(pairs)
            return await original(session, tables, pairs, stamp, **kwargs)
        expected = sorted(ident for ident, _ in pairs)
        if args.mode == "rollback":
            sp = await session.begin_nested()
            assert await transfer(session, tables, pairs, Counter()) == expected
            await sp.rollback()
            counts["rollbacks"] += 1
        assert await transfer(session, tables, pairs, counts) == expected
        if args.mode == "rollback":
            assert await transfer(session, tables, pairs, Counter()) == []
            counts["replays"] += 1
        return await original(session, tables, [], stamp, **kwargs)

    with patch.object(pipeline, "mount", witness), patch.object(pipeline.m, "write_vectors", measured):
        record = await pipeline.run(args)
    assert counts["rows"] == args.files * args.batches * 10 == record["answered"]
    assert record["null_rows"] == 0
    record.update(confirmation=counts, mode=args.mode, hash_vector_sha256=digest)
    print(json.dumps(record, sort_keys=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["sqlite", "pg"])
    p.add_argument("mode", choices=["original", "rollback", "bulk"])
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--database", default="embed")
    p.add_argument("--files", type=int, default=500)
    p.add_argument("--batches", type=int, default=2)
    p.add_argument("--deferred", action="store_true")
    p.set_defaults(
        pending=True,
        trial="landing",
        outage=False,
        overwrite=False,
        twins=False,
        locks=False,
        progress=True,
        profile=False,
    )
    options = p.parse_args()
    assert not options.deferred or options.engine == "pg"
    asyncio.run(run(options))
