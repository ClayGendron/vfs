"""Role-local lock and retry counters for real DatabaseStorage calls."""

from __future__ import annotations

import ctypes
import math
import os
import re
from collections import Counter
from contextvars import ContextVar
from time import monotonic
from typing import TYPE_CHECKING, Any, cast

from fixture import mount, postgres
from sqlalchemy import event

if TYPE_CHECKING:
    from collections.abc import Iterable

ROLE_NAMES = ("read", "write", "batch", "refresh", "hot", "probe", "rebuild")
WAL_GROUPS = (
    "exclusive_offset_0",
    "other_exclusive",
    "shared",
    "exclusive_checkpoint",
    "exclusive_recovery",
    "exclusive_read_mark",
    "begin_immediate_foreground",
    "begin_immediate_statistics",
)
WAIT = re.compile(r"process \d+ (still waiting for|acquired) (\w+) on (\w+).* after ([.\d]+) ms(?: at character \d+)?")
WAL = None
if not postgres():
    WAL = ctypes.CDLL(os.environ["LOAD_WAL"])
    WAL.load_count.restype = ctypes.c_longlong
    WAL.load_count.argtypes = [ctypes.c_int] * 3


# ---------------------------------------------------------------------------
# Observations
# ---------------------------------------------------------------------------


def milliseconds(seconds: float) -> float:
    return round(seconds * 1000, 3)


def distribution(seconds: Iterable[float]) -> dict:
    values = sorted(seconds)
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        **{
            name: milliseconds(values[math.ceil(len(values) * p / 100) - 1])
            for p, name in ((50, "p50"), (95, "p95"), (99, "p99"), (100, "max"))
        },
    }


class Meter:
    """One mount per role. All live statement bindings and transaction modes stay VFS defaults."""

    def __init__(self, role: str) -> None:
        self.role = ROLE_NAMES.index(role)
        self.store = mount(role)
        self.current = {}
        self.serial = 0
        self.call = ContextVar("load_request", default=0)
        self.clear()
        engine = self.store._host.engine.sync_engine
        event.listen(engine, "connect", self.connect)
        if postgres():
            event.listen(engine, "before_cursor_execute", self.inflight)
        else:
            event.listen(engine, "before_cursor_execute", self.before)
            event.listen(engine, "after_cursor_execute", self.after)
            event.listen(engine, "handle_error", self.failure)
        retry = self.store._host.with_retry

        async def counted(fn: Any) -> Any:
            self.counts["retry_scopes"] += 1
            self.serial += 1
            self.call.set(self.serial)
            first = True

            async def attempt() -> Any:
                nonlocal first
                self.counts["attempts"] += 1
                if not first:
                    self.counts["retries"] += 1
                first = False
                return await fn()

            return await retry(attempt)

        # Install the counter only on the mounted instance. The callback is already bound.
        cast("Any", self.store._host).with_retry = counted

    def clear(self) -> None:
        self.counts = Counter(retries=0)
        self.waited = set()
        self.handoffs = []
        self.begin = []
        self.base = self.wal_state()

    def wal_state(self) -> dict:
        if not WAL:
            return {}
        return {key: [WAL.load_count(self.role, i, j) for j in range(2)] for i, key in enumerate(WAL_GROUPS)}

    def connect(self, dbapi_connection: Any, _record: Any) -> None:
        if postgres():
            dbapi_connection.driver_connection.add_log_listener(self.lock_event)
        else:
            dbapi_connection.run_async(self.load_wal)

    async def load_wal(self, conn: Any) -> None:
        await conn.enable_load_extension(True)
        try:
            await conn.load_extension(os.environ["LOAD_WAL"])
        finally:
            await conn.enable_load_extension(False)
        async with conn.execute("SELECT observe_locks(?)", (self.role,)) as cursor:
            if (await cursor.fetchone()) != (1,):
                raise ValueError("WAL observation unavailable")

    def inflight(self, conn: Any, _cursor: Any, statement: str, _params: Any, _ctx: Any, _many: Any) -> None:
        pid = conn.connection.driver_connection.get_server_pid()
        if statement.startswith("UPDATE vfs_entries SET version=") and "incoming.v_path" in statement:
            operation = "parent_bump"
            self.counts["bump_statements"] += 1
        else:
            operation = statement.split(" ", 1)[0][:15].lower()
        self.current[pid] = (self.call.get(), operation)

    def lock_event(self, conn: Any, message: Any) -> None:
        match = WAIT.fullmatch(message.message)
        if match:
            action, mode, target, ms = match.groups()
            key = mode + "_" + target
            if action == "acquired":
                self.counts["acquired_" + key] += 1
                self.handoffs.append(float(ms) / 1000)
                call, kind = self.current.get(conn.get_server_pid(), (0, "unattributed"))
                self.counts["acquired_in_" + kind] += 1
                self.waited.add(call)
            else:
                self.counts["waiting_" + key] += 1
        elif "waiting for" in message.message or " acquired " in message.message:
            self.counts["unparsed"] += 1

    def before(self, _conn: Any, _cursor: Any, statement: str, _params: Any, ctx: Any, _many: Any) -> None:
        if statement.startswith("BEGIN IMMEDIATE"):
            self.counts["begin_requests"] += 1
            ctx.load_started = monotonic()

    def after(self, _conn: Any, _cursor: Any, statement: str, _params: Any, ctx: Any, _many: Any) -> None:
        if statement.startswith("BEGIN IMMEDIATE"):
            self.begin.append(monotonic() - ctx.load_started)

    def failure(self, ctx: Any) -> None:
        self.counts[getattr(ctx.original_exception, "sqlite_errorname", "unknown")] += 1

    def report(self) -> dict:
        if postgres():
            return {
                **self.counts,
                "scopes_with_acquired_wait": len(self.waited),
                "acquired_wait_ms": distribution(self.handoffs),
            }
        return {
            **self.counts,
            "begin_immediate_ms": distribution(self.begin),
            "shm_attempts_busy": {
                k: [a - b for a, b in zip(v, self.base[k], strict=True)] for k, v in self.wal_state().items()
            },
        }
