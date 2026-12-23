"""Write cost, stored bytes and read cost of every shape as its fresh tier grows. One JSON per engine.

    uv run python run_shapes.py sqlite|postgres [--shapes name,name] [--sizes 100,1000,...] [--tag extra]

The tier grows by single-file writes, 50 to a transaction to save time; at each size every pattern is read
three times and the middle run kept, then writes of 1, 10, 100 and 1,000 files are measured each in a
transaction of its own. A shape stops growing when its tables pass the byte ceiling. `E-scan` is today's scan side.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

from common import (
    PATTERNS,
    RESULTS,
    add_common,
    base_counts,
    index_side,
    make_common,
    median_run,
    ms,
    plan_of,
    save,
    scan_side,
    verifier_of,
)
from corpus import load
from engines import Lite, Pg
from shapes import every_shape

CEILING = {"sqlite": 4_000_000_000, "postgres": 900_000_000}
WRITE_SAMPLES = ((1, 20), (10, 5), (100, 2), (1000, 1))
WRITES_AT = (2500, 10_000, 25_000)
GROWTH_TXN = 50


class Feed:
    """Files by entry id, 1 upward, the corpus repeated past its end."""

    def __init__(self) -> None:
        self.names, self.bodies, self.grams = load()

    def at(self, entry: int) -> int:
        return (entry - 1) % len(self.names)

    def write(self, first: int, count: int) -> tuple[list[tuple[int, Any]], list[str]]:
        places = [self.at(e) for e in range(first, first + count)]
        return [(e, self.grams[p]) for e, p in zip(range(first, first + count), places, strict=True)], [
            self.bodies[p] for p in places
        ]

    def common(self, first: int, last: int) -> list[tuple[int, str, str]]:
        return [(e, f"{self.names[self.at(e)]}#{e}", self.bodies[self.at(e)]) for e in range(first, last + 1)]


async def store(db: Any, rows: Any) -> None:
    for table, (columns, values) in rows.items():
        await db.insert(table, columns, values)


async def grow_common(db: Any, feed: Feed, state: dict[str, int], upto: int) -> None:
    while state["common"] < upto:
        last = min(upto, state["common"] + 1000)
        await db.begin()
        await add_common(db, feed.common(state["common"] + 1, last))
        await db.commit()
        state["common"] = last


async def sample_writes(db: Any, encode: Any, feed: Feed, first: int) -> tuple[dict[str, Any], int]:
    """Writes of each size, each its own transaction; Postgres's first follows a checkpoint."""
    out: dict[str, Any] = {}
    for size, samples in WRITE_SAMPLES:
        await db.settle()
        seen = []
        for _ in range(samples):
            write, bodies = feed.write(first, size)
            start = time.perf_counter()
            rows = encode(write, first, bodies)
            coded = time.perf_counter() - start
            before = await db.log_mark()
            db.stats.clear()
            start = time.perf_counter()
            await db.begin()
            await store(db, rows)
            stored = time.perf_counter() - start
            await db.commit()
            took = time.perf_counter() - start
            stats = dict(db.stats)
            after = await db.log_mark()
            seen.append(
                {
                    "encode_ms": ms(coded),
                    "store_ms": ms(stored),
                    "ms": ms(took),
                    "wal": after[0] - before[0],
                    "wal_page_images": after[1] - before[1],
                    "payload": sum(len(v) if isinstance(v, bytes | str) else 4 for _, r in rows.values() for t in r for v in t if not isinstance(v, list)),
                    **stats,
                }
            )
            first += size
        keys = seen[0]
        out[str(size)] = {
            "samples": samples,
            "first": seen[0],
            "mean": {k: round(sum(s.get(k, 0) for s in seen) / samples, 2) for k in keys},
            "median_ms": sorted(s["ms"] for s in seen)[samples // 2],
        }
    if db.name == "sqlite":
        await db.run("PRAGMA wal_autocheckpoint=1000")
    return out, first


async def read_all(db: Any, shape: Any, df: dict[int, int]) -> dict[str, Any]:
    out = {}
    for name in PATTERNS:
        verifier = verifier_of(name)
        groups = plan_of(verifier)
        if groups is None or shape is None:
            if shape is None:
                out[name] = median_run([await scan_side(db, verifier) for _ in range(3)])
            continue
        out[name] = median_run([await index_side(db, shape, groups, df, verifier) for _ in range(3)])
        out[name]["groups"] = len(groups)
    return out


async def one_shape(db: Any, feed: Feed, state: dict[str, int], shape: Any, sizes: list[int], df: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if shape is not None:
        shape.engine = db.name
        for sql in shape.ddl(db.name):
            await db.run(sql)
    first, tables = 1, shape.stored(db.name) if shape else ["entries", "content"]
    for size in sizes:
        start = time.perf_counter()
        while shape is not None and first <= size:
            await db.begin()
            for _ in range(min(GROWTH_TXN, size - first + 1)):
                write, bodies = feed.write(first, 1)
                await store(db, shape.encode(write, first, bodies))
                first += 1
            await db.commit()
        held = first - 1 if shape else size
        await grow_common(db, feed, state, held)
        if db.name == "postgres":
            await db.run("ANALYZE")
        stored = await db.size(tables)
        at: dict[str, Any] = {"files": held, "bytes": stored, "bytes_per_file": stored // (held if shape else state["common"])}
        at["grow_s"] = round(time.perf_counter() - start, 1)
        if shape is None:
            # The common tables hold more than `size` files when another shape grew past it.
            await db.run(f"UPDATE entries SET encoded = (id > {size})")
        at["reads"] = await read_all(db, shape, df)
        if shape is not None and size in WRITES_AT:
            at["writes"], first = await sample_writes(db, shape.encode, feed, first)
        out[str(size)] = at
        print(db.name, shape.name if shape else "E-scan", size, stored, at["grow_s"], flush=True)
        if stored > CEILING[db.name]:
            out["stopped"] = f"past {CEILING[db.name]} bytes at {size}"
            break
    if shape is not None:
        for table in shape.tables:
            await db.run(f"DROP TABLE {table}")
    return out


async def body_writes(db: Any, feed: Feed, state: dict[str, int]) -> dict[str, Any]:
    """The write every shape rides on: the entry row and the body row alone."""

    def encode(write: Any, write_id: int, bodies: Any) -> Any:
        names = [f"w/{e}" for e, _ in write]
        entries = [(e, n, n, "c", len(b), 1, False) for (e, _), n, b in zip(write, names, bodies, strict=True)]
        columns = ("id", "path", "name", "ext", "size_bytes", "version", "encoded")
        return {
            "entries": (columns, entries),
            "content": (("id", "content"), [(e, b) for (e, _), b in zip(write, bodies, strict=True)]),
        }

    out, state["common"] = await sample_writes(db, encode, feed, state["common"] + 1)
    state["common"] -= 1
    return out


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    parser.add_argument("--shapes", default="")
    parser.add_argument("--sizes", default="100,1000,2500,10000,25000")
    parser.add_argument("--tag", default="")
    args = parser.parse_args()
    feed = Feed()
    df = base_counts(feed.grams)
    shapes: dict[str, Any] = {"E-scan": None, **every_shape()}
    chosen = args.shapes.split(",") if args.shapes else list(shapes)
    sizes = [int(s) for s in args.sizes.split(",")]
    label = f"shapes-{args.engine}{args.tag}"
    db = Lite(label) if args.engine == "sqlite" else await Pg.open()
    path = RESULTS / f"{label}.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    state = {"common": 0}
    try:
        await make_common(db)
        out["plans"] = {n: [len(g) for g in plan_of(verifier_of(n)) or []] for n in PATTERNS}
        for name in chosen:
            if name == "E-scan":
                continue
            out[name] = await one_shape(db, feed, state, shapes[name], sizes, df)
            save(label, out)
        if "E-scan" in chosen:
            out["E-scan"] = await one_shape(db, feed, state, None, sizes, df)
            out["body-write"] = await body_writes(db, feed, state)
            save(label, out)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
