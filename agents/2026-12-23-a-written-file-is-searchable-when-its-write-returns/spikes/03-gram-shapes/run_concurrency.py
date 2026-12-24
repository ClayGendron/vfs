"""Eight Postgres writers, each in a loop of single-file writes: throughput, latency, and what a session waits on.

    uv run python run_concurrency.py

Every write carries the entry and body rows, then the shape's rows, in one transaction. A ninth connection
samples `pg_stat_activity` and `pg_locks` for this database about every 10 ms.
"""

from __future__ import annotations

import asyncio
import itertools
import time
from collections import Counter
from typing import Any

import asyncpg
from common import make_common, ms, save
from corpus import load
from engines import DATABASE, DSN, Pg
from shapes import Buckets, Forward, Loose, Signature, Tiny

WRITERS, SECONDS = 8, 6.0
SAMPLE = """SELECT coalesce(wait_event_type || ':' || wait_event, 'running') FROM pg_stat_activity
WHERE datname = current_database() AND state = 'active' AND pid <> pg_backend_pid()"""


async def writer(conn: Any, shape: Any, ids: Any, feed: Any, until: float, times: list[float]) -> None:
    _names, bodies, grams = feed
    while time.perf_counter() < until:
        entry = next(ids)
        at = entry % len(bodies)
        rows = shape.encode([(entry, grams[at])], entry) if shape else {}
        start = time.perf_counter()
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO entries VALUES ($1, $2, $2, 'c', $3, 1, false)", entry, f"w/{entry}", len(bodies[at])
            )
            await conn.execute("INSERT INTO content VALUES ($1, $2)", entry, bodies[at])
            for table, (columns, records) in rows.items():
                await conn.copy_records_to_table(table, records=records, columns=columns)
        times.append(time.perf_counter() - start)


async def watch(conn: Any, until: float, seen: Counter[str]) -> None:
    while time.perf_counter() < until:
        seen.update(row[0] for row in await conn.fetch(SAMPLE))
        seen["ungranted locks"] += await conn.fetchval("SELECT count(*) FROM pg_locks WHERE NOT granted")
        seen["samples"] += 1
        await asyncio.sleep(0.01)


async def main() -> None:
    feed = load()
    db = await Pg.open()
    out: dict[str, Any] = {}
    try:
        await make_common(db)
        ids = itertools.count(1)
        shapes = [None, Loose(by_entry=False), Tiny(), Buckets(64), Forward(), Signature(1024), Signature(None)]
        for shape in shapes:
            for sql in shape.ddl("postgres") if shape else []:
                await db.run(sql)
            pool = [await asyncpg.connect(DSN + DATABASE) for _ in range(WRITERS + 1)]
            times: list[float] = []
            seen: Counter[str] = Counter()
            until = time.perf_counter() + SECONDS
            await asyncio.gather(
                *(writer(c, shape, ids, feed, until, times) for c in pool[1:]), watch(pool[0], until, seen)
            )
            times.sort()
            name = shape.name if shape else "body-only"
            out[name] = {
                "writes": len(times),
                "per_second": round(len(times) / SECONDS, 1),
                "p50_ms": ms(times[len(times) // 2]),
                "p95_ms": ms(times[len(times) * 95 // 100]),
                "waits": dict(seen.most_common()),
            }
            print(name, out[name], flush=True)
            for conn in pool:
                await conn.close()
            for table in shape.tables if shape else []:
                await db.run(f"DROP TABLE {table}")
        save("concurrency-postgres", out)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
