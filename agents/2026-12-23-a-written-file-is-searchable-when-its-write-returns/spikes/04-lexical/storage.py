"""What each shape stores per write and reads per query, on SQLite or Postgres.

    uv run python storage.py sqlite|postgres [shape ...]

For each shape alone in a fresh database: fill the tier file by file to 100, 1,000, 2,500, 10,000 and 25,000 files
(Postgres stops at 10,000 for the server's memory), query it at every stop, and at 2,500 time write calls of 1, 10,
100 and 1,000 files taken from files not yet in the tier, then a fold's delete of a tenth of the tier.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from collections import Counter

from common import RAW, corpus, counted, save, split
from kit import opened, wal_of
from shapes import SHAPES, Written, as_blocks, corpus_totals, fetch, overlay, payload, rows_for, scored, store
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession
from ulid import ULID

from vfs.offload import CONTENT_BYTE_BUDGET

ENGINE = sys.argv[1]
STOPS = (100, 1_000, 2_500, 10_000, 25_000)
CALLS = {1: 30, 10: 10, 100: 5, 1_000: 1}


def prepared() -> list[Written]:
    files = corpus()
    out, chunk_id = [], 0
    for number, (file, texts) in enumerate(zip(files, split(files), strict=True), 1):
        held = []
        for piece in texts:
            chunk_id += 1
            held.append((chunk_id, counted(piece)))
        out.append(Written(number, str(ULID()), file, held))
    return out


async def size(engine, shape: str) -> int:
    async with engine.begin() as connection:
        if ENGINE == "sqlite":
            pages = (await connection.execute(text("PRAGMA page_count"))).scalar_one()
            return pages * 16384
        return (await connection.execute(text(f"select pg_total_relation_size('{shape}')"))).scalar_one()


def query_sets(files: list[Written]) -> dict[str, list[list[str]]]:
    """Rare terms (2 to 20 chunks of the first 2,500 files, held by the first 100) and the commonest, 1, 3 and 8 each."""
    df = Counter(t for w in files[:2_500] for _id, d in w.docs for t in d.tfs)
    rare = sorted(t for t in {t for w in files[:100] for _id, d in w.docs for t in d.tfs} if 2 <= df[t] <= 20)
    rare = rare[:: max(1, len(rare) // 80)]
    common = [t for t, _n in df.most_common(8)]
    out = {f"rare-{n}": [rare[i * n : i * n + n] for i in range(10)] for n in (1, 3, 8)}
    out |= {f"common-{n}": [common[:n]] for n in (1, 3, 8)}
    return out | {"mixed-3": [[common[i], *rare[2 * i : 2 * i + 2]] for i in range(8)]}


async def queried(session, shape: str, terms: list[str], sizes: dict[int, int]) -> dict[str, float]:
    best = None
    for _ in range(3):
        begun = time.perf_counter()
        if shape == "body":
            statements, count, received, blocks = await overlay(session, terms, sizes, CONTENT_BYTE_BUDGET)
            fetched = shaped = time.perf_counter()
        else:
            statements, rows = await fetch(session, shape, terms, sizes)
            fetched = time.perf_counter()
            blocks, _counts = as_blocks(shape, rows, terms)
            shaped = time.perf_counter()
            count, received = len(rows), payload(rows)
        begun_score = time.perf_counter()
        scored(blocks, len(terms))
        score = time.perf_counter() - begun_score
        took = {
            "statements": statements,
            "rows": count,
            "bytes": received,
            "fetch_ms": (fetched - begun) * 1e3,
            "shape_ms": (shaped - fetched) * 1e3,
            "score_ms": score * 1e3,
        }
        if best is None or took["fetch_ms"] + took["shape_ms"] < best["fetch_ms"] + best["shape_ms"]:
            best = took
    return best


async def main() -> None:
    files = prepared()
    queries = query_sets(files)
    kept = RAW / f"storage_{ENGINE}.json"
    report: dict[str, object] = json.loads(kept.read_text()) if kept.exists() else {}
    report["queries"] = queries
    for shape in sys.argv[2:] or ("docs", "chunks", "loose", "block", "forward", "body"):
        engine = await opened(ENGINE, (shape,))
        entry: dict[str, object] = {}
        report[shape] = entry
        done = 0
        reserve = files[2_500:]
        async with AsyncSession(engine) as session:
            for stop in STOPS:
                if ENGINE == "postgres" and stop > 10_000:
                    continue
                for at in range(done, stop, 500):
                    rows = [r for w in files[at : min(at + 500, stop)] for r in rows_for(shape, [w])]
                    await store(session, shape, rows)
                    await session.commit()
                done = stop
                if ENGINE == "postgres":
                    await session.execute(text(f"analyze {shape}"))
                else:
                    await session.commit()
                    await session.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
                await session.commit()
                held: dict[str, object] = {"table_bytes": None}
                if shape == "docs":
                    begun = time.perf_counter()
                    n, total = await corpus_totals(session)
                    held["totals"] = {"chunks": n, "tokens": total, "ms": (time.perf_counter() - begun) * 1e3}
                elif shape != "chunks":
                    sizes = {w.number: len(w.file.body) for w in files[:stop]}
                    for name, group in queries.items():
                        runs = [await queried(session, shape, terms, sizes) for terms in group]
                        held[name] = {k: round(statistics.median(r[k] for r in runs), 2) for k in runs[0]}
                await session.commit()
                held["table_bytes"] = await size(engine, shape) if ENGINE == "sqlite" else None
                if ENGINE == "postgres":
                    held["table_bytes"] = (
                        await session.execute(text(f"select pg_total_relation_size('{shape}')"))
                    ).scalar_one()
                    await session.commit()
                entry[str(stop)] = held
                print(ENGINE, shape, stop, held, flush=True)
                if stop == 2_500:
                    entry["writes"] = await writes(session, engine, shape, reserve)
                    entry["fold"] = await fold(session, engine, shape, files[:250])
                    print(ENGINE, shape, "writes", entry["writes"], entry["fold"], flush=True)
                    await store(session, shape, [r for w in files[:250] for r in rows_for(shape, [w])])
                    await session.commit()
        await engine.dispose()
        save(f"storage_{ENGINE}.json", report)


async def writes(session, engine, shape: str, reserve: list[Written]) -> dict[str, object]:
    """Write calls into the tier at 2,500 files, each its own transaction, their rows removed after."""
    median = [w for w in reserve if 3_500 <= len(w.file.body) <= 4_700][:30]
    out: dict[str, object] = {}
    groups = {f"calls_of_{n}": [reserve[i * n : (i + 1) * n] for i in range(m)] for n, m in CALLS.items()}
    groups["calls_of_1_median_file"] = [[w] for w in median]
    if ENGINE == "sqlite":
        await session.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
        await session.commit()
    for name, calls in groups.items():
        await session.execute(text("select 1"))
        await session.commit()
        rows_total = bytes_total = 0
        build = spent = 0.0
        before = await wal_of(ENGINE, session)
        for call in calls:
            begun = time.perf_counter()
            rows = rows_for(shape, call)
            built = time.perf_counter()
            await store(session, shape, rows)
            await session.commit()
            spent += time.perf_counter() - built
            build += built - begun
            rows_total += len(rows)
            bytes_total += payload(rows)
        after = await wal_of(ENGINE, session)
        files = sum(len(c) for c in calls)
        out[name] = {
            "calls": len(calls),
            "files": files,
            "rows_per_file": round(rows_total / files, 1),
            "payload_per_file": round(bytes_total / files),
            **{f"{k}_per_file": round((after[k] - before.get(k, 0)) / files, 1) for k in after},
            "build_ms_per_call": round(build / len(calls) * 1e3, 2),
            "store_ms_per_call": round(spent / len(calls) * 1e3, 2),
        }
        await removed(session, shape, [w for call in calls for w in call])
    return out


async def removed(session, shape: str, written: list[Written]) -> None:
    table = SHAPES[shape]
    column = {"loose": "chunk_id", "block": "seq", "docs": "chunk_id", "forward": "chunk_id"}.get(shape, "id")
    keys = [w.number for w in written] if shape == "body" else [chunk_id for w in written for chunk_id, _d in w.docs]
    for at in range(0, len(keys), 30_000):
        await session.execute(delete(table).where(table.c[column].in_(keys[at : at + 30_000])))
    await session.commit()


async def fold(session, engine, shape: str, written: list[Written]) -> dict[str, float]:
    """A tenth of the tier removed by its chunk ids, as a fold removes what it covered."""
    before = await wal_of(ENGINE, session)
    begun = time.perf_counter()
    await removed(session, shape, written)
    spent = time.perf_counter() - begun
    after = await wal_of(ENGINE, session)
    return {"files": len(written), "ms": round(spent * 1e3, 1), **{k: after[k] - before[k] for k in after}}


asyncio.run(main())
