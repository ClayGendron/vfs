"""Fixed-arrival foreground traffic, two atomic overwrites and one refresh in separate interpreters.

Session roles use separate mounts on one database. All offsets share the same
machine monotonic clock. Start with the database left by prepare.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path as LocalPath
from time import monotonic
from typing import TYPE_CHECKING

from fixture import BATCH_CALLER, BULK, DESK, SCOPE, WRITE_BATCH, batch_entries, body, checked, emit, facts
from meter import Meter, distribution, milliseconds
from prepare import OVERWRITES

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

CYCLE = (
    "read",
    "ls",
    "write",
    "read",
    "glob",
    "grep",
    "write",
    "read",
    "ls",
    "read",
    "write",
    "read",
    "glob",
    "read",
    "search",
    "write",
    "read",
    "ls",
    "write",
    "read",
)
RATE = len(CYCLE)
WINDOW = WRITE_BATCH // 50
STARTUP = 15
BASE = 30
PHASES = ("control", "bulk", "bulk_refresh", "after")
END = 2 * (BASE + WINDOW)
BOUNDARIES = (0, BASE, BASE + WINDOW, BASE + 2 * WINDOW, END)
EXPECTED = {"ls": 16, "read": 1, "write": 1, "glob": 16, "grep": 16, "search": 10}


@dataclass(frozen=True)
class Arrival:
    index: int
    offset: float
    start: float
    end: float
    kind: str
    errors: tuple[str, ...]
    ok: bool


# ---------------------------------------------------------------------------
# Fixed-rate arrivals and background work
# ---------------------------------------------------------------------------


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=LocalPath)
    parser.add_argument("--worker", choices=("batch", "refresh"))
    parser.add_argument("--start", type=float)
    parser.add_argument("--revision", type=int, default=0)
    parser.add_argument("--barrier", action="store_true", help="Reproduce stress pilot with a drain at each phase")
    args = parser.parse_args()
    if args.worker:
        emit(json.dumps(await background(args.worker, args.start, args.revision)))
        return
    if not args.save:
        parser.error("supply --save")
    reader, writer = Meter("read"), Meter("write")
    jobs = []
    try:
        for m in (reader, writer):
            checked(await m.store.first_touch())
        before = await facts(reader.store)
        callers = [Authority.of(Principal(f"person-{i}")) for i in range(1000)]
        for i in range(RATE):
            if CYCLE[i] != "write":
                sample = await _one(i, monotonic(), callers[i], reader, writer, args.revision)
                if not sample.ok:
                    raise ValueError(sample)
        start = monotonic() + STARTUP
        for role in ("batch", "refresh"):
            jobs.append(  # noqa: PERF401 - keep the first handle for cleanup if the second fails
                await asyncio.create_subprocess_exec(
                    sys.executable,
                    __file__,
                    "--worker",
                    role,
                    "--start",
                    str(start),
                    "--revision",
                    str(args.revision),
                    stdout=asyncio.subprocess.PIPE,
                )
            )
        rows = []
        per_phase: dict[str, dict] = {}
        cohorts = {}
        for phase, a, b in zip(PHASES, BOUNDARIES[:-1], BOUNDARIES[1:], strict=True):
            await _at(start + a)
            cpu = _cpu()
            reader.clear()
            writer.clear()
            pending = []
            for i in range(a * RATE, b * RATE):
                await _at(start + i / RATE)
                user = 0 if i % RATE in (6, 9, 13) else 1 + (i * 97) % 999
                pending.append(asyncio.create_task(_one(i, start, callers[user], reader, writer, args.revision)))
            cohorts[phase] = pending
            if args.barrier:
                await asyncio.gather(*pending)
            elif b < END:
                await _at(start + b)
            else:
                await asyncio.gather(*(task for group in cohorts.values() for task in group))
            cpu_after = _cpu()
            per_phase[phase] = {
                "cgroup_cpu": {k: v - cpu[k] for k, v in cpu_after.items()},
                "read": reader.report(),
                "write": writer.report(),
                "done_at_sample": sum(task.done() for task in pending),
            }
            args.save.write_text(json.dumps({"before": before, "phases": per_phase}, indent=2) + "\n")
            emit(phase, per_phase[phase]["done_at_sample"])
        for phase, b in zip(PHASES, BOUNDARIES[1:], strict=True):
            completed = await asyncio.gather(*cohorts[phase])
            rows += completed
            per_phase[phase].update(
                {
                    "drained_after_end_ms": milliseconds(max(0, max(r.end for r in completed) - b)),
                    "completed_by_end": sum(r.end <= b for r in completed),
                    **_summarize(completed),
                }
            )
        work = []
        for job in jobs:
            out, _ = await asyncio.wait_for(job.communicate(), 180)
            if job.returncode:
                raise ValueError((job.returncode, out[:500]))
            work += json.loads(out)
        after = await facts(reader.store)
        report = {
            "before": before,
            "after": after,
            "phases": per_phase,
            "work": work,
            "revision": args.revision,
            "barrier": args.barrier,
        }
        for item in work:
            overlap = [r for r in rows if item["start_s"] <= r.offset < item["end_s"]]
            item["arrived_during"] = _summarize(overlap, detail=False)
            item["actually_started_during"] = _summarize(
                [r for r in rows if item["start_s"] <= r.start < item["end_s"]], detail=False
            )
            item["entirely_inside"] = {
                kind: sum(r.start >= item["start_s"] and r.end <= item["end_s"] and r.kind == kind for r in rows)
                for kind in EXPECTED
            }
        args.save.write_text(json.dumps(report, indent=2) + "\n")
        await _verify(reader.store, args.revision)
        emit("completed", len(rows))
    finally:
        for job in jobs:
            if job.returncode is None:
                job.terminate()
                await asyncio.wait_for(job.wait(), 10)
        await reader.store.close()
        await writer.store.close()


async def background(role: str, start: float, revision: int) -> list[dict]:
    meter = Meter(role)
    events = []
    try:
        checked(await meter.store.first_touch())
        repetitions = (1, 2) if role == "batch" else (2,)
        for rep in repetitions:
            if role == "batch":
                entries = batch_entries(revision + rep)
            await _at(start + BASE + (rep - 1) * WINDOW)
            meter.clear()
            actual = monotonic()
            updated = None
            if role == "batch":
                result = await meter.store.write(entries=entries, authority=BATCH_CALLER)
                updated = len(result.rows)
            else:
                result = await meter.store.refresh()
            done = monotonic()
            if role == "batch" and result.success:
                checked(result, WRITE_BATCH, "updated")
            events.append(
                {
                    "operation": role,
                    "success": result.success,
                    "records": dict(Counter(str(e.kind) for e in result.errors)),
                    "start_s": round(actual - start, 6),
                    "end_s": round(done - start, 6),
                    "duration_s": round(done - actual, 6),
                    "updated": updated,
                    "locks": meter.report(),
                }
            )
        return events
    finally:
        await meter.store.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _one(i: int, origin: float, who: Authority, reader: Meter, writer: Meter, revision: int) -> Arrival:
    start = monotonic()
    store = reader.store
    kind = CYCLE[i % RATE]
    second = i // RATE
    since_phase = second - max(left for left in BOUNDARIES if left <= second)
    if kind == "search" and since_phase % 30 != 3:
        kind = "read"
    expected = None
    if kind == "read":
        if i % RATE in (0, 9, 19):
            path = Path(f"{BULK}/f{(i * 37) % WRITE_BATCH:05}.txt")
        else:
            path = Path(f"{DESK}/f{i % 16:02}.txt")
        result = await store.read(path=path, authority=who)
    elif kind == "ls":
        result = await store.ls(path=Path(DESK), authority=who)
    elif kind == "glob":
        result = await store.glob(patterns=SCOPE, authority=who)
    elif kind == "grep":
        result = await store.grep(pattern="lantern", globs=SCOPE, authority=who)
    elif kind == "search":
        result = await store.search(query="lantern", globs=SCOPE, authority=who)
    else:
        create = i % (2 * RATE) == 2
        name = f"new{revision}_{i}" if create else f"f{(i * 37) % OVERWRITES:03}"
        expected = "created" if create else "updated"
        entry = Entry(path=Path(f"/small/{name}.txt"), content=body(revision, i))
        result = await writer.store.write(entries=[entry], authority=who)
    end = monotonic()
    errors = [f"{e.severity}/{e.kind}" for e in result.errors]
    valid = result.success
    if valid and len(result.rows) != EXPECTED[kind]:
        valid = False
        errors.append("wrong_count")
    if valid and expected and getattr(result.rows[0], "status", None) != expected:
        valid = False
        errors.append("wrong_status")
    return Arrival(i, i / RATE, start - origin, end - origin, kind, tuple(errors), valid)


async def _verify(store: DatabaseStorage, revision: int) -> None:
    for i in (0, WRITE_BATCH // 2, WRITE_BATCH - 1):
        result = checked(await store.read(path=Path(f"{BULK}/f{i:05}.txt"), authority=BATCH_CALLER), 1)
        if result.rows[0].content != body(revision + 2, i):
            raise ValueError("Unexpected batch content")


def _summarize(rows: list[Arrival], detail: bool = True) -> dict:
    reads = [r for r in rows if r.kind != "write"]
    writes = [r for r in rows if r.kind == "write"]
    report = {"all_reads": _metric(reads), "write_calls": _metric(writes)}
    if detail:
        report["by_verb"] = {k: _metric([r for r in reads if r.kind == k]) for k in EXPECTED if k != "write"}
        report["bulk_reads"] = _metric([r for r in reads if r.kind == "read" and r.index % RATE in (0, 9, 19)])
    return report


def _metric(rows: list[Arrival]) -> dict:
    return {
        "ok": sum(r.ok for r in rows),
        "records": dict(Counter(e for r in rows for e in r.errors)),
        "latency_ms": distribution(r.end - r.offset for r in rows),
        "dispatch_lag_ms": distribution(r.start - r.offset for r in rows),
        "service_ms": distribution(r.end - r.start for r in rows),
    }


async def _at(target: float) -> None:
    await asyncio.sleep(max(0, target - monotonic()))


def _cpu() -> dict:
    source = LocalPath("/sys/fs/cgroup/cpu.stat")
    if not source.exists():
        return {}
    return {
        k: int(v)
        for k, v in (line.split() for line in source.read_text().splitlines())
        if k in ("usage_usec", "nr_periods", "nr_throttled", "throttled_usec")
    }


if __name__ == "__main__":

    async def _bounded() -> None:
        async with asyncio.timeout(END + 240):
            await main()

    asyncio.run(_bounded())
