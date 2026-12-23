"""The combined write and the search, for each lexical shape, into tiers of 100 to 10,000 files.

    uv run python run_tier.py sqlite|postgres [shape ...]

At each stop: every query kind is asked, then 60 warm-up and 80 measured single-file writes go in, half of them of 3.5
to 4.7 KB and half of 8 to 12 KB, each its own transaction. On Postgres eight more writes each follow a CHECKPOINT.
The body alone, and body with chunks, are measured under the shape ``none``. The files a measured write adds count
towards the next stop, and every shape gets the same files under the same ids.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from collections import Counter
from typing import Any

from data import RESULTS, TIER, load
from kit import Mint, commit_write, fill, opened, rows_of, schema, settle
from shapes import SHAPES, Shape, ceiling, weight

from vfs.models.lexical import idf, score_blocks

ENGINE = sys.argv[1] if sys.argv[1:] else ""
STOPS = (100, 500, 1_000, 2_500, 10_000)
WRITE_STOPS = (100, 1_000, 2_500, 10_000)
AVG_DL = 227.0
DEPTH, NAMED = 25_000, 1_000


def query_sets(files: list) -> tuple[dict[str, list[list[str]]], dict[str, float]]:
    """Eight queries a kind, from the first 2,500 files' document counts, and each term's weight under them."""
    df = Counter(t for f in files[:2_500] for p in f.pieces for t in p.tfs)
    chunks = sum(len(f.pieces) for f in files[:2_500])
    rare = sorted(t for t in {t for f in files[:100] for p in f.pieces for t in p.tfs} if 2 <= df[t] <= 20)
    rare = rare[:: max(1, len(rare) // 60)]
    ranked = [t for t, _ in df.most_common(600)]
    common, middling = ranked[:24], ranked[150:600:7]
    kinds = {
        "rare-1": [[rare[i]] for i in range(8)],
        "common-1": [[common[i]] for i in range(8)],
        "one-rare-3": [[rare[8 + i], common[2 * i], common[2 * i + 1]] for i in range(8)],
        "common-3": [common[i * 3 : i * 3 + 3] for i in range(8)],
        "mixed-8": [[*rare[16 + 2 * i : 18 + 2 * i], *middling[3 * i : 3 * i + 3], *common[i : i + 3]] for i in range(8)],
    }
    return kinds, {t: idf(df[t], chunks) for group in kinds.values() for q in group for t in q}


NAME = (
    "SELECT c.id, e.entry_id, e.path, e.owner_id, e.everyone_level, e.index_stamp FROM vfs_chunks c"
    " JOIN vfs_entries e ON e.entry_id = c.entry_id WHERE NOT e.encoded AND e.deleted_at IS NULL AND c.id"
)


async def searched(db: Any, shape: Shape, terms: list[str], idfs: list[float]) -> tuple[dict[str, float], list]:
    bounds = [ceiling(v) for v in idfs]
    db.stats.clear()
    marks = [time.perf_counter()]
    rows = await shape.fetch(db, terms)
    marks.append(time.perf_counter())
    spent = dict(db.stats)
    blocks = shape.blocks(rows, terms, bounds)
    marks.append(time.perf_counter())
    ranked = score_blocks(blocks, idfs, AVG_DL, DEPTH)
    marks.append(time.perf_counter())
    named = {r[0]: r for r in await db.fetch_in(NAME, [c for c, _ in ranked[:NAMED]])} if ranked else {}
    top = [(c, round(s, 9)) for c, s in ranked if c in named][:10]
    marks.append(time.perf_counter())
    fetch, make, score, name = ((b - a) * 1e3 for a, b in zip(marks, marks[1:], strict=False))
    took = {"total": sum((fetch, make, score, name)), "fetch": fetch, "shape": make, "score": score, "name": name}
    return took | {"statements": db.stats["statements"], "rows": spent["rows"], "bytes": spent["bytes"]}, top


async def asked(db: Any, shape: Shape, kinds: dict, idfs: dict[str, float]) -> tuple[dict, dict]:
    out, tops = {}, {}
    for kind, queries in kinds.items():
        runs = []
        tops[kind] = []
        for terms in queries:
            tries = [await searched(db, shape, terms, [idfs[t] for t in terms]) for _ in range(4)]
            runs.append(min((t for t, _ in tries), key=lambda t: t["total"]))
            tops[kind].append(tries[0][1])
        out[kind] = {k: round(statistics.median(r[k] for r in runs), 2) for k in runs[0]}
    return out, tops


async def written(db: Any, shape: Shape, mint: Mint, take: Any, parts: str) -> dict[str, Any]:
    """The 60 warm-up and 80 measured writes, then on Postgres eight that each follow a checkpoint."""
    out: dict[str, Any] = {}
    await settle(db)
    start = await db.log_mark()
    for file in take("any", 60):
        await commit_write(db, rows_of(ENGINE, shape, mint.new(file), parts))
    for label in ("median", "mean"):
        took, encode, rows, binds, statements, size = [], [], 0, 0, 0, 0
        files = take(label, 40)
        mark = await db.log_mark()
        for file in files:
            begun = time.perf_counter()
            made = rows_of(ENGINE, shape, mint.new(file), parts)
            encode.append((time.perf_counter() - begun) * 1e3)
            took.append(await commit_write(db, made))
            statements += len(made)
            rows += sum(len(r) for _, _, r in made)
            binds += sum(len(c) * len(r) for _, c, r in made)
            size += sum(weight(r) for _, _, r in made)
        after = await db.log_mark()
        n = len(files)
        took.sort()
        out[label] = {
            "file_bytes": round(sum(len(f.body.encode()) for f in files) / n),
            "statements": round(statements / n, 1),
            "rows": round(rows / n, 1),
            "binds": round(binds / n),
            "payload": round(size / n),
            "wal": round((after[0] - mark[0]) / n),
            "wal_images": round((after[1] - mark[1]) / n),
            "ms_p50": round(took[n // 2], 3),
            "ms_p95": round(took[n * 95 // 100], 3),
            "encode_ms": round(statistics.median(encode), 3),
        }
    after = await db.log_mark()
    out["wal_mean_of_140_after_checkpoint"] = round((after[0] - start[0]) / 140)
    if ENGINE == "postgres":
        logged, took = [], []
        for file in take("median", 8):
            made = rows_of(ENGINE, shape, mint.new(file), parts)
            await db.run("CHECKPOINT")
            mark = await db.log_mark()
            took.append(await commit_write(db, made))
            logged.append((await db.log_mark())[0] - mark[0])
        out["after_checkpoint"] = {"wal": round(statistics.mean(logged)), "ms": round(statistics.median(took), 3)}
    return out


async def sustained(db: Any, shape: Shape, mint: Mint, take: Any) -> dict[str, float]:
    """SQLite alone: 200 writes back to back with the engine's own checkpointing on, as a store runs."""
    made = [rows_of(ENGINE, shape, mint.new(f)) for f in take("any", 200)]
    await settle(db)
    db.db.execute("PRAGMA wal_autocheckpoint=1000")
    begun = time.perf_counter()
    took = sorted([await commit_write(db, rows) for rows in made])
    spent = time.perf_counter() - begun
    db.db.execute("PRAGMA wal_autocheckpoint=0")
    return {
        "per_second": round(200 / spent, 1),
        "hold_p50": round(took[100], 3),
        "hold_p99": round(took[197], 3),
        "hold_max": round(took[-1], 3),
    }


async def grams(db: Any, shape: Shape) -> dict[str, float]:
    """Grep's nomination over the gram signatures: a fixed ten-gram test, on Postgres in the engine."""
    table = "fresh_file" if shape.merged else "fresh_grams"
    took = []
    for _ in range(7):
        begun = time.perf_counter()
        if ENGINE == "postgres":
            test = " AND ".join(f"get_bit(bits, ({h}::bigint >> (32 - lg))::int) = 1" for h in range(7, 1 << 32, 429496729))
            await db.fetch(f"SELECT entry FROM {table} WHERE {test}")
        else:
            await db.fetch(f"SELECT entry, lg, bits FROM {table}")
        took.append((time.perf_counter() - begun) * 1e3)
    return {"gram_nominate_ms": round(statistics.median(took), 2)}


async def one(shape: Shape, parts: str, label: str, files: list, kinds: dict, idfs: dict) -> tuple[dict, dict]:
    db = await opened(ENGINE)
    out: dict[str, Any] = {}
    tops: dict[str, Any] = {}
    try:
        await schema(db, shape)
        mint = Mint()
        tier = iter(files[:TIER])
        spare = files[TIER:]
        pools = {
            "median": iter([f for f in spare if 3_500 <= len(f.body.encode()) <= 4_700] * 3),
            "mean": iter([f for f in spare if 8_000 <= len(f.body.encode()) <= 12_000] * 3),
            "any": iter(spare),
        }
        held = 0

        def take(pool: str, count: int) -> list:
            nonlocal held
            held += count
            return [next(pools[pool]) for _ in range(count)]

        for stop in STOPS:
            await fill(db, shape, [mint.new(next(tier)) for _ in range(stop - held)])
            held = stop
            await settle(db)
            here = out[str(stop)] = {}
            tables = [t for t in (*shape.tables, "vfs_chunks") if t]
            here["size"] = {t: await db.size([t]) for t in tables}
            here |= await grams(db, shape)
            if shape.name != "none":
                here["search"], tops[str(stop)] = await asked(db, shape, kinds, idfs)
            if stop in WRITE_STOPS:
                here["write"] = await written(db, shape, mint, take, parts)
                if ENGINE == "sqlite" and stop == 2_500:
                    here["sustained"] = await sustained(db, shape, mint, take)
            print(ENGINE, label, stop, json.dumps(here), flush=True)
    finally:
        await db.close()
    return out, tops


async def main() -> None:
    files = load()
    kinds, idfs = query_sets(files)
    kept = RESULTS / f"tier-{ENGINE}.json"
    report = json.loads(kept.read_text()) if kept.exists() else {}
    report["queries"] = kinds
    runs = [("body", "b", "none"), ("body+chunks", "bc", "none"), *((n, "bcgl", n) for n in SHAPES)]
    seen: dict[str, Any] = {}
    for label, parts, name in runs:
        if sys.argv[2:] and label not in sys.argv[2:]:
            continue
        shape = SHAPES[name]
        report[label], tops = await one(shape, parts, label, files, kinds, idfs)
        if tops:
            seen[label] = tops
            first = next(iter(seen))
            report[label]["same_top_ten_as"] = {first: tops == seen[first]}
            print(label, "top tens equal to", first, tops == seen[first], flush=True)
        kept.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
