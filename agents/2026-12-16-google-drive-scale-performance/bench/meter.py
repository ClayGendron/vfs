"""Deterministic SQL, byte-transfer, timing, and parity instrumentation for vfs benchmarks."""

from __future__ import annotations

import asyncio
import cProfile
import datetime as dt
import hashlib
import io
import json
import pstats
import sqlite3
import statistics
import time
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator, Sequence

    from vfs.storage.backends.database import DatabaseStorage

_CONTROL_PREFIXES = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK", "SET ")
_STATISTICS_NAME = "vfs_statistics"


def _is_statistics_statement(sql: str) -> bool:
    """Return whether *sql* belongs to SQLite planner-statistics maintenance rather than the verb."""
    stripped = sql.lstrip()
    upper = stripped.upper()
    if upper.startswith("ANALYZE "):
        return True
    if upper.startswith("PRAGMA") and ("OPTIMIZE" in upper or "INDEX_LIST" in upper):
        return True
    return "sqlite_stat1" in stripped or _STATISTICS_NAME in stripped


def _is_control_statement(sql: str) -> bool:
    """Return whether *sql* is transaction or session control rather than a data statement."""
    upper = sql.lstrip().upper()
    return upper.startswith(_CONTROL_PREFIXES)


def cell_bytes(value: Any) -> int:
    """Deterministic payload byte estimate for one database result cell or bound parameter."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return 1
    if isinstance(value, (int, float)):
        return 8
    if isinstance(value, (bytes, bytearray, memoryview)):
        return len(value)
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    if isinstance(value, (dt.datetime, dt.date)):
        return 8
    if isinstance(value, uuid.UUID):
        return 16
    if hasattr(value, "nbytes") and isinstance(value.nbytes, int):
        return int(value.nbytes)
    if isinstance(value, (list, tuple)):
        return sum(cell_bytes(item) for item in value)
    if isinstance(value, dict):
        return sum(cell_bytes(k) + cell_bytes(v) for k, v in value.items())
    return len(str(value).encode("utf-8"))


def row_bytes(row: Any) -> int:
    """Payload bytes across all columns of one fetched database row."""
    if row is None:
        return 0
    if isinstance(row, (tuple, list)):
        return sum(cell_bytes(v) for v in row)
    try:
        return sum(cell_bytes(v) for v in tuple(row))
    except TypeError:
        return cell_bytes(row)


def params_bytes(parameters: Any) -> int:
    """Total bound parameter payload bytes sent with one statement."""
    if parameters is None:
        return 0
    if isinstance(parameters, dict):
        return sum(cell_bytes(v) for v in parameters.values())
    if isinstance(parameters, (list, tuple)):
        return sum(params_bytes(item) if isinstance(item, (dict, list, tuple)) else cell_bytes(item) for item in parameters)
    return cell_bytes(parameters)


@dataclass
class StatementRecord:
    """One executed SQL statement with its fetched row and byte totals."""

    sql: str
    is_control: bool
    bind_bytes: int
    rows_retrieved: int = 0
    bytes_retrieved: int = 0
    duration_ms: float = 0.0
    parameters_preview: str = ""


@dataclass
class CallCapture:
    """Aggregated database activity for one measured operation."""

    sql_statements: int = 0
    control_statements: int = 0
    rows_retrieved: int = 0
    bytes_retrieved: int = 0
    bind_bytes_sent: int = 0
    records: list[StatementRecord] = field(default_factory=list)

    def add_record(self, rec: StatementRecord) -> None:
        self.records.append(rec)
        if rec.is_control:
            self.control_statements += 1
        else:
            self.sql_statements += 1
        self.bind_bytes_sent += rec.bind_bytes

    def add_fetched(self, rec: StatementRecord, rows: int, nbytes: int) -> None:
        rec.rows_retrieved += rows
        rec.bytes_retrieved += nbytes
        self.rows_retrieved += rows
        self.bytes_retrieved += nbytes


class StorageMeter:
    """SQLAlchemy engine listener that counts exact statements, rows, and payload bytes retrieved."""

    def __init__(self, storage: DatabaseStorage) -> None:
        self._storage = storage
        self._engine = storage.engine.sync_engine
        self._active: CallCapture | None = None
        self._pending: dict[int, tuple[StatementRecord, float]] = {}
        self._installed = False

    async def settle(self) -> None:
        """Drain any background rights materialization scheduled during warmup before metered runs."""
        settle_fn = getattr(self._storage._host, "settle_rights_materialization", None)
        if callable(settle_fn):
            await settle_fn()

    def install(self) -> None:
        if self._installed:
            return
        event.listen(self._engine, "before_cursor_execute", self._before)
        event.listen(self._engine, "after_cursor_execute", self._after)
        self._installed = True

    def uninstall(self) -> None:
        if not self._installed:
            return
        event.remove(self._engine, "before_cursor_execute", self._before)
        event.remove(self._engine, "after_cursor_execute", self._after)
        self._installed = False

    @contextmanager
    def capture(self) -> Iterator[CallCapture]:
        self.install()
        cap = CallCapture()
        prev = self._active
        self._active = cap
        try:
            yield cap
        finally:
            self._active = prev

    def _before(
        self,
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        cap = self._active
        if cap is None or _is_statistics_statement(statement):
            return
        rec = StatementRecord(
            sql=" ".join(statement.split()),
            is_control=_is_control_statement(statement),
            bind_bytes=params_bytes(parameters),
        )
        cap.add_record(rec)
        self._pending[id(cursor)] = (rec, time.perf_counter())

    def _after(
        self,
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        cap = self._active
        entry = self._pending.pop(id(cursor), None)
        if cap is None or entry is None:
            return
        rec, started = entry
        rec.duration_ms = (time.perf_counter() - started) * 1000.0

        # Async drivers (aiosqlite, asyncpg) materialize non-streaming results into cursor._rows.
        # Streaming cursors (yield_per / server_side) fetch incrementally via fetchmany/fetchone/fetchall.
        is_streaming = bool(
            context is not None
            and (context.execution_options.get("stream_results") or context.execution_options.get("yield_per"))
        )
        prefetched = getattr(cursor, "_rows", None)
        if prefetched is not None and not is_streaming:
            rows = list(prefetched)
            if rows:
                cap.add_fetched(rec, len(rows), sum(row_bytes(r) for r in rows))
            return

        # Track streaming cursor by id via class-level fetch wrapper (handles __slots__ cursors).
        self._register_streaming_cursor(cursor, cap, rec)

    _PATCHED_CLASSES: set[type] = set()
    _STREAM_TARGETS: dict[int, tuple[CallCapture, StatementRecord]] = {}

    @classmethod
    def _ensure_class_patched(cls, cursor_cls: type) -> None:
        if cursor_cls in cls._PATCHED_CLASSES:
            return
        cls._PATCHED_CLASSES.add(cursor_cls)

        orig_fetchone = getattr(cursor_cls, "fetchone", None)
        orig_fetchmany = getattr(cursor_cls, "fetchmany", None)
        orig_fetchall = getattr(cursor_cls, "fetchall", None)
        orig_close = getattr(cursor_cls, "close", None)

        if callable(orig_fetchone):
            def wrapped_fetchone(self_cur: Any, *args: Any, **kwargs: Any) -> Any:
                row = orig_fetchone(self_cur, *args, **kwargs)
                target = StorageMeter._STREAM_TARGETS.get(id(self_cur))
                if row is not None and target is not None:
                    t_cap, t_rec = target
                    t_cap.add_fetched(t_rec, 1, row_bytes(row))
                return row

            cursor_cls.fetchone = wrapped_fetchone

        if callable(orig_fetchmany):
            def wrapped_fetchmany(self_cur: Any, *args: Any, **kwargs: Any) -> Any:
                rows = orig_fetchmany(self_cur, *args, **kwargs)
                target = StorageMeter._STREAM_TARGETS.get(id(self_cur))
                if rows and target is not None:
                    t_cap, t_rec = target
                    t_cap.add_fetched(t_rec, len(rows), sum(row_bytes(r) for r in rows))
                return rows

            cursor_cls.fetchmany = wrapped_fetchmany

        if callable(orig_fetchall):
            def wrapped_fetchall(self_cur: Any, *args: Any, **kwargs: Any) -> Any:
                rows = orig_fetchall(self_cur, *args, **kwargs)
                target = StorageMeter._STREAM_TARGETS.get(id(self_cur))
                if rows and target is not None:
                    t_cap, t_rec = target
                    t_cap.add_fetched(t_rec, len(rows), sum(row_bytes(r) for r in rows))
                return rows

            cursor_cls.fetchall = wrapped_fetchall

        if callable(orig_close):
            def wrapped_close(self_cur: Any, *args: Any, **kwargs: Any) -> Any:
                StorageMeter._STREAM_TARGETS.pop(id(self_cur), None)
                return orig_close(self_cur, *args, **kwargs)

            cursor_cls.close = wrapped_close

    def _register_streaming_cursor(self, cursor: Any, cap: CallCapture, rec: StatementRecord) -> None:
        self._ensure_class_patched(type(cursor))
        StorageMeter._STREAM_TARGETS[id(cursor)] = (cap, rec)


@dataclass
class WorkloadResult:
    """Recorded metrics for one benchmark workload."""

    name: str
    front: str
    engine: str
    scale: str
    caller: str
    iterations: int
    wall_ms_median: float
    wall_ms_p95: float
    wall_ms_min: float
    wall_ms_runs: list[float]
    sql_statements: int
    control_statements: int
    rows_retrieved: int
    bytes_retrieved: int
    bind_bytes_sent: int
    fingerprint: str
    top_sql: list[dict[str, Any]] = field(default_factory=list)
    profile_top: list[str] = field(default_factory=list)
    notes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def digest_payload(payload: Any) -> str:
    """Stable SHA-256 fingerprint over a JSON-serializable canonical output summary."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def summarize_top_sql(records: Sequence[StatementRecord], limit: int = 8) -> list[dict[str, Any]]:
    """Aggregate executed SQL shapes by normalized prefix and sort by cumulative time."""
    grouped: dict[str, dict[str, Any]] = {}
    for rec in records:
        key = rec.sql[:200]
        slot = grouped.get(key)
        if slot is None:
            slot = {
                "sql": key,
                "is_control": rec.is_control,
                "count": 0,
                "total_ms": 0.0,
                "rows": 0,
                "bytes": 0,
                "bind_bytes": 0,
            }
            grouped[key] = slot
        slot["count"] += 1
        slot["total_ms"] += rec.duration_ms
        slot["rows"] += rec.rows_retrieved
        slot["bytes"] += rec.bytes_retrieved
        slot["bind_bytes"] += rec.bind_bytes
    ranked = sorted(grouped.values(), key=lambda item: item["total_ms"], reverse=True)
    for item in ranked:
        item["total_ms"] = round(item["total_ms"], 3)
    return ranked[:limit]


async def measure_workload(
    *,
    name: str,
    front: str,
    engine: str,
    scale: str,
    caller: str,
    meter: StorageMeter,
    fn: Callable[[], Awaitable[Any]],
    summarize: Callable[[Any], Any],
    warmup: int = 1,
    iterations: int = 5,
    reset_between: Callable[[], Awaitable[None]] | None = None,
    profile: bool = False,
) -> WorkloadResult:
    """Execute *fn* serially with warmup, metering, parity fingerprinting, and optional cProfile."""
    for _ in range(warmup):
        if reset_between is not None:
            await reset_between()
        await fn()
    await meter.settle()

    timings: list[float] = []
    last_capture: CallCapture | None = None
    last_fingerprint = ""
    extra_notes: dict[str, Any] = {}

    for idx in range(iterations):
        if reset_between is not None:
            await reset_between()
        with meter.capture() as cap:
            t0 = time.perf_counter()
            out = await fn()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
        timings.append(elapsed_ms)
        summary = summarize(out)
        fp = digest_payload(summary)
        if idx == 0:
            last_fingerprint = fp
            extra_notes["summary"] = summary
        elif fp != last_fingerprint:
            extra_notes["fingerprint_drift"] = True
        last_capture = cap

    profile_lines: list[str] = []
    if profile:
        if reset_between is not None:
            await reset_between()
        pr = cProfile.Profile()
        pr.enable()
        await fn()
        pr.disable()
        buf = io.StringIO()
        stats = pstats.Stats(pr, stream=buf).sort_stats("cumtime")
        stats.print_stats(20)
        profile_lines = [line for line in buf.getvalue().splitlines() if line.strip()][:24]

    assert last_capture is not None
    ordered = sorted(timings)
    p95_idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))

    return WorkloadResult(
        name=name,
        front=front,
        engine=engine,
        scale=scale,
        caller=caller,
        iterations=iterations,
        wall_ms_median=round(statistics.median(ordered), 3),
        wall_ms_p95=round(ordered[p95_idx], 3),
        wall_ms_min=round(ordered[0], 3),
        wall_ms_runs=[round(t, 3) for t in timings],
        sql_statements=last_capture.sql_statements,
        control_statements=last_capture.control_statements,
        rows_retrieved=last_capture.rows_retrieved,
        bytes_retrieved=last_capture.bytes_retrieved,
        bind_bytes_sent=last_capture.bind_bytes_sent,
        fingerprint=last_fingerprint,
        top_sql=summarize_top_sql(last_capture.records),
        profile_top=profile_lines,
        notes=extra_notes,
    )


def sqlite_vm_steps(db_path: str, sql: str, params: tuple[Any, ...] = ()) -> int:
    """Count hundreds of SQLite virtual-machine steps for *sql* on *db_path*."""
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    with closing(sqlite3.connect(db_path, timeout=30)) as conn:
        conn.set_progress_handler(tick, 100)
        conn.execute(sql, params).fetchall()
    return ticks[0]


async def pg_explain_buffers(storage: DatabaseStorage, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) on Postgres for diagnostic inspection."""
    engine = create_async_engine(storage.engine.url)
    try:
        async with engine.connect() as conn:
            res = await conn.execute(text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"), params or {})
            plan = res.scalar_one()
            if isinstance(plan, str):
                plan = json.loads(plan)
            top = plan[0]
            return {
                "planning_ms": top.get("Planning Time"),
                "execution_ms": top.get("Execution Time"),
                "shared_hit_blocks": top.get("Plan", {}).get("Shared Hit Blocks"),
                "shared_read_blocks": top.get("Plan", {}).get("Shared Read Blocks"),
                "node_type": top.get("Plan", {}).get("Node Type"),
                "actual_rows": top.get("Plan", {}).get("Actual Rows"),
            }
    finally:
        await engine.dispose()


def compare_results(baseline: Sequence[dict[str, Any]], current: Sequence[dict[str, Any]]) -> tuple[str, bool]:
    """Render a before/after comparison table and return whether every gate passed."""
    base_map = {(r["engine"], r["scale"], r["name"]): r for r in baseline}
    lines = [
        f"{'Workload':<38} {'Eng':<4} {'Base ms':>9} {'Curr ms':>9} {'Speedup':>8} "
        f"{'SQL b->c':>11} {'Bytes b->c':>19} {'Gate':<8}",
        "-" * 116,
    ]
    all_ok = True
    for cur in current:
        key = (cur["engine"], cur["scale"], cur["name"])
        base = base_map.get(key)
        if base is None:
            lines.append(
                f"{cur['name']:<38} {cur['engine'][:4]:<4} {'-':>9} {cur['wall_ms_median']:>9.2f} {'NEW':>8} "
                f"{'-':>11} {'-':>19} {'NEW':<8}"
            )
            continue
        speedup = base["wall_ms_median"] / cur["wall_ms_median"] if cur["wall_ms_median"] > 0 else float("inf")
        sql_ok = cur["sql_statements"] <= base["sql_statements"]
        bytes_ok = cur["bytes_retrieved"] <= base["bytes_retrieved"]
        parity_ok = cur["fingerprint"] == base["fingerprint"]
        gate_parts: list[str] = []
        if not sql_ok:
            gate_parts.append("SQL+")
        if not bytes_ok:
            gate_parts.append("BYTES+")
        if not parity_ok:
            gate_parts.append("PARITY!")
        gate = "PASS" if not gate_parts else ",".join(gate_parts)
        if gate != "PASS":
            all_ok = False
        sql_str = f"{base['sql_statements']}->{cur['sql_statements']}"
        bytes_str = f"{base['bytes_retrieved']}->{cur['bytes_retrieved']}"
        lines.append(
            f"{cur['name']:<38} {cur['engine'][:4]:<4} {base['wall_ms_median']:>9.2f} "
            f"{cur['wall_ms_median']:>9.2f} {speedup:>7.2f}x {sql_str:>11} {bytes_str:>19} {gate:<8}"
        )
    return "\n".join(lines), all_ok
