"""Taking a folded fresh tier away: DELETE, TRUNCATE and DROP, and who waits behind each.

    uv run python run_reclaim.py sqlite|postgres

A tier of 2,500 files (10,000 for the signature). The delete names the folded entries, as a compaction must
while writes go on. On Postgres a second run holds a reader's transaction open for two seconds across the
reclaim, and starts a new reader and a new writer behind it.
"""

from __future__ import annotations

import argparse
import asyncio
import sqlite3
import time
from typing import Any

import asyncpg
from common import ms, save
from corpus import load
from engines import DATABASE, DSN, Lite, Pg
from shapes import Buckets, Loose, Signature

TIERS = ((Loose(by_entry=True), 2500), (Buckets(64), 2500), (Signature(None), 10_000))
HOLD = 2.0


async def fill(db: Any, shape: Any, files: int, grams: Any) -> None:
    for sql in shape.ddl(db.name):
        await db.run(sql)
    for first in range(1, files + 1, 100):
        await db.begin()
        for entry in range(first, first + 100):
            for table, (columns, rows) in shape.encode([(entry, grams[entry - 1])], entry).items():
                await db.insert(table, columns, rows)
        await db.commit()


async def reclaim(db: Any, shape: Any, how: str, files: int) -> None:
    for table in shape.tables:
        if how == "delete":
            key = "entry" if table in ("loose", "signature") else "segment"
            await db.execute_in(f"DELETE FROM {table} WHERE {key}", list(range(1, files + 1)))
        elif how == "truncate":
            await db.run(f"TRUNCATE {table}" if db.name == "postgres" else f"DELETE FROM {table}")
        else:
            await db.run(f"DROP TABLE {table}")


async def cost(db: Any, shape: Any, how: str, files: int, grams: Any) -> dict[str, Any]:
    await fill(db, shape, files, grams)
    size = await db.size(shape.tables)
    await db.settle()
    mark = await db.log_mark()
    start = time.perf_counter()
    await db.begin()
    await reclaim(db, shape, how, files)
    await db.commit()
    took = time.perf_counter() - start
    after = await db.log_mark()
    out = {"ms": ms(took), "size": size, "wal": after[0] - mark[0], "wal_page_images": after[1] - mark[1]}
    if how == "drop":
        return out
    out["size_after"] = await db.size(shape.tables)
    if db.name == "postgres" and how == "delete":
        start = time.perf_counter()
        for table in shape.tables:
            await db.run(f"VACUUM {table}")
        swept = await db.log_mark()
        out |= {"vacuum_ms": ms(time.perf_counter() - start), "vacuum_wal": swept[0] - after[0]}
        out["size_after_vacuum"] = await db.size(shape.tables)
    for table in shape.tables:
        await db.run(f"DROP TABLE {table}")
    return out


async def timed(work: Any) -> float:
    start = time.perf_counter()
    await work
    return ms(time.perf_counter() - start)


async def waits(db: Any, shape: Any, how: str, files: int, grams: Any) -> dict[str, Any]:
    """An old reader holds its snapshot; the reclaim starts; then a new reader and a new writer arrive.

    `drop-rotated` is a rotation: the new reader and writer use the successor table, and the old one is dropped.
    """
    await fill(db, shape, files, grams)
    table = shape.tables[0]
    target = table
    if how == "drop-rotated":
        await db.run(f"CREATE TABLE successor (LIKE {table} INCLUDING ALL)")
        target = "successor"
    old, reader, writer = [await asyncpg.connect(DSN + DATABASE) for _ in range(3)]
    held = old.transaction(isolation="repeatable_read")
    await held.start()
    await old.fetchval(f"SELECT count(*) FROM {table}")
    _, (columns, rows) = next(iter(shape.encode([(10**6, grams[0])], 10**6).items()))

    async def write() -> None:
        async with writer.transaction():
            await writer.copy_records_to_table(target, records=rows, columns=columns)

    async def go() -> None:
        await db.begin()
        await reclaim(db, shape, "drop" if how.startswith("drop") else how, files)
        await db.commit()

    async def behind(work: Any) -> float:
        await asyncio.sleep(0.5)
        return await timed(work)

    async def release() -> None:
        await asyncio.sleep(HOLD)
        await held.commit()

    results = await asyncio.gather(
        timed(go()),
        behind(reader.fetchval(f"SELECT count(*) FROM (SELECT 1 FROM {target} LIMIT 1) x")),
        behind(write()),
        release(),
        return_exceptions=True,
    )
    names = ("reclaim_ms", "new_reader_ms", "new_writer_ms")
    out = {n: r if isinstance(r, float) else type(r).__name__ for n, r in zip(names, results, strict=False)}
    for conn in (old, reader, writer):
        await conn.close()
    for one in (*shape.tables, "successor"):
        await db.run(f"DROP TABLE IF EXISTS {one}")
    return out


async def lite_waits(db: Lite, shape: Any, how: str, files: int, grams: Any) -> dict[str, Any]:
    """The reclaim's transaction open: a reader on its own connection answers, and a writer is refused at once."""
    await fill(db, shape, files, grams)
    other = db.connect()
    other.execute("PRAGMA busy_timeout=0")
    start = time.perf_counter()
    await db.begin()
    await reclaim(db, shape, how, files)
    seen = other.execute(f"SELECT count(*) FROM {shape.tables[0]}").fetchone()[0]
    try:
        other.execute("BEGIN IMMEDIATE")
        refused = False
    except sqlite3.OperationalError:
        refused = True
    await db.commit()
    out = {"lock_held_ms": ms(time.perf_counter() - start), "reader_rows_during": seen, "writer_refused": refused}
    other.close()
    for table in shape.tables:
        await db.run(f"DROP TABLE IF EXISTS {table}")
    return out


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    _names, _bodies, grams = load()
    out: dict[str, Any] = {}
    db = Lite("reclaim") if engine == "sqlite" else await Pg.open()
    try:
        for shape, files in TIERS:
            one = out[f"{shape.name} {files}"] = {}
            for how in ("delete", "truncate", "drop"):
                one[how] = await cost(db, shape, how, files, grams)
            if engine == "postgres":
                for how in ("delete", "truncate", "drop-rotated"):
                    one[f"waits {how}"] = await waits(db, shape, how, files, grams)
            else:
                for how in ("delete", "drop"):
                    one[f"waits {how}"] = await lite_waits(db, shape, how, files, grams)
            print(engine, shape.name, one, flush=True)
        save(f"reclaim-{engine}", out)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
