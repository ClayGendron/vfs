"""A rewind through a handle: what it answers, and what a handle left in a removed turn is answered.

Every count is of statements the store's engine sent, of calls a storage received, of rows read back, or of
refusals, and none reads a clock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests.base.test_authority import CALLS
from tests.base.test_session_guard import Recording, flushes_held, refused_as_changed
from tests.base.test_session_turns import calls_of, stamps_of, words
from tests.support.base_doubles import RecorderStorage
from tests.support.kernel_store import besides_filing, statements_of
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import NotFoundError, ValidationError, VFSError
from vfs.kernel_store.rewinds import NO_SUCH_TURN
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.kernel_store.turns import SESSION_NOT_STORED, TURN_REMOVED
from vfs.ops import MUTATING_OPS, WRITE_GATED_OPS
from vfs.results import ErrorKind, classified
from vfs.session import AsyncSession
from vfs.session_records import Rewind
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.ops import Op
    from vfs.results import Outcome

SYSTEM = Authority.system()
FORWARDED_CHANGES = sorted(op for op in WRITE_GATED_OPS if hasattr(AsyncSession, op))


@pytest.fixture
def storage() -> Recording:
    return Recording()


@pytest.fixture
async def fs(storage: Recording) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    assert (await kernel.write(path="/a.md", content="first\n", authority=SYSTEM)).success
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


async def rival(fs: AsyncVirtualFileSystem, content: str = "theirs\n") -> None:
    assert (await fs.write(path="/a.md", content=content, authority=SYSTEM)).success


def refused_for_its_turn(result: Outcome) -> None:
    """*result* is the one refusal of a change through a turn a rewind removed: no row, no path."""
    assert result.success is False
    assert [(error.kind, error.path, error.message) for error in result.errors] == [
        (ErrorKind.not_found, None, f"Not found: {TURN_REMOVED}")
    ]


# ---------------------------------------------------------------------------
# The rewind
# ---------------------------------------------------------------------------


async def test_a_rewind_answers_what_it_removed_and_the_turns_page_shows_the_rest(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    for number in range(1, 5):
        await session.start_turn(f"msg_{number}")
        assert (await session.read("/a.md")).success
        # A later stamp of a path replaces one that still waits, so each turn's is stored before the next.
        await fs._kernel_store.drain()

    answer = await session.rewind(before_turn="msg_3")

    # Each read deleted nothing below it, so four stamps stood and the two of turns 3 and 4 went.
    assert answer == Rewind(before_turn="msg_3", turns=2, stamps=2)
    assert [turn.id for turn in (await session.turns()).rows] == ["msg_1", "msg_2"]
    assert await stamps_of(fs) == [("/a.md", 1, True), ("/a.md", 2, True)]
    again = await session.start_turn("msg_3")
    assert again.number == 5


@pytest.mark.parametrize("id", ["", "a/b", "..", " msg", "msg\n", "m" * 256, "a\x00b"])
async def test_an_unlawful_turn_id_is_refused_before_any_statement(
    fs: AsyncVirtualFileSystem, session: AsyncSession, id: str
) -> None:
    await session.start_turn("msg_1")
    sent = statements_of(fs._kernel_store)

    with pytest.raises(ValidationError) as refused:
        await session.rewind(before_turn=id)

    assert sent == []
    assert refused.value.result is not None and refused.value.result.ops == ("rewind",)
    [error] = refused.value.result.errors
    assert error.kind is ErrorKind.invalid and "a turn id" in error.message


async def test_a_turn_id_that_is_missing_or_no_str_raises_type_error(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    sent = statements_of(fs._kernel_store)
    bads: list[Any] = [None, 4, b"msg_4"]
    for bad in bads:
        with pytest.raises(TypeError):
            await session.rewind(before_turn=bad)
    positional: Any = session.rewind
    with pytest.raises(TypeError):
        await positional("msg_4")
    with pytest.raises(TypeError):
        await positional()
    assert sent == []


async def test_a_rewind_to_a_turn_the_session_does_not_have_is_not_found_and_names_no_id(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_1")
    others = await fs.session("thread-7", principal="bob")
    await others.start_turn("msg_2")

    with pytest.raises(NotFoundError) as refused:
        await session.rewind(before_turn="msg_2")

    assert refused.value.result is not None and refused.value.result.ops == ("rewind",)
    [error] = refused.value.result.errors
    assert (error.kind, error.message) == (ErrorKind.not_found, f"Not found: {NO_SUCH_TURN}")
    assert "msg_2" not in str(refused.value) and "thread-7" not in str(refused.value)
    assert [turn.id for turn in (await session.turns()).rows] == ["msg_1"]
    assert [turn.id for turn in (await others.turns()).rows] == ["msg_2"]


async def test_a_rewind_of_a_session_that_is_not_stored_is_not_found(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_1")
    assert await fs.remove_session(session.owner_id, "thread-7", authority=SYSTEM) is True

    with pytest.raises(NotFoundError) as refused:
        await session.rewind(before_turn="msg_1")

    assert refused.value.result is not None
    assert [error.message for error in refused.value.result.errors] == [f"Not found: {SESSION_NOT_STORED}"]


async def test_a_store_that_is_away_raises_its_fact_from_a_rewind(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("msg_1")
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    monkeypatch.setattr(fs._kernel_store, "commit", refuse)

    with pytest.raises(VFSError, match="the store is away") as raised:
        await session.rewind(before_turn="msg_1")

    monkeypatch.undo()
    assert raised.value.result is not None and raised.value.result.ops == ("rewind",)
    [error] = raised.value.result.errors
    assert error.kind is ErrorKind.unavailable
    assert [turn.id for turn in (await session.turns()).rows] == ["msg_1"]


async def test_a_rewind_judges_no_right_leaves_no_call_and_does_not_move_last_used_at() -> None:
    """A caller with no right at any path rewinds its own session, and nothing but the session's records moves."""
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await kernel.set_posture("/", "none", authority=SYSTEM)).success
        handle = await kernel.session("thread-7", principal="cy")
        await handle.start_turn("msg_1")
        before = (await calls_of(kernel), await _last_used(kernel))

        assert await handle.rewind(before_turn="msg_1") == Rewind(before_turn="msg_1", turns=1, stamps=0)

        assert (await calls_of(kernel), await _last_used(kernel)) == before
    finally:
        await kernel.close()


async def _last_used(fs: AsyncVirtualFileSystem) -> list[Any]:
    store = fs._kernel_store
    await store.drain()
    sessions = store.tables.sessions
    rows = await store.query(lambda transaction: transaction.execute(sessions.select().order_by(sessions.c.id)))
    return [(row.id, row.last_used_at) for row in rows]


async def test_a_rewind_sends_no_statement_to_any_mount() -> None:
    """Guards a rewind that touches a file: it changes the session's records and nothing on a mount."""
    storage = RecorderStorage()
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    try:
        handle = await kernel.session("thread-7", principal="ann")
        await handle.start_turn("msg_1")
        await handle.read("/a.md")
        received = len(storage.calls)

        await handle.rewind(before_turn="msg_1")

        assert len(storage.calls) == received
    finally:
        await kernel.close()


# ---------------------------------------------------------------------------
# A handle left in a removed turn
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("op", FORWARDED_CHANGES)
async def test_a_change_through_a_handle_in_a_removed_turn_is_refused_and_nothing_is_dispatched(op: Op) -> None:
    """Guards a change sent as written from a line the user threw away, its stamps dropped and nobody told."""
    storage = RecorderStorage()
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    try:
        handle = await kernel.session("thread-7", principal="ann")
        await handle.start_turn("msg_1")
        await (await kernel.session("thread-7", principal="ann")).rewind(before_turn="msg_1")
        received = len(storage.calls)

        refused = await getattr(handle, op)(**CALLS[op])

        refused_for_its_turn(refused)
        assert refused.ops == (op,) and len(storage.calls) == received
    finally:
        await kernel.close()


def test_every_change_a_handle_forwards_is_among_those_tested() -> None:
    assert set(FORWARDED_CHANGES) == set(WRITE_GATED_OPS)


async def test_a_change_is_refused_with_the_guard_off_and_with_every_path_waiting(fs: AsyncVirtualFileSystem) -> None:
    """Guards a turn tested only where a stamp is looked up in the store."""
    unguarded = await fs.session("thread-7", principal="ann", write_guard=False)
    guarded = await fs.session("thread-7", principal="ann")
    await unguarded.start_turn("msg_1")
    await guarded.start_turn("msg_1")
    store = fs._kernel_store

    with flushes_held():
        assert (await guarded.read("/a.md")).success
        await (await fs.session("thread-7", principal="ann")).rewind(before_turn="msg_1")
        sent = statements_of(store)
        refused_for_its_turn(await unguarded.write(path="/a.md", content="mine\n"))
        assert words(sent) == ["SELECT"]
        sent.clear()
        refused_for_its_turn(await guarded.write(path="/a.md", content="mine\n"))
        assert words(sent) == ["SELECT"]

    assert (await fs.read("/a.md", authority=SYSTEM)).rows[0].content == "first\n"


async def test_a_read_through_a_handle_in_a_removed_turn_is_served_and_its_stamps_are_dropped(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_1")
    await session.rewind(before_turn="msg_1")
    sent = statements_of(fs._kernel_store)

    shown = await session.read("/a.md")

    assert shown.success and shown.rows[0].content == "first\n" and sent == []
    assert await stamps_of(fs) == []


async def test_a_change_through_a_handle_under_zero_sends_what_part_five_sends_unless_a_waiting_row_names_a_turn(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """A handle outside every turn pays for a turn only when a stamp that waits was filed under one."""
    in_a_turn = await fs.session("thread-7", principal="ann")
    await in_a_turn.start_turn("msg_1")
    store = fs._kernel_store

    with flushes_held():
        assert (await session.read("/a.md")).success
        sent = statements_of(store)
        assert (await session.write(path="/a.md", content="mine\n")).success
        assert besides_filing(sent) == []

        assert (await in_a_turn.read("/a.md")).success
        assert (await session.write(path="/a.md", content="more\n")).success
        # One query: the session's key, then which of the waiting rows' turns are live.
        looked = besides_filing(sent)
        assert words(looked) == ["SELECT", "SELECT"]
        assert "vfs_session_turns" in looked[-1].sql


async def test_a_change_in_a_turn_of_a_session_that_is_not_stored_is_not_answered_with_the_rewinds_words(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_1")
    assert await fs.remove_session(session.owner_id, "thread-7", authority=SYSTEM) is True

    written = await session.write(path="/a.md", content="mine\n")

    assert not any(TURN_REMOVED in error.message for error in written.errors)


@pytest.mark.parametrize("op", ["write", "mkdir", "chmod", "grant"])
async def test_a_store_that_is_away_refuses_a_change_in_a_turn_and_outside_one_only_a_change_that_is_filed(
    op: Op, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a change let through in a turn nobody could prove is still there, or filed under a life unread."""
    storage = RecorderStorage()
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    try:
        in_a_turn = await kernel.session("thread-7", principal="ann", write_guard=False)
        outside = await kernel.session("thread-7", principal="ann", write_guard=False)
        await in_a_turn.start_turn("msg_1")
        received = len(storage.calls)
        monkeypatch.setattr(kernel._kernel_store, "query", refuse)

        refused = await getattr(in_a_turn, op)(**CALLS[op])
        assert [error.kind for error in refused.errors] == [ErrorKind.unavailable]
        assert "the store is away" in refused.errors[0].message and len(storage.calls) == received

        unguarded = await getattr(outside, op)(**CALLS[op])
        if op in MUTATING_OPS:
            assert "the store is away" in unguarded.errors[0].message and len(storage.calls) == received
        else:
            assert len(storage.calls) > received
    finally:
        monkeypatch.undo()
        await kernel.close()


async def test_a_waiting_stamp_of_a_removed_turn_does_not_fill_a_precondition(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    """Guards a row written behind for a removed turn that decides a change it may no longer be stored for."""
    in_a_turn = await fs.session("thread-7", principal="ann")
    await in_a_turn.start_turn("msg_1")

    with flushes_held():
        assert (await in_a_turn.read("/a.md")).success
        await rival(fs)
        await session.rewind(before_turn="msg_1")

        written = await session.write(path="/a.md", content="mine\n")

        assert written.success and storage.required("write")[-1] == {}

    assert await stamps_of(fs) == [("/a.md", 0, True)]


async def test_a_kept_turns_change_is_decided_by_what_it_read_when_a_removed_turns_stamp_waits(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a path skipped because a removed turn's row waits for it, so a kept turn's stale read is not found."""
    await session.start_turn("msg_1")
    assert (await session.read("/a.md")).success
    await fs._kernel_store.drain()
    await rival(fs)
    later = await fs.session("thread-7", principal="ann")
    await later.start_turn("msg_2")

    with flushes_held():
        assert (await later.read("/a.md")).success
        await session.rewind(before_turn="msg_2")

        refused_as_changed(await session.write(path="/a.md", content="mine\n"), "/a.md")

    assert (await fs.read("/a.md", authority=SYSTEM)).rows[0].content == "theirs\n"


async def test_a_change_in_a_live_turn_whose_own_stamp_waits_sends_the_one_read_of_its_turn(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a change in a turn that trusts a waiting stamp and never asks whether its turn still stands."""
    await session.start_turn("msg_1")

    with flushes_held():
        assert (await session.read("/a.md")).success
        sent = statements_of(fs._kernel_store)

        assert (await session.write(path="/a.md", content="mine\n")).success

        assert words(besides_filing(sent)) == ["SELECT"]


async def test_the_handles_turn_is_left_as_it_is_and_a_start_turn_makes_its_changes_pass_again(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a handle put outside every turn by a rewind, which would file a thrown-away line's changes under 0."""
    turn = await session.start_turn("msg_1")

    await session.rewind(before_turn="msg_1")

    assert session.turn == turn
    refused_for_its_turn(await session.write(path="/a.md", content="mine\n"))
    refused_for_its_turn(await session.mkdir("/notes"))
    again = await session.start_turn("msg_1")
    assert (again.id, again.number) == ("msg_1", 2) and session.turn == again
    assert (await session.write(path="/a.md", content="mine\n")).success
    assert await stamps_of(fs) == [("/a.md", 2, True)]


# ---------------------------------------------------------------------------
# The synchronous face
# ---------------------------------------------------------------------------


def test_the_synchronous_handle_rewinds() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as sync_fs:
        handle = sync_fs.session("thread-7", principal="ann")
        handle.start_turn("msg_1")
        handle.start_turn("msg_2")

        assert handle.rewind(before_turn="msg_2") == Rewind(before_turn="msg_2", turns=1, stamps=0)
        assert [turn.id for turn in handle.turns().rows] == ["msg_1"]
        with pytest.raises(NotFoundError):
            handle.rewind(before_turn="msg_2")
