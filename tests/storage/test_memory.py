"""The in-memory storage's capability pin and single-connection
concurrency contract.

One ``StaticPool`` connection serves the whole storage, so the engine
host serializes sessions: overlapping callers queue, never collide,
and the database survives a cold-start storm intact.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import event

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage


def test_capabilities_pin_the_landed_set() -> None:
    # A drift alarm in both directions: this pin must move together
    # with the backend's declaration ("exec" is the unlanded family).
    assert InMemoryStorage().capabilities() == frozenset(
        {
            "read",
            "stat",
            "versions",
            "ls",
            "tree",
            "glob",
            "grep",
            "search",
            "traverse",
            "write",
            "edit",
            "mkdir",
            "mkedge",
            "rmedge",
            "delete",
            "restore",
            "destroy",
            "move",
            "copy",
            "chmod",
            "accept_body",
            "grant",
            "revoke",
            "grants",
            "set_posture",
            "add_member",
            "remove_member",
        }
    )


@pytest.mark.parametrize(
    "build",
    [InMemoryStorage, lambda: DatabaseStorage(url="sqlite+aiosqlite:///file::memory:?cache=shared&uri=true")],
    ids=["private", "shared cache"],
)
async def test_an_in_memory_storage_declares_no_durability_and_sends_no_probe(build) -> None:
    """Guards: SQLite answers ``synchronous`` as FULL for a database in memory, which keeps nothing past it."""
    storage = build()
    sent: list[str] = []
    event.listen(
        storage.engine.sync_engine,
        "before_cursor_execute",
        lambda _conn, _cursor, statement, *_rest: sent.append(statement) if "synchronous" in statement else None,
    )
    assert (await storage.first_touch()).success is True
    assert ("durability" in storage.traits(), sent) == (False, [])
    await storage.close()


class TestInMemoryConcurrency:
    async def test_overlapping_writes_on_a_warm_storage_both_succeed(self) -> None:
        storage = InMemoryStorage()
        assert (await storage.write(entries=[Entry(path=Path("/warm.txt"), content="x")])).success
        first, second = await asyncio.gather(
            storage.write(entries=[Entry(path=Path("/a.txt"), content="x")]),
            storage.write(entries=[Entry(path=Path("/b.txt"), content="x")]),
        )
        assert first.success, first.errors
        assert second.success, second.errors
        await storage.close()

    async def test_cold_start_write_storm_all_succeed_and_data_survives(self) -> None:
        # The review's storm: 30 concurrent writes on a fresh instance
        # hung the loop or wiped the database before serialization.
        storage = InMemoryStorage()
        results = await asyncio.gather(
            *(storage.write(entries=[Entry(path=Path(f"/f{i:02}.txt"), content="x")]) for i in range(30))
        )
        assert all(result.success for result in results)
        listing = await storage.ls(path=Path("/"))
        assert listing.success
        assert len(listing.rows) == 30
        await storage.close()

    async def test_reads_overlap_writes_cleanly(self) -> None:
        storage = InMemoryStorage()
        assert (await storage.write(entries=[Entry(path=Path("/r.txt"), content="body")])).success
        read, write = await asyncio.gather(
            storage.read(path=Path("/r.txt")),
            storage.write(entries=[Entry(path=Path("/w.txt"), content="x")]),
        )
        assert read.success and write.success
        assert read.rows[0].content == "body"
        await storage.close()
