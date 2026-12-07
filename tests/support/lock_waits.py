"""Waiting, on a real server, until a call queues behind another transaction's lock.

A race test holds one transaction at a seam and starts a rival that must queue behind it. The rival's
wait is not visible from Python, so the server is asked: Postgres lists every backend that waits on a
lock in ``pg_stat_activity``. The count is narrowed to statements naming the test's own schema, so two
runs on one server never see each other's waits.

    task = asyncio.ensure_future(storage.write(...))
    await until_a_call_waits_on_a_lock(storage, task)
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

LOCK_WAITERS = text(
    "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND position(:schema IN query) > 0"
)
"""How many server backends queue behind another transaction's lock on a statement naming ``:schema``."""

LOCK_WAIT_DEADLINE = 30
"""The seconds :func:`until_a_call_waits_on_a_lock` waits before it gives up, so a missed wait ends the test."""


async def lock_waiters(storage: DatabaseStorage) -> int:
    """How many statements on *storage*'s schema wait on a lock now, read on a connection of its own."""
    async with storage._host.engine.connect() as probe:
        await probe.execution_options(isolation_level="AUTOCOMMIT")
        return int((await probe.execute(LOCK_WAITERS, _schema_of(storage))).scalar_one())


async def until_a_call_waits_on_a_lock(storage: DatabaseStorage, task: asyncio.Future[Any]) -> None:
    """Return once a statement on *storage*'s schema waits on a lock, or *task* has ended."""
    async with storage._host.engine.connect() as probe:
        await probe.execution_options(isolation_level="AUTOCOMMIT")
        async with asyncio.timeout(LOCK_WAIT_DEADLINE):
            while not task.done() and not (await probe.execute(LOCK_WAITERS, _schema_of(storage))).scalar():
                await asyncio.sleep(0.01)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _schema_of(storage: DatabaseStorage) -> dict[str, str]:
    """The bind that narrows the count to statements naming *storage*'s schema."""
    return {"schema": f"{storage._host.tables.entry.schema}."}
