"""Measure one real rebuild on the loaded fixture, optionally with the foreground and ingest traffic.

A separate Linux supervisor watches each child process. All intervals use
monotonic time on the same host. Start on a disposable store after stripes.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import resource
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import asyncpg
from fixture import BATCH_CALLER, BULK, WRITE_BATCH, batch_entries, body, checked, emit, facts, postgres
from meter import Meter
from sqlalchemy import event, text
from traffic import RATE, WINDOW, Arrival, _at, _cpu, _one, _summarize

from vfs.authority import Authority, Principal
from vfs.paths import Path as VPath
from vfs.storage.backends.database import indexing, lexical, maintenance

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from types import ModuleType

STAGES = {
    maintenance: (
        "_render_step",
        "_chunk_pass",
        "publish_epoch",
        "publish_delta",
        "reclaim_epochs",
        "collect_segment_drift",
        "collect_edge_drift",
        "collect_flag_drift",
        "_signal_phase",
        "_embedded",
    ),
    indexing: ("_post_epoch", "build_lexical_epoch", "build_lexical_delta"),
    lexical: ("_fed", "_drained"),
}
RSS_GUARD_KIB = 8 * 1024 * 1024
DEADLINE = 1800


# ---------------------------------------------------------------------------
# Measurements of the live path. No changes to inputs or return values.
# ---------------------------------------------------------------------------


def lock_totals(m: Meter) -> dict:
    report = m.report()
    if postgres():
        report["pids"] = sorted(m.current)
    return report


def log_totals(path: Path, position: int, report: dict) -> dict:
    """Attribute the engine log's hold notices using only this run's client PIDs."""
    clients = dict.fromkeys(report["rebuild"]["locks"]["pids"], "rebuild")
    if "foreground" in report:
        for role in ("read", "write"):
            clients.update(dict.fromkeys(report["foreground"][role]["pids"], role))
        for batch in report["batch"]["windows"]:
            clients.update(dict.fromkeys(batch["locks"]["pids"], "batch"))
    reported = Counter()
    acquired = Counter()
    advisory = Counter()
    details = []
    with path.open("rb") as log:
        log.seek(position)
        for row in log:
            prefix = re.search(rb"\[(\d+)\] (LOG|DETAIL):  (.*)", row[:240])
            if not prefix:
                continue
            pid, code, message = prefix.groups()
            if (role := clients.get(int(pid))) is None:
                continue
            if code == b"DETAIL" and (held := re.match(rb"Process holding the lock: (\d+)\.", message)):
                other = clients.get(int(held[1]), "unknown")
                reported[f"{role} behind {other}"] += 1
            elif code == b"LOG" and re.match(rb"process \d+ acquired \w+ on ", message):
                acquired[role] += 1
                if b" on advisory lock " in message:
                    advisory[role] += 1
                details.append([role, message.decode("ascii", "replace")])
    return {"hold_notices": reported, "acquisitions": acquired, "advisory": advisory, "messages": details}


class Stages:
    def __init__(self, meter: Meter, hooks: ExitStack, start: float) -> None:
        self.start = start
        self.rows: list[dict] = []
        self.counts = Counter()
        event.listen(meter.store._host.engine.sync_engine, "after_cursor_execute", self.sql)
        if postgres():
            original = asyncpg.Connection.copy_records_to_table

            async def copy(conn: asyncpg.Connection, *args: Any, **kwargs: Any) -> Any:
                self.counts["copy"] += 1
                return await original(conn, *args, **kwargs)

            hooks.enter_context(patch.object(asyncpg.Connection, "copy_records_to_table", copy))
        for module, names in STAGES.items():
            for name in names:
                hooks.enter_context(patch.object(module, name, self.wrap(module, name)))

    def sql(self, _conn: Any, cursor: Any, statement: str, _args: Any, _ctx: Any, _many: bool) -> None:
        self.counts["statements"] += 1
        if statement.startswith("DELETE "):
            self.counts["deleted"] += cursor.rowcount
        if statement.startswith("UPDATE vfs_entries SET encoded="):
            self.counts["entry_updates"] += cursor.rowcount

    def wrap(self, module: ModuleType, name: str) -> Callable[..., Awaitable[Any]]:
        original = getattr(module, name)

        async def stage(*args: Any, **kwargs: Any) -> Any:
            before = self.counts.copy()
            start = monotonic()
            emit("begin", name, round(start - self.start, 3))
            result = await original(*args, **kwargs)
            end = monotonic()
            if name == "_post_epoch":
                self.counts["posted"] += len(result)
            if name == "_fed":
                self.counts["docs"] += result
            row = {
                "phase": name,
                "start_s": round(start - self.start, 6),
                "end_s": round(end - self.start, 6),
                "duration_s": round(end - start, 6),
                "hwm_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "counts": self.counts - before,
            }
            emit("end", row)
            self.rows.append(row)
            return result

        return stage


async def probe_paths(meter: Meter, revision: int, paths: list[str]) -> list[dict]:
    """Check scoped reads for each distinct batch state and again after one quiet refresh."""
    observations = []
    for path in paths:
        grep = await meter.store.grep(pattern=f"edition {revision} item", globs=(path,), authority=BATCH_CALLER)
        search = await meter.store.search(query="edition", globs=(path,), authority=BATCH_CALLER)
        observations.append(
            {
                "path": path,
                "grep": [str(r.path) for r in grep.rows],
                "search": [str(r.path) for r in search.rows],
                "records": [str(e.kind) for ans in (grep, search) for e in ans.errors],
            }
        )
    return observations


async def inventory(revision: int | None = None, paths: list[str] | None = None) -> dict:
    meter = Meter("probe")
    try:
        checked(await meter.store.first_touch())
        out: dict = await facts(meter.store)
        async with meter.store._host.session_factory() as session:
            for field, statement in {
                "base": "SELECT current_gram_epoch FROM vfs_index_state",
                "epochs": "SELECT count(*) FROM vfs_gram_epochs",
                "docs": "SELECT count(*) FROM vfs_lex_docs",
                "index_docs": "SELECT sum(n_docs) FROM vfs_lex_stats",
                "signals": "SELECT count(*) FROM vfs_signals",
                "unreleased": "SELECT count(lease_holder) FROM vfs_index_state",
            }.items():
                out[field] = (await session.execute(text(statement))).scalar_one()
            query = text(
                """SELECT encoded,chunked,indexed_epoch IS NOT NULL AS stamped,
                    count(*) AS n, min(path) AS sample
                FROM vfs_entries WHERE path>=:lo AND path<:hi
                GROUP BY encoded,chunked,indexed_epoch IS NOT NULL
                ORDER BY encoded,chunked,indexed_epoch IS NOT NULL"""
            )
            result = await session.execute(query, {"lo": BULK + "/", "hi": BULK + "0"})
            out["batch_shape"] = [dict(row) for row in result.mappings()]
            if postgres():
                out["db_bytes"] = (
                    await session.execute(text("SELECT pg_database_size(current_database())"))
                ).scalar_one()
            else:
                file = Path(str(meter.store._host.engine.url.database))
                wal = file.with_name(file.name + "-wal")
                out.update(main_bytes=file.stat().st_size, wal_bytes=wal.stat().st_size if wal.exists() else 0)
        if revision is not None:
            for i in (0, WRITE_BATCH // 2, WRITE_BATCH - 1):
                path = VPath(f"{BULK}/f{i:05}.txt")
                answer = checked(await meter.store.read(path=path, authority=BATCH_CALLER), 1)
                if answer.rows[0].content != body(revision, i):
                    raise ValueError("Final batch sample mismatch")
            out["samples"] = 3
            paths = paths if paths is not None else [s["sample"] for s in out["batch_shape"]]
            out["probes"] = await probe_paths(meter, revision, paths)
        return out
    finally:
        await meter.store.close()


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------


async def _ready(folder: Path, role: str) -> float:
    (folder / (role + ".ready")).touch()
    while not (folder / "start").exists():
        await asyncio.sleep(0.02)
    start = float((folder / "start").read_text())
    await _at(start)
    return start


async def maintain(folder: Path, verb: str) -> dict:
    m = Meter(verb)
    try:
        checked(await m.store.first_touch())
        await m.store._host.settle_statistics()
        m.clear()
        with ExitStack() as hooks:
            start = await _ready(folder, verb)
            stages = Stages(m, hooks, start)
            actual = monotonic()
            answer = await m.store.rebuild() if verb == "rebuild" else await m.store.refresh()
            end = monotonic()
            (folder / "done").touch()
            await m.store._host.settle_statistics()
        return {
            "start_s": round(actual - start, 6),
            "end_s": round(end - start, 6),
            "duration_s": round(end - actual, 6),
            "success": answer.success,
            "records": [{"kind": str(e.kind), "message": e.message[:200]} for e in answer.errors],
            "counts": stages.counts,
            "locks": lock_totals(m),
            "phases": sorted(stages.rows, key=lambda r: r["start_s"]),
        }
    finally:
        await m.store.close()


async def ingest(folder: Path, revision: int) -> dict:
    m = Meter("batch")
    rows = []
    try:
        checked(await m.store.first_touch())
        entries = batch_entries(revision)
        start = await _ready(folder, "batch")
        while True:
            m.clear()
            actual = monotonic()
            answer = await m.store.write(entries=entries, authority=BATCH_CALLER)
            end = monotonic()
            if answer.success:
                checked(answer, WRITE_BATCH, "updated")
            rows.append(
                {
                    "revision": revision,
                    "start_s": round(actual - start, 6),
                    "end_s": round(end - start, 6),
                    "updated": len(answer.rows),
                    "success": answer.success,
                    "records": [str(e.kind) for e in answer.errors],
                    "locks": lock_totals(m),
                }
            )
            emit("batch", rows[-1])
            revision += 1
            due = start + len(rows) * WINDOW
            entries = batch_entries(revision)
            while monotonic() < due and not (folder / "done").exists():
                await asyncio.sleep(min(0.05, max(0, due - monotonic())))
            if (folder / "done").exists():
                return {"windows": rows}
    finally:
        await m.store.close()


async def foreground(folder: Path, revision: int) -> dict:
    reader, writer = Meter("read"), Meter("write")
    try:
        for m in (reader, writer):
            checked(await m.store.first_touch())
            m.clear()
        callers = [Authority.of(Principal(f"person-{i}")) for i in range(1000)]
        start = await _ready(folder, "foreground")
        jobs = []
        while not jobs or not (folder / "done").exists():
            for _ in range(RATE):
                i = len(jobs)
                await _at(start + i / RATE)
                user = 0 if i % RATE in (6, 9, 13) else 1 + (i * 97) % 999
                jobs.append(asyncio.create_task(_one(i, start, callers[user], reader, writer, revision)))
            await _at(start + len(jobs) / RATE)
        rows = await asyncio.gather(*jobs)
        (folder / "arrivals").write_text(json.dumps([vars(r) for r in rows]))
        return {
            "calls": len(rows),
            "read": lock_totals(reader),
            "write": lock_totals(writer),
            **_summarize(rows),
        }
    finally:
        await reader.store.close()
        await writer.store.close()


async def worker(role: str, folder: Path, revision: int) -> None:
    async with asyncio.timeout(DEADLINE):
        if role in ("refresh", "rebuild"):
            result = await maintain(folder, role)
        elif role == "batch":
            result = await ingest(folder, revision)
        else:
            result = await foreground(folder, revision)
        result["hwm_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        (folder / role).write_text(json.dumps(result))


# ---------------------------------------------------------------------------
# Supervisor. A separate process stays responsive even during CPU-only phases.
# ---------------------------------------------------------------------------


def launch(folder: Path, traffic: bool, revision: int, verb: str = "rebuild") -> dict:
    roles = [verb, "foreground", "batch"] if traffic else [verb]
    jobs: dict[str, subprocess.Popen] = {}
    samples: dict[str, list[tuple[float, int]]] = {k: [] for k in roles}
    until = monotonic() + DEADLINE
    cpu = _cpu()
    start = None
    try:
        for role in roles:
            jobs[role] = subprocess.Popen(
                [sys.executable, __file__, "--worker", role, "--save", str(folder), "--revision", str(revision)]
            )
        while True:
            active = False
            for role, job in jobs.items():
                status = job.poll()
                if status:
                    raise RuntimeError(f"{role} returned {status}")
                if status is not None:
                    continue
                active = True
                try:
                    stat = Path(f"/proc/{job.pid}/status").read_text().splitlines()
                except (FileNotFoundError, ProcessLookupError):
                    continue
                for line in stat:
                    if line.startswith("VmRSS:"):
                        rss = int(line.split()[1])
                        samples[role].append((monotonic(), rss))
                        if rss >= RSS_GUARD_KIB:
                            raise MemoryError(f"{role} reached {rss} KiB, experiment aborted")
            if not active:
                break
            if monotonic() > until:
                raise TimeoutError("Supervisor deadline passed")
            if start is None and all((folder / (r + ".ready")).exists() for r in roles):
                start = monotonic() + 0.5
                (folder / "origin").write_text(str(start))
                (folder / "origin").rename(folder / "start")
            sleep(0.05)
    finally:
        for job in jobs.values():
            if job.poll() is None:
                job.kill()
            job.wait(timeout=10)
    if start is None:
        raise RuntimeError("No synchronized launch")
    report = {role: json.loads((folder / role).read_text()) for role in roles}
    report["cpu"] = {k: v - cpu[k] for k, v in _cpu().items()}
    arrivals = [Arrival(**r) for r in json.loads((folder / "arrivals").read_text())] if traffic else []
    full = report[verb]
    for stage in [full, *full["phases"]]:
        left, right = stage["start_s"], stage["end_s"]
        points = [kib for wall, kib in samples[verb] if left <= wall - start < right]
        if points:
            stage["sampled_kib"] = [points[0], max(points), points[-1]]
        if traffic:
            during = [a for a in arrivals if left <= a.start < right]
            counts = {}
            for role in ("reads", "writes"):
                group = [a for a in during if (a.kind == "write") == (role == "writes")]
                stats = _summarize(group, detail=False)["write_calls" if role == "writes" else "all_reads"]
                counts[role] = {
                    "started": len(group),
                    "completed_inside": sum(a.end <= right for a in group),
                    "latency_ms": stats["latency_ms"],
                    "ok": stats["ok"],
                }
            stage["overlap"] = counts
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", required=True, type=Path)
    parser.add_argument("--traffic", action="store_true")
    parser.add_argument("--pg-log", type=Path, help="Optional private server log with %m [%p] prefix")
    parser.add_argument("--revision", type=int, default=100)
    parser.add_argument("--settle", action="store_true", help="Follow the rebuild with one quiet refresh")
    parser.add_argument("--existing", type=int, help="Known batch revision for checks with no traffic")
    parser.add_argument("--worker", choices=["rebuild", "refresh", "foreground", "batch"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        asyncio.run(worker(args.worker, args.save, args.revision))
        return
    before = asyncio.run(inventory())
    emit("before", before)
    offset = args.pg_log.stat().st_size if args.pg_log else 0
    with tempfile.TemporaryDirectory(dir=args.save.parent) as tmp:
        report = launch(Path(tmp), args.traffic, args.revision)
    if args.pg_log:
        report["server_log"] = log_totals(args.pg_log, offset, report)
    last = args.existing
    if args.traffic:
        last = max((b["revision"] for b in report["batch"]["windows"] if b["success"]), default=None)
    report["before"] = before
    report["after"] = asyncio.run(inventory(last))
    emit("after", report["after"])
    if args.settle:
        args.save.write_text(json.dumps(report, indent=2) + "\n")
        with tempfile.TemporaryDirectory(dir=args.save.parent) as tmp:
            report["quiet"] = launch(Path(tmp), False, args.revision, verb="refresh")
        paths = [s["path"] for s in report["after"].get("probes", [])]
        report["settled"] = asyncio.run(inventory(last, paths))
        emit("settled", report["settled"])
    args.save.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
