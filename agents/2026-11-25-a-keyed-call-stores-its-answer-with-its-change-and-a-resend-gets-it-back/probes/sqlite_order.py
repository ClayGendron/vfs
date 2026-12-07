"""On SQLite, where a writer's lock is taken against a claim, and what a second send of one key does, statement by statement.

Run from a checkout that holds the same tree: ``uv run python <this file>``. It writes one SQLite file in a
temporary directory that it removes. The claim table is a stand-in made for the probe, ``probe_claims``, since
the replay tables are not built; each writer session is opened as ``_mutate`` opens one, through the storage's
own session factory with ``write_execution_options``, so the storage's own begin listener sends its ``BEGIN``.
Every statement each session sends is logged with its session's label, in the order sent.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as FilePath
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.core import BUSY_TIMEOUT_CAP
from vfs.storage.backends.database.dialects import write_execution_options
from vfs.storage.backends.sqlite import SQLiteStorage

CLAIM = text("INSERT INTO probe_claims (request_id) VALUES (:id) ON CONFLICT (request_id) DO NOTHING")
LOG: list[str] = []


def listen(storage: SQLiteStorage) -> None:
    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def _log(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:  # noqa: ARG001
        label = conn.get_execution_options().get("probe_label", "-")
        LOG.append(f"{label}: {' '.join(statement.split())[:80]}")


def options(storage: SQLiteStorage, label: str, **extra: Any) -> dict[str, Any]:
    return {**write_execution_options(storage._host.profile), "probe_label": label, **extra}


async def first_send(storage: SQLiteStorage, held: asyncio.Event, release: asyncio.Event) -> None:
    async with storage._host.session_factory() as session:
        await session.connection(execution_options=options(storage, "A"))
        LOG.append("A: writer session open; no statement of a body has run")
        claimed = (await session.execute(CLAIM, {"id": "k"})).rowcount
        LOG.append(f"A: claim touched {claimed} row")
        held.set()
        await release.wait()
        await session.commit()
        LOG.append("A: committed")


async def second_send(storage: SQLiteStorage, label: str, cap: int | None) -> str:
    extra = {BUSY_TIMEOUT_CAP: cap} if cap is not None else {}
    try:
        async with storage._host.session_factory() as session:
            await session.connection(execution_options=options(storage, label, **extra))
            LOG.append(f"{label}: writer session open")
            claimed = (await session.execute(CLAIM, {"id": "k"})).rowcount
            LOG.append(f"{label}: claim touched {claimed} rows")
            await session.commit()
            return f"claim touched {claimed} rows"
    except OperationalError as exc:
        LOG.append(f"{label}: refused at the writer session's open: {exc.orig}")
        return f"refused: {exc.orig}"


async def main(folder: str) -> None:
    database = FilePath(folder) / "order.db"
    storage = SQLiteStorage(path=database)
    await storage.write(entries=[Entry(path=Path("/a.txt"), content="a\n")], authority=Authority.system())
    await storage.close()
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE probe_claims (request_id TEXT PRIMARY KEY)")
    storage = SQLiteStorage(path=database)
    listen(storage)

    held, release = asyncio.Event(), asyncio.Event()
    first = asyncio.create_task(first_send(storage, held, release))
    await held.wait()
    print("== Case 1: a second send while the first holds its claim, its wait capped at 200 ms")
    print(f"B answered: {await second_send(storage, 'B', 200)}")

    print("== Case 2: a second send with the profile's own wait, the first released once B's BEGIN is sent")
    second = asyncio.create_task(second_send(storage, "C", None))
    for _ in range(500):
        if any(line.startswith("C: BEGIN") for line in LOG):
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.2)
    LOG.append("-: C's BEGIN was sent and C has not opened; releasing A")
    release.set()
    await first
    print(f"C answered: {await second}")
    await storage.close()
    print("== Every statement in the order sent")
    for line in LOG:
        print(f"   {line}")


with tempfile.TemporaryDirectory() as scratch:
    asyncio.run(main(scratch))
