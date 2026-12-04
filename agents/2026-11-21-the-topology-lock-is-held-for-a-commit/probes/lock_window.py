"""How long a 10,000-target delete holds the topology lock, and which other calls wait behind it.

Run from the repository root:

    uv run python agents/2026-11-21-the-topology-lock-is-held-for-a-commit/probes/lock_window.py postgres URL
    uv run python agents/2026-11-21-the-topology-lock-is-held-for-a-commit/probes/lock_window.py sqlite

Phase 1 deletes 10,000 files alone and counts the statements its connection
issues from the lock read to the commit. Phase 2 freezes a second 10,000-file
delete at its claim window (lock held, every read done, nothing written),
starts one rival of each kind, waits two seconds, records which rivals
returned and, on Postgres, which backends wait on a lock and on what, then
lets the delete commit and records when the rest return. On Postgres the
probe makes a schema of its own and drops it at the end.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import uuid
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import seams
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.replace import EditOperation

SYSTEM = Authority.system()
FILES = 10_000
FROZEN_SECONDS = 2.0
RIVAL_DEADLINE = 60.0


class Tape:
    """Every statement each connection issues, and where the lock read and the commit fell."""

    def __init__(self) -> None:
        self.by_conn: dict[int, list[str]] = {}
        self.lock_at: dict[int, int] = {}
        self.lock_time: dict[int, float] = {}
        self.commits: list[tuple[int, int, float]] = []
        self.held: list[tuple[list[str], float]] = []

    def attach(self, sync_engine: Any) -> None:
        event.listen(sync_engine, "before_cursor_execute", self._statement)
        event.listen(sync_engine, "commit", self._commit)

    def _statement(self, conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        key = id(conn.connection.dbapi_connection)
        seen = self.by_conn.setdefault(key, [])
        seen.append(statement)
        if "vfs_lock" in statement and key not in self.lock_at:
            self.lock_at[key] = len(seen)
            self.lock_time[key] = time.monotonic()

    def _commit(self, conn: Any) -> None:
        key = id(conn.connection.dbapi_connection)
        if key in self.lock_at:
            seen = self.by_conn.get(key, [])
            now = time.monotonic()
            self.commits.append((key, len(seen) - self.lock_at[key], now))
            self.held.append((seen[self.lock_at[key] :], now - self.lock_time[key]))
            del self.lock_at[key]


async def seeded(storage: Any, prefix: str) -> list[Any]:
    entries = [Entry(path=Path(f"{prefix}/f{n:05}.md"), content=f"body {n}") for n in range(FILES)]
    written = await storage.write(entries=entries, parents=True, authority=SYSTEM)
    assert written.success, written.errors
    return list(written.observations)


async def world(storage: Any) -> None:
    small = ["/other/a.md", "/other/b.md", "/other/c.md", "/src/m.md", "/src/c.md", "/gone.md", "/swept.md"]
    entries = [Entry(path=Path(p), content="x") for p in small]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
    assert (await storage.mkdir(path=Path("/dst"), authority=SYSTEM)).success
    assert (await storage.delete(path=Path("/gone.md"), authority=SYSTEM)).success


def rivals(storage: Any) -> dict[str, Any]:
    """One call of each kind, each on its own connection, against paths the frozen delete never touches."""
    sweep = getattr(storage, "sweep", None) or storage.destroy
    return {
        "delete": lambda: storage.delete(path=Path("/other/a.md"), authority=SYSTEM),
        "restore": lambda: storage.restore(path=Path("/gone.md"), authority=SYSTEM),
        "move": lambda: storage.move(operations=[ResolvedPair(Path("/src/m.md"), Path("/dst/m.md"))]),
        "copy": lambda: storage.copy(operations=[ResolvedPair(Path("/src/c.md"), Path("/dst/c.md"))]),
        "sweep/destroy": lambda: sweep(path=Path("/.vfs/trash"), authority=SYSTEM),
        "read": lambda: storage.read(path=Path("/other/b.md"), authority=SYSTEM),
        "glob": lambda: storage.glob(patterns=("/other/**",)),
        "search": lambda: storage.search(query="body", authority=SYSTEM),
        "write new": lambda: storage.write(entries=[Entry(path=Path("/other/new.md"), content="n")]),
        "edit existing": lambda: storage.edit(
            path=Path("/other/c.md"), edits=[EditOperation(old="x", new="y")], authority=SYSTEM
        ),
    }


async def waiting_on_locks(url: str) -> list[str]:
    """Backends waiting on a lock, with the relation and the blocking pids, from pg_stat_activity and pg_locks."""
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT a.pid, a.wait_event_type, a.wait_event, l.locktype, l.relation::regclass::text AS rel,"
                    " l.mode, pg_blocking_pids(a.pid) AS blockers, left(a.query, 70) AS query"
                    " FROM pg_stat_activity a LEFT JOIN pg_locks l ON l.pid = a.pid AND NOT l.granted"
                    " WHERE a.wait_event_type = 'Lock' AND a.datname = current_database()"
                )
            )
            return [
                f"pid {r.pid} {r.wait_event}/{r.locktype} {r.rel} {r.mode} blocked by {r.blockers}: {r.query}"
                for r in rows
            ]
    finally:
        await engine.dispose()


async def run(storage: Any, url: str | None) -> None:
    tape = Tape()
    tape.attach(storage._host.engine.sync_engine)
    await world(storage)
    first = await seeded(storage, "/big")
    second = await seeded(storage, "/bulk")

    tape.commits.clear()
    tape.held.clear()
    started = time.monotonic()
    result = await storage.delete(observations=first, authority=SYSTEM)
    assert result.success, result.errors
    [(_, statements, committed)] = tape.commits
    print(f"phase 1: delete of {FILES} targets: {statements} statements from the lock read to the commit")
    [(body, held)] = tape.held
    print(f"phase 1: whole call {committed - started:.2f}s, lock read to commit {held:.2f}s (one run, not a test)")
    for statement in body:
        print("phase 1: under the lock:", " ".join(statement.split())[:110])

    tape.commits.clear()
    report: dict[str, str] = {}
    tasks: dict[str, asyncio.Task[Any]] = {}
    frozen_at = 0.0

    async def frozen() -> None:
        nonlocal frozen_at
        seams.clear("delete:post-collect")
        frozen_at = time.monotonic()
        for name, call in rivals(storage).items():
            tasks[name] = asyncio.ensure_future(asyncio.wait_for(call(), RIVAL_DEADLINE))
        await asyncio.sleep(FROZEN_SECONDS)
        for name, task in tasks.items():
            report[name] = "returned while the lock was held" if task.done() else "waited"
        if url is not None:
            for line in await waiting_on_locks(url):
                print("phase 2: waiting:", line)

    seams.install("delete:post-collect", frozen)
    result = await storage.delete(observations=second, authority=SYSTEM)
    assert result.success, result.errors
    released = time.monotonic()
    for name, task in tasks.items():
        outcome = await task
        ok = "ok" if outcome.success else f"refused {[e.kind for e in outcome.errors]}"
        late = released - frozen_at
        print(f"phase 2: {name:14} {report[name]:34} {ok}; the frozen delete held the lock {late:.2f}s")


async def main() -> None:
    engine_name = sys.argv[1]
    if engine_name == "postgres":
        url = sys.argv[2]
        schema = f"vfs_probe_{uuid.uuid4().hex[:10]}"
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        storage = PostgresStorage(url=url, schema=schema)
        try:
            await run(storage, url)
        finally:
            await storage.close()
            async with admin.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            await admin.dispose()
        return
    with tempfile.TemporaryDirectory() as scratch:
        storage = SQLiteStorage(path=os.path.join(scratch, "probe.db"))
        try:
            await run(storage, None)
        finally:
            await storage.close()


if __name__ == "__main__":
    asyncio.run(main())
