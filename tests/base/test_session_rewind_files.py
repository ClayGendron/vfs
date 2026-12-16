"""A rewind that puts files back: what it changes, what blocks it, and what it reports.

Every count is of calls a storage received, of rows of the record, of questions a policy was asked or of
refusals, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import contextvars
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event

from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs import rewind as rewind_module
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.decisions import Decision, policy
from vfs.exceptions import NotFoundError, ValidationError, VFSError, WriteConflictError
from vfs.kernel_store.sessions import life_of
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Rows, classified
from vfs.rewind import REWIND_BATCH, REWIND_MOVE_BATCH
from vfs.steps import DeleteStep, MoveStep, Mutation, WriteStep
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.session_changes import CHANGES_PAGE_MAX, ChangePage, SessionChange

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Coroutine

    from vfs.session import AsyncSession
    from vfs.session_records import Rewind

SYSTEM = Authority.system()
TRASH = "/.vfs/trash"
ENGINES = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
HANG_GUARD = 60


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
async def fs(storage: InMemoryStorage) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    assert (await kernel.write(path="/a.md", content="first\n", authority=SYSTEM)).success
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


async def body(fs: AsyncVirtualFileSystem, path: str) -> str | None:
    """The text at *path*, or ``None`` when nothing live is there."""
    read = await fs.read(path=path, authority=SYSTEM)
    return read.rows[0].content if read.success else None


async def live(fs: AsyncVirtualFileSystem, *paths: str) -> list[bool]:
    """Whether something live stands at each of *paths*."""
    return [(await fs.stat(path=path, authority=SYSTEM)).success for path in paths]


async def trashed(fs: AsyncVirtualFileSystem, *paths: str) -> list[bool]:
    """Whether a deleted row stands at each of *paths*, read at its trash path."""
    return [(await fs.stat(path=TRASH + path, authority=SYSTEM)).success for path in paths]


async def record(fs: AsyncVirtualFileSystem, storage: InMemoryStorage, owner: str = "ann") -> list[SessionChange]:
    """Every row the session ``thread-7`` of *owner* holds on *storage*, oldest first."""
    store = fs._kernel_store
    life = await store.query(lambda transaction: life_of(store, transaction, (owner, "thread-7")))
    assert life is not None
    page = await storage.session_changes(life=life, from_turn=0, limit=CHANGES_PAGE_MAX)
    assert isinstance(page, ChangePage) and page.cursor is None
    return sorted(page.rows, key=lambda row: row.id)


def shown(answer: Rewind) -> list[tuple[str, str | None]]:
    """Each row of a rewind's report: the path and the status."""
    assert answer.files is not None
    return [(str(row.path), row.status) for row in answer.files.rows]


def blocks(result: Any) -> list[tuple[str | None, ErrorKind, str]]:
    """Each error of a refused rewind's report: its path, its kind and its reason."""
    return [(error.path, error.kind, error.data["vfs.rewind"]["reason"]) for error in result.errors]


def errors_of(refused: VFSError) -> list[ResultError]:
    """The errors of a refused rewind's report."""
    assert refused.result is not None
    return list(refused.result.errors)


async def turn_ids(session: AsyncSession) -> list[str]:
    """The ids of the session's turns, oldest first."""
    return [turn.id for turn in (await session.turns()).rows]


async def ok(result: Any) -> Any:
    answered = await result
    assert answered.success, answered.errors
    return answered


class StopError(Exception):
    """What a stopped call raises in place of being sent."""


class Sent:
    """The calls a rewind's walk sends through the kernel's four verbs, with a hook or a stop before one of them.

    A hook runs in a context of its own, so what it changes is another
    caller's and is filed under no session.
    """

    def __init__(self, fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.real: dict[str, Any] = {}
        self.hooks: dict[int, Callable[[], Coroutine[Any, Any, object]]] = {}
        self.stops: dict[int, type[BaseException]] = {}
        self.count = 0
        for verb in ("write", "delete", "restore", "move"):
            self.real[verb] = getattr(fs, verb)
            monkeypatch.setattr(fs, verb, self._wrapped(verb))

    def before(self, number: int, hook: Callable[[], Coroutine[Any, Any, object]]) -> None:
        """Run *hook* just before the call *number* from now, counted from 1."""
        self.hooks[self.count + number] = hook

    def stop_at(self, number: int, raising: type[BaseException] = StopError) -> None:
        """Raise *raising* in place of sending the call *number* from now, counted from 1."""
        self.stops[self.count + number] = raising

    def _wrapped(self, verb: str) -> Callable[..., Awaitable[Any]]:
        async def sent(*args: Any, **call: Any) -> Any:
            self.count += 1
            number = self.count
            hook = self.hooks.pop(number, None)
            if hook is not None:
                await asyncio.get_running_loop().create_task(hook(), context=contextvars.Context())
            if number in self.stops:
                raise self.stops.pop(number)
            self.calls.append((verb, {key: value for key, value in call.items() if key != "authority"}))
            return await self.real[verb](*args, **call)

        return sent


# ---------------------------------------------------------------------------
# What is put back
# ---------------------------------------------------------------------------


async def test_preview_without_files_is_refused_invalid(session: AsyncSession) -> None:
    await session.start_turn("t1")
    with pytest.raises(ValidationError, match="preview=True shows what files=True would put back; pass both"):
        await session.rewind(before_turn="t1", preview=True)
    assert await turn_ids(session) == ["t1"]


async def test_a_write_an_edit_and_an_append_are_put_back_by_one_write_of_the_body_before(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.edit(path="/a.md", old="second", new="third"))
    await ok(session.write(path="/a.md", content="more\n", append=True))
    before = await record(fs, storage)
    assert [row.what for row in before] == ["written", "written", "written"]

    answer = await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "first\n"
    assert (answer.before_turn, answer.turns, answer.edges) == ("t1", 1, 0)
    assert shown(answer) == [("/a.md", "updated")]
    stat = (await fs.stat(path="/a.md", authority=SYSTEM)).rows[0]
    assert answer.files is not None and answer.files.ops == ("rewind",)
    assert (answer.files.rows[0].version, answer.files.rows[0].vid) == (5, stat.vid)
    after = await record(fs, storage)
    assert [(row.what, row.undoes) for row in after[3:]] == [("written", before[0].id)]
    assert await turn_ids(session) == ["t0"]


async def test_a_made_file_and_a_made_directory_go_to_the_trash(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.mkdir(path="/d"))
    await ok(session.write(path="/d/new.md", content="new\n"))
    await ok(session.write(path="/top.md", content="top\n"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/new.md", "/top.md", "/a.md") == [False, False, False, True]
    assert await trashed(fs, "/d", "/top.md") == [True, True]
    assert shown(answer) == [("/top.md", "deleted"), ("/d/new.md", "deleted"), ("/d", "deleted")]


async def test_a_write_with_parents_and_a_copy_of_a_tree_are_put_back_with_each_directory_after_what_is_beneath_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/src/x/one.md", content="1\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/p/q/r.md", content="r\n", parents=True))
    await ok(session.copy(src="/src", dest="/dst"))
    await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/p", "/p/q", "/p/q/r.md", "/dst", "/dst/x", "/dst/x/one.md") == [False] * 6
    assert await live(fs, "/src/x/one.md") == [True]


async def test_a_deleted_file_is_restored_and_a_moved_file_is_moved_back(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await ok(session.move(src="/b.md", dest="/c.md"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/a.md", "/b.md", "/c.md") == [True, True, False]
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("first\n", "b\n")
    assert shown(answer) == [("/b.md", "created"), ("/a.md", "created")]


async def test_a_move_over_a_file_is_put_back_with_the_replaced_file_restored(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.move(src="/b.md", dest="/a.md", replace=True))
    await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("first\n", "b\n")


async def test_a_file_moved_away_and_replaced_by_a_new_file_comes_back_to_its_path(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.move(src="/a.md", dest="/old.md"))
    await ok(session.write(path="/a.md", content="new\n"))
    await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/a.md"), await live(fs, "/old.md")) == ("first\n", [False])
    assert await trashed(fs, "/a.md") == [True]


async def test_a_chmod_is_put_back_by_a_write_with_the_bit_before(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.chmod(path="/a.md", executable=True))
    assert (await fs.stat(path="/a.md", authority=SYSTEM)).rows[0].executable is True
    answer = await session.rewind(before_turn="t1", files=True)
    assert (await fs.stat(path="/a.md", authority=SYSTEM)).rows[0].executable is False
    assert await body(fs, "/a.md") == "first\n"
    assert shown(answer) == [("/a.md", "updated")]


async def test_a_swap_of_two_files_through_a_third_path_is_undone(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.move(src="/a.md", dest="/tmp.md"))
    await ok(session.move(src="/b.md", dest="/a.md"))
    await ok(session.move(src="/tmp.md", dest="/b.md"))
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("b\n", "first\n")
    await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("first\n", "b\n")
    assert await live(fs, "/tmp.md") == [False]


async def test_a_directory_moved_after_its_files_were_edited_is_moved_back_with_them(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/d/f.md", content="f\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/d/f.md", content="edited\n"))
    await ok(session.move(src="/d", dest="/e"))
    await ok(session.write(path="/e/g.md", content="g\n"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/d/f.md") == "f\n"
    assert await live(fs, "/e", "/d/g.md") == [False, False]
    assert await trashed(fs, "/e/g.md") == [True]
    assert shown(answer) == [("/e/g.md", "deleted"), ("/d", "created"), ("/d/f.md", "created")]


# ---------------------------------------------------------------------------
# What blocks a rewind
# ---------------------------------------------------------------------------


async def test_a_file_changed_by_another_caller_blocks_and_nothing_is_put_back(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/a.md", ErrorKind.conflict, "changed")]
    error = errors_of(refused.value)[0]
    assert error.data is not None and error.data["vfs.rewind"]["whats"] == ["written"]
    assert error.retryable is False
    assert "so nothing was put back" in error.message
    assert (await body(fs, "/a.md"), await body(fs, "/new.md")) == ("theirs\n", "new\n")
    assert await turn_ids(session) == ["t1"]


async def test_a_path_taken_by_another_caller_blocks_as_path_taken(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.move(src="/a.md", dest="/b.md"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/b.md", ErrorKind.exists, "path_taken")]
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("theirs\n", "first\n")


async def test_a_destroyed_entry_blocks_as_gone(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    assert (await fs.destroy(TRASH + "/a.md", authority=SYSTEM)).success
    with pytest.raises(NotFoundError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/a.md", ErrorKind.not_found, "gone")]


async def test_a_file_made_and_deleted_or_destroyed_in_the_removed_turns_needs_nothing_and_is_unchanged(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/scratch.md", content="s\n"))
    await ok(session.delete(path="/scratch.md"))
    await ok(session.write(path="/gone.md", content="g\n"))
    await ok(session.delete(path="/gone.md"))
    assert (await fs.destroy(TRASH + "/gone.md", authority=SYSTEM)).success
    rows = len(await record(fs, storage))
    answer = await session.rewind(before_turn="t1", files=True)
    assert shown(answer) == [("/gone.md", "unchanged"), ("/scratch.md", "unchanged")]
    assert answer.files is not None and answer.files.rows[0].vid is None
    assert len(await record(fs, storage)) == rows
    assert await trashed(fs, "/scratch.md") == [True]


# ---------------------------------------------------------------------------
# A preview
# ---------------------------------------------------------------------------


async def test_a_preview_returns_the_report_and_sends_no_insert_update_or_delete(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    await fs._kernel_store.drain()
    sent: list[str] = []
    listeners = [
        (engine, lambda *args: sent.append(args[2]))
        for engine in (storage._host.engine.sync_engine, fs._kernel_store._engine_core().engine.sync_engine)
    ]
    for engine, listener in listeners:
        event.listen(engine, "before_cursor_execute", listener)
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    for engine, listener in listeners:
        event.remove(engine, "before_cursor_execute", listener)
    assert shown(answer) == [("/new.md", "deleted"), ("/a.md", "updated")]
    assert sent and [sql for sql in sent if sql.split(None, 1)[0] in {"INSERT", "UPDATE", "DELETE"}] == []
    assert (await body(fs, "/a.md"), await body(fs, "/new.md")) == ("second\n", "new\n")


async def test_a_preview_answers_turns_and_stamps_as_zero(session: AsyncSession) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert (answer.before_turn, answer.turns, answer.stamps, answer.edges) == ("t1", 0, 0, 0)
    assert await turn_ids(session) == ["t1"]


async def test_a_preview_returns_its_blocks_and_does_not_raise(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None and answer.files.rows == ()
    assert blocks(answer.files) == [("/a.md", ErrorKind.conflict, "changed")]
    with pytest.raises(NotFoundError):
        await session.rewind(before_turn="never", files=True, preview=True)


# ---------------------------------------------------------------------------
# The memory after the files
# ---------------------------------------------------------------------------


async def test_a_put_back_files_kept_stamp_moves_to_its_new_vid_and_its_next_edit_goes_through(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await session.rewind(before_turn="t1", files=True)
    await session.start_turn("t2")
    await ok(session.edit(path="/a.md", old="first", new="again"))
    assert await body(fs, "/a.md") == "again\n"


async def test_a_stamp_of_another_state_is_kept_and_the_next_edit_is_refused(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.read(path="/a.md"))
    await ok(session.write(path="/a.md", content="mine\n"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert shown(answer) == [("/a.md", "updated")] and await body(fs, "/a.md") == "theirs\n"
    await session.start_turn("t2")
    refused = await session.edit(path="/a.md", old="theirs", new="again")
    assert not refused.success and [error.kind for error in refused.errors] == [ErrorKind.changed]


async def refused_unread(fs: AsyncVirtualFileSystem, session: AsyncSession, path: str, theirs: str) -> None:
    """The session's write of *path* with no read is refused as changed, and *theirs* stands."""
    refused = await session.write(path=path, content="blind\n")
    assert not refused.success and [error.kind for error in refused.errors] == [ErrorKind.changed]
    assert await body(fs, path) == theirs


async def test_a_file_another_caller_wrote_after_an_earlier_rewind_keeps_its_stamp_in_a_later_rewind(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    await session.start_turn("t1")
    await session.start_turn("t2")
    await ok(session.write(path="/a.md", content="second\n"))
    await session.rewind(before_turn="t2", files=True)
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True)
    assert shown(answer) == [("/a.md", "unchanged")]
    await session.start_turn("t3")
    await refused_unread(fs, session, "/a.md", "theirs\n")


async def test_a_file_another_caller_wrote_after_a_rewind_that_stopped_before_the_memory_keeps_its_stamp(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))

    def falls(*_arguments: object, **_keywords: object) -> object:
        raise StopError

    with monkeypatch.context() as patched:
        patched.setattr(rewind_module, "rewind_turns", falls)
        with pytest.raises(StopError):
            await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "first\n"
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    await session.rewind(before_turn="t1", files=True)
    await session.start_turn("t2")
    await refused_unread(fs, session, "/a.md", "theirs\n")


async def test_a_file_another_caller_wrote_during_the_walk_after_its_own_step_keeps_its_stamp(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    await session.start_turn("t1")
    await ok(session.delete(path="/b.md"))
    await ok(session.write(path="/a.md", content="second\n"))
    sent = Sent(fs, monkeypatch)

    async def theirs() -> None:
        assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success

    sent.before(2, theirs)
    await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["write", "restore"]
    await session.start_turn("t2")
    await refused_unread(fs, session, "/a.md", "theirs\n")


async def test_edges_are_not_put_back_and_are_counted(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.mkedge(source="/a.md", target="/b.md", edge_type="cites"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert (answer.edges, shown(answer)) == (1, [])
    kept = await fs.rmedge(source="/a.md", target="/b.md", edge_type="cites", authority=SYSTEM)
    assert kept.success and len(kept.rows) == 1


async def test_a_rewind_without_files_then_one_with_files_puts_back_the_removed_turns_too(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await session.start_turn("t2")
    await ok(session.write(path="/a.md", content="second\n"))
    await session.rewind(before_turn="t2")
    assert await body(fs, "/a.md") == "second\n"
    answer = await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/a.md"), shown(answer)) == ("first\n", [("/a.md", "updated")])


async def test_a_later_rewind_to_an_earlier_turn_folds_what_an_earlier_rewind_put_back(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/one.md", content="1\n"))
    await session.start_turn("t2")
    await ok(session.write(path="/a.md", content="second\n"))
    await session.rewind(before_turn="t2", files=True)
    rows = len(await record(fs, storage))
    answer = await session.rewind(before_turn="t1", files=True)
    assert shown(answer) == [("/a.md", "unchanged"), ("/one.md", "deleted")]
    assert len(await record(fs, storage)) == rows + 1
    assert (await body(fs, "/a.md"), await live(fs, "/one.md")) == ("first\n", [False])


# ---------------------------------------------------------------------------
# The policies
# ---------------------------------------------------------------------------


async def test_a_policy_typed_delete_step_is_asked_of_a_rewind_deleting_beneath_its_path_and_its_denial_changes_nothing(
    storage: InMemoryStorage,
) -> None:
    asked: list[Any] = []

    @policy
    async def keep_contracts(step: DeleteStep | MoveStep) -> Decision:
        asked.append(step)
        return Decision.deny("contracts are kept") if step.touches("/contracts") else Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[keep_contracts])
    try:
        assert (await fs.mkdir(path="/contracts", authority=SYSTEM)).success
        session = await fs.session("thread-7", principal="ann")
        await session.start_turn("t1")
        await ok(session.write(path="/contracts/new.md", content="new\n"))
        await ok(session.write(path="/free.md", content="free\n"))
        asked.clear()
        with pytest.raises(WriteConflictError) as refused:
            await session.rewind(before_turn="t1", files=True)
        assert [error.kind for error in errors_of(refused.value)] == [ErrorKind.policy_denied]
        assert [type(step).__name__ for step in asked] == ["DeleteStep"]
        assert await live(fs, "/contracts/new.md", "/free.md") == [True, True]
        assert await turn_ids(session) == ["t1"]
    finally:
        await fs.close()


async def test_the_system_authority_is_asked_no_policy(storage: InMemoryStorage) -> None:
    asked: list[Any] = []

    @policy
    async def watch(step: Mutation) -> Decision:
        asked.append(step)
        return Decision.deny("no")

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[watch])
    try:
        session = await fs.session("thread-7", authority=SYSTEM)
        await session.start_turn("t1")
        await ok(session.write(path="/new.md", content="new\n"))
        await session.rewind(before_turn="t1", files=True)
        assert asked == [] and await live(fs, "/new.md") == [False]
    finally:
        await fs.close()


async def test_a_write_step_question_carries_the_bodies_put_back_and_none_are_read_when_no_policy_is_typed_for_write(
    storage: InMemoryStorage,
) -> None:
    asked: list[WriteStep] = []

    @policy
    async def watch(step: WriteStep) -> Decision:
        asked.append(step)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[watch])
    try:
        assert (await fs.write(path="/a.md", content="first\n", authority=SYSTEM)).success
        session = await fs.session("thread-7", principal="ann")
        await session.start_turn("t1")
        await ok(session.write(path="/a.md", content="second\n"))
        asked.clear()
        await session.rewind(before_turn="t1", files=True)
        assert [[entry.content for entry in step.entries or ()] for step in asked] == [["first\n"]]
        assert await body(fs, "/a.md") == "first\n"
    finally:
        await fs.close()


async def test_a_block_raises_with_every_block_and_leaves_the_memory_and_the_files(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.write(path="/b.md", content="second\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    for path in ("/a.md", "/b.md"):
        assert (await fs.write(path=path, content="theirs\n", authority=SYSTEM)).success
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    result = refused.value.result
    assert isinstance(result, Rows) and result.rows == ()
    assert sorted(blocks(result)) == [
        ("/a.md", ErrorKind.conflict, "changed"),
        ("/b.md", ErrorKind.conflict, "changed"),
    ]
    assert await live(fs, "/new.md") == [True]
    assert await turn_ids(session) == ["t1"]


# ---------------------------------------------------------------------------
# Holding names
# ---------------------------------------------------------------------------


async def test_a_made_file_where_the_session_deleted_another_is_deleted_under_a_holding_name(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await ok(session.write(path="/a.md", content="new\n"))
    made = (await record(fs, storage))[1]
    assert made.what == "made"
    answer = await session.rewind(before_turn="t1", files=True)
    holding = f"/a.md.vfs-rewound-{made.id}"
    assert await body(fs, "/a.md") == "first\n"
    assert await trashed(fs, holding) == [True]
    assert await live(fs, holding) == [False]
    assert shown(answer) == [(holding, "deleted"), ("/a.md", "created")]
    rows = (await record(fs, storage))[2:]
    assert [(row.what, row.undoes) for row in rows] == [
        ("moved", None),
        ("deleted", made.id),
        ("restored", made.id - 1),
    ]


async def test_a_made_entry_left_at_its_holding_path_is_moved_back_and_its_steps_start_over(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await ok(session.write(path="/a.md", content="new\n"))
    made = (await record(fs, storage))[1]
    holding = f"/a.md.vfs-rewound-{made.id}"
    sent = Sent(fs, monkeypatch)
    sent.stop_at(2)
    with pytest.raises(StopError):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, holding, "/a.md") == [True, False]
    assert await turn_ids(session) == ["t1"]

    sent.calls.clear()
    await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["move", "move", "delete", "restore"]
    assert await body(fs, "/a.md") == "first\n"
    assert await live(fs, holding) == [False]
    assert await trashed(fs, holding) == [True]
    assert await turn_ids(session) == []


async def test_a_holding_name_that_would_be_too_long_blocks_as_name_too_long(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    long = "/" + "n" * 250 + ".md"
    assert (await fs.write(path=long, content="old\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path=long))
    await ok(session.write(path=long, content="new\n"))
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [(long, ErrorKind.invalid, "name_too_long")]
    assert await body(fs, long) == "new\n"


async def test_a_made_and_deleted_file_in_front_of_an_older_deleted_file_is_restored_and_deleted_under_a_holding_name(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await ok(session.write(path="/a.md", content="new\n"))
    await ok(session.delete(path="/a.md"))
    made = (await record(fs, storage))[1]
    await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "first\n"
    assert await trashed(fs, f"/a.md.vfs-rewound-{made.id}") == [True]
    rows = (await record(fs, storage))[3:]
    assert [row.what for row in rows] == ["restored", "moved", "deleted", "restored"]


# ---------------------------------------------------------------------------
# A directory the session restored
# ---------------------------------------------------------------------------


async def tree(fs: AsyncVirtualFileSystem) -> None:
    """A directory ``/d`` holding a file and a file two levels down, deleted whole by another caller."""
    for path in ("/d/f.md", "/d/s/g.md"):
        assert (await fs.write(path=path, content=path + "\n", parents=True, authority=SYSTEM)).success
    assert (await fs.delete(path="/d", authority=SYSTEM)).success


async def test_a_restored_directory_goes_back_to_the_trash_with_its_members_as_one_set(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    assert await live(fs, "/d", "/d/f.md", "/d/s", "/d/s/g.md") == [True] * 4
    sent = Sent(fs, monkeypatch)
    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/f.md", "/d/s", "/d/s/g.md") == [False] * 4
    assert shown(answer) == [("/d", "deleted")]
    [(verb, call)] = sent.calls
    assert (verb, call["cascade"]) == ("delete", True)
    assert sorted(call["paths"]) == ["/d", "/d/f.md", "/d/s", "/d/s/g.md"]
    assert sorted(call["if_vids"]) == ["/d", "/d/f.md", "/d/s", "/d/s/g.md"]
    assert (await fs.restore(path="/d", authority=SYSTEM)).success
    assert await live(fs, "/d", "/d/f.md", "/d/s", "/d/s/g.md") == [True] * 4


async def test_a_restored_directory_with_another_callers_file_at_any_depth_blocks_as_not_empty(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    assert (await fs.write(path="/d/s/t/new.md", content="theirs\n", parents=True, authority=SYSTEM)).success
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/d", ErrorKind.not_empty, "not_empty")]
    assert await live(fs, "/d", "/d/s/t/new.md") == [True, True]


async def test_a_restored_directory_whose_member_another_caller_wrote_blocks_as_not_empty(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    assert (await fs.write(path="/d/s/g.md", content="theirs\n", authority=SYSTEM)).success
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/d", ErrorKind.not_empty, "not_empty")]
    assert await body(fs, "/d/s/g.md") == "theirs\n"


async def test_a_directory_restored_with_to_is_moved_back_to_where_it_was_deleted_and_deleted_there_with_every_member(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d", to="/e"))
    assert await live(fs, "/e/f.md", "/e/s/g.md", "/d") == [True, True, False]
    sent = Sent(fs, monkeypatch)
    answer = await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["move", "delete"]
    assert sorted(sent.calls[1][1]["paths"]) == ["/d", "/d/f.md", "/d/s", "/d/s/g.md"]
    assert await live(fs, "/e", "/d") == [False, False]
    assert shown(answer) == [("/d", "deleted")]
    assert (await fs.restore(path="/d", authority=SYSTEM)).success
    assert await live(fs, "/d/f.md", "/d/s/g.md") == [True, True]


async def test_a_file_restored_with_to_is_moved_back_and_deleted_at_the_path_it_was_deleted_at(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.restore(path="/a.md", to="/b.md"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/a.md", "/b.md") == [False, False]
    assert await trashed(fs, "/a.md", "/b.md") == [True, False]
    assert shown(answer) == [("/a.md", "deleted")]
    assert (await fs.restore(path="/a.md", authority=SYSTEM)).success
    assert await body(fs, "/a.md") == "first\n"


async def test_a_restore_with_to_whose_earlier_path_another_caller_took_blocks_as_path_taken(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.restore(path="/a.md", to="/b.md"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/b.md", ErrorKind.exists, "path_taken")]
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("theirs\n", "first\n")


async def test_a_member_directory_the_session_restored_goes_back_to_the_trash_as_its_own_set_with_what_it_brought_back(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await tree(fs)
    assert (await fs.mkdir(path="/d", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.restore(path="/d/s"))
    assert await live(fs, "/d/s", "/d/s/g.md", "/d/f.md") == [True, True, False]
    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/s", "/d/s/g.md") == [True, False, False]
    assert shown(answer) == [("/d/s", "deleted")]
    assert (await fs.restore(path="/d/s", authority=SYSTEM)).success
    assert await live(fs, "/d/s", "/d/s/g.md") == [True, True]


async def test_a_file_made_in_a_directory_the_session_then_deleted_is_deleted_again_after_the_directorys_restore(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/d/f.md", content="f\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/d/new.md", content="new\n"))
    await ok(session.delete(path="/d"))
    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/f.md", "/d/new.md") == [True, True, False]
    assert await trashed(fs, "/d/new.md") == [True]
    assert shown(answer) == [("/d", "created"), ("/d/new.md", "deleted")]


# ---------------------------------------------------------------------------
# More that blocks
# ---------------------------------------------------------------------------


async def test_a_made_directory_is_deleted_held_to_its_vid_and_another_callers_directory_at_its_path_blocks(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.mkdir(path="/made"))
    await session.start_turn("t2")
    await ok(session.mkdir(path="/kept"))
    vid = (await fs.stat(path="/kept", authority=SYSTEM)).rows[0].vid
    sent = Sent(fs, monkeypatch)
    await session.rewind(before_turn="t2", files=True)
    [(verb, call)] = sent.calls
    assert (verb, call["cascade"], call["if_vids"]) == ("delete", False, {"/kept": vid})

    assert (await sent.real["move"](src="/made", dest="/theirs", authority=SYSTEM)).success
    assert (await fs.mkdir(path="/made", authority=SYSTEM)).success
    with pytest.raises(NotFoundError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/theirs", ErrorKind.not_found, "not_there")]
    assert await live(fs, "/made", "/theirs") == [True, True]


async def test_a_change_of_another_caller_between_two_of_the_sessions_blocks_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    await session.start_turn("t3")
    await ok(session.read(path="/a.md"))
    await ok(session.write(path="/a.md", content="third\n"))
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/a.md", ErrorKind.conflict, "changed")]
    assert (errors_of(refused.value)[0].data or {})["vfs.rewind"]["whats"] == ["written", "written"]
    assert await body(fs, "/a.md") == "third\n"


async def test_a_restore_or_a_move_back_into_a_directory_another_caller_deleted_blocks_as_no_parent(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    for path in ("/p/gone.md", "/q/moved.md"):
        assert (await fs.write(path=path, content="x\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/p/gone.md"))
    await ok(session.move(src="/q/moved.md", dest="/moved.md"))
    for path in ("/p", "/q"):
        assert (await fs.delete(path=path, authority=SYSTEM)).success
    with pytest.raises(NotFoundError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert sorted(blocks(refused.value.result)) == [
        ("/moved.md", ErrorKind.not_found, "no_parent"),
        ("/p/gone.md", ErrorKind.not_found, "no_parent"),
    ]
    assert await live(fs, "/moved.md") == [True]


async def test_a_made_directory_holding_another_callers_file_blocks_as_not_empty(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.mkdir(path="/d"))
    await ok(session.write(path="/d/mine.md", content="mine\n"))
    assert (await fs.write(path="/d/theirs.md", content="theirs\n", authority=SYSTEM)).success
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/d", ErrorKind.not_empty, "not_empty")]
    assert await live(fs, "/d", "/d/mine.md", "/d/theirs.md") == [True, True, True]


# ---------------------------------------------------------------------------
# Rights, mounts and the order of the questions
# ---------------------------------------------------------------------------


async def test_a_missing_right_found_by_admits_blocks_before_any_step(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    sent = Sent(fs, monkeypatch)
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    kinds = {error.kind for error in errors_of(refused.value)}
    assert kinds == {ErrorKind.permission_denied}
    assert sent.calls == []
    assert (await body(fs, "/a.md"), await live(fs, "/new.md")) == ("second\n", [True])
    assert await turn_ids(session) == ["t1"]
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and preview.files.rows == ()
    assert {error.kind for error in preview.files.errors} == {ErrorKind.permission_denied}


async def test_a_block_on_one_mount_stops_every_mount(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await fs.add_mount(InMemoryStorage(), "/data")
    assert (await fs.write(path="/data/x.md", content="x\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.write(path="/data/x.md", content="second\n"))
    assert (await fs.write(path="/data/x.md", content="theirs\n", authority=SYSTEM)).success
    sent = Sent(fs, monkeypatch)
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/data/x.md", ErrorKind.conflict, "changed")]
    assert sent.calls == []
    assert await body(fs, "/a.md") == "second\n"

    assert (await sent.real["write"](path="/data/y.md", content="y\n", authority=SYSTEM)).success
    await session.start_turn("t2")
    await ok(session.write(path="/a.md", content="third\n"))
    await ok(session.write(path="/data/y.md", content="second\n"))
    answer = await session.rewind(before_turn="t2", files=True)
    assert shown(answer) == [("/a.md", "updated"), ("/data/y.md", "updated")]
    assert (await body(fs, "/a.md"), await body(fs, "/data/y.md")) == ("second\n", "y\n")


async def test_every_batch_is_asked_before_the_first_step_and_no_step_is_shown_again(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, int]] = []
    sent: list[Sent] = []

    @policy
    async def watch(step: Mutation) -> Decision:
        asked.append((type(step).__name__, len(sent[0].calls) if sent else -1))
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[watch])
    try:
        for path in ("/a.md", "/b.md"):
            assert (await fs.write(path=path, content="first\n", authority=SYSTEM)).success
        session = await fs.session("thread-7", principal="ann")
        await session.start_turn("t1")
        await ok(session.write(path="/a.md", content="second\n"))
        await ok(session.write(path="/new.md", content="new\n"))
        await ok(session.delete(path="/b.md"))
        asked.clear()
        sent.append(Sent(fs, monkeypatch))
        await session.rewind(before_turn="t1", files=True)
        assert asked == [("RestoreStep", 0), ("DeleteStep", 0), ("WriteStep", 0)]
        assert [verb for verb, _ in sent[0].calls] == ["restore", "delete", "write"]
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# A walk stopped by a race, and its undo
# ---------------------------------------------------------------------------


async def raced(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    """Three files, and a turn that wrote ``/z.md``, made ``/new.md`` and deleted ``/b.md``, in that order."""
    for path in ("/b.md", "/z.md"):
        assert (await fs.write(path=path, content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/z.md", content="mine\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    await ok(session.delete(path="/b.md"))


def theirs(sent: Sent, *paths: str) -> Callable[[], Coroutine[Any, Any, object]]:
    """A hook in which another caller writes each of *paths*."""

    async def hook() -> None:
        for path in paths:
            assert (await sent.real["write"](path=path, content="theirs\n", authority=SYSTEM)).success

    return hook


async def test_a_step_refused_by_a_race_undoes_every_batch_sent_and_leaves_the_files_as_the_session_left_them(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await raced(fs, session)
    sent = Sent(fs, monkeypatch)
    sent.before(3, theirs(sent, "/z.md"))
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    report = refused.value.result
    assert isinstance(report, Rows) and report.rows == ()
    assert [(error.path, error.kind) for error in report.errors] == [("/z.md", ErrorKind.conflict)]
    assert [verb for verb, _ in sent.calls] == ["restore", "delete", "write", "restore", "delete"]
    assert await live(fs, "/b.md", "/new.md") == [False, True]
    assert (await body(fs, "/new.md"), await body(fs, "/z.md")) == ("new\n", "theirs\n")
    assert await trashed(fs, "/b.md") == [True]
    assert await turn_ids(session) == ["t1"]
    rows = (await record(fs, storage))[3:]
    assert [row.what for row in rows] == ["restored", "deleted", "restored", "deleted"]
    assert [row.undoes for row in rows[2:]] == [rows[1].id, rows[0].id]


async def test_an_undo_step_refused_by_a_further_race_is_sent_one_a_call_and_its_entry_is_named_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in ("/b.md", "/x1.md", "/x2.md", "/x3.md"):
        assert (await fs.write(path=path, content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/b.md"))
    for path in ("/x1.md", "/x2.md", "/x3.md"):
        await ok(session.write(path=path, content="mine\n"))
    sent = Sent(fs, monkeypatch)
    sent.before(2, theirs(sent, "/b.md"))
    sent.before(3, theirs(sent, "/x2.md"))
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    report = refused.value.result
    assert isinstance(report, Rows)
    assert (report.errors[0].path, report.errors[0].kind) == ("/b.md", ErrorKind.exists)
    assert blocks(Rows(ops=("rewind",), errors=report.errors[1:])) == [("/x2.md", ErrorKind.conflict, "left")]
    assert [(str(row.path), row.status) for row in report.rows] == [("/x2.md", "updated")]
    assert [(verb, len(call.get("entries", ()))) for verb, call in sent.calls] == [
        ("write", 3),
        ("restore", 0),
        ("write", 3),
        ("write", 1),
        ("write", 1),
        ("write", 1),
    ]
    assert [await body(fs, path) for path in ("/x1.md", "/x2.md", "/x3.md")] == ["mine\n", "theirs\n", "mine\n"]
    assert await turn_ids(session) == ["t1"]


async def test_an_undo_step_blocked_by_an_entry_left_before_it_is_named_left_too(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/z.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/z.md", content="mine\n"))
    await ok(session.move(src="/a.md", dest="/old.md"))
    await ok(session.write(path="/a.md", content="new\n"))
    sent = Sent(fs, monkeypatch)
    sent.before(3, theirs(sent, "/z.md", "/a.md"))
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    report = refused.value.result
    assert isinstance(report, Rows)
    assert (report.errors[0].path, report.errors[0].kind) == ("/z.md", ErrorKind.conflict)
    left = blocks(Rows(ops=("rewind",), errors=report.errors[1:]))
    assert sorted(left) == [("/a.md", ErrorKind.conflict, "left"), ("/a.md", ErrorKind.conflict, "left")]
    assert sorted((str(row.path), row.status) for row in report.rows) == [("/a.md", "deleted"), ("/a.md", "updated")]
    assert (await body(fs, "/a.md"), await live(fs, "/old.md")) == ("theirs\n", [False])


async def holding_name(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await ok(session.delete(path="/a.md"))
    await ok(session.write(path="/a.md", content="new\n"))


async def restored_with_to(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await ok(session.restore(path="/d", to="/e"))


async def moved_then_written(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await ok(session.move(src="/a.md", dest="/m.md"))
    await ok(session.write(path="/m.md", content="mine\n"))


@pytest.mark.parametrize(
    ("changes", "steps", "stands"),
    [
        (holding_name, 3, {"/a.md": "new\n"}),
        (restored_with_to, 2, {"/e/f.md": "/d/f.md\n", "/e/s/g.md": "/d/s/g.md\n", "/d/f.md": None}),
        (moved_then_written, 2, {"/m.md": "mine\n", "/a.md": None}),
    ],
    ids=["a made file under a holding name", "a directory restored with to", "a file moved and then written"],
)
async def test_an_undo_of_an_entry_the_walk_stepped_twice_returns_it(
    fs: AsyncVirtualFileSystem,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    changes: Callable[[AsyncVirtualFileSystem, AsyncSession], Awaitable[None]],
    steps: int,
    stands: dict[str, str | None],
) -> None:
    await tree(fs)
    assert (await fs.write(path="/z.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/z.md", content="mine\n"))
    await changes(fs, session)
    sent = Sent(fs, monkeypatch)
    sent.before(steps + 1, theirs(sent, "/z.md"))
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    report = refused.value.result
    assert isinstance(report, Rows) and report.rows == ()
    assert [(error.path, error.kind) for error in report.errors] == [("/z.md", ErrorKind.conflict)]
    assert len(sent.calls) == 2 * steps + 1
    assert {path: await body(fs, path) for path in stands} == stands


async def test_an_undone_walk_moves_no_stamp_and_the_next_edit_of_an_entry_it_changed_is_refused(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in ("/b.md", "/z.md"):
        assert (await fs.write(path=path, content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/z.md", content="mine\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    await ok(session.write(path="/b.md", content="mine\n"))
    sent = Sent(fs, monkeypatch)
    sent.before(3, theirs(sent, "/z.md"))
    with pytest.raises(WriteConflictError):
        await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/b.md") == "mine\n"
    refused = await session.edit(path="/b.md", old="mine", new="again")
    assert not refused.success and [error.kind for error in refused.errors] == [ErrorKind.changed]


async def test_a_second_call_after_an_undone_walk_blocks_as_changed_and_changes_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await raced(fs, session)
    sent = Sent(fs, monkeypatch)
    sent.before(3, theirs(sent, "/z.md"))
    with pytest.raises(WriteConflictError):
        await session.rewind(before_turn="t1", files=True)
    sent.calls.clear()
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/z.md", ErrorKind.conflict, "changed")]
    assert sent.calls == []
    assert await live(fs, "/b.md", "/new.md") == [False, True]


async def test_an_undone_walk_folds_so_that_a_later_rewind_plans_the_sessions_rows_again(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in ("/b.md", "/z.md"):
        assert (await fs.write(path=path, content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/b.md"))
    await ok(session.write(path="/z.md", content="mine\n"))
    await ok(session.write(path="/new.md", content="new\n"))
    sent = Sent(fs, monkeypatch)
    sent.before(3, theirs(sent, "/b.md"))
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert [(error.path, error.kind) for error in errors_of(refused.value)] == [("/b.md", ErrorKind.exists)]
    assert (await body(fs, "/z.md"), await body(fs, "/new.md")) == ("mine\n", "new\n")
    assert (await sent.real["move"](src="/b.md", dest="/c.md", authority=SYSTEM)).success

    sent.calls.clear()
    answer = await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["delete", "write", "restore"]
    assert shown(answer) == [("/new.md", "deleted"), ("/z.md", "updated"), ("/b.md", "created")]
    assert [await body(fs, path) for path in ("/z.md", "/b.md", "/new.md")] == ["first\n", "first\n", None]
    undone = [row.undoes for row in await record(fs, storage)]
    assert undone.count(None) == 3 and len(undone) == 10
    assert await turn_ids(session) == []


# ---------------------------------------------------------------------------
# A rewind stopped part way
# ---------------------------------------------------------------------------


async def test_a_rewind_stopped_by_a_cancel_inside_a_batch_is_finished_by_the_same_call(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await raced(fs, session)
    sent = Sent(fs, monkeypatch)
    sent.stop_at(2, asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/b.md", "/new.md") == [True, True]
    assert [verb for verb, _ in sent.calls] == ["restore"]
    assert await turn_ids(session) == ["t1"]

    sent.calls.clear()
    answer = await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["delete", "write"]
    assert shown(answer) == [("/b.md", "unchanged"), ("/new.md", "deleted"), ("/z.md", "updated")]
    assert (await body(fs, "/z.md"), await live(fs, "/b.md", "/new.md")) == ("first\n", [True, False])
    assert await turn_ids(session) == []


async def test_a_rewind_stopped_between_the_files_and_the_memory_is_finished_by_the_same_call_with_no_step(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t0")
    await ok(session.read(path="/a.md"))
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    await ok(session.write(path="/new.md", content="new\n"))

    def falls(*_args: Any, **_kwargs: Any) -> Any:
        raise StopError

    with monkeypatch.context() as patched:
        patched.setattr(rewind_module, "rewind_turns", falls)
        with pytest.raises(StopError):
            await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/a.md"), await live(fs, "/new.md")) == ("first\n", [False])
    assert await turn_ids(session) == ["t0", "t1"]

    sent = Sent(fs, monkeypatch)
    answer = await session.rewind(before_turn="t1", files=True)
    assert sent.calls == []
    assert shown(answer) == [("/a.md", "unchanged"), ("/new.md", "unchanged")]
    assert await turn_ids(session) == ["t0"]
    await session.start_turn("t2")
    await ok(session.edit(path="/a.md", old="first", new="again"))


# ---------------------------------------------------------------------------
# On every engine: batch sizes, the hold of a restored directory, and who waits
# ---------------------------------------------------------------------------


@asynccontextmanager
async def kernel_on(url_var: str | None) -> AsyncGenerator[tuple[AsyncVirtualFileSystem, AsyncSession]]:
    """A kernel on SQLite, or on the server *url_var* names, with ann's session ``thread-7``."""
    if url_var is None:
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
        try:
            yield fs, await fs.session("thread-7", principal="ann")
        finally:
            await fs.close()
        return
    async with server_storage(url_var) as storage:
        fs = AsyncVirtualFileSystem(storage=storage, log=False)
        try:
            assert (await fs.grant("/", "ann", "read_write", authority=SYSTEM)).success
            yield fs, await fs.session("thread-7", principal="ann")
        finally:
            await fs.close()


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_walk_sends_its_batches_at_the_declared_sizes(
    url_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with kernel_on(url_var) as (fs, session):
        moved = [f"/m{n:02}.md" for n in range(REWIND_MOVE_BATCH + 1)]
        made = [f"/n{n:03}.md" for n in range(REWIND_BATCH + 1)]
        entries = [Entry(path=Path(path), content="x\n") for path in moved]
        assert (await fs.write(entries=entries, authority=SYSTEM)).success
        await session.start_turn("t1")
        await ok(session.write(entries=[Entry(path=Path(path), content="x\n") for path in made]))
        await ok(session.move(moves=[(path, path + ".moved") for path in moved]))
        sent = Sent(fs, monkeypatch)
        await session.rewind(before_turn="t1", files=True)
        sizes = [(verb, len(call.get("moves") or call.get("paths") or ())) for verb, call in sent.calls]
        assert sizes == [("move", REWIND_MOVE_BATCH), ("move", 1), ("delete", REWIND_BATCH), ("delete", 1)]
        assert await live(fs, moved[0], moved[-1], made[0], made[-1]) == [True, True, False, False]


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_restored_directorys_delete_is_refused_when_another_caller_writes_beneath_it_after_the_read(
    url_var: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with kernel_on(url_var) as (fs, session):
        await tree(fs)
        await session.start_turn("t1")
        await ok(session.restore(path="/d"))
        paths = ["/d", "/d/f.md", "/d/s", "/d/s/g.md"]
        read = {path: (await fs.stat(path=path, authority=SYSTEM)).rows[0].vid for path in paths}
        sent = Sent(fs, monkeypatch)

        async def writes_beneath() -> None:
            wrote = await sent.real["write"](path="/d/s/t/new.md", content="theirs\n", parents=True, authority=SYSTEM)
            assert wrote.success

        sent.before(1, writes_beneath)
        with pytest.raises(WriteConflictError) as refused:
            await session.rewind(before_turn="t1", files=True)
        [(verb, call)] = sent.calls
        assert (verb, call["cascade"], call["if_vids"]) == ("delete", True, read)
        assert [(error.path, error.kind) for error in errors_of(refused.value)] == [("/d/s", ErrorKind.conflict)]
        assert await live(fs, *paths, "/d/s/t/new.md") == [True] * 5
        assert await turn_ids(session) == ["t1"]


@pytest.mark.parametrize("url_var", ENGINE_LEGS)
async def test_a_read_and_a_write_of_another_file_answer_while_a_batch_holds_the_mount_lock_row(url_var: str) -> None:
    async with kernel_on(url_var) as (fs, session):
        for path in ("/a.md", "/other.md"):
            assert (await fs.write(path=path, content="first\n", authority=SYSTEM)).success
        await session.start_turn("t1")
        await ok(session.delete(path="/a.md"))
        answered: list[str] = []

        async def others() -> None:
            read = await asyncio.wait_for(fs.read(path="/other.md", authority=SYSTEM), HANG_GUARD)
            answered.extend(["read"] if read.success else [])
            wrote = fs.write(path="/other.md", content="theirs\n", authority=SYSTEM)
            answered.extend(["write"] if (await asyncio.wait_for(wrote, HANG_GUARD)).success else [])

        async def held() -> None:
            seams.clear("mutate:before-commit")
            await asyncio.get_running_loop().create_task(others(), context=contextvars.Context())

        with seams.installed("mutate:before-commit", held):
            await session.rewind(before_turn="t1", files=True)
        assert answered == ["read", "write"]
        assert (await body(fs, "/a.md"), await body(fs, "/other.md")) == ("first\n", "theirs\n")


# ---------------------------------------------------------------------------
# Scale
# ---------------------------------------------------------------------------


@pytest.mark.slow
async def test_a_rewind_of_10000_written_files_sends_a_bounded_number_of_statements(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [f"/w/f{n:05}.md" for n in range(10_000)]
    first = [Entry(path=Path(path), content="first\n") for path in paths]
    assert (await fs.write(entries=first, parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(entries=[Entry(path=Path(path), content="second\n") for path in paths]))
    sent = Sent(fs, monkeypatch)
    statements: list[str] = []
    engine = storage._host.engine.sync_engine

    def listener(*args: Any) -> None:
        statements.append(args[2])

    event.listen(engine, "before_cursor_execute", listener)
    try:
        answer = await session.rewind(before_turn="t1", files=True)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert [(verb, len(call["entries"])) for verb, call in sent.calls] == [("write", REWIND_BATCH)] * 40
    assert answer.files is not None and len(answer.files.rows) == 10_000
    assert (await body(fs, paths[0]), await body(fs, paths[-1])) == ("first\n", "first\n")
    # About forty statements a batch, transaction control counted, and the plan's reads; none grows with a file.
    assert len(statements) < 45 * (10_000 // REWIND_BATCH)


# ---------------------------------------------------------------------------
# Corners of the plan
# ---------------------------------------------------------------------------


async def test_a_file_deleted_in_a_directory_then_moved_aside_for_another_is_restored_where_it_was(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    for path in ("/e/x.md", "/d/y.md"):
        assert (await fs.write(path=path, content=path + "\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/e/x.md"))
    await ok(session.move(src="/e", dest="/old"))
    await ok(session.move(src="/d", dest="/e"))
    await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/e/x.md"), await body(fs, "/d/y.md")) == ("/e/x.md\n", "/d/y.md\n")
    assert await live(fs, "/old", "/e/y.md") == [False, False]


async def test_an_entry_blocked_at_two_of_its_paths_is_named_once(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.move(src="/a.md", dest="/b.md"))
    await ok(session.move(src="/b.md", dest="/c.md"))
    for path in ("/a.md", "/b.md"):
        assert (await fs.write(path=path, content="theirs\n", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [("/c.md", ErrorKind.exists, "path_taken")]


async def test_a_made_file_in_a_directory_another_caller_deleted_needs_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/d/f.md", content="f\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/d/new.md", content="new\n"))
    assert (await fs.delete(path="/d", authority=SYSTEM)).success
    sent = Sent(fs, monkeypatch)
    answer = await session.rewind(before_turn="t1", files=True)
    assert sent.calls == [] and shown(answer) == [("/d/new.md", "unchanged")]
    assert await turn_ids(session) == []


async def test_a_directory_the_session_deleted_that_another_caller_brought_back_blocks_as_not_there(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.mkdir(path="/d", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/d"))
    assert (await fs.restore(path="/d", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [("/d", ErrorKind.not_found, "not_there")]


async def test_a_deleted_file_behind_another_callers_deleted_file_blocks_as_path_taken(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [("/a.md", ErrorKind.exists, "path_taken")]


async def test_a_holding_path_that_holds_a_file_blocks_the_made_entry_alone_as_path_taken(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await ok(session.write(path="/a.md.vfs-rewound-3", content="in the way\n"))
    await ok(session.write(path="/a.md", content="new\n"))
    assert [(row.id, row.what) for row in await record(fs, storage)] == [(1, "deleted"), (2, "made"), (3, "made")]
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [("/a.md", ErrorKind.exists, "path_taken")]


async def test_a_restore_with_to_whose_earlier_path_holds_the_sessions_own_new_file_blocks_as_path_taken(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="new\n"))
    await ok(session.restore(path="/a.md", to="/b.md"))
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [("/b.md", ErrorKind.exists, "path_taken")]


async def test_a_restored_directory_holding_a_blocked_file_the_session_moved_in_blocks_as_not_empty(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await tree(fs)
    assert (await fs.write(path="/x.md", content="x\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    await ok(session.move(src="/x.md", dest="/d/x.md"))
    assert (await fs.write(path="/d/x.md", content="theirs\n", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert sorted(blocks(answer.files)) == [
        ("/d", ErrorKind.not_empty, "not_empty"),
        ("/d/x.md", ErrorKind.conflict, "changed"),
    ]


async def test_a_file_going_back_beneath_a_blocked_file_of_the_session_blocks_as_no_parent(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/p/x.md", content="x\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/p/x.md"))
    await ok(session.delete(path="/p"))
    await ok(session.write(path="/p", content="mine\n"))
    assert (await fs.write(path="/p", content="theirs\n", authority=SYSTEM)).success
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert sorted(blocks(answer.files)) == [
        ("/p", ErrorKind.conflict, "changed"),
        ("/p/x.md", ErrorKind.not_found, "no_parent"),
    ]


async def test_a_type_and_a_body_of_bytes_are_put_back(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    typed = Entry(path=Path("/t.md"), content="first\n", mime_type="text/x-test")
    raw = Entry(path=Path("/r.bin"), data=b"\x00\x01first")
    assert (await fs.write(entries=[typed, raw], authority=SYSTEM)).success
    first = (await fs.stat(path="/r.bin", authority=SYSTEM)).rows[0]
    await session.start_turn("t1")
    await ok(session.write(path="/t.md", content="second\n"))
    await ok(session.write(path="/r.bin", content="second\n"))
    assert (await fs.stat(path="/t.md", authority=SYSTEM)).rows[0].mime_type is None
    await session.rewind(before_turn="t1", files=True)
    assert (await fs.stat(path="/t.md", authority=SYSTEM)).rows[0].mime_type == "text/x-test"
    after = (await fs.stat(path="/r.bin", authority=SYSTEM)).rows[0]
    assert (after.content_hash, after.mime_type, after.size_bytes) == (first.content_hash, first.mime_type, 7)
    assert await body(fs, "/t.md") == "first\n"


# ---------------------------------------------------------------------------
# Corners of the walk
# ---------------------------------------------------------------------------


async def test_a_made_directory_another_caller_moved_during_the_walk_stops_it_as_a_race(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.mkdir(path="/made"))
    await ok(session.write(path="/a.md", content="second\n"))
    sent = Sent(fs, monkeypatch)

    async def moves_it() -> None:
        assert (await sent.real["move"](src="/made", dest="/theirs", authority=SYSTEM)).success

    sent.before(1, moves_it)
    with pytest.raises(WriteConflictError, match="it changed after this rewind was planned") as refused:
        await session.rewind(before_turn="t1", files=True)
    assert [(error.path, error.kind) for error in errors_of(refused.value)] == [("/made", ErrorKind.conflict)]
    assert [verb for verb, _ in sent.calls] == ["write", "write"]
    assert (await body(fs, "/a.md"), await live(fs, "/theirs")) == ("second\n", [True])


async def test_a_file_written_into_a_restored_directory_during_the_walk_stops_it_as_a_race(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    await ok(session.write(path="/a.md", content="second\n"))
    sent = Sent(fs, monkeypatch)
    sent.before(1, theirs(sent, "/d/new.md"))
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert [(error.path, error.kind) for error in errors_of(refused.value)] == [("/d", ErrorKind.conflict)]
    assert [verb for verb, _ in sent.calls] == ["write", "write"]
    assert (await body(fs, "/a.md"), await body(fs, "/d/new.md")) == ("second\n", "theirs\n")


@pytest.mark.parametrize("answers", ["an error", "no row"])
async def test_a_body_that_cannot_be_read_stops_the_rewind_before_any_policy_is_asked_and_before_any_step(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, answers: str
) -> None:
    asked: list[WriteStep] = []

    @policy
    async def watch(step: WriteStep) -> Decision:
        asked.append(step)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[watch])
    try:
        assert (await fs.write(path="/a.md", content="first\n", authority=SYSTEM)).success
        session = await fs.session("thread-7", principal="ann")
        await session.start_turn("t1")
        await ok(session.write(path="/a.md", content="second\n"))
        asked.clear()
        away = classified(ErrorKind.unavailable, detail="the mount is away")

        async def unread(**_call: Any) -> Rows[Any]:
            return Rows(ops=("read",), errors=[away] if answers == "an error" else [])

        monkeypatch.setattr(storage, "read_versions", unread)
        sent = Sent(fs, monkeypatch)
        with pytest.raises(VFSError) as refused:
            await session.rewind(before_turn="t1", files=True)
        kind = ErrorKind.unavailable if answers == "an error" else ErrorKind.not_found
        assert [error.kind for error in errors_of(refused.value)] == [kind]
        assert asked == [] and sent.calls == []
        assert await body(fs, "/a.md") == "second\n" and await turn_ids(session) == ["t1"]
    finally:
        await fs.close()


async def test_a_write_policy_is_shown_the_body_put_back_into_a_file_the_removed_turns_deleted(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[list[str | None]] = []

    @policy
    async def no_secrets(step: WriteStep) -> Decision:
        bodies = [entry.content for entry in step.entries or ()]
        asked.append(bodies)
        return Decision.deny("a secret") if any(each and "SECRET" in each for each in bodies) else Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[no_secrets])
    try:
        assert (await fs.write(path="/a.md", content="SECRET first\n", authority=SYSTEM)).success
        session = await fs.session("thread-7", principal="ann")
        await session.start_turn("t1")
        await ok(session.write(path="/a.md", content="clean\n"))
        await ok(session.delete(path="/a.md"))
        # A later entry at the path, deleted after it, is the one the trash address shows.
        await ok(session.write(path="/a.md", content="later\n"))
        await ok(session.delete(path="/a.md"))
        asked.clear()
        sent = Sent(fs, monkeypatch)
        with pytest.raises(WriteConflictError) as refused:
            await session.rewind(before_turn="t1", files=True)
        assert [error.kind for error in errors_of(refused.value)] == [ErrorKind.policy_denied]
        assert asked == [["SECRET first\n"]]
        assert sent.calls == [] and await live(fs, "/a.md") == [False]
    finally:
        await fs.close()


@pytest.mark.parametrize("member", ["session_changes", "find_entries", "find_entries of paths", "entries_beneath"])
async def test_a_mount_that_cannot_be_read_raises_its_fact_from_the_plan(
    fs: AsyncVirtualFileSystem,
    session: AsyncSession,
    storage: InMemoryStorage,
    monkeypatch: pytest.MonkeyPatch,
    member: str,
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    await ok(session.move(src="/a.md", dest="/b.md"))
    away = classified(ErrorKind.unavailable, detail="the mount is away")
    name = member.split()[0]
    real = getattr(storage, name)

    async def unread(**call: Any) -> Any:
        return away if not member.endswith("paths") or call["paths"] else await real(**call)

    monkeypatch.setattr(storage, name, unread)
    with pytest.raises(VFSError, match="the mount is away") as refused:
        await session.rewind(before_turn="t1", files=True)
    assert refused.value.result is not None and refused.value.result.ops == ("rewind",)
    assert await live(fs, "/d", "/b.md") == [True, True]


async def test_a_store_that_is_away_raises_its_fact_before_the_plan_and_at_the_memory(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="second\n"))
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    with monkeypatch.context() as patched:
        patched.setattr(fs._kernel_store, "query", refuse)
        with pytest.raises(VFSError, match="the store is away"):
            await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "second\n"
    with monkeypatch.context() as patched:
        patched.setattr(fs._kernel_store, "commit", refuse)
        with pytest.raises(VFSError, match="the store is away"):
            await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "first\n"
    assert await turn_ids(session) == ["t1"]
    await session.rewind(before_turn="t1", files=True)
    assert await turn_ids(session) == []


async def test_a_rewind_with_files_of_a_session_that_is_not_stored_is_not_found(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    assert await fs.remove_session(session.owner_id, "thread-7", authority=SYSTEM) is True
    with pytest.raises(NotFoundError):
        await session.rewind(before_turn="t1", files=True)


# ---------------------------------------------------------------------------
# One caller alone is never blocked by its own changes
# ---------------------------------------------------------------------------


async def standing(fs: AsyncVirtualFileSystem) -> dict[str, str | None]:
    """Every live entry of the mount outside the kernel's own folders: a file's text, ``None`` for a directory."""
    listed = await fs.tree(path="/", authority=SYSTEM, limit=1000)
    assert listed.success, listed.errors
    kept = [row for row in listed.rows if not str(row.path).startswith(("/.vfs", "/tmp")) and str(row.path) != "/"]
    return {str(row.path): await body(fs, str(row.path)) if row.kind == "file" else None for row in kept}


async def a_tree(fs: AsyncVirtualFileSystem) -> None:
    """Live files two levels down, a file at the root, and a directory beside them, written by another caller."""
    for path in ("/d/s/c.md", "/d/f.md", "/x.md", "/o/p/q.md"):
        assert (await fs.write(path=path, content=path + "\n", parents=True, authority=SYSTEM)).success


async def deletes_a_file_then_its_directory(session: AsyncSession) -> None:
    await ok(session.delete(path="/d/s/c.md"))
    await ok(session.delete(path="/d"))


async def moves_a_file_out_then_deletes_its_directory(session: AsyncSession) -> None:
    await ok(session.move(src="/d/s/c.md", dest="/c.md"))
    await ok(session.delete(path="/d"))


async def replaces_a_file_then_deletes_its_directory(session: AsyncSession) -> None:
    await ok(session.delete(path="/d/f.md"))
    await ok(session.write(path="/d/f.md", content="new\n"))
    await ok(session.delete(path="/d"))


async def moves_a_file_over_another_then_deletes_the_directory(session: AsyncSession) -> None:
    await ok(session.read(path="/d/f.md"))
    await ok(session.move(src="/x.md", dest="/d/f.md", replace=True))
    await ok(session.delete(path="/d"))


async def deletes_a_file_twice_at_one_path(session: AsyncSession) -> None:
    await ok(session.delete(path="/x.md"))
    await ok(session.write(path="/x.md", content="second\n"))
    await ok(session.delete(path="/x.md"))
    await ok(session.write(path="/x.md", content="third\n"))


@pytest.mark.parametrize(
    "turn",
    [
        deletes_a_file_then_its_directory,
        moves_a_file_out_then_deletes_its_directory,
        replaces_a_file_then_deletes_its_directory,
        moves_a_file_over_another_then_deletes_the_directory,
        deletes_a_file_twice_at_one_path,
    ],
)
async def test_a_turn_of_one_caller_alone_is_put_back_whole(
    fs: AsyncVirtualFileSystem, session: AsyncSession, turn: Callable[[AsyncSession], Awaitable[None]]
) -> None:
    await a_tree(fs)
    before = await standing(fs)
    await session.start_turn("t1")
    await turn(session)
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and not preview.files.errors
    await session.rewind(before_turn="t1", files=True)
    assert await standing(fs) == before
    assert await turn_ids(session) == []


async def test_a_directory_moved_into_a_restored_one_is_moved_out_with_all_it_holds_before_the_sweep(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await a_tree(fs)
    await tree(fs)
    before = await standing(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    await ok(session.move(src="/o", dest="/d/o"))
    await session.rewind(before_turn="t1", files=True)
    assert await standing(fs) == before and await trashed(fs, "/d") == [True]


async def test_a_second_rewind_restores_a_file_an_earlier_rewinds_delete_lies_in_front_of(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = await standing(fs)
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    for turn in ("t2", "t3"):
        await session.start_turn(turn)
        await ok(session.write(path="/a.md", content=turn + "\n"))
        await session.rewind(before_turn=turn, files=True)
    assert await live(fs, "/a.md") == [False]
    sent = Sent(fs, monkeypatch)
    answer = await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["restore", "move", "delete", "restore", "move", "delete", "restore"]
    assert shown(answer)[-1] == ("/a.md", "created")
    assert await standing(fs) == before and await turn_ids(session) == []
    # The record closes every row, so a rewind of nothing more finds nothing to do.
    await session.start_turn("t9")
    assert shown(await session.rewind(before_turn="t9", files=True)) == []


async def test_a_deleted_row_of_another_caller_in_front_of_a_file_blocks_its_restore_before_any_step(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/a.md"))
    rows = len(await record(fs, storage))
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None
    assert blocks(preview.files) == [("/a.md", ErrorKind.exists, "path_taken")]
    sent = Sent(fs, monkeypatch)
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/a.md", ErrorKind.exists, "path_taken")]
    assert sent.calls == [] and len(await record(fs, storage)) == rows


# ---------------------------------------------------------------------------
# An earlier try that stopped part way
# ---------------------------------------------------------------------------


async def test_a_block_after_an_earlier_try_stopped_part_way_names_each_entry_that_try_put_back_as_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/b.md"))
    sent = Sent(fs, monkeypatch)
    sent.stop_at(2, asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["restore"] and await live(fs, "/b.md") == [True]
    assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success
    expected = [("/a.md", ErrorKind.conflict, "changed"), ("/b.md", ErrorKind.conflict, "left")]
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and blocks(preview.files) == expected and preview.files.rows == ()
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == expected
    assert await live(fs, "/b.md") == [True] and await turn_ids(session) == ["t1"]


async def test_an_earlier_try_that_stopped_part_way_and_no_block_is_finished_and_names_nothing_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/b.md"))
    sent = Sent(fs, monkeypatch)
    sent.stop_at(2, asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await session.rewind(before_turn="t1", files=True)
    answer = await session.rewind(before_turn="t1", files=True)
    assert answer.files is not None and not answer.files.errors
    assert (await body(fs, "/a.md"), await body(fs, "/b.md")) == ("first\n", "first\n")


async def test_an_entry_a_stopped_walk_returned_is_not_named_left_by_the_next_block(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/b.md"))
    sent = Sent(fs, monkeypatch)

    async def theirs() -> None:
        assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success

    sent.before(2, theirs)
    with pytest.raises(WriteConflictError):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/b.md") == [False]
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/a.md", ErrorKind.conflict, "changed")]


@pytest.mark.parametrize("stopped_at", [2, 3])
async def test_a_lift_an_earlier_try_left_half_done_is_finished_by_the_next_rewind(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch, stopped_at: int
) -> None:
    before = await standing(fs)
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await session.start_turn("t2")
    await ok(session.write(path="/a.md", content="t2\n"))
    await session.rewind(before_turn="t2", files=True)
    sent = Sent(fs, monkeypatch)
    sent.stop_at(stopped_at, asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/a.md") == [stopped_at == 2]
    sent.calls.clear()
    await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == (
        ["move", "delete", "restore"] if stopped_at == 2 else ["delete", "restore"]
    )
    assert await standing(fs) == before and await turn_ids(session) == []


async def test_a_walk_undone_cleanly_names_no_entry_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.restore(path="/d"))
    await ok(session.write(path="/d/s/new.md", content="made by the session\n"))
    before = await standing(fs)
    sent = Sent(fs, monkeypatch)

    async def theirs() -> None:
        assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success

    sent.before(3, theirs)
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert [(error.path, error.kind) for error in errors_of(refused.value)] == [("/a.md", ErrorKind.conflict)]
    assert await standing(fs) == {**before, "/a.md": "theirs\n"}


# ---------------------------------------------------------------------------
# Guards of the walk, the plan and the undo, each held by one test
# ---------------------------------------------------------------------------


async def writes_a_member(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.write(path="/d/s/g.md", content="theirs\n", authority=SYSTEM)).success


async def takes_a_member(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.move(src="/d/s/g.md", dest="/kept.md", authority=SYSTEM)).success


@pytest.mark.parametrize("strike", [writes_a_member, takes_a_member])
async def test_a_member_another_caller_changed_after_the_plan_and_before_the_walks_listing_stops_the_sweep(
    fs: AsyncVirtualFileSystem,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    strike: Callable[[AsyncVirtualFileSystem], Coroutine[Any, Any, None]],
) -> None:
    await tree(fs)
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    real, reads = rewind_module._beneath, [0]

    async def beneath(storage: Any, entry_id: str) -> Any:
        reads[0] += 1
        # The first read is the plan's and the second the walk's, just before its sweep.
        if reads[0] == 2:
            await asyncio.get_running_loop().create_task(strike(fs), context=contextvars.Context())
        return await real(storage, entry_id)

    monkeypatch.setattr(rewind_module, "_beneath", beneath)
    sent = Sent(fs, monkeypatch)
    with pytest.raises(WriteConflictError):
        await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls if verb == "delete"] == []
    assert await live(fs, "/d") == [True] and await turn_ids(session) == ["t1"]
    theirs = "theirs\n" if strike is writes_a_member else "/d/s/g.md\n"
    assert theirs in (await body(fs, "/d/s/g.md"), await body(fs, "/kept.md"))


async def test_a_file_another_caller_changed_between_two_steps_of_it_stops_the_walk(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await ok(session.restore(path="/a.md"))
    sent = Sent(fs, monkeypatch)
    real, reads = rewind_module._found, [0]

    async def theirs() -> None:
        assert (await sent.real["restore"](path="/a.md", authority=SYSTEM)).success
        assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success
        assert (await sent.real["delete"](path="/a.md", authority=SYSTEM)).success

    async def found(*args: Any) -> Any:
        reads[0] += 1
        # The first read is the plan's; the second is the walk's, of the file its own delete left with no vid.
        if reads[0] == 2:
            await asyncio.get_running_loop().create_task(theirs(), context=contextvars.Context())
        return await real(*args)

    monkeypatch.setattr(rewind_module, "_found", found)
    with pytest.raises(WriteConflictError):
        await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["delete"]
    assert await live(fs, "/a.md") == [False] and await turn_ids(session) == ["t1"]


async def test_an_entry_whose_row_the_undo_cannot_find_is_named_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/b.md"))
    sent = Sent(fs, monkeypatch)

    async def theirs() -> None:
        assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success

    sent.before(2, theirs)
    monkeypatch.setattr(rewind_module, "_own_rows", lambda _rows, _walk: [])
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    errors = errors_of(refused.value)
    assert [(error.path, error.kind) for error in errors] == [
        ("/a.md", ErrorKind.conflict),
        ("/b.md", ErrorKind.conflict),
    ]
    assert errors[1].data is not None and errors[1].data["vfs.rewind"]["reason"] == "left"
    assert await live(fs, "/b.md") == [True]


async def test_the_mounts_gate_refuses_a_rewind_before_any_step_and_a_preview_shows_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    shut = classified(ErrorKind.permission_denied, Path("/a.md"), detail="the mount takes no write")
    monkeypatch.setattr(fs, "_gate_entry", lambda *_args, **_kwargs: shut)
    sent = Sent(fs, monkeypatch)
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and list(preview.files.errors) == [shut] and preview.files.rows == ()
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert errors_of(refused.value) == [shut]
    assert sent.calls == [] and await turn_ids(session) == ["t1"]


async def test_a_move_into_a_directory_an_earlier_move_of_the_batch_brings_back_is_a_call_of_its_own(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await a_tree(fs)
    before = await standing(fs)
    await session.start_turn("t1")
    await ok(session.move(src="/d/s", dest="/s2"))
    await ok(session.move(src="/d", dest="/e"))
    sent = Sent(fs, monkeypatch)
    await session.rewind(before_turn="t1", files=True)
    assert [(verb, len(call["moves"])) for verb, call in sent.calls] == [("move", 1), ("move", 1)]
    assert await standing(fs) == before


async def test_a_plan_entry_left_beneath_a_restored_directory_blocks_its_sweep_and_is_not_blocked_itself(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await tree(fs)
    assert (await fs.write(path="/x.md", content="x\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.restore(path="/d"))
    await ok(session.move(src="/x.md", dest="/d/x.md"))
    await ok(session.write(path="/x.md", content="mine\n"))
    assert (await fs.write(path="/x.md", content="theirs\n", authority=SYSTEM)).success
    sent = Sent(fs, monkeypatch)
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    # The moved file is behind the changed one at its old path, and so stays beneath the directory.
    assert sorted(blocks(refused.value.result)) == [
        ("/d", ErrorKind.not_empty, "not_empty"),
        ("/x.md", ErrorKind.conflict, "changed"),
    ]
    assert sent.calls == []


async def test_an_entry_behind_a_blocked_one_is_set_aside_with_its_older_changes_and_named_by_no_block(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/x.md", content="x\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/x.md", content="mine\n"))
    await ok(session.move(src="/x.md", dest="/y.md"))
    await ok(session.write(path="/x.md", content="new\n"))
    assert (await fs.write(path="/x.md", content="theirs\n", authority=SYSTEM)).success
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None
    assert blocks(preview.files) == [("/x.md", ErrorKind.conflict, "changed")]


async def test_the_bodies_of_one_batch_are_read_and_sent_in_groups_within_the_walks_bytes(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = ["/w/1.md", "/w/2.md", "/w/3.md"]
    first = [Entry(path=Path(path), content="12345678") for path in paths]
    assert (await fs.write(entries=first, parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(entries=[Entry(path=Path(path), content="second\n") for path in paths]))
    monkeypatch.setattr(rewind_module, "REWIND_BODY_BYTES", 10)
    sent = Sent(fs, monkeypatch)
    await session.rewind(before_turn="t1", files=True)
    assert [(verb, len(call["entries"])) for verb, call in sent.calls] == [("write", 1)] * 3
    assert [await body(fs, path) for path in paths] == ["12345678"] * 3


async def test_the_waiting_stamps_are_written_before_the_memory_is_rewound(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    store, order = fs._kernel_store, []
    drain, commit = store.drain, store.commit

    async def drained(scope: Any) -> Any:
        order.append(("drain", scope))
        return await drain(scope)

    async def committed(*args: Any, **kwargs: Any) -> Any:
        order.append(("commit", None))
        return await commit(*args, **kwargs)

    sent = Sent(fs, monkeypatch)

    async def watch() -> None:
        monkeypatch.setattr(store, "drain", drained)
        monkeypatch.setattr(store, "commit", committed)

    sent.before(1, watch)
    await session.rewind(before_turn="t1", files=True)
    # The walk is done by then; what is left is the drain of the session's scope, then the memory's commit.
    assert order[-2:] == [("drain", session._ref.scope), ("commit", None)]


def change(row_id: int, turn: int, what: Any, path: str, entry_id: str, *, kind: str = "file") -> SessionChange:
    """One row of the record, with no version and nothing before."""
    blank: tuple[None, ...] = (None,) * 11
    return SessionChange(row_id, turn, None, what, kind, entry_id, path, *blank)


def test_an_entry_is_a_member_of_a_restored_directory_only_by_a_row_of_the_restores_own_turn() -> None:
    root = change(1, 1, "restored", "/d", "d", kind="directory")
    groups = {
        "d": [root],
        "same": [change(2, 1, "restored_with", "/d/f.md", "same")],
        "later": [change(3, 2, "restored_with", "/d/g.md", "later")],
        "elsewhere": [change(4, 1, "restored_with", "/e/h.md", "elsewhere")],
    }
    assert rewind_module._members(groups) == {1: {"same"}}


def test_the_undo_takes_as_its_own_only_rows_written_after_the_plan_read_the_record() -> None:
    older = change(4, 1, "written", "/a.md", "a")._replace(version_after=3)
    newer = change(6, 1, "written", "/a.md", "a")._replace(version_after=3, undoes=4)
    other = change(7, 2, "written", "/a.md", "a")._replace(version_after=3)
    walk: Any = SimpleNamespace(plan=SimpleNamespace(high=5), label=SimpleNamespace(turn_number=1), wrote={("a", 3)})
    assert rewind_module._own_rows([older, newer, other], walk) == [newer._replace(undoes=None)]


# ---------------------------------------------------------------------------
# What stands in the way of lifting a file an earlier rewind deleted
# ---------------------------------------------------------------------------


async def rewound_in_front(session: AsyncSession, path: str, *, file: bool = True) -> None:
    """Delete *path* in ``t1``, make it anew in ``t2``, and rewind ``t2``: the new entry lies deleted in front."""
    await session.start_turn("t1")
    await ok(session.delete(path=path))
    await session.start_turn("t2")
    await ok(session.write(path=path, content="t2\n") if file else session.mkdir(path=path))
    await session.rewind(before_turn="t2", files=True)


async def blocked(session: AsyncSession) -> list[tuple[str | None, ErrorKind, str]]:
    """The blocks a preview of the rewind of ``t1`` with files reports."""
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None
    return blocks(preview.files)


async def test_a_file_in_front_that_another_caller_brought_back_and_deleted_again_blocks_the_restore(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rewound_in_front(session, "/a.md")
    assert (await fs.restore(path="/a.md", authority=SYSTEM)).success
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    assert await blocked(session) == [("/a.md", ErrorKind.exists, "path_taken")]


async def test_a_directory_in_front_that_another_caller_deleted_with_the_one_above_it_blocks_the_restore(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await a_tree(fs)
    await rewound_in_front(session, "/d/s", file=False)
    assert (await fs.restore(path="/d/s", authority=SYSTEM)).success
    assert (await fs.delete(path="/d", authority=SYSTEM)).success
    assert await blocked(session) == [("/d/s", ErrorKind.exists, "path_taken")]


async def test_a_deleted_row_of_another_caller_in_front_of_the_file_in_front_blocks_the_restore(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rewound_in_front(session, "/a.md")
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    assert (await fs.delete(path="/a.md", authority=SYSTEM)).success
    assert await blocked(session) == [("/a.md", ErrorKind.exists, "path_taken")]


async def test_a_live_file_the_session_wrote_at_the_path_blocks_the_lifting_of_the_file_in_front(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rewound_in_front(session, "/a.md")
    assert (await fs.write(path="/a.md", content="theirs\n", authority=SYSTEM)).success
    await session.start_turn("t3")
    await ok(session.read(path="/a.md"))
    await ok(session.write(path="/a.md", content="mine\n"))
    assert await blocked(session) == [("/a.md", ErrorKind.exists, "path_taken")] * 2
    assert await body(fs, "/a.md") == "mine\n"


async def half_lifted(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch, path: str, *, file: bool
) -> Sent:
    """Leave the lift of the entry in front of *path* half done: brought back, and the rewind of ``t1`` cancelled."""
    await rewound_in_front(session, path, file=file)
    sent = Sent(fs, monkeypatch)
    sent.stop_at(2, asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, path) == [True]
    return sent


async def test_a_file_another_caller_changed_while_its_lift_was_half_done_blocks_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = await half_lifted(fs, session, monkeypatch, "/a.md", file=True)
    assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success
    assert await blocked(session) == [("/a.md", ErrorKind.conflict, "changed")]
    with pytest.raises(WriteConflictError):
        await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "theirs\n" and await turn_ids(session) == ["t1"]


async def test_a_directory_another_caller_filled_while_its_lift_was_half_done_blocks_as_not_empty(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await a_tree(fs)
    sent = await half_lifted(fs, session, monkeypatch, "/o", file=False)
    assert (await sent.real["write"](path="/o/theirs.md", content="theirs\n", authority=SYSTEM)).success
    assert await blocked(session) == [("/o", ErrorKind.not_empty, "not_empty")]


async def test_a_directory_another_caller_moved_while_its_lift_was_half_done_blocks_as_not_there(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await a_tree(fs)
    sent = await half_lifted(fs, session, monkeypatch, "/o", file=False)
    assert (await sent.real["move"](src="/o", dest="/theirs", authority=SYSTEM)).success
    assert await blocked(session) == [("/theirs", ErrorKind.not_found, "not_there")]


async def test_a_file_the_session_wrote_at_the_holding_name_blocks_the_rest_of_a_half_done_lift(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await half_lifted(fs, session, monkeypatch, "/a.md", file=True)
    made = next(row for row in await record(fs, storage) if row.what == "made")
    await session.start_turn("t3")
    await ok(session.write(path=f"/a.md.vfs-rewound-{made.id}", content="mine\n"))
    assert await blocked(session) == [("/a.md", ErrorKind.exists, "path_taken")]


@pytest.mark.parametrize("file", [True, False], ids=["a file", "a directory"])
async def test_an_entry_another_caller_brought_back_after_an_earlier_try_deleted_it_is_left_as_it_stands(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch, file: bool
) -> None:
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.write(path="/n", content="made\n") if file else session.mkdir(path="/n"))
    sent = Sent(fs, monkeypatch)
    sent.stop_at(2, asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/n") == [False]
    assert (await sent.real["restore"](path="/n", authority=SYSTEM)).success
    sent.calls.clear()
    await session.rewind(before_turn="t1", files=True)
    assert [verb for verb, _ in sent.calls] == ["write"]
    assert await live(fs, "/n") == [True] and await body(fs, "/a.md") == "first\n"


async def test_a_stranger_where_a_made_directory_stood_blocks_that_directory_and_not_the_one_moved_back_after(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await a_tree(fs)
    await session.start_turn("t1")
    await ok(session.move(src="/o", dest="/old"))
    await ok(session.mkdir(path="/o"))
    await ok(session.move(src="/o", dest="/e"))
    assert await blocked(session) == []
    assert (await fs.write(path="/o", content="theirs\n", authority=SYSTEM)).success
    assert await blocked(session) == [("/e", ErrorKind.exists, "path_taken")]


async def test_a_body_that_cannot_be_read_as_the_walk_reaches_it_stops_the_walk_and_what_it_sent_is_undone(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/b.md", content="first\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/b.md"))
    away = classified(ErrorKind.unavailable, detail="the mount is away")

    async def unread(**_call: Any) -> Rows[Any]:
        return Rows(ops=("read",), errors=[away])

    monkeypatch.setattr(storage, "read_versions", unread)
    sent = Sent(fs, monkeypatch)
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert [error.kind for error in errors_of(refused.value)] == [ErrorKind.unavailable]
    assert [verb for verb, _ in sent.calls] == ["restore", "delete"]
    assert await live(fs, "/b.md") == [False] and await body(fs, "/a.md") == "mine\n"
    assert await turn_ids(session) == ["t1"]


async def test_a_restored_directory_the_walk_brought_back_is_swept_again_with_its_members_when_the_walk_is_undone(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await a_tree(fs)
    await session.start_turn("t1")
    await ok(session.write(path="/a.md", content="mine\n"))
    await ok(session.delete(path="/d"))
    before = await standing(fs)
    sent = Sent(fs, monkeypatch)

    async def theirs() -> None:
        assert (await sent.real["write"](path="/a.md", content="theirs\n", authority=SYSTEM)).success

    sent.before(2, theirs)
    with pytest.raises(WriteConflictError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert [(error.path, error.kind) for error in errors_of(refused.value)] == [("/a.md", ErrorKind.conflict)]
    assert [(verb, call.get("cascade")) for verb, call in sent.calls] == [
        ("restore", None),
        ("write", None),
        ("delete", True),
    ]
    assert await standing(fs) == {**before, "/a.md": "theirs\n"}


async def test_a_policys_own_write_during_a_sessions_change_is_not_the_sessions_and_a_rewind_leaves_it(
    storage: InMemoryStorage,
) -> None:
    held: dict[str, AsyncVirtualFileSystem] = {}

    @policy
    async def ledger(step: WriteStep) -> Decision:
        if not step.authority.is_system:
            line = await held["fs"].write(path="/audit/ledger.md", content="seen\n", parents=True, authority=SYSTEM)
            assert line.success, line.errors
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=storage, log=False, policies=[ledger])
    held["fs"] = fs
    try:
        session = await fs.session("thread-7", principal="ann")
        await session.start_turn("t1")
        await ok(session.write(path="/a.md", content="mine\n"))
        # The record holds the session's own change alone, so the rewind names and touches nothing else.
        assert [(row.what, row.path) for row in await record(fs, storage)] == [("made", "/a.md")]
        answer = await session.rewind(before_turn="t1", files=True)
        assert shown(answer) == [("/a.md", "deleted")]
        assert await body(fs, "/audit/ledger.md") == "seen\n"
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# A member restored alone, a path a rewind left a file in front of, and two rewinds at once
# ---------------------------------------------------------------------------


async def test_a_file_restored_alone_out_of_a_directory_deleted_in_the_removed_turns_comes_back_with_the_directory(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: InMemoryStorage
) -> None:
    for name in ("c", "e"):
        assert (await fs.write(path=f"/d/{name}.md", content=f"{name}\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/d"))
    await ok(session.mkdir(path="/d"))
    await ok(session.restore(path="/d/c.md"))
    rows = await record(fs, storage)
    assert [(row.what, row.path) for row in rows] == [("deleted", "/d"), ("made", "/d"), ("restored", "/d/c.md")]
    # The restored row names the set its file left: the old directory's.
    assert [row.target_id for row in rows] == [None, None, rows[0].entry_id]
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and not preview.files.errors

    answer = await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/c.md", "/d/e.md") == [True, True, True]
    assert (await body(fs, "/d/c.md"), await body(fs, "/d/e.md")) == ("c\n", "e\n")
    # The old directory is brought back, and then the file, which rejoins it.
    after = (await record(fs, storage))[3:]
    walked = [(row.what, row.entry_id, row.path) for row in after if row.what == "restored"]
    assert walked == [("restored", rows[0].entry_id, "/d"), ("restored", rows[2].entry_id, "/d/c.md")]
    assert sorted(shown(answer)) == sorted(shown(preview))
    assert await turn_ids(session) == []


async def test_a_directory_restored_alone_out_of_a_deleted_directory_comes_back_with_it_and_with_what_it_held(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    for path in ("/d/s/g.md", "/d/e.md"):
        assert (await fs.write(path=path, content="x\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/d"))
    await ok(session.mkdir(path="/d"))
    await ok(session.restore(path="/d/s"))
    await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/s", "/d/s/g.md", "/d/e.md") == [True, True, True, True]


async def test_a_file_restored_alone_whose_own_delete_stood_before_the_cut_goes_back_to_the_trash(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    for name in ("c", "e"):
        assert (await fs.write(path=f"/d/{name}.md", content=f"{name}\n", parents=True, authority=SYSTEM)).success
    assert (await fs.delete(path="/d/c.md", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/d"))
    await ok(session.mkdir(path="/d"))
    await ok(session.restore(path="/d/c.md"))
    await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/c.md", "/d/e.md") == [True, False, True]
    assert await trashed(fs, "/d/c.md") == [True]


async def test_a_made_file_restored_alone_out_of_a_made_directory_the_session_deleted_ends_in_the_trash(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.mkdir(path="/m"))
    await ok(session.write(path="/m/x.md", content="x\n"))
    await ok(session.delete(path="/m"))
    await ok(session.mkdir(path="/m"))
    await ok(session.restore(path="/m/x.md"))
    await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/m", "/m/x.md", "/a.md") == [False, False, True]
    assert await turn_ids(session) == []


async def test_a_file_an_earlier_rewind_deleted_and_the_session_brought_back_is_set_aside_for_the_file_before_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("t1")
    await ok(session.delete(path="/a.md"))
    await session.start_turn("t2")
    await ok(session.write(path="/a.md", content="second\n"))
    await session.rewind(before_turn="t2", files=True)
    await session.start_turn("t3")
    await ok(session.restore(path="/a.md"))
    assert await body(fs, "/a.md") == "second\n"
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and not preview.files.errors

    await session.rewind(before_turn="t1", files=True)
    assert await body(fs, "/a.md") == "first\n"
    assert await turn_ids(session) == []


async def test_a_written_file_another_caller_deleted_with_its_directory_blocks_as_not_there(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/d/f.md", content="f\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/d/f.md", content="mine\n"))
    assert (await fs.delete(path="/d", authority=SYSTEM)).success
    with pytest.raises(NotFoundError) as refused:
        await session.rewind(before_turn="t1", files=True)
    assert blocks(refused.value.result) == [("/d/f.md", ErrorKind.not_found, "not_there")]


async def test_a_walk_stopped_after_another_rewind_removed_its_turn_undoes_nothing_and_is_not_found(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/old.md", content="old\n", authority=SYSTEM)).success
    await session.start_turn("t0")
    await session.start_turn("t1")
    await ok(session.write(path="/n.md", content="made\n"))
    await ok(session.delete(path="/old.md"))
    again = await fs.session("thread-7", principal="ann")
    sent = Sent(fs, monkeypatch)
    # The second rewind runs whole once the first has put /old.md back and before it deletes /n.md.
    sent.before(2, lambda: again.rewind(before_turn="t1", files=True))

    with pytest.raises(NotFoundError, match="no turn of that id"):
        await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/old.md", "/n.md", "/a.md") == [True, False, True]
    assert await body(fs, "/old.md") == "old\n"
    assert await turn_ids(session) == ["t0"]
    # The first walk's restore, the second's delete, the first's refused delete: no undo was sent.
    assert [verb for verb, _call in sent.calls] == ["restore", "delete", "delete"]


async def test_a_file_restored_to_another_path_out_of_a_deleted_directory_is_moved_back_in_once_the_directory_is(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    for name in ("c", "e"):
        assert (await fs.write(path=f"/d/{name}.md", content=f"{name}\n", parents=True, authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path="/d"))
    await ok(session.restore(path="/d/c.md", to="/c.md"))
    await session.rewind(before_turn="t1", files=True)
    assert await live(fs, "/d", "/d/c.md", "/d/e.md", "/c.md") == [True, True, True, False]
    assert await body(fs, "/d/c.md") == "c\n"


async def test_a_file_the_session_brought_back_whose_holding_name_would_be_too_long_blocks_as_name_too_long(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    long = "/" + "n" * 250 + ".md"
    assert (await fs.write(path=long, content="old\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path=long))
    await session.start_turn("t2")
    await ok(session.write(path=long, content="new\n"))
    await ok(session.delete(path=long))
    await ok(session.restore(path=long))
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert blocks(answer.files) == [(long, ErrorKind.invalid, "name_too_long")]
    assert await body(fs, long) == "new\n"


async def test_a_file_restored_in_front_of_an_older_delete_whose_holding_name_would_be_too_long_blocks(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    long = "/" + "n" * 250 + ".md"
    assert (await fs.write(path=long, content="x\n", authority=SYSTEM)).success
    assert (await fs.delete(path=long, authority=SYSTEM)).success
    assert (await fs.write(path=long, content="y\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.delete(path=long))
    await ok(session.restore(path=long, to="/other.md"))
    await ok(session.restore(path=long))
    answer = await session.rewind(before_turn="t1", files=True, preview=True)
    assert answer.files is not None
    assert (long, ErrorKind.invalid, "name_too_long") in blocks(answer.files)
    assert await body(fs, long) == "x\n"
    assert await body(fs, "/other.md") == "y\n"


async def test_a_walk_stopped_because_its_session_was_removed_names_what_it_put_back_as_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/old.md", content="old\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.write(path="/n.md", content="made\n"))
    await ok(session.delete(path="/old.md"))
    sent = Sent(fs, monkeypatch)

    async def remove() -> None:
        assert await fs.remove_session(session.owner_id, "thread-7", authority=SYSTEM) is True

    sent.before(2, remove)
    with pytest.raises(VFSError) as refused:
        await session.rewind(before_turn="t1", files=True)
    reasons = [error.data.get("vfs.rewind", {}).get("reason") for error in errors_of(refused.value) if error.data]
    assert reasons == ["left"]
    assert await live(fs, "/old.md", "/n.md") == [True, True]


async def test_a_file_deleted_and_brought_back_in_the_removed_turns_is_not_set_aside_from_its_own_earlier_steps(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert (await fs.write(path="/d/a.md", content="under\n", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/b.md", content="moved\n", authority=SYSTEM)).success
    await session.start_turn("t1")
    await ok(session.move(src="/b.md", dest="/d/a.md", replace=True))
    await ok(session.delete(path="/d/a.md"))
    await ok(session.restore(path="/d/a.md"))
    preview = await session.rewind(before_turn="t1", files=True, preview=True)
    assert preview.files is not None and not preview.files.errors
    await session.rewind(before_turn="t1", files=True)
    assert (await body(fs, "/b.md"), await body(fs, "/d/a.md")) == ("moved\n", "under\n")
