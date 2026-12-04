"""What each engine argument the spec names gets today: refused at construction, or accepted and answered later.

Run from the repository root, SQLite only, no server:

    uv run python agents/2026-11-21-a-storage-owns-its-engine-well/probe-02-engine-arguments-accepted-today.py
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile

from sqlalchemy.ext.asyncio import create_async_engine

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage


async def _answer(label: str, build) -> None:  # noqa: ANN001
    try:
        storage = build()
    except ValueError as exc:
        print(f"{label}: refused at construction: {str(exc)[:110]}")
        return
    result = await storage.first_touch()
    if result.success:
        print(f"{label}: accepted; first touch succeeded; pool {type(storage.engine.sync_engine.pool).__name__}")
    else:
        error = result.errors[0]
        print(f"{label}: accepted; first touch answered {error.kind} retryable={error.retryable}")
    await storage.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        url = f"sqlite+aiosqlite:///{directory}/probe.db"
        await _answer(
            "sync creator",
            lambda: DatabaseStorage(url=url, engine_arguments={"creator": lambda: sqlite3.connect(":memory:")}),
        )
        await _answer(
            "connect_args autocommit",
            lambda: DatabaseStorage(url=url, engine_arguments={"connect_args": {"autocommit": True}}),
        )
        auto = DatabaseStorage(url=url, engine_arguments={"connect_args": {"autocommit": True}})
        wrote = await auto.write(entries=[Entry(path=Path("/auto.txt"), content="a")])
        await auto.close()
        reader = DatabaseStorage(url=url)
        landed = (await reader.read(path=Path("/auto.txt"))).success
        await reader.close()
        print(
            f"connect_args autocommit: write answered success={wrote.success} {[(e.kind.value, e.retryable, str(e.message)[:80]) for e in wrote.errors]}; a second storage reads it: {landed}"
        )
        shared = create_async_engine(url).sync_engine.pool
        first = DatabaseStorage(url=url, engine_arguments={"pool": shared})
        second = DatabaseStorage(url=url, engine_arguments={"pool": shared})
        print(
            f"one pool given to two storages: both built, same pool: {first.engine.sync_engine.pool is second.engine.sync_engine.pool}"
        )
        await first.close()
        await second.close()
    memory = "sqlite+aiosqlite:///file::memory:?cache=shared&uri=true"
    storage = DatabaseStorage(url=memory)
    print(f"file::memory: shared cache: pool {type(storage.engine.sync_engine.pool).__name__}")
    assert (await storage.first_touch()).success
    writes = await asyncio.gather(
        *(storage.write(entries=[Entry(path=Path(f"/f{n}.txt"), content="x")]) for n in range(8))
    )
    failed = [str(w.errors[0])[:90] for w in writes if not w.success]
    print(f"file::memory: shared cache: 8 writes at once, {len(failed)} failed; first: {failed[:1]}")
    await storage.close()


asyncio.run(asyncio.wait_for(main(), timeout=120))
