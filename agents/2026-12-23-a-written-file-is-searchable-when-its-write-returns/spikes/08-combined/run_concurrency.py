"""1, 8 and 16 Postgres writers of distinct files: writes a second, latency, and what a session waits on.

    uv run python run_concurrency.py [shape ...]

Each run starts from a tier of 2,500 files and lasts 5 seconds; three rounds a cell, the middle round reported. The
writers sit in up to four client processes, and every row is built before the clock starts, so the client only sends.
A sampler reads ``pg_stat_activity`` and ``pg_locks`` about every 10 ms, as study 03 did.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import multiprocessing as mp
import sys
import time
from collections import Counter
from typing import Any

import asyncpg
from data import RESULTS, TIER, load
from kit import DSN, Mint, Statements, fill, opened, rows_of, schema, settle
from shapes import SHAPES

SECONDS, ROUNDS, HELD = 5.0, 3, 2_500
BUDGET = {1: 6_000, 8: 20_000, 16: 20_000}
SAMPLE = """SELECT coalesce(wait_event_type || ':' || wait_event, 'running') FROM pg_stat_activity
WHERE datname = current_database() AND state = 'active' AND pid <> pg_backend_pid()"""


async def loop(conn: Any, feed: Any, until: float, times: list[float]) -> None:
    send = Statements()
    for rows in feed:
        if (start := time.perf_counter()) >= until:
            return
        async with conn.transaction():
            await send.send("postgres", conn, rows)
        times.append(time.perf_counter() - start)
    raise RuntimeError("the prepared writes ran out before the clock")


def client(writers: int, prepared: list, ready: Any, go: Any, out: Any) -> None:
    async def run() -> None:
        conns = [await asyncpg.connect(DSN) for _ in range(writers)]
        times: list[float] = []
        ready.release()
        go.wait()
        until = time.perf_counter() + SECONDS
        feed = iter(prepared)
        await asyncio.gather(*(loop(c, feed, until, times) for c in conns))
        for conn in conns:
            await conn.close()
        out.put(times)

    asyncio.run(run())


async def watch(until: float, seen: Counter[str]) -> None:
    conn = await asyncpg.connect(DSN)
    while time.perf_counter() < until:
        seen.update(row[0] for row in await conn.fetch(SAMPLE))
        seen["ungranted locks"] += await conn.fetchval("SELECT count(*) FROM pg_locks WHERE NOT granted")
        seen["samples"] += 1
        await asyncio.sleep(0.01)
    await conn.close()


async def cell(label: str, parts: str, shape: Any, files: list, spare: list, writers: int, rate: list[float]) -> dict:
    db = await opened("postgres")
    try:
        await schema(db, shape)
        mint = Mint()
        await fill(db, shape, [mint.new(f) for f in files])
        await settle(db)
        clients = min(4, writers)
        # Enough prepared writes for the clock: half again what the last round used, or the cap.
        count = min(BUDGET[writers], int(max(rate) * SECONDS * 1.6) + 400) if rate else BUDGET[writers]
        made = [rows_of("postgres", shape, mint.new(f), parts) for f in itertools.islice(itertools.cycle(spare), count)]
        ready, go, out = mp.Semaphore(0), mp.Event(), mp.Queue()
        procs = [
            mp.Process(target=client, args=(writers // clients, made[i::clients], ready, go, out)) for i in range(clients)
        ]
        for p in procs:
            p.start()
        for _ in procs:
            ready.acquire()
        await db.run("CHECKPOINT")
        before = await db.db.fetchval("SELECT wal_bytes FROM pg_stat_wal")
        seen: Counter[str] = Counter()
        go.set()
        await watch(time.perf_counter() + SECONDS, seen)
        times = sorted(itertools.chain.from_iterable([out.get(timeout=30) for _ in procs]))
        for p in procs:
            p.join(30)
        await asyncio.sleep(0.5)
        after = await db.db.fetchval("SELECT wal_bytes FROM pg_stat_wal")
        return {
            "writes": len(times),
            "per_second": round(len(times) / SECONDS, 1),
            "p50_ms": round(times[len(times) // 2] * 1e3, 2),
            "p99_ms": round(times[len(times) * 99 // 100] * 1e3, 2),
            "wal_per_write": round(int(after - before) / len(times)),
            "waits": dict(seen.most_common(9)),
        }
    finally:
        await db.close()


async def main() -> None:
    files = load()
    tier, spare = files[:HELD], files[TIER:]
    kept = RESULTS / "concurrency-postgres.json"
    report = json.loads(kept.read_text()) if kept.exists() else {}
    runs = [("body", "b", "none"), *((n, "bcgl", n) for n in SHAPES)]
    rounds: dict[tuple[str, int], list[dict]] = {}
    for turn in range(ROUNDS):
        for label, parts, name in runs if turn % 2 == 0 else reversed(runs):
            if sys.argv[1:] and label not in sys.argv[1:]:
                continue
            for writers in (1, 8, 16):
                held = rounds.setdefault((label, writers), [])
                got = await cell(label, parts, SHAPES[name], tier, spare, writers, [r["per_second"] for r in held])
                held.append(got)
                print(turn, label, writers, got, flush=True)
                middle = sorted(held, key=lambda r: r["per_second"])[len(held) // 2]
                every = [r["per_second"] for r in held]
                report.setdefault(label, {})[str(writers)] = {**middle, "rounds": every}
                kept.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    mp.set_start_method("fork")
    asyncio.run(main())
