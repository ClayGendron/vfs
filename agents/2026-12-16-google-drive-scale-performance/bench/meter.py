"""The counted pass and the timed pass of a workload, and the instruments the counted pass carries.

A workload runs once with every instrument attached, for its counts, and separately on a storage
with none attached, for its clock; an instrument never perturbs a time. The counted pass is read
twice: when the verb returns (``counts``), and again once the storage's background work has
settled (``background``, the difference). On PostgreSQL the counted storage reaches the server
through the latency proxy, and the work inside the server is read from ``pg_stat_statements`` over
a direct control connection. On SQLite a progress handler counts virtual-machine steps.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import hashlib
import json
import math
import pathlib
import statistics
import time
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.util import await_only

from vfs.storage.backends.database.engine import STATISTICS_NAME

from .corpus import EMBED_DIM, clone_database, drop_database, open_storage, pg_url_for_db
from .latency_proxy import query as proxy_query

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncEngine

    from vfs.storage.backends.database import DatabaseStorage

    from .corpus import EngineKind, ScaleKind
    from .latency_proxy import RunningProxy

COUNTED_STEP_GRANULARITY = 100
"""The progress handler of a counted SQLite storage fires every 100 virtual-machine steps."""
TIMED_STEP_GRANULARITY = 10_000
"""A timed SQLite storage carries the handler only to enforce the deadline, so it fires rarely."""
VOLATILE_FIELDS = frozenset({"created_at", "updated_at", "deleted_at", "granted_at", "ran_at", "vid", "entry_id", "id"})
"""Wall-clock fields and generated identifiers, left out of a fingerprint by name."""
FLOAT_DIGITS = 6
TOP_STATEMENTS = 5
TOP_STATEMENT_BLOCKS = 10_000
"""The top statements are kept only for a call of at least this many blocks, about 80 MB of pages."""
STATEMENT_CHARS = 200
SETTLE_SECONDS = 120.0
ADDITIVE = (
    "statements",
    "bytes_sent",
    "bytes_received",
    "connections",
    "round_trips",
    "ramp_round_trips",
    "blocks",
    "temp_blocks_written",
    "wal_bytes",
    "engine_rows",
    "engine_calls",
    "vm_steps",
)
"""Counts that add up over time, so the background share is the difference of two reads."""


@dataclass(frozen=True)
class Workload:
    """One call to measure, the deployment row that justifies it, and how to prepare each call."""

    name: str
    front: str
    caller: str
    row: str
    call: Callable[[DatabaseStorage], Awaitable[Any]]
    ordered: bool = True
    before: Callable[[DatabaseStorage], Awaitable[None]] | None = None
    cold: bool = False
    embedder: bool = True
    fresh: bool = False
    warmup: int = 1
    iterations: int = 3
    deadline_s: float = 20.0


class SlowError(Exception):
    """A call ran past its workload's deadline; the workload is recorded as slow."""


# ---------------------------------------------------------------------------
# Measuring one workload
# ---------------------------------------------------------------------------


async def measure(workload: Workload, front: Front) -> dict[str, Any]:
    """Run *workload*'s counted pass and timed pass on *front*; a failure is recorded, never raised."""
    record: dict[str, Any] = {
        "name": workload.name,
        "front": workload.front,
        "caller": workload.caller,
        "row": workload.row,
        "status": "ok",
    }
    try:
        if not workload.fresh:
            for counted in (True, False):
                opened = await front.storage(counted=counted, embedder=workload.embedder)
                for _ in range(workload.warmup):
                    await _prepare(workload, opened)
                    await _call(workload, opened)
        record.update(await _counted_pass(workload, front))
        record["ms"] = await _timed_pass(workload, front)
    except SlowError:
        record["status"] = "slow"
        await front.discard_storages()
    except Exception as exc:
        record["status"] = "error"
        record["error"] = f"{type(exc).__name__}: {exc}"[:STATEMENT_CHARS]
        await front.discard_storages()
    return record


async def settle(storage: DatabaseStorage) -> None:
    """Wait for the storage's background work: planner statistics, and rights materialization on heads with it."""
    host = storage._host
    waits = [host.settle_statistics()]
    materialization = getattr(host, "settle_rights_materialization", None)
    if materialization is not None:
        waits.append(materialization())
    await asyncio.wait_for(asyncio.gather(*waits), SETTLE_SECONDS)


def forget_rights(storage: DatabaseStorage) -> None:
    """Empty the storage's rights cache, so the next call resolves its caller cold."""
    storage._rights = type(storage._rights)()


# ---------------------------------------------------------------------------
# The fingerprint of an answer
# ---------------------------------------------------------------------------


def fingerprint(answer: Any, *, ordered: bool) -> str:
    """SHA-256 of every row and field of *answer*; lists are sorted when the verb defines no order."""
    data = _canonical(answer)
    if not ordered:
        data = _sorted_lists(data)
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def answer_summary(answer: Any) -> dict[str, Any]:
    """What a person reads beside the fingerprint: success, row count, first and last path."""
    rows = list(getattr(answer, "nodes", None) or getattr(answer, "rows", None) or ())
    paths = [str(getattr(row, "path", "")) for row in rows]
    errors = [str(getattr(e, "kind", e)) for e in getattr(answer, "errors", ())]
    return {
        "success": bool(getattr(answer, "success", True)),
        "rows": len(rows),
        "first": paths[0] if paths else None,
        "last": paths[-1] if paths else None,
        "errors": errors[:5],
    }


# ---------------------------------------------------------------------------
# The databases and storages of one front
# ---------------------------------------------------------------------------


@dataclass
class Opened:
    """One storage and the instruments attached to it."""

    storage: DatabaseStorage
    statements: Statements | None
    steps: VmSteps | None


class Front:
    """One disposable database for a front's workloads, and the storages opened on it.

    Counted storages carry the instruments and, on PostgreSQL, reach the server through the proxy;
    timed storages carry none and connect directly. Both are cached per embedder setting.
    """

    def __init__(
        self,
        engine: EngineKind,
        scale: ScaleKind,
        tag: str,
        *,
        snapshot_dir: pathlib.Path,
        work_dir: pathlib.Path,
        admin_url: str,
        proxy: RunningProxy | None,
        embed_dim: int = EMBED_DIM,
        empty: bool = False,
    ) -> None:
        self.engine, self.scale, self.tag = engine, scale, tag
        self.snapshot_dir, self.work_dir, self.admin_url = snapshot_dir, work_dir, admin_url
        self.proxy, self.embed_dim, self.empty = proxy, embed_dim, empty
        self.where = ""
        self._opened: dict[tuple[bool, bool], Opened] = {}
        self._control: AsyncEngine | None = None

    async def open(self) -> None:
        """Clone the snapshot, or make an empty database, and open the control connection on PostgreSQL."""
        self.where = await clone_database(
            self.engine,
            self.scale,
            self.tag,
            snapshot_dir=self.snapshot_dir,
            work_dir=self.work_dir,
            admin_url=self.admin_url,
            empty=self.empty,
        )
        if self.engine == "postgres":
            self._control = create_async_engine(self.admin_url, isolation_level="AUTOCOMMIT")

    async def close(self) -> None:
        """Close every storage, the control connection, and drop the database."""
        await self.discard_storages()
        if self._control is not None:
            await self._control.dispose()
        await drop_database(self.engine, self.where, self.admin_url)

    async def storage(self, *, counted: bool, embedder: bool) -> Opened:
        """The cached storage of this kind, opened and first-touched on first use."""
        key = (counted, embedder)
        if key not in self._opened:
            opened = self.fresh(counted=counted, embedder=embedder)
            outcome = await opened.storage.first_touch()
            if not outcome.success:
                raise RuntimeError(f"first touch failed: {outcome.errors}")
            self._opened[key] = opened
        return self._opened[key]

    def fresh(self, *, counted: bool, embedder: bool) -> Opened:
        """A new storage that has opened no connection yet; the caller closes it."""
        if self.engine == "sqlite":
            storage = open_storage("sqlite", sqlite_path=pathlib.Path(self.where), embed_dim=self._dim(embedder))
        else:
            url = make_url(pg_url_for_db(self.where, self.admin_url))
            if counted and self.proxy is not None:
                url = url.set(host="127.0.0.1", port=self.proxy.listen)
            storage = open_storage(
                "postgres", pg_url=url.render_as_string(hide_password=False), embed_dim=self._dim(embedder)
            )
        statements = Statements(storage) if counted else None
        steps = None
        if self.engine == "sqlite":
            steps = VmSteps(storage, COUNTED_STEP_GRANULARITY if counted else TIMED_STEP_GRANULARITY)
        return Opened(storage, statements, steps)

    async def discard_storages(self) -> None:
        """Close every cached storage, after a slow or failed call left one in an unknown state."""
        opened, self._opened = list(self._opened.values()), {}
        for item in opened:
            await _close(item)

    def instruments(self, opened: Opened) -> Instruments:
        """The instruments of one counted call on *opened*."""
        return Instruments(opened, self.proxy, self._control, self.where if self.engine == "postgres" else None)

    def _dim(self, embedder: bool) -> int | None:
        return self.embed_dim if embedder else None


# ---------------------------------------------------------------------------
# Instruments
# ---------------------------------------------------------------------------


class Statements:
    """Statements one storage issues, transaction control included, and the bytes bound and buffered.

    ``statistics_statements`` counts, within ``statements``, those the storage's planner-statistics task
    issued: the task and its inner pass task carry vfs's ``STATISTICS_NAME``, and the hooks run inside them.
    """

    def __init__(self, storage: DatabaseStorage) -> None:
        self.counts = dict.fromkeys(("statements", "bind_bytes", "fetched_bytes", "statistics_statements"), 0)
        engine = storage.engine.sync_engine
        event.listen(engine, "before_cursor_execute", self._before)
        event.listen(engine, "after_cursor_execute", self._after)
        for name in ("begin", "commit", "rollback", "savepoint", "release_savepoint", "rollback_savepoint"):
            event.listen(engine, name, self._control)

    def reset(self) -> None:
        """Zero the counts."""
        self.counts = dict.fromkeys(self.counts, 0)

    def _before(self, conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        self._count()
        self.counts["bind_bytes"] += _value_bytes(parameters)

    def _after(self, conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        # Buffered rows only; a server-side cursor's rows are fetched later and not counted.
        self.counts["fetched_bytes"] += _value_bytes(list(getattr(cursor, "_rows", None) or ()))

    def _control(self, *_: Any) -> None:
        self._count()

    def _count(self) -> None:
        self.counts["statements"] += 1
        if _in_statistics_task():
            self.counts["statistics_statements"] += 1


class VmSteps:
    """A progress handler on every SQLite connection of one storage: it counts steps, and ends a late call.

    It is installed from the pool's connect event, as the storage installs its vector extension, so it
    must be attached before the storage opens its first connection.
    """

    def __init__(self, storage: DatabaseStorage, granularity: int) -> None:
        self.granularity = granularity
        self.ticks = 0
        self.deadline = math.inf
        event.listen(storage.engine.sync_engine, "connect", self._install)

    @property
    def steps(self) -> int:
        """Virtual-machine steps since the last reset, to the granularity."""
        return self.ticks * self.granularity

    def _install(self, dbapi_connection: Any, _record: Any) -> None:
        inner = dbapi_connection._connection
        await_only(inner.set_progress_handler(self._tick, self.granularity))

    def _tick(self) -> int:
        self.ticks += 1
        return 1 if time.monotonic() > self.deadline else 0


class Instruments:
    """Every count of one counted call: statements, the wire, and the work inside the engine."""

    def __init__(self, opened: Opened, proxy: RunningProxy | None, control: AsyncEngine | None, db: str | None) -> None:
        self.opened, self.proxy, self.control, self.db = opened, proxy, control, db

    async def reset(self) -> None:
        """Zero every instrument."""
        if self.opened.statements is not None:
            self.opened.statements.reset()
        if self.opened.steps is not None:
            self.opened.steps.ticks = 0
        if self.proxy is not None:
            proxy_query(self.proxy.stats, reset=True)
        if self.control is not None:
            await self._pg("SELECT pg_stat_statements_reset(0, (SELECT oid FROM pg_database WHERE datname = :db), 0)")

    async def read(self) -> dict[str, int]:
        """Every count since the last reset."""
        counts: dict[str, int] = {}
        statements = self.opened.statements
        if statements is not None:
            counts["statements"] = statements.counts["statements"]
            if self.proxy is None:
                counts["bytes_sent"] = statements.counts["bind_bytes"]
                counts["bytes_received"] = statements.counts["fetched_bytes"]
        if self.opened.steps is not None:
            counts["vm_steps"] = self.opened.steps.steps
        if self.proxy is not None:
            counts.update(proxy_query(self.proxy.stats))
        if self.control is not None:
            found = await self._pg(_PG_SUMS)
            row = found.one()
            counts.update({key: int(value or 0) for key, value in row._mapping.items()})
        return counts

    async def evictions(self) -> int:
        """Statements ``pg_stat_statements`` has evicted since the server started; a move voids the engine counts."""
        if self.control is None:
            return 0
        return int((await self._pg("SELECT dealloc FROM pg_stat_statements_info")).scalar_one())

    async def top_statements(self) -> list[dict[str, Any]]:
        """The statements of the call with the most blocks, five at most, their text cut to 200 characters."""
        if self.control is None:
            return []
        found = await self._pg(_PG_TOP)
        return [
            {"blocks": int(r.blocks), "calls": int(r.calls), "query": " ".join(r.query.split())[:STATEMENT_CHARS]}
            for r in found
        ]

    async def _pg(self, sql: str) -> Any:
        assert self.control is not None
        async with self.control.connect() as conn:
            return await conn.execute(text(sql), {"db": self.db, "limit": TOP_STATEMENTS})


_PG_FILTER = "FROM pg_stat_statements WHERE dbid = (SELECT oid FROM pg_database WHERE datname = :db)"
_PG_SUMS = (
    "SELECT sum(shared_blks_hit + shared_blks_read) AS blocks, sum(temp_blks_written) AS temp_blocks_written,"
    " sum(wal_bytes) AS wal_bytes, sum(rows) AS engine_rows, sum(calls) AS engine_calls " + _PG_FILTER
)
_PG_TOP = (
    "SELECT query, calls, shared_blks_hit + shared_blks_read AS blocks "
    + _PG_FILTER
    + " ORDER BY blocks DESC, calls DESC LIMIT :limit"
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _counted_pass(workload: Workload, front: Front) -> dict[str, Any]:
    if workload.fresh:
        opened = front.fresh(counted=True, embedder=workload.embedder)
    else:
        opened = await front.storage(counted=True, embedder=workload.embedder)
        await settle((await front.storage(counted=False, embedder=workload.embedder)).storage)
    try:
        await _prepare(workload, opened)
        instruments = front.instruments(opened)
        evictions = await instruments.evictions()
        await instruments.reset()
        answer = await _call(workload, opened)
        counts = await instruments.read()
        top = await instruments.top_statements() if counts.get("blocks", 0) >= TOP_STATEMENT_BLOCKS else []
        await settle(opened.storage)
        total = await instruments.read()
        statistics_statements = opened.statements.counts["statistics_statements"] if opened.statements else 0
        evicted = await instruments.evictions() != evictions
    finally:
        if workload.fresh:
            await _close(opened)
    summary = answer_summary(answer)
    counts["rows"] = summary["rows"]
    background = {key: total[key] - counts[key] for key in ADDITIVE if key in counts}
    record = {
        "counts": counts,
        "background": {key: value for key, value in background.items() if value},
        "fingerprint": fingerprint(answer, ordered=workload.ordered),
        "summary": summary,
        "statistics_statements": statistics_statements,
    }
    if top:
        record["top_statements"] = top
    if evicted:
        record["evicted"] = True
    return record


async def _timed_pass(workload: Workload, front: Front) -> dict[str, Any]:
    runs: list[float] = []
    for _ in range(workload.iterations):
        if workload.fresh:
            opened = front.fresh(counted=False, embedder=workload.embedder)
        else:
            opened = await front.storage(counted=False, embedder=workload.embedder)
        try:
            await _prepare(workload, opened)
            started = time.perf_counter()
            await _call(workload, opened)
            runs.append(round((time.perf_counter() - started) * 1000.0, 3))
        finally:
            if workload.fresh:
                await _close(opened)
    return {"median": statistics.median(runs), "min": min(runs), "runs": runs}


async def _prepare(workload: Workload, opened: Opened) -> None:
    if workload.before is not None:
        await workload.before(opened.storage)
    if workload.cold:
        forget_rights(opened.storage)
    await settle(opened.storage)


async def _call(workload: Workload, opened: Opened) -> Any:
    steps = opened.steps
    started = time.monotonic()
    if steps is not None:
        steps.deadline = started + workload.deadline_s
    try:
        answer = await asyncio.wait_for(workload.call(opened.storage), workload.deadline_s)
    except TimeoutError as exc:
        raise SlowError(workload.name) from exc
    finally:
        if steps is not None:
            steps.deadline = math.inf
    if time.monotonic() - started >= workload.deadline_s:
        raise SlowError(workload.name)
    return answer


async def _close(opened: Opened) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(opened.storage.close(), SETTLE_SECONDS)


def _in_statistics_task() -> bool:
    try:
        task = asyncio.current_task()
    except RuntimeError:
        return False
    name = task.get_name() if task is not None else ""
    return name == STATISTICS_NAME or name.startswith(f"{STATISTICS_NAME}-")


def _canonical(value: Any) -> Any:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items() if k not in VOLATILE_FIELDS}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_canonical(item) for item in value]
    if isinstance(value, float):
        return round(value, FLOAT_DIGITS)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def _sorted_lists(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sorted_lists(v) for k, v in value.items()}
    if isinstance(value, list):
        items = [_sorted_lists(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    return value


def _value_bytes(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (bytes, bytearray, memoryview)):
        return len(value)
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    if isinstance(value, (bool, int, float, dt.date, dt.datetime)):
        return 8
    if isinstance(value, uuid.UUID):
        return 16
    if isinstance(value, dict):
        return sum(_value_bytes(v) for v in value.values())
    if isinstance(value, (list, tuple)) or hasattr(value, "__iter__"):
        return sum(_value_bytes(v) for v in value)
    return len(str(value).encode("utf-8"))
