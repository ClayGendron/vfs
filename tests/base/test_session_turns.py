"""A handle's turn: started by the host, held on the handle, and named by every record a call leaves.

Every count is of statements the store's engine sent, of rows read back, or of refusals, and none reads a clock.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.kernel_store import Gate, statements_of
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import NotFoundError, ValidationError, VFSError
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.results import ErrorKind, classified
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import VirtualFileSystem
from vfs.turns import NO_TURN, Turn, TurnPage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.session import AsyncSession

SYSTEM = Authority.system()
BOT = Principal("bot", kind="service")


def people(*names: str) -> Authority:
    return Authority.on_behalf_of({Principal(name) for name in names}, actor=BOT)


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
    assert (await kernel.write(path="/a.md", content="first\n", authority=SYSTEM)).success
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


async def stamps_of(fs: AsyncVirtualFileSystem) -> list[tuple[str, int, bool]]:
    """Every stamp stored once what waits is stored: its path, its turn's number, and whether it holds a vid."""
    store = fs._kernel_store
    await store.drain()
    stamps = store.tables.stamps
    read = stamps.select().order_by(stamps.c.path, stamps.c.turn_number)
    rows = await store.query(lambda transaction: transaction.execute(read))
    return [(row.path, row.turn_number, row.vid is not None) for row in rows]


async def rival(fs: AsyncVirtualFileSystem, content: str) -> None:
    assert (await fs.write(path="/a.md", content=content, authority=SYSTEM)).success


def words(sent: list[Any], since: int = 0) -> list[str]:
    return [item.sql.split()[0] for item in sent[since:] if not item.sql.startswith("BEGIN")]


# ---------------------------------------------------------------------------
# The turn on the handle
# ---------------------------------------------------------------------------


async def test_the_handles_turn_is_none_until_a_start_and_then_the_turn(session: AsyncSession) -> None:
    assert session.turn is None

    turn = await session.start_turn("msg_4")

    assert isinstance(turn, Turn) and (turn.id, turn.number) == ("msg_4", 1)
    assert session.turn is turn
    again = await session.start_turn("msg_4")
    assert again == turn and session.turn is again
    later = await session.start_turn("msg_5")
    assert (later.id, later.number) == ("msg_5", 2) and session.turn is later
    assert await session.start_turn("msg_4") == turn and session.turn == turn


async def test_two_handles_of_one_session_hold_two_turns_and_neither_moves_the_other(
    fs: AsyncVirtualFileSystem,
) -> None:
    one, two = await fs.session("thread-7", principal="ann"), await fs.session("thread-7", principal="ann")
    four = await one.start_turn("msg_4")
    five = await two.start_turn("msg_5")

    assert (one.turn, two.turn) == (four, five) and (four.number, five.number) == (1, 2)
    await one.read("/a.md")
    await two.read("/a.md")
    assert (await fs.session("thread-7", principal="ann")).turn is None
    # Each handle's read is filed under its own turn, and the one of the higher number is current.
    assert await stamps_of(fs) == [("/a.md", 1, True), ("/a.md", 2, True)]
    assert (await one.read("/a.md")).success
    # A read through the earlier turn's handle is stored last, so it deleted the stamp above it.
    assert await stamps_of(fs) == [("/a.md", 1, True)]


async def test_a_call_keeps_the_turn_it_began_in_when_the_handle_moves(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a call that reads the handle's turn when it leaves its record, and not when it begins."""
    await session.start_turn("msg_4")
    gate = Gate()

    with seams.installed("kernel-store:before-flush", gate):
        reading = asyncio.ensure_future(session.read("/a.md"))
        await asyncio.sleep(0)
        await session.start_turn("msg_5")
        assert (await reading).success
        gate.open()

    assert session.turn is not None and session.turn.number == 2
    assert await stamps_of(fs) == [("/a.md", 1, True)]


async def test_a_handle_that_starts_no_turn_files_under_zero_and_sends_no_statement(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a handle that looks its session's latest turn up before a read."""
    other = await fs.session("thread-7", principal="ann")
    await other.start_turn("msg_4")
    sent = statements_of(fs._kernel_store)
    gate = Gate()

    with seams.installed("kernel-store:before-flush", gate):
        assert (await session.read("/a.md")).success
        assert (await session.stat("/a.md")).success
        assert words(sent) == []
        gate.open()

    assert session.turn is None
    assert await stamps_of(fs) == [("/a.md", NO_TURN, True)]


async def test_start_turn_and_turns_judge_no_right_and_leave_no_call() -> None:
    """A caller with no right at any path starts and lists the turns of its own session."""
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await kernel.set_posture("/", "none", authority=SYSTEM)).success
        handle = await kernel.session("thread-7", principal="cy")
        assert not (await handle.read("/a.md")).success
        before = await calls_of(kernel)

        turn = await handle.start_turn("msg_4")
        page = await handle.turns()

        assert page == TurnPage((turn,), None)
        assert await calls_of(kernel) == before
    finally:
        await kernel.close()


async def calls_of(fs: AsyncVirtualFileSystem) -> list[str]:
    store = fs._kernel_store
    await store.drain()
    calls = store.tables.calls
    rows = await store.query(lambda transaction: transaction.execute(calls.select().order_by(calls.c.call_id)))
    return [row.verb for row in rows]


@pytest.mark.parametrize("id", ["", "a/b", "..", " msg", "msg\n", "m" * 256, "a\x00b"])
async def test_a_refused_turn_id_sends_no_statement(fs: AsyncVirtualFileSystem, session: AsyncSession, id: str) -> None:
    sent = statements_of(fs._kernel_store)

    with pytest.raises(ValidationError) as refused:
        await session.start_turn(id)

    assert sent == [] and session.turn is None
    assert refused.value.result is not None and refused.value.result.ops == ("start_turn",)
    [error] = refused.value.result.errors
    assert error.kind is ErrorKind.invalid and "a turn id" in error.message


async def test_a_turn_id_that_is_no_str_raises_type_error_and_sends_no_statement(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    sent = statements_of(fs._kernel_store)
    ids: list[Any] = [None, 4, b"msg_4"]
    for id in ids:
        with pytest.raises(TypeError):
            await session.start_turn(id)
            pytest.fail(f"no error for {id!r}")
        assert sent == [] and session.turn is None, id
    with pytest.raises(TypeError):
        await session.start_turn()  # ty: ignore[missing-argument]
    assert sent == [] and session.turn is None


async def test_a_start_in_a_session_that_was_removed_is_not_found_and_leaves_the_handles_turn(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    turn = await session.start_turn("msg_4")
    assert await fs.remove_session("ann", "thread-7", authority=SYSTEM) is True

    with pytest.raises(NotFoundError, match="the session is not stored") as raised:
        await session.start_turn("msg_5")

    assert raised.value.result is not None and raised.value.result.ops == ("start_turn",)
    assert session.turn is turn
    assert (await session.turns()) == TurnPage((), None)


async def test_a_store_that_is_away_raises_its_fact_from_a_start_and_from_a_page(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    monkeypatch.setattr(fs._kernel_store, "query", refuse)

    for op, call in (("start_turn", session.start_turn("msg_4")), ("turns", session.turns())):
        with pytest.raises(VFSError, match="the store is away") as raised:
            await call
        assert raised.value.result is not None and raised.value.result.ops == (op,)
        [error] = raised.value.result.errors
        assert error.kind is ErrorKind.unavailable
    assert session.turn is None


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


async def test_a_handles_page_walks_its_sessions_turns(session: AsyncSession) -> None:
    started = [await session.start_turn(f"msg_{n}") for n in range(5)]

    first = await session.turns(limit=2)
    second = await session.turns(after=first.next_after, limit=2)
    last = await session.turns(after=second.next_after)

    assert (first.rows, first.next_after) == (tuple(started[:2]), "2")
    assert (second.rows, second.next_after) == (tuple(started[2:4]), "4")
    assert (last.rows, last.next_after) == ((started[4],), None)
    bads: list[dict[str, Any]] = [{"after": "0"}, {"after": 3}, {"limit": 0}, {"limit": True}]
    for bad in bads:
        with pytest.raises(ValidationError) as refused:
            await session.turns(**bad)
        assert refused.value.result is not None and refused.value.result.ops == ("turns",)


async def test_a_call_for_other_people_is_shown_none_of_the_sessions_turns(fs: AsyncVirtualFileSystem) -> None:
    """The leak test: the handle is the reach, and other people's handle of the same id is another session."""
    theirs = await fs.session("thread-7", authority=people("ann", "bob"))
    await theirs.start_turn("msg_1")
    await theirs.start_turn("msg_2")

    wider = await fs.session("thread-7", authority=people("ann", "bob", "cy"))
    alone = await fs.session("thread-7", authority=people("ann"))

    for handle in (wider, alone):
        assert await handle.turns() == TurnPage((), None)
        turn = await handle.start_turn("msg_2")
        assert turn.number == 1
        assert (await handle.turns()).rows == (turn,)
    assert [turn.id for turn in (await theirs.turns()).rows] == ["msg_1", "msg_2"]


# ---------------------------------------------------------------------------
# What a stamp is filed under
# ---------------------------------------------------------------------------


async def test_a_stamp_names_the_turn_its_call_began_in_when_written_after_the_handle_moved(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    await session.start_turn("msg_4")
    gate = Gate()

    with seams.installed("kernel-store:before-flush", gate):
        assert (await session.read("/a.md")).success
        assert (await session.cli("cat /b.md")).success
        await session.start_turn("msg_5")
        gate.open()

    assert await stamps_of(fs) == [("/a.md", 1, True), ("/b.md", 1, True)]
    assert (await session.read("/b.md")).success
    assert await stamps_of(fs) == [("/a.md", 1, True), ("/b.md", 1, True), ("/b.md", 2, True)]


async def test_a_refusal_through_a_handle_in_an_earlier_turn_is_cleared_by_its_own_read(
    fs: AsyncVirtualFileSystem,
) -> None:
    earlier, later = await fs.session("thread-7", principal="ann"), await fs.session("thread-7", principal="ann")
    await earlier.start_turn("msg_4")
    await later.start_turn("msg_5")
    assert (await later.read("/a.md")).success
    await rival(fs, "theirs\n")

    refused = await earlier.edit("/a.md", "theirs", "mine")
    assert [failure.kind for failure in refused.failures] == [ErrorKind.changed]
    assert (await earlier.read("/a.md")).success
    edited = await earlier.edit("/a.md", "theirs", "mine")

    assert edited.success
    # The earlier turn's stamp is the one stored last, so it is current and the later turn's is gone.
    assert await stamps_of(fs) == [("/a.md", 1, True)]


async def test_a_handle_outside_every_turn_is_held_to_its_own_read_in_a_session_that_has_turns(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    in_a_turn = await fs.session("thread-7", principal="ann")
    await in_a_turn.start_turn("msg_4")
    assert (await in_a_turn.read("/a.md")).success
    await rival(fs, "theirs\n")

    assert (await session.read("/a.md")).success
    edited = await session.edit("/a.md", "theirs", "mine")
    await rival(fs, "theirs again\n")
    refused = await session.edit("/a.md", "theirs", "mine")

    assert edited.success
    assert [failure.kind for failure in refused.failures] == [ErrorKind.changed]
    assert await stamps_of(fs) == [("/a.md", NO_TURN, True)]


# ---------------------------------------------------------------------------
# A host's chat stack
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stack", "requests"),
    [
        ("vercel ai sdk", [("chat_1", "m1"), ("chat_1", "m1"), ("chat_1", "m3"), ("chat_1", "m3")]),
        ("ag-ui", [("thread_1", "m1"), ("thread_1", "m1"), ("thread_1", "m1"), ("thread_1", "m5")]),
        ("langgraph", [("thread_1", "run_a"), ("thread_1", "run_a"), ("thread_1", "run_b")]),
        ("its own loop", [("conv_1", "u1"), ("conv_1", "u2"), ("conv_1", "u2"), ("conv_1", "u1")]),
    ],
)
async def test_each_chat_stacks_requests_make_the_turns_its_row_says(
    fs: AsyncVirtualFileSystem, stack: str, requests: list[tuple[str, str]]
) -> None:
    """Each request asks for its handle and starts its message's turn first; any number of starts make one turn."""
    numbers: dict[str, int] = {}
    for conversation, message in requests:
        handle = await fs.session(conversation, principal="ann")
        turn = await handle.start_turn(message)
        assert numbers.setdefault(message, turn.number) == turn.number, stack
        assert (await handle.read("/a.md")).success

    conversation = requests[0][0]
    listed = (await (await fs.session(conversation, principal="ann")).turns()).rows
    assert [turn.id for turn in listed] == list(dict.fromkeys(message for _, message in requests))
    assert [turn.number for turn in listed] == list(range(1, len(listed) + 1))


# ---------------------------------------------------------------------------
# The synchronous face
# ---------------------------------------------------------------------------


def test_the_synchronous_handle_starts_lists_and_holds_a_turn() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as sync_fs:
        handle = sync_fs.session("thread-7", principal="ann")
        assert handle.turn is None

        turn = handle.start_turn("msg_4")

        assert handle.turn == turn and (turn.id, turn.number) == ("msg_4", 1)
        assert handle.turns() == TurnPage((turn,), None)
        assert handle.turns(after="1", limit=5) == TurnPage((), None)
        assert sync_fs.mkdir("/notes", authority=SYSTEM).success
        assert handle.cli("cd /notes; pwd").stdout == "/notes\n"
        assert handle.cli("pwd").stdout == "/notes\n"
        assert handle.cli("pwd", cwd="/").stdout == "/\n"
