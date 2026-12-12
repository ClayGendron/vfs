"""Count lock waits per mount during a producing batch and an overlapping pass."""

from __future__ import annotations

import ctypes
import os
from collections import Counter
from typing import TYPE_CHECKING, Any

from sqlalchemy import event

from vfs.storage.backends.database import DatabaseStorage

if TYPE_CHECKING:
    from vfs.embedding import EmbeddingProvider

LOG_WAITS = {"log_lock_waits": "on", "deadlock_timeout": "1ms", "client_min_messages": "log"}


class Watch:
    def __init__(self, url: str, schema: str | None, meter: EmbeddingProvider, role: int) -> None:
        self.role = role
        self.events: Counter[str] = Counter()
        self.handle = None
        options = {}
        if schema:
            options = {"connect_args": {"server_settings": LOG_WAITS}}
        else:
            self.handle = ctypes.CDLL(os.environ["LOAD_WAL"])
            self.handle.load_count.restype = ctypes.c_longlong
            self.handle.load_count.argtypes = [ctypes.c_int] * 3
        self.db = DatabaseStorage(url=url, schema=schema, embedder=meter, engine_arguments=options)
        engine = self.db._host.engine.sync_engine
        event.listen(engine, "connect", self.connect)
        event.listen(engine, "after_cursor_execute", self.after)
        event.listen(engine, "handle_error", self.failure)

    def connect(self, conn: Any, _: Any) -> None:
        if self.handle:
            conn.run_async(self.attach)
        else:
            conn.driver_connection.add_log_listener(self.notice)

    async def attach(self, conn: Any) -> None:
        await conn.enable_load_extension(True)
        try:
            await conn.load_extension(os.environ["LOAD_WAL"])
        finally:
            await conn.enable_load_extension(False)
        async with conn.execute("SELECT observe_locks(?)", (self.role,)) as cursor:
            assert await cursor.fetchone() == (1,)

    def notice(self, _: Any, log: Any) -> None:
        if "still waiting for" in log.message:
            self.events["waiting"] += 1
        elif " acquired " in log.message:
            self.events["acquired"] += 1

    def after(self, _: Any, _cursor: Any, sql: str, params: Any, _context: Any, many: bool) -> None:
        if sql.startswith("BEGIN IMMEDIATE"):
            self.events["begin_immediate"] += 1
        if sql.startswith("UPDATE ") and "vfs_chunks SET embedding=" in sql:
            self.events["landing_calls"] += 1
            self.events["landing_parameters"] += len(params) if many else 1

    def failure(self, error: Any) -> None:
        self.events[getattr(error.original_exception, "sqlite_errorname", "error")] += 1

    def read(self) -> Counter[str]:
        counts = self.events.copy()
        if self.handle:
            for group, name in enumerate(["writer", "other_exclusive", "shared"]):
                counts[name] = self.handle.load_count(self.role, group, 0)
                counts[name + "_busy"] = self.handle.load_count(self.role, group, 1)
        else:
            counts.update(waiting=0, acquired=0)
        return counts

    def start(self) -> None:
        self.before = self.read()

    def report(self) -> dict[str, int]:
        counts = self.read()
        counts.subtract(self.before)
        return dict(counts)
