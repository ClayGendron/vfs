"""A cascade delete of a grandparent beside a create beneath it, ordered by hand, at the branch's level and at dev's.

The create has inserted its row and bumped its parent and waits before its fence; the delete then runs to its commit
while the create holds the parent's row lock; the create is released after a pause and commits.

Run from the repository root: VFS_TEST_POSTGRES_URL=... PYTHONPATH=. uv run pytest <this file> -n 2 -p no:cacheprovider
--rootdir=. -c pyproject.toml --timeout 60. Printed on 2026-12-04 against PostgreSQL 19 at 96a97b49: see the code review.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from sqlalchemy import select
from tests.support.server_schemas import server_storage

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import authorized

ENV = "VFS_TEST_POSTGRES_URL"


async def _state(storage) -> dict[str, bool]:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(entry.c.path, entry.c.deleted_at))).all()
    return {r.path: r.deleted_at is None for r in rows}


@pytest.mark.parametrize("mode", ["branch", "dev"])
async def test_create_beside_grandparent_delete(mode: str, monkeypatch) -> None:
    async with server_storage(ENV) as storage:
        if mode == "dev":
            storage._host._profile = replace(storage._host.profile, write_isolation=None, guard_miss="reprobe")
        assert (await storage.mkdir(path=Path("/a/b"), parents=True)).success
        bumped, go = asyncio.Event(), asyncio.Event()
        original = authorized.hold_rights

        async def paused(session, *args, **kwargs):
            if not bumped.is_set():
                bumped.set()
                await go.wait()
            return await original(session, *args, **kwargs)

        monkeypatch.setattr(authorized, "hold_rights", paused)
        create = asyncio.create_task(storage.write(entries=[Entry(path=Path("/a/b/f.md"), content="x")]))
        await bumped.wait()
        delete = asyncio.create_task(storage.delete(path=Path("/a")))
        await asyncio.sleep(1.0)
        go.set()
        created, deleted = await create, await delete
        state = await _state(storage)
        print(mode, "create", created.success, created.errors, "delete", deleted.success, deleted.errors, state)
        live_under_dead = state.get("/a/b/f.md") is True and state.get("/a/b") is False
        assert not live_under_dead, f"{mode}: /a/b/f.md live under a deleted /a/b: {state}"
