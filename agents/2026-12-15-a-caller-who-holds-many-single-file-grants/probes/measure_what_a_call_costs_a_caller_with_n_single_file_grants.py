"""What each verb call costs ben as the number of single-file grants he holds grows, cold and warm.

Run from the repository root after ``build_the_corpus.py`` has built the world:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_a_call_costs_a_caller_with_n_single_file_grants.py sqlite many_grants_1m 1000000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_a_call_costs_a_caller_with_n_single_file_grants.py postgres many_grants_1m 1000000

For each N it brings ben's one-file grants up to N through the public ``grant`` verb, then runs every
call as ben. *Cold* empties the storage's rights cache before each run, so the call resolves ben's
rights from the rows; *warm* runs after a call that filled it. Statements, bind values, bind bytes and
SQL text bytes come from a listener on the storage's engine; transaction control is not counted. Wall
times are medians over the runs (research only, never a test). The time spent inside
``resolve_authority`` and inside ``Visibility.road`` is measured by wrapping both at run time. The
cache entry's weight is read off the cache. Nothing in ``src/`` is changed. Results go to a JSON file
in the scratch directory and a Markdown table on stdout. The script carries its own deadline.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import rights as rights_module

DEADLINE_SECONDS = 4 * 3600
NS = tuple(int(n) for n in os.environ.get("PROBE_NS", "0,10,100,1000,5000,10000,50000").split(","))
TIMERS: dict[str, float] = {"compile": 0.0, "road": 0.0}


def _instrument() -> None:
    original_resolve = backend_module.resolve_authority
    original_road = rights_module.Visibility.road

    async def timed_resolve(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return await original_resolve(*args, **kwargs)
        finally:
            TIMERS["compile"] += time.perf_counter() - started

    async def timed_road(self: Any, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return await original_road(self, *args, **kwargs)
        finally:
            TIMERS["road"] += time.perf_counter() - started

    backend_module.resolve_authority = timed_resolve
    rights_module.Visibility.road = timed_road


def _clear(storage: Any) -> None:
    storage._rights._cached.clear()
    storage._rights._held = 0


async def _ben_shares(storage: Any) -> int:
    async with storage.engine.connect() as conn:
        found = await conn.execute(
            text("SELECT count(*) FROM vfs_grants WHERE principal_id = 'ben' AND path_prefix != '/home/ben'")
        )
        return int(found.scalar_one())


async def run_call(fs: Any, storage: Any, counter: world.Counter, call: Any, *, cold: bool, runs: int) -> dict[str, Any]:
    """*runs* timed runs of *call*; the counts and the two inner timers of the last run."""
    samples: list[float] = []
    inner: dict[str, float] = {}
    answer = None
    if not cold:
        await call()
    for _ in range(runs):
        if cold:
            _clear(storage)
        TIMERS["compile"] = TIMERS["road"] = 0.0
        counter.reset()
        counter.armed = True
        started = time.perf_counter()
        answer = await call()
        samples.append(time.perf_counter() - started)
        counter.armed = False
        inner = {k: round(v * 1000, 2) for k, v in TIMERS.items()}
    assert answer is not None
    rows = len(answer) if hasattr(answer, "__len__") else None
    hard = [str(e.kind) for e in answer.errors if "unavailable" not in str(e.kind)]
    return {
        "ms": world.median_ms(samples),
        "min_ms": round(min(samples) * 1000, 2),
        "rows": rows,
        "success": answer.success,
        "errors": hard[:3],
        **counter.summary(),
        "compile_ms": inner["compile"],
        "road_ms": inner["road"],
    }


async def main(engine: str, name: str, total: int) -> None:
    url = world.pg_url(name) if engine == "postgres" else world.sqlite_url(name)
    _instrument()
    fs, storage = world.open_fs(url)
    counter = world.Counter()
    counter.attach(storage)
    order = world.shared_order(total)
    shared = order[0]
    leaf = shared.rsplit("/", 1)[0]
    project = leaf.rsplit("/", 1)[0]
    results: dict[str, Any] = {"engine": engine, "name": name, "total": total, "shared": shared, "by_n": {}}
    out = Path(world.SCRATCH) / f"baseline_{engine}_{name}{os.environ.get('PROBE_SUFFIX', '')}.json"
    stamp = [0]

    def fresh() -> str:
        stamp[0] += 1
        return f"/home/ben/w/new_{time.time_ns()}_{stamp[0]}.md"

    calls = {
        "stat shared file": lambda: fs.stat(path=shared, authority=world.BEN),
        "read shared file": lambda: fs.read(path=shared, authority=world.BEN),
        "ls dir holding it": lambda: fs.ls(path=leaf, authority=world.BEN),
        "ls its project dir": lambda: fs.ls(path=project, authority=world.BEN),
        "ls /home": lambda: fs.ls(path="/home", authority=world.BEN),
        "ls /home/ben": lambda: fs.ls(path="/home/ben", authority=world.BEN),
        "glob **/s3/f0.md": lambda: fs.glob("**/s3/f0.md", authority=world.BEN),
        "grep needle": lambda: fs.grep("needle", authority=world.BEN),
        "search needle": lambda: fs.search("needle", authority=world.BEN),
        "search needle lantern": lambda: fs.search("needle lantern", authority=world.BEN),
        "write own home": lambda: fs.write(path=fresh(), content="ben writes", parents=True, authority=world.BEN),
    }
    try:
        await fs.stat(path="/home", authority=world.SYSTEM)
        for n in NS:
            have = await _ben_shares(storage)
            started = time.perf_counter()
            for path in order[have:n]:
                answer = await fs.grant(path, "ben", "read", authority=world.SYSTEM)
                assert answer.success, answer.errors
            for path in order[n : have + 1]:
                await fs.revoke(path, "ben", authority=world.SYSTEM)
            assert await _ben_shares(storage) == n, "ben's shares are not the first N of the shuffle"
            grant_seconds = time.perf_counter() - started
            heavy = n >= 10_000
            cold_runs, warm_runs = (3, 5) if heavy else (5, 9)
            if "PROBE_RUNS" in os.environ:
                cold_runs, warm_runs = (int(r) for r in os.environ["PROBE_RUNS"].split(","))
            row: dict[str, Any] = {"grants_added_s": round(grant_seconds, 1), "calls": {}}
            skipped = set(filter(None, os.environ.get("PROBE_SKIP", "").split(",")))
            for label, call in calls.items():
                if label in skipped:
                    continue
                cold = await run_call(fs, storage, counter, call, cold=True, runs=cold_runs)
                warm = await run_call(fs, storage, counter, call, cold=False, runs=warm_runs)
                row["calls"][label] = {"cold": cold, "warm": warm}
                print(f"N={n} {label}: cold {cold['ms']} ms ({cold['statements']} st, {cold['binds']} binds, "
                      f"{cold['bind_bytes']} B, compile {cold['compile_ms']} road {cold['road_ms']}) | warm {warm['ms']} ms "
                      f"({warm['statements']} st, {warm['binds']} binds, road {warm['road_ms']}) rows={warm['rows']}",
                      flush=True)
            cached = storage._rights._cached.get(("ben",))
            row["cache_weight_bytes"] = None if cached is None else cached.weight
            # One rights change: a grant to ben of one more file, then the next call; then its revoke.
            extra = order[n]
            counter.reset()
            counter.armed = True
            started = time.perf_counter()
            granted = await fs.grant(extra, "ben", "read", authority=world.SYSTEM)
            grant_ms = (time.perf_counter() - started) * 1000
            counter.armed = False
            row["grant one more"] = {"ms": round(grant_ms, 2), "success": granted.success, **counter.summary()}
            TIMERS["compile"] = 0.0
            counter.reset()
            counter.armed = True
            started = time.perf_counter()
            await fs.stat(path=shared, authority=world.BEN)
            row["stat after the grant"] = {
                "ms": round((time.perf_counter() - started) * 1000, 2),
                "compile_ms": round(TIMERS["compile"] * 1000, 2),
                **counter.summary(),
            }
            counter.reset()
            counter.armed = True
            started = time.perf_counter()
            revoked = await fs.revoke(extra, "ben", authority=world.SYSTEM)
            revoke_ms = (time.perf_counter() - started) * 1000
            counter.armed = False
            row["revoke it"] = {"ms": round(revoke_ms, 2), "success": revoked.success, **counter.summary()}
            TIMERS["compile"] = 0.0
            counter.reset()
            counter.armed = True
            started = time.perf_counter()
            await fs.stat(path=shared, authority=world.BEN)
            counter.armed = False
            row["stat after the revoke"] = {
                "ms": round((time.perf_counter() - started) * 1000, 2),
                "compile_ms": round(TIMERS["compile"] * 1000, 2),
                **counter.summary(),
            }
            print(f"N={n} grant {row['grant one more']} | next stat {row['stat after the grant']} | "
                  f"revoke {row['revoke it']} | next stat {row['stat after the revoke']} | "
                  f"cache weight {row['cache_weight_bytes']}", flush=True)
            results["by_n"][str(n)] = row
            out.write_text(json.dumps(results, indent=1))
    finally:
        await fs.close()
    print(f"\nwrote {out}")


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg), DEADLINE_SECONDS))
