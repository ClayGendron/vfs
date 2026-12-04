"""Probe 02: which ways of touching one shared row survive a rival's committed update under REPEATABLE READ.

Usage: ``uv run python probes/02_hot_row_under_repeatable_read.py``.

Two asyncpg connections, A (the loser) and B (the rival), on a throwaway table ``probe_hot.dir(id, path,
version, deleted_at)`` with ``path`` under a unique index, in a schema of its own dropped at the end.
Each fact prints ``ok`` or the SQLSTATE A's statement raised:

- F1: A at REPEATABLE READ reads, B bumps ``version`` and commits, A runs the guarded bump. The shape of
  ``_bump_parents`` today.
- F2: A at REPEATABLE READ takes ``SELECT ... FOR UPDATE`` on the row as its first statement while B holds
  it; B commits; A bumps.
- F3: A at REPEATABLE READ takes ``pg_advisory_xact_lock`` as its first statement while B holds it and has
  bumped; B commits; A bumps.
- F4: A at READ COMMITTED reads, B bumps and commits, A runs the guarded bump.
- F5: A at REPEATABLE READ reads, B bumps ``version`` and commits, A takes ``FOR KEY SHARE`` on the row.
- F6: as F5, but B changes ``path`` (a key column) instead.
- F7: as F5, but B sets ``deleted_at`` (not a key column) instead.

What it printed on PostgreSQL 19 (``probes/02_results.txt``) is the evidence decision 1 of the spec rests on.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import asyncpg

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

DSN = "postgresql://vfs:vfs@localhost:54320/vfs_conc"
SCHEMA = "probe_hot"
BUMP = f"UPDATE {SCHEMA}.dir SET version = version + 1 WHERE id = 1 AND path = '/d' AND deleted_at IS NULL"


async def reset(admin: asyncpg.Connection) -> None:
    await admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}")
    await admin.execute(
        f"CREATE TABLE {SCHEMA}.dir (id int PRIMARY KEY, path text NOT NULL UNIQUE, version int NOT NULL,"
        " deleted_at timestamptz)"
    )
    await admin.execute(f"INSERT INTO {SCHEMA}.dir VALUES (1, '/d', 1, NULL)")


async def outcome(statement: Awaitable[object]) -> str:
    try:
        await statement
    except asyncpg.PostgresError as exc:
        return f"{exc.sqlstate} {type(exc).__name__}"
    return "ok"


async def snapshot_then(isolation: str, rival: str, then: str) -> str:
    """A takes its snapshot with a plain read, B runs *rival* and commits, A runs *then*."""
    a, b = await asyncpg.connect(DSN), await asyncpg.connect(DSN)
    try:
        await a.execute(f"BEGIN ISOLATION LEVEL {isolation}")
        await a.fetch(f"SELECT version FROM {SCHEMA}.dir WHERE id = 1")
        await b.execute(rival)
        result = await outcome(a.fetch(then))
        await a.execute("ROLLBACK")
        return result
    finally:
        await a.close()
        await b.close()


async def lock_first(first: str, rival_lock: str) -> str:
    """B holds a lock and has bumped; A's first statement waits on that lock; B commits; A bumps."""
    a, b = await asyncpg.connect(DSN), await asyncpg.connect(DSN)
    try:
        await b.execute("BEGIN")
        await b.fetch(rival_lock)
        await b.execute(BUMP)
        await a.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        waiting = asyncio.ensure_future(a.fetch(first))
        await asyncio.sleep(0.2)
        await b.execute("COMMIT")
        first_result = await outcome(waiting)
        result = first_result if first_result != "ok" else await outcome(a.execute(BUMP))
        await a.execute("ROLLBACK")
        return result
    finally:
        await a.close()
        await b.close()


async def main() -> None:
    admin = await asyncpg.connect(DSN)
    facts: list[tuple[str, Callable[[], Awaitable[str]]]] = [
        ("F1 RR read, rival bump, guarded bump", lambda: snapshot_then("REPEATABLE READ", BUMP, BUMP)),
        (
            "F2 RR first statement FOR UPDATE waits on rival",
            lambda: lock_first(
                f"SELECT 1 FROM {SCHEMA}.dir WHERE id = 1 FOR UPDATE", f"SELECT 1 FROM {SCHEMA}.dir WHERE id = 1"
            ),
        ),
        (
            "F3 RR first statement advisory lock waits on rival",
            lambda: lock_first("SELECT pg_advisory_xact_lock(42)", "SELECT pg_advisory_xact_lock(42)"),
        ),
        ("F4 RC read, rival bump, guarded bump", lambda: snapshot_then("READ COMMITTED", BUMP, BUMP)),
        (
            "F5 RR read, rival bump, FOR KEY SHARE",
            lambda: snapshot_then("REPEATABLE READ", BUMP, f"SELECT 1 FROM {SCHEMA}.dir WHERE id = 1 FOR KEY SHARE"),
        ),
        (
            "F6 RR read, rival moves path, FOR KEY SHARE",
            lambda: snapshot_then(
                "REPEATABLE READ",
                f"UPDATE {SCHEMA}.dir SET path = '/e' WHERE id = 1",
                f"SELECT 1 FROM {SCHEMA}.dir WHERE id = 1 FOR KEY SHARE",
            ),
        ),
        (
            "F7 RR read, rival tombstones, FOR KEY SHARE",
            lambda: snapshot_then(
                "REPEATABLE READ",
                f"UPDATE {SCHEMA}.dir SET deleted_at = now() WHERE id = 1",
                f"SELECT 1 FROM {SCHEMA}.dir WHERE id = 1 FOR KEY SHARE",
            ),
        ),
    ]
    try:
        print(await admin.fetchval("SELECT version()"))
        for name, fact in facts:
            await reset(admin)
            print(f"{name:52} {await fact()}")
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await admin.close()


if __name__ == "__main__":
    asyncio.run(main())
