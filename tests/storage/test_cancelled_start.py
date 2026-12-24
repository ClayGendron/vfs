"""The start that writes the tools' entries is a task of the file system, and closing the file system ends it whole.

A caller that waits on the start and is cancelled leaves it running. When the file system is closed
while the start is still inside a round trip of its storage, the start is cancelled and its storage
closed after it: no connection the start opened is left behind unclosed.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import event

from tests.support.cancelled_callers import (
    TURNS,
    HeldRoundTrip,
    Host,
    cancel_while_held,
    held_round_trips,
    starts_with,
)
from vfs import AsyncVirtualFileSystem, Authority

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Iterator

SYSTEM = Authority.system()


@pytest.fixture
def round_trip(monkeypatch: pytest.MonkeyPatch) -> Iterator[HeldRoundTrip]:
    held = held_round_trips(monkeypatch)
    yield held
    held.let_go()


class Closes:
    """How many connections the pool of *host* opened and how many it closed, from the moment this is made."""

    def __init__(self, host: Host) -> None:
        self.opened = 0
        self.closed = 0
        pool = host.engine.sync_engine
        event.listen(pool, "connect", self._opened)
        event.listen(pool, "close", self._closed)
        event.listen(pool, "close_detached", self._closed)

    def _opened(self, *_args: object) -> None:
        self.opened += 1

    def _closed(self, *_args: object) -> None:
        self.closed += 1


@pytest.mark.parametrize("held", ["execute PRAGMA busy_timeout", "execute SELECT vfs_entries.path"])
async def test_a_file_system_closed_while_its_start_is_in_a_round_trip_closes_every_connection_it_opened(
    round_trip: HeldRoundTrip, tmp_path: pathlib.Path, held: str
) -> None:
    host = Host("in a file", tmp_path / "one")
    try:
        kernel = AsyncVirtualFileSystem(storage=host.storage, default_authority=SYSTEM, log=False, homes=False)
        assert (await kernel.write(path="/a.txt", content="old")).success
        await host.storage._host.settle_statistics()
        await host.engine.dispose()
        closes = Closes(host)
        round_trip.again()
        round_trip.hold(starts_with(held))
        await cancel_while_held(kernel.stat("/bin"), round_trip)
        await kernel.close()
        assert closes.opened >= 1
        assert closes.closed == closes.opened
    finally:
        await host.close()


async def test_cancelling_close_while_a_start_is_unwinding_still_closes_every_storage_on_retry(
    round_trip: HeldRoundTrip, tmp_path: pathlib.Path
) -> None:
    """Cancelling ``close()`` while it awaits a cancelled start keeps owned storages parked for the retry."""
    host = Host("in a file", tmp_path / "two")
    try:
        kernel = AsyncVirtualFileSystem(storage=host.storage, default_authority=SYSTEM, log=False, homes=False)
        assert (await kernel.write(path="/a.txt", content="old")).success
        await host.storage._host.settle_statistics()
        await host.engine.dispose()
        closes = Closes(host)
        round_trip.again()
        round_trip.hold(starts_with("execute SELECT vfs_entries.path"))
        stat_task = asyncio.create_task(kernel.stat("/bin"))
        await round_trip.reached.wait()
        stat_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stat_task
        close_task = asyncio.create_task(kernel.close())
        for _ in range(TURNS):
            await asyncio.sleep(0)
        assert not close_task.done()
        close_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await close_task
        round_trip.let_go()
        await kernel.close()
        assert closes.opened >= 1
        assert closes.closed == closes.opened
    finally:
        round_trip.let_go()
        await host.close()
