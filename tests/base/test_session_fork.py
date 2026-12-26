"""A fork through a handle: who it goes to, what its handle holds, and what neither side reaches of the other.

Every count is of statements the store's engine sent, of calls a storage received, of rows read back, or of
refusals, and none reads a clock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import func, select

import vfs.base
from tests.base.test_session_folder_leak import CASES, NEVER, STANDS, others_secrets, said, world_on
from tests.base.test_session_guard import Recording, held, shown
from tests.base.test_session_turns import calls_of
from tests.support.kernel_store import statements_of
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import NotFoundError, ValidationError, VFSError, WriteConflictError
from vfs.kernel_store.forks import NAME_HELD, NO_SUCH_TURN, PEOPLE_CHANGED
from vfs.kernel_store.sessions import SessionEndings, life_of, remove_session
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.kernel_store.turns import SESSION_NOT_STORED
from vfs.results import ErrorKind, classified
from vfs.session import AsyncSession
from vfs.session_records import SessionParent
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.request_keys import request_id_of
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

SYSTEM = Authority.system()
BOT = Principal("bot", kind="service")
SYSTEM_ONLY = "a session of the system is forked only to the system, and no other session is forked to it"
SHARE_NONE = "a session is forked only to people who share a person with it, and the people named share none"
OWN_NAME = "a session is not forked onto its own name: give another id or other people"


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
    """Ann's session of three turns, which was shown ``/a.md`` in the first."""
    handle = await fs.session("thread-7", principal="ann", actor="assistant")
    for number in range(1, 4):
        await handle.start_turn(f"msg_{number}")
        if number == 1:
            assert (await handle.read("/a.md")).success
    return handle


async def room(fs: AsyncVirtualFileSystem, id: str = "room", *names: str) -> AsyncSession:
    """The session *id* of an audience, of two turns, which was shown ``/a.md`` in the first."""
    handle = await fs.session(id, audience=list(names or ("ann", "bob")), actor="bot")
    await handle.start_turn("msg_1")
    assert (await handle.read("/a.md")).success
    await handle.start_turn("msg_2")
    return handle


async def rows_under(fs: AsyncVirtualFileSystem, handle: AsyncSession) -> tuple[int, int, int]:
    """What the store holds under *handle*'s session: its turns, the turns with a state, and its stamps."""
    store = fs._kernel_store
    await store.drain()
    sessions, turns, stamps = store.tables.sessions, store.tables.session_turns, store.tables.stamps
    key = select(sessions.c.session_key).where(sessions.c.owner_id == handle.owner_id, sessions.c.id == handle.id)
    counts = [
        select(func.count()).select_from(turns).where(turns.c.session_key == key.scalar_subquery()),
        select(func.count(turns.c.shell_state)).where(turns.c.session_key == key.scalar_subquery()),
        select(func.count()).select_from(stamps).where(stamps.c.session_key == key.scalar_subquery()),
    ]

    async def read(transaction: Any) -> tuple[int, int, int]:
        found = [(await transaction.execute(count)).scalar_one() for count in counts]
        return found[0], found[1], found[2]

    return await store.query(read)


def refusal(raised: pytest.ExceptionInfo[Any], kind: ErrorKind, detail: str) -> Any:
    """The one error of a refused fork, checked for its kind, its words and its op."""
    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert (error.kind, error.path) == (kind, None)
    assert error.message.endswith(f": {detail}")
    assert raised.value.result.ops == ("fork",)
    return error


# ---------------------------------------------------------------------------
# The fork and its handle
# ---------------------------------------------------------------------------


async def test_a_fork_lists_the_turns_before_the_cut_and_numbers_its_next_turn_at_the_cut(
    session: AsyncSession,
) -> None:
    whole = await session.fork("thread-8")
    cut = await session.fork("thread-9", before_turn="msg_3")

    assert [(turn.id, turn.number) for turn in (await whole.turns()).rows] == [
        ("msg_1", 1),
        ("msg_2", 2),
        ("msg_3", 3),
    ]
    assert whole.parent == SessionParent(owner_id="ann", id="thread-7", before_turn=None, number=4)
    assert (await whole.start_turn("msg_9")).number == 4
    assert [turn.id for turn in (await cut.turns()).rows] == ["msg_1", "msg_2"]
    assert cut.parent == SessionParent(owner_id="ann", id="thread-7", before_turn="msg_3", number=3)
    assert [turn.id for turn in (await session.turns()).rows] == ["msg_1", "msg_2", "msg_3"]
    assert session.turn is not None and session.turn.id == "msg_3"


async def test_a_fork_to_people_not_all_in_the_room_lists_the_turns_and_holds_no_stamp_and_no_state(
    fs: AsyncVirtualFileSystem,
) -> None:
    parent = await room(fs, "thread-7")
    assert (await parent.cli("cd /; export KEPT=1")).exit_code == 0

    same = await parent.fork("thread-8")
    other = await parent.fork("thread-8", audience=["ann", "cy"], actor="bot")

    assert [turn.id for turn in (await other.turns()).rows] == ["msg_1", "msg_2"]
    assert await rows_under(fs, same) == await rows_under(fs, parent)
    assert (await rows_under(fs, parent))[1:] >= (1, 1)
    assert await rows_under(fs, other) == (2, 0, 0)
    assert other.owner_id != parent.owner_id and other.owner_id.startswith("audience:")


async def test_the_fork_handle_has_no_turn_the_parents_guard_and_its_own_empty_folder(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    loose = await fs.session("thread-7", principal="ann", actor="assistant", write_guard=False)
    assert (await session.write(path=f"{session.temp_path}/notes.txt", content="the parent's")).success

    branch = await loose.fork("thread-8")
    guarded = await session.fork("thread-9")

    assert branch.turn is None and (branch.write_guard, guarded.write_guard) == (False, True)
    assert (branch.id, branch.owner_id, branch.temp_path) == ("thread-8", "ann", "/tmp/ann/thread-8")
    assert branch.authority.session_folder == "/tmp/ann/thread-8"
    assert branch.authority.subjects == session.authority.subjects
    assert branch.authority.actor == session.authority.actor
    listed = await branch.ls(branch.temp_path)
    assert listed.success and list(listed.rows) == []
    store = fs._kernel_store
    life = await store.query(lambda transaction: life_of(store, transaction, ("ann", "thread-8")))
    assert life is not None and await storage.session_folder_life("/tmp/ann/thread-8") == life


async def test_no_people_named_forks_for_the_handles_own_people_and_actor(fs: AsyncVirtualFileSystem) -> None:
    parent = await room(fs)

    branch = await parent.fork()

    assert branch.owner_id == parent.owner_id and branch.id != parent.id
    assert branch.audience.members == ("ann", "bob")
    assert branch.authority.subjects == parent.authority.subjects
    assert branch.authority.actor == parent.authority.actor
    assert branch.temp_path is not None and branch.temp_path != parent.temp_path
    assert branch.temp_path.endswith(f"/{branch.id}")


async def test_people_named_three_ways_reach_one_owner(fs: AsyncVirtualFileSystem) -> None:
    parent = await room(fs)
    both = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=BOT)

    rooms = [
        await parent.fork("r1", audience=["bob", "ann"], actor="bot"),
        await parent.fork("r2", authority=both),
        await parent.fork("r3"),
    ]
    alone = [
        await parent.fork("a1", principal="ann"),
        await parent.fork("a2", audience=["ann"], actor="bot"),
        await parent.fork("a3", authority=Authority.of(Principal("ann"))),
    ]

    assert {branch.owner_id for branch in rooms} == {parent.owner_id}
    assert {branch.owner_id for branch in alone} == {"ann"}
    assert [branch.authority.actor.sub for branch in alone] == ["ann", "bot", "ann"]


async def test_the_system_forks_only_to_the_system(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    operator = await fs.session("ops", authority=SYSTEM)
    sent = statements_of(fs._kernel_store)

    cases: list[tuple[AsyncSession, dict[str, Any]]] = [
        (operator, {"principal": "ann"}),
        (session, {"authority": SYSTEM}),
    ]
    for parent, people in cases:
        with pytest.raises(ValidationError) as raised:
            await parent.fork("ops-2", **people)
        refusal(raised, ErrorKind.invalid, SYSTEM_ONLY)
    assert sent == []

    named = await operator.fork("ops-2", authority=SYSTEM)
    default = await operator.fork("ops-3")
    assert (named.owner_id, default.owner_id) == ("system", "system")
    assert named.parent == SessionParent("system", "ops", None, 1)


async def test_a_fork_to_people_who_share_none_is_refused(fs: AsyncVirtualFileSystem) -> None:
    parent = await room(fs)
    sent = statements_of(fs._kernel_store)

    strangers: list[dict[str, Any]] = [{"principal": "cy"}, {"audience": ["cy", "dee"], "actor": "bot"}]
    for people in strangers:
        with pytest.raises(ValidationError) as raised:
            await parent.fork("elsewhere", **people)
        refusal(raised, ErrorKind.invalid, SHARE_NONE)

    assert sent == []
    assert (await parent.fork("shared", audience=["bob", "cy"], actor="bot")).audience.members == ("bob", "cy")


async def test_a_fork_onto_its_own_name_is_refused(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    sent = statements_of(fs._kernel_store)

    same: list[dict[str, Any]] = [{}, {"principal": "ann"}, {"audience": ["ann"], "actor": "other-bot"}]
    for people in same:
        with pytest.raises(ValidationError) as raised:
            await session.fork("thread-7", **people)
        refusal(raised, ErrorKind.invalid, OWN_NAME)

    assert sent == []
    kept = await session.fork("thread-7", audience=["ann", "bob"], actor="bot")
    assert (kept.id, kept.parent) == ("thread-7", SessionParent("ann", "thread-7", None, 4))
    assert kept.owner_id != "ann"


REFUSED_ARGUMENTS: dict[str, dict[str, Any]] = {
    "an id of two segments": {"id": "a/b"},
    "an id that is too long": {"id": "i" * 256},
    "a turn id of two segments": {"before_turn": "a/b"},
    "an empty turn id": {"before_turn": ""},
    "a principal beside an audience": {"principal": "ann", "audience": ["ann"]},
    "several people and no actor": {"audience": ["ann", "bob"]},
    "an audience given as a str": {"audience": "ann", "actor": "bot"},
    "an actor beside an authority": {"authority": Authority.of(Principal("ann")), "actor": "bot"},
    "an actor and no people": {"actor": "bot"},
    "the anonymous caller": {"authority": Authority.anonymous()},
    "an unlawful principal": {"principal": ""},
}


async def test_each_refused_argument_sends_no_statement(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    sent = statements_of(fs._kernel_store)
    for case, refused in REFUSED_ARGUMENTS.items():
        arguments: dict[str, Any] = {"id": "thread-8", **refused}

        with pytest.raises(ValidationError) as raised:
            await session.fork(**arguments)

        assert sent == [], case
        assert raised.value.result is not None and raised.value.result.ops == ("fork",), case
        [error] = raised.value.result.errors
        assert error.kind is ErrorKind.invalid, case


async def test_a_value_of_the_wrong_type_raises_type_error_and_sends_no_statement(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    sent = statements_of(fs._kernel_store)
    fork: Any = session.fork

    for arguments in ({"id": 8}, {"before_turn": 3}, {"before_turn": b"msg_3"}, {"authority": "ann"}):
        with pytest.raises(TypeError):
            await fork(**arguments)
    with pytest.raises(TypeError):
        await fork("thread-8", "msg_3")

    assert sent == []


# ---------------------------------------------------------------------------
# What a fork refuses once it has read
# ---------------------------------------------------------------------------


async def test_a_fork_before_a_turn_the_session_lacks_is_not_found_and_names_the_turn_in_its_data(
    session: AsyncSession,
) -> None:
    with pytest.raises(NotFoundError) as raised:
        await session.fork("thread-8", before_turn="msg_9")

    error = refusal(raised, ErrorKind.not_found, NO_SUCH_TURN)
    assert dict(error.data) == {"before_turn": "msg_9"} and "msg_9" not in error.message


async def test_a_fork_to_a_name_its_owner_holds_is_refused_and_says_whether_it_is_this_fork(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.fork("thread-8", before_turn="msg_2")
    await fs.session("thread-9", principal="ann")

    held_names = {}
    for id, before_turn in (("thread-8", "msg_2"), ("thread-8", None), ("thread-9", None)):
        with pytest.raises(WriteConflictError) as raised:
            await session.fork(id, before_turn=before_turn)
        held_names[id, before_turn] = dict(refusal(raised, ErrorKind.exists, NAME_HELD).data)["same_fork"]

    assert held_names == {("thread-8", "msg_2"): True, ("thread-8", None): False, ("thread-9", None): False}


async def test_a_fork_after_a_member_change_is_conflict(fs: AsyncVirtualFileSystem) -> None:
    parent = await room(fs)
    await parent.audience.add_member("cy")

    with pytest.raises(WriteConflictError) as raised:
        await parent.fork("branch")

    refusal(raised, ErrorKind.conflict, PEOPLE_CHANGED)
    again = await fs.session("room", audience=["ann", "bob", "cy"], actor="bot")
    assert (await again.fork("branch")).audience.members == ("ann", "bob", "cy")


async def test_a_fork_of_a_session_that_is_not_stored_is_not_found(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert await fs.remove_session("ann", "thread-7", authority=SYSTEM) is True

    with pytest.raises(NotFoundError) as raised:
        await session.fork("thread-8")

    refusal(raised, ErrorKind.not_found, SESSION_NOT_STORED)


async def test_a_store_that_is_away_is_raised_as_its_own_error_under_the_forks_op(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = classified(ErrorKind.unavailable, detail="the store is away", retryable=True)

    async def fail(*_args: Any, **_kwargs: Any) -> Any:
        raise KernelStoreUnavailable(away)

    monkeypatch.setattr(vfs.base, "fork_session", fail)

    with pytest.raises(VFSError) as raised:
        await session.fork("thread-8")

    assert raised.value.result is not None
    assert (raised.value.result.ops, raised.value.result.errors) == (("fork",), [away])


async def test_a_fork_whose_name_is_removed_before_its_folder_is_not_found_and_no_session_is_made_under_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a fork that answers a removed name by making an empty session under it and returning its handle."""
    fork_session = vfs.base.fork_session
    found_or_made: list[Any] = []

    async def removed_once_made(store: Any, *arguments: Any) -> Any:
        opened = await fork_session(store, *arguments)
        assert await remove_session(store, "ann", "thread-8", endings=SessionEndings()) is True
        return opened

    async def find_or_make(*arguments: Any, **_keywords: Any) -> Any:
        found_or_made.append(arguments)
        raise AssertionError("a fork ran the find-or-make")

    monkeypatch.setattr(vfs.base, "fork_session", removed_once_made)
    monkeypatch.setattr(vfs.base, "open_session", find_or_make)

    with pytest.raises(NotFoundError) as raised:
        await session.fork("thread-8")

    refusal(raised, ErrorKind.not_found, SESSION_NOT_STORED)
    assert found_or_made == []
    store = fs._kernel_store
    assert await store.query(lambda transaction: life_of(store, transaction, ("ann", "thread-8"))) is None
    assert (await fs.stat("/tmp/ann/thread-8", authority=SYSTEM)).success is False


async def test_a_fork_whose_folder_path_holds_deleted_rows_runs_the_folder_step_again_and_returns_its_handle(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a fork that reads a folder step asked to run again as a removed name, and calls a stored fork gone."""
    assert (await fs.mkdir("/tmp/ann/thread-8", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/tmp/ann/thread-8/x.txt", content="x", authority=SYSTEM)).success
    assert (await fs.delete("/tmp/ann/thread-8", authority=SYSTEM)).success

    branch = await session.fork("thread-8")

    assert branch.parent == SessionParent("ann", "thread-7", None, 4)
    assert branch.temp_path == "/tmp/ann/thread-8"
    assert (await fs.stat("/tmp/ann/thread-8", authority=SYSTEM)).success
    assert (await fs.stat("/tmp/ann/thread-8/x.txt", authority=SYSTEM)).success is False


async def test_a_fork_that_stands_and_whose_folder_could_not_be_made_is_unavailable_and_never_not_found(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a fork that says its session is not stored whenever its folder step asks to run again."""
    runs: list[str] = []

    async def never_stands(*_arguments: Any) -> bool:
        runs.append("run")
        return False

    monkeypatch.setattr(fs, "_folder_stands", never_stands)

    with pytest.raises(VFSError) as raised:
        await session.fork("thread-8")

    refusal(raised, ErrorKind.unavailable, vfs.base._FORK_FOLDER_NOT_MADE)
    assert len(runs) == vfs.base._FOLDER_RUNS
    store = fs._kernel_store
    assert await store.query(lambda transaction: life_of(store, transaction, ("ann", "thread-8"))) is not None


async def test_a_folder_failure_of_a_fork_is_raised_under_the_forks_op(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a fork whose folder step answers as ``session`` does, under an op the caller did not call."""
    away = classified(ErrorKind.unavailable, detail="the root is away", retryable=True)

    async def failing(_folder: str) -> Any:
        return away

    monkeypatch.setattr(storage, "session_folder_life", failing)

    with pytest.raises(VFSError) as raised:
        await session.fork("thread-8")

    assert raised.value.result is not None
    assert (raised.value.result.ops, raised.value.result.errors) == (("fork",), [away])


# ---------------------------------------------------------------------------
# The lineage
# ---------------------------------------------------------------------------


async def test_parent_is_read_on_every_handle_of_a_fork_and_is_none_on_a_session(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    branch = await session.fork("thread-8", before_turn="msg_2")

    again = await fs.session("thread-8", principal="ann")

    lineage = SessionParent(owner_id="ann", id="thread-7", before_turn="msg_2", number=2)
    assert branch.parent == again.parent == lineage
    assert session.parent is None and (await fs.session("thread-7", principal="ann")).parent is None


async def test_a_listing_shows_each_forks_parent(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await session.fork("thread-8")
    await session.fork("thread-9", before_turn="msg_3")

    page = await fs.sessions(authority=SYSTEM)

    assert {info.id: info.parent for info in page.rows} == {
        "thread-7": None,
        "thread-8": SessionParent("ann", "thread-7", None, 4),
        "thread-9": SessionParent("ann", "thread-7", "msg_3", 3),
    }


async def test_removing_the_parent_changes_nothing_in_the_fork(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    branch = await session.fork("thread-8")
    before = await rows_under(fs, branch)

    assert await fs.remove_session("ann", "thread-7", authority=SYSTEM) is True

    assert await rows_under(fs, branch) == before
    assert [turn.id for turn in (await branch.turns()).rows] == ["msg_1", "msg_2", "msg_3"]
    assert (await fs.session("thread-8", principal="ann")).parent == SessionParent("ann", "thread-7", None, 4)
    assert (await branch.ls(branch.temp_path)).success


async def test_a_fork_of_a_fork_names_its_own_parent(session: AsyncSession) -> None:
    first = await session.fork("thread-8", before_turn="msg_3")

    second = await first.fork("thread-9")

    assert second.parent == SessionParent("ann", "thread-8", None, 3)
    assert [turn.id for turn in (await second.turns()).rows] == ["msg_1", "msg_2"]


# ---------------------------------------------------------------------------
# What a fork shares and what it leaves behind
# ---------------------------------------------------------------------------


async def test_a_fork_changes_no_file_and_the_other_sides_next_change_is_refused_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    changes = len(storage.required())
    before = (await fs.stat("/a.md", authority=SYSTEM)).rows[0].vid

    branch = await session.fork("thread-8")

    assert len(storage.required()) == changes
    assert (await fs.stat("/a.md", authority=SYSTEM)).rows[0].vid == before
    mine = await branch.write(path="/a.md", content="the branch's\n")
    theirs = await session.write(path="/a.md", content="the parent's\n")
    assert mine.success and storage.required("write")[-1] == {"if_vids": {"/a.md": before}}
    assert [error.kind for error in theirs.errors] == [ErrorKind.changed]
    await shown(session, "/a.md")
    assert (await session.write(path="/a.md", content="the parent's\n")).success
    assert [error.kind for error in (await branch.write(path="/a.md", content="again\n")).errors] == [ErrorKind.changed]


async def test_a_change_through_the_fork_is_filed_under_the_forks_life_and_not_the_parents(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    """Guards a fork whose changes are filed with its parent's, which a rewind of either would then undo."""
    branch = await session.fork("thread-8")
    store = fs._kernel_store
    parents, forks = [
        await store.query(lambda transaction, name=(handle.owner_id, handle.id): life_of(store, transaction, name))
        for handle in (session, branch)
    ]

    assert (await branch.write(path="/b.md", content="the branch's\n")).success
    assert (await session.write(path="/c.md", content="the parent's\n")).success

    table = storage._host.tables.session_changes
    async with storage._host.session_factory() as reader:
        filed = (
            await reader.execute(select(table.c.life, table.c.turn_number, table.c.path).order_by(table.c.id))
        ).all()
    assert parents != forks
    assert [tuple(row) for row in filed] == [(forks, 0, "/b.md"), (parents, 3, "/c.md")]


async def test_a_rewind_of_the_fork_puts_back_only_what_the_fork_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    assert (await session.write(path="/a.md", content="the parent's\n")).success
    branch = await session.fork("thread-8")
    await branch.start_turn("msg_4")
    assert (await branch.write(path="/b.md", content="the branch's\n")).success

    answer = await branch.rewind(before_turn="msg_4", files=True)

    assert answer.files is not None
    assert [(str(row.path), row.status) for row in answer.files.rows] == [("/b.md", "updated")]
    bodies = [(await fs.read(path=path, authority=SYSTEM)).rows[0].content for path in ("/a.md", "/b.md")]
    assert bodies == ["the parent's\n", "first\n"]
    assert [turn.id for turn in (await session.turns()).rows] == ["msg_1", "msg_2", "msg_3"]


async def test_a_keyed_change_sent_again_through_the_fork_is_filled_with_the_stamps_vid_and_is_another_call(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    """Guards a fork answered from its parent's kept answer, or held to a version its parent's change replaced."""
    [first] = await shown(session, "/a.md")
    once = await session.write(path="/a.md", content="mine\n", request_key="k-1")
    request = request_id_of(session.authority, "k-1")

    branch = await session.fork("thread-8")

    carried = (await held(fs, branch, "/a.md"))["/a.md"]
    assert carried == (await held(fs, session, "/a.md"))["/a.md"]
    assert (carried.vid, carried.request_key, carried.held) == (once.rows[0].vid, request, first)
    through_the_fork = await branch.write(path="/a.md", content="mine\n", request_key="k-1")
    assert through_the_fork.success and through_the_fork.errors == []
    assert storage.required("write")[-1] == {"if_vids": {"/a.md": once.rows[0].vid}}
    assert through_the_fork.rows[0].status == "unchanged"
    through_the_parent = await session.write(path="/a.md", content="mine\n", request_key="k-1")
    assert [error.kind for error in through_the_parent.errors] == [ErrorKind.replayed]


async def test_a_fork_judges_no_right_and_leaves_no_call() -> None:
    """A caller with no right at any path forks its own session, and no call's row is written."""
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await kernel.set_posture("/", "none", authority=SYSTEM)).success
        handle = await kernel.session("thread-7", principal="cy")
        await handle.start_turn("msg_1")
        before = await calls_of(kernel)

        branch = await handle.fork("thread-8")

        assert [turn.id for turn in (await branch.turns()).rows] == ["msg_1"]
        assert await calls_of(kernel) == before
    finally:
        await kernel.close()


async def test_a_fork_gets_nothing_of_the_parents_folder_and_cannot_reach_it() -> None:
    """Every op at the parent's folder through the fork is answered as at a folder that never stood."""
    async with world_on(None) as (fs, _callers):
        parent = await fs.session("s1", principal="ann")
        assert parent.temp_path == STANDS

        branch = await parent.fork("f1")

        listed = await branch.ls(branch.temp_path)
        assert branch.temp_path == "/tmp/ann/f1" and listed.success and list(listed.rows) == []
        who = branch.authority
        for case in CASES:
            stands = await case.call(fs, who, STANDS)
            never = await case.call(fs, who, NEVER)
            assert tuple(error.kind for error in stands.failures) == case.kinds, case.name
            text = stands.model_dump_json() + never.model_dump_json()
            assert [secret for secret in others_secrets(who) if secret in text] == [], case.name
            assert said(stands, STANDS) == said(never, NEVER), case.name


async def test_a_person_in_the_parent_and_not_the_fork_reaches_nothing_of_the_fork(
    fs: AsyncVirtualFileSystem,
) -> None:
    parent = await room(fs)
    branch = await parent.fork("solo", principal="ann")
    kept = f"{branch.temp_path}/kept.txt"
    assert (await branch.write(path=kept, content="for ann alone")).success

    bobs = await fs.session("solo", principal="bob")

    assert (bobs.owner_id, bobs.parent) == ("bob", None)
    assert list((await bobs.turns()).rows) == [] and await rows_under(fs, bobs) == (0, 0, 0)
    for other in (bobs, parent):
        read = await other.read(kept)
        assert [error.kind for error in read.errors] == [ErrorKind.not_found]
        assert "for ann alone" not in read.model_dump_json()
    assert (await rows_under(fs, branch))[2] >= 1


async def test_a_person_in_the_fork_and_not_the_parent_reaches_nothing_of_the_parent(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    kept = f"{session.temp_path}/kept.txt"
    assert (await session.write(path=kept, content="for ann alone")).success
    assert (await session.cli("cd /; export TOKEN=xyzzy")).exit_code == 0
    assert (await rows_under(fs, session))[1:] >= (1, 2)

    branch = await session.fork("thread-8", audience=["ann", "cy"], actor="bot")

    assert await rows_under(fs, branch) == (3, 0, 0)
    read = await branch.read(kept)
    assert [error.kind for error in read.errors] == [ErrorKind.not_found]
    assert "for ann alone" not in read.model_dump_json()
    shell = await branch.cli("echo ${TOKEN:-none}; pwd")
    assert "xyzzy" not in shell.stdout and shell.stdout.startswith("none\n")
    cys = await fs.session("thread-7", principal="cy")
    assert list((await cys.turns()).rows) == [] and cys.parent is None


# ---------------------------------------------------------------------------
# The synchronous face
# ---------------------------------------------------------------------------


def test_the_synchronous_handle_forks_and_reads_its_parent() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as sync_fs:
        handle = sync_fs.session("thread-7", principal="ann")
        handle.start_turn("msg_1")
        handle.start_turn("msg_2")

        branch = handle.fork("thread-8", before_turn="msg_2")

        assert type(branch) is type(handle) and handle.parent is None
        assert branch.parent == SessionParent("ann", "thread-7", "msg_2", 2)
        assert [turn.id for turn in branch.turns().rows] == ["msg_1"]
        assert branch.fork("thread-9", audience=["ann", "bob"], actor="bot").owner_id.startswith("audience:")
        with pytest.raises(ValidationError):
            handle.fork("thread-7")
