"""Compare siblings under one existing parent with one existing parent per lane.

Run with --tag unique to the run. Each call is named, creates one file, and checks
the answer. No external retries or lock expiry tweaks.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from contextvars import ContextVar
from pathlib import Path as LocalPath
from time import monotonic

from fixture import checked, emit
from meter import Meter, distribution
from sqlalchemy import text

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

LANES = (1, 2, 4, 8, 16)
LANE = ContextVar("lane", default=0)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--save", type=LocalPath, required=True)
    parser.add_argument("--total", type=int, default=320)
    args = parser.parse_args()
    if args.total % max(LANES) or args.total <= 0:
        raise ValueError("Choose a positive multiple of 16")
    meter = Meter("hot")
    runs = []
    try:
        checked(await meter.store.first_touch())
        start_count = await _rows(meter)
        for index, lanes in enumerate(LANES):
            for shared in (True, False) if index % 2 else (False, True):
                row = await raced(meter, lanes, args.total, shared, args.tag)
                emit(row)
                runs.append(row)
                args.save.write_text(json.dumps(runs, indent=2) + "\n")
        if (await _rows(meter)) - start_count != sum(item["ok"] for item in runs):
            raise ValueError("Durable row count disagrees with successful calls")
    finally:
        await meter.store.close()


async def raced(meter: Meter, lanes: int, total: int, shared: bool, tag: str) -> dict:
    times = []
    errors = []
    ids = set()

    async def lane(i: int) -> None:
        LANE.set(i)
        caller = Authority.of(Principal(f"writer-{i}"))
        directory = "/hot" if shared else f"/shard/d{i:02}"
        for j in range(total // lanes):
            path = Path(f"{directory}/{tag}-{lanes:02}-{i:02}-{j:05}.txt")
            entries = [Entry(path=path, content="hot write")]
            start = monotonic()
            result = await meter.store.write(entries=entries, authority=caller)
            times.append(monotonic() - start)
            if result.success:
                checked(result, 1, "created")
                ids.add(str(result.rows[0].path))
            else:
                errors.append(str(result.errors[0].kind))

    meter.clear()
    start = monotonic()
    await asyncio.gather(*(lane(i) for i in range(lanes)))
    elapsed = monotonic() - start
    if len(ids) + len(errors) != total:
        raise ValueError((len(ids), len(errors)))
    return {
        "lanes": lanes,
        "parents": "one" if shared else "per-lane",
        "ok": len(ids),
        "errors": {e: errors.count(e) for e in sorted(set(errors))},
        "elapsed_s": round(elapsed, 4),
        "ok_s": round(len(ids) / elapsed, 2),
        "service_ms": distribution(times),
        "locks": meter.report(),
    }


async def _rows(meter: Meter) -> int:
    async with meter.store._host.session_factory() as session:
        result = await session.execute(text("SELECT count(*) FROM vfs_entries WHERE kind='file'"))
        return result.scalar_one()


if __name__ == "__main__":

    async def _bounded() -> None:
        async with asyncio.timeout(600):
            await main()

    asyncio.run(_bounded())
