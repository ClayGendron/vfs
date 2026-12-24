"""A closed storage: the sessions a close waits for, the ones it refuses, and the start that opens the storage again.

Nothing here waits on a clock. A verb is held at a seam inside its
transaction, or before its next session, while the close runs. What the
two engines share is in the storage contract; here are the two places
SQLite keeps a database, and the gate by itself.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import event
from sqlalchemy.util import await_only

from tests.support.cancelled_callers import HOSTS, turns_of_the_loop
from tests.support.kernel_store import Connections
from vfs import DatabaseStorage, InMemoryStorage
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.closing import SessionGate, StorageClosed
from vfs.storage.backends.database.engine import EngineCore

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models import Change
    from vfs.results import Outcome, Rows

DATABASE = "vfs.sqlite"


def _storage(where: str, tmp_path: pathlib.Path) -> DatabaseStorage:
    """A storage of its own in one of the two places SQLite keeps a database."""
    if where == "in memory":
        return InMemoryStorage()
    return DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path / DATABASE}")


def _settling(tmp_path: pathlib.Path) -> DatabaseStorage:
    """A storage in a file whose rebuild sends one settling statement."""
    storage = _storage("in a file", tmp_path)
    storage._host._profile = replace(storage._host._profile, rebuild_settling=("ANALYZE {table}",))
    return storage


def _beside(tmp_path: pathlib.Path) -> list[str]:
    """What the directory holds beside the database file."""
    return sorted(entry.name for entry in tmp_path.iterdir() if entry.name != DATABASE)


def _kinds(answer: Outcome) -> list[str]:
    return [error.kind for error in answer.errors]


async def _write(storage: DatabaseStorage, name: str) -> Rows[Change]:
    return await storage.write(entries=[Entry(path=Path(name), content=name)])


class _InHand:
    """One write held inside its transaction until it is let go."""

    def __init__(self, call: asyncio.Task[Rows[Change]], release: asyncio.Event) -> None:
        self.call = call
        self._release = release

    async def let_go(self) -> Rows[Change]:
        self._release.set()
        return await self.call


@asynccontextmanager
async def _write_in_hand(storage: DatabaseStorage) -> AsyncGenerator[_InHand]:
    """A write of ``/in-hand.txt`` that has read its snapshot, and holds its transaction for the block."""
    assert (await _write(storage, "/warm.txt")).success is True
    inside, release = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        inside.set()
        await release.wait()

    with seams.installed("write:before-apply", hold):
        call = asyncio.ensure_future(_write(storage, "/in-hand.txt"))
        await inside.wait()
        yield _InHand(call, release)


# ---------------------------------------------------------------------------
# A close beside a call
# ---------------------------------------------------------------------------


class TestACloseBesideACall:
    async def test_the_file_is_alone_in_its_directory_once_the_close_returns(self, tmp_path: pathlib.Path) -> None:
        """Guards a dispose beneath a running write: its connection outlives the close, and the side files with it."""
        storage = _storage("in a file", tmp_path)
        async with _write_in_hand(storage) as held:
            closing = asyncio.ensure_future(storage.close())
            await turns_of_the_loop()
            assert not closing.done()
            assert (await held.let_go()).success is True
            await closing
        assert _beside(tmp_path) == []

    @pytest.mark.parametrize("where", HOSTS)
    async def test_a_close_cut_short_leaves_the_dispose_to_the_last_session(
        self, where: str, tmp_path: pathlib.Path
    ) -> None:
        """Guards a close whose caller gave up: disposing beneath the write, or never disposing at all."""
        storage = _storage(where, tmp_path)
        connections = Connections(storage)
        async with _write_in_hand(storage) as held:
            closing = asyncio.ensure_future(storage.close())
            await turns_of_the_loop()
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
            assert connections.open > 0
            assert (await held.let_go()).success is True
        assert (connections.open, _beside(tmp_path)) == (0, [])
        assert _kinds(await storage.stat(path=Path("/warm.txt"))) == [ErrorKind.backend_unavailable]
        await storage.close()

    @pytest.mark.parametrize("where", HOSTS)
    async def test_a_start_after_a_close_cut_short_keeps_the_database_open(
        self, where: str, tmp_path: pathlib.Path
    ) -> None:
        """Guards a dispose left behind by a close that the host took back: in memory it costs the database."""
        storage = _storage(where, tmp_path)
        async with _write_in_hand(storage) as held:
            closing = asyncio.ensure_future(storage.close())
            await turns_of_the_loop()
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
            starting = asyncio.ensure_future(storage.first_touch())
            await turns_of_the_loop()
            assert (await held.let_go()).success is True
            assert (await starting).success is True
        assert (await storage.read(path=Path("/in-hand.txt"))).one().content == "/in-hand.txt"
        await storage.close()

    async def test_a_call_that_waits_its_turn_as_the_close_lands_is_refused(self) -> None:
        """Guards the queue of a database in one connection: each call in it ran on, and the close waited for all."""
        storage = InMemoryStorage()
        async with _write_in_hand(storage) as held:
            behind = asyncio.ensure_future(_write(storage, "/behind.txt"))
            await turns_of_the_loop()
            closing = asyncio.ensure_future(storage.close())
            await turns_of_the_loop()
            assert not behind.done() and not closing.done()
            assert (await held.let_go()).success is True
            assert _kinds(await behind) == [ErrorKind.backend_unavailable]
            await closing

    async def test_a_question_that_needs_no_session_is_refused_too(self, tmp_path: pathlib.Path) -> None:
        """Guards the check at readiness: the gate alone stops only a call that asks for a session."""
        storage = _storage("in a file", tmp_path)
        assert (await storage.rungs_at(paths=[Path("/")], authority=Authority.system())).success is True
        await storage.close()
        refused = await storage.rungs_at(paths=[Path("/")], authority=Authority.system())
        assert _kinds(refused) == [ErrorKind.backend_unavailable]

    async def test_an_extension_install_opens_no_closed_storage(self, tmp_path: pathlib.Path) -> None:
        """Guards the one admin verb that runs before first touch, and so past the check every other verb makes."""
        storage = _storage("in a file", tmp_path)
        await storage.close()
        connections = Connections(storage)
        assert _kinds(await storage.install_extensions()) == [ErrorKind.backend_unavailable]
        assert connections.opened == []


class TestACloseBesideARebuildsSettling:
    """The settling statement runs outside any session, so it takes its own place at the gate.

    Only the Postgres profile declares one, so each test gives SQLite's profile a statement of its own.
    """

    async def test_a_settling_after_the_close_opens_nothing_and_is_a_warning(self, tmp_path: pathlib.Path) -> None:
        """Guards a close landing after a rebuild's last session: the settling opened the engine again for good."""
        storage = _settling(tmp_path)
        assert (await _write(storage, "/warm.txt")).success is True
        await storage.close()
        connections = Connections(storage)
        unsettled = await storage._host.settle_rebuilt()
        assert connections.opened == []
        assert unsettled is not None and unsettled.severity == Severity.warning
        assert "the storage is closed" in unsettled.message

    async def test_a_settling_overtaken_as_it_waits_for_a_connection_sends_nothing(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Guards a close held for a whole settling statement that had not begun when the gate was shut."""
        storage = _settling(tmp_path)
        assert (await _write(storage, "/warm.txt")).success is True
        await storage._host.settle_statistics()
        sent: list[str] = []

        def shut(conn: Any, record: Any, proxy: Any) -> None:
            storage._host._gate.shut()

        def grab(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
            sent.append(statement)

        event.listen(storage.engine.sync_engine, "checkout", shut)
        event.listen(storage.engine.sync_engine, "before_cursor_execute", grab)
        unsettled = await storage._host.settle_rebuilt()
        assert sent == []
        assert unsettled is not None and "the storage is closed" in unsettled.message
        await storage.close()
        assert _beside(tmp_path) == []

    async def test_a_close_waits_for_a_settling_in_hand(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards a dispose beneath the settling statement, whose connection outlives the close."""
        storage = _settling(tmp_path)
        connections = Connections(storage)
        assert (await _write(storage, "/warm.txt")).success is True
        await storage._host.settle_statistics()
        inside, release = asyncio.Event(), asyncio.Event()
        disposals: list[bool] = []
        dispose = EngineCore.close

        async def disposing(core: EngineCore) -> None:
            disposals.append(release.is_set())
            await dispose(core)

        monkeypatch.setattr(EngineCore, "close", disposing)

        def hold(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
            if statement.startswith("ANALYZE"):
                inside.set()
                await_only(release.wait())

        event.listen(storage.engine.sync_engine, "before_cursor_execute", hold)
        settling = asyncio.ensure_future(storage._host.settle_rebuilt())
        await inside.wait()
        closing = asyncio.ensure_future(storage.close())
        await turns_of_the_loop()
        assert disposals == []
        release.set()
        assert await settling is None
        await closing
        assert disposals == [True]
        assert (connections.open, _beside(tmp_path)) == (0, [])


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


class _Session:
    """A session that needs no database."""

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *exc_info: object) -> None: ...


def _gate(session: type[_Session] = _Session) -> SessionGate:
    return SessionGate(lambda: cast("AsyncSession", session()))


class TestTheGate:
    async def test_a_session_that_cannot_be_entered_is_not_in_hand(self) -> None:
        """Guards the count: a failed enter left in it makes the next close wait for ever."""

        class _Exploding(_Session):
            async def __aenter__(self) -> _Session:
                raise RuntimeError("enter failed")

        gate = _gate(_Exploding)
        with pytest.raises(RuntimeError, match="enter failed"):
            async with gate():
                pass
        gate.shut()
        await gate.emptied()

    async def test_a_session_whose_exit_fails_is_no_longer_in_hand(self) -> None:
        class _Unleavable(_Session):
            async def __aexit__(self, *exc_info: object) -> None:
                raise LookupError("no way out")

        gate = _gate(_Unleavable)
        with pytest.raises(LookupError, match="no way out"):
            async with gate():
                pass
        gate.shut()
        await gate.emptied()

    async def test_an_open_gate_lets_through_what_a_shut_one_refuses(self) -> None:
        gate = _gate()
        gate.shut()
        with pytest.raises(StorageClosed, match="the storage is closed"):
            async with gate():
                pass
        gate.open()
        async with gate() as session:
            assert isinstance(cast("Any", session), _Session)

    async def test_two_closes_wait_for_the_one_session(self) -> None:
        """Guards an event of each close's own: the last session out would wake one of the two."""
        gate = _gate()
        async with gate():
            gate.shut()
            closes = [asyncio.ensure_future(gate.emptied()) for _ in range(2)]
            await turns_of_the_loop()
            assert [close.done() for close in closes] == [False, False]
        await asyncio.gather(*closes)

    def test_a_gate_waits_on_the_loop_of_each_close(self) -> None:
        """Guards an event kept from one close to the next: it belongs to a loop that has ended."""
        gate = _gate()

        async def close_beside_a_session() -> list[str]:
            order: list[str] = []
            async with gate():
                gate.shut()
                closing = asyncio.ensure_future(gate.emptied())
                closing.add_done_callback(lambda _task: order.append("closed"))
                await turns_of_the_loop()
                order.append("left")
            await closing
            await turns_of_the_loop()
            gate.open()
            return order

        assert [asyncio.run(close_beside_a_session()) for _ in range(2)] == [["left", "closed"]] * 2
