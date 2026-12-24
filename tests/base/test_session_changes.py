"""What a session changes is filed on the mount it changed: the life and the turn the kernel hands a storage.

Every count is of calls a storage received, of statements an engine sent, of rows read back, of
log records or of refusals, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.pool import AsyncAdaptedQueuePool

import vfs.base
from tests.support.kernel_store import SteppedClock, statements_of
from tests.support.statements import recorded as mount_statements
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import VFSError
from vfs.kernel_store.sessions import life_of
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.kernel_store.turns import SESSION_NOT_STORED
from vfs.models import Entry
from vfs.ops import MUTATING_OPS
from vfs.results import ErrorKind, ResultError, classified
from vfs.session_records import SESSION_CLOSE_GRACE
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.session_changes import Filing
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncIterator, Sequence

    from vfs.session import AsyncSession

SYSTEM = Authority.system()
DAY = 24 * 3600.0
KEEPS_NO_RECORD = (
    "the storage mounted here keeps no record of what a session changes, so a session cannot change anything there"
)
CONFIRM_LATE = "the kernel store did not answer the session's confirm in time; call again"


class Filed(InMemoryStorage):
    """An in-memory storage that keeps the filing each changing call handed it."""

    def __init__(self) -> None:
        super().__init__()
        self.filings: list[tuple[str, Filing | None]] = []

    def lives(self) -> list[tuple[str, str | None, int | None]]:
        """Each changing call received: its op, and the life and the turn it was filed under."""
        return [(op, filing and filing.life, filing and filing.turn_number) for op, filing in self.filings]


def _kept(op: str) -> Any:
    real = getattr(InMemoryStorage, op)

    async def verb(self: Filed, *args: Any, **kwargs: Any) -> Any:
        self.filings.append((op, kwargs.get("filing")))
        return await real(self, *args, **kwargs)

    return verb


for _op in MUTATING_OPS:
    setattr(Filed, _op, _kept(_op))


class NoRecord(Filed):
    """A storage that keeps no record of what a session changes."""

    def traits(self) -> dict[str, str]:
        declared = dict(super().traits())
        del declared["session_changes"]
        return declared


class Unending(Filed):
    """A storage whose ending answers every life it is handed, as a mount of another format does."""

    def __init__(self) -> None:
        super().__init__()
        self.refuses = True
        self.handed: list[list[str]] = []

    async def end_session_changes(self, lives: Sequence[str]) -> dict[str, ResultError]:
        self.handed.append(list(lives))
        if not self.refuses:
            return await super().end_session_changes(lives)
        return dict.fromkeys(lives, classified(ErrorKind.schema_mismatch, detail="the mount is of another format"))


@pytest.fixture
def storage() -> Filed:
    return Filed()


@pytest.fixture
async def fs(storage: Filed) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    assert (await kernel.write(path="/a.md", content="first\n", authority=SYSTEM)).success
    del storage.filings[:]
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem, storage: Filed) -> AsyncSession:
    """The system's own session, which may call every changing verb; its folder's making is left out."""
    return await opened(fs, storage)


async def opened(fs: AsyncVirtualFileSystem, storage: Filed, **options: Any) -> AsyncSession:
    """The system's session ``thread-7``, with what the kernel sent the storage to make its folder left out."""
    handle = await fs.session("thread-7", authority=SYSTEM, **options)
    del storage.filings[:]
    return handle


async def life(fs: AsyncVirtualFileSystem, session: AsyncSession) -> str:
    store = fs._kernel_store
    found = await store.query(lambda transaction: life_of(store, transaction, (session.owner_id, session.id)))
    assert found is not None
    return found


async def record(storage: InMemoryStorage) -> list[tuple[str, int, str, str]]:
    """Every row of a mount's record in the order written: its life, its turn, what was done and the path."""
    table = storage._host.tables.session_changes
    async with storage._host.session_factory() as reader:
        rows = (await reader.execute(select(table).order_by(table.c.id))).all()
    return [(row.life, row.turn_number, row.what, row.path) for row in rows]


async def markers(fs: AsyncVirtualFileSystem) -> int:
    """How many markers stand in the store: the rows a freed name left behind."""
    store = fs._kernel_store
    sessions = store.tables.sessions
    counted = select(func.count()).select_from(sessions).where(sessions.c.id.is_(None))
    return (await store.query(lambda transaction: transaction.execute(counted))).scalar_one()


def lone(result: Any) -> ResultError:
    assert result.success is False
    [error] = result.errors
    return error


# ---------------------------------------------------------------------------
# What a storage is handed
# ---------------------------------------------------------------------------


async def test_each_changing_verb_through_a_handle_hands_its_storage_the_life_and_the_turn(
    fs: AsyncVirtualFileSystem, storage: Filed, session: AsyncSession
) -> None:
    """Guards a route to a storage that the filing does not ride: every changing verb is walked."""
    turn = await session.start_turn("msg_1")
    await session.write(path="/b.md", content="b\n")
    await session.edit("/b.md", "b", "c")
    await session.mkdir("/d")
    await session.copy("/b.md", "/d/b.md")
    await session.move("/d/b.md", "/d/c.md")
    await session.chmod("/b.md", executable=True)
    await session.mkedge(source="/a.md", target="/b.md", edge_type="ref")
    await session.rmedge(source="/a.md", target="/b.md", edge_type="ref")
    await session.delete("/d/c.md")
    await session.restore("/d/c.md")
    await session.delete("/d/c.md")
    await session.destroy()
    await session.accept_body("/b.md")

    assert {op for op, _ in storage.filings} == set(MUTATING_OPS)
    standing = await life(fs, session)
    assert {(found, number) for _, found, number in storage.lives()} == {(standing, turn.number)}
    assert turn.number == 1


async def test_a_handle_with_no_turn_files_under_zero(
    fs: AsyncVirtualFileSystem, storage: Filed, session: AsyncSession
) -> None:
    assert (await session.write(path="/b.md", content="b\n")).success
    assert storage.lives() == [("write", await life(fs, session), NO_TURN)]
    assert await record(storage) == [(await life(fs, session), 0, "made", "/b.md")]


async def test_a_verb_through_no_handle_hands_no_filing(fs: AsyncVirtualFileSystem, storage: Filed) -> None:
    await opened(fs, storage)
    sent = statements_of(fs._kernel_store)
    assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    assert storage.lives() == [("write", None, None)]
    assert await record(storage) == []
    assert [item.sql for item in sent if "vfs_sessions" in item.sql] == []


async def test_a_handle_of_one_file_system_files_nothing_in_another(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a label read by a kernel it was not bound for, which would file under a session it does not hold."""
    other_storage = Filed()
    other = AsyncVirtualFileSystem(storage=other_storage, log=False)
    try:

        async def through_the_other() -> None:
            # Inside the handle's own call, where its label is bound: the other kernel must not read it.
            seams.clear("write:before-apply")
            assert (await other.write(path="/x.md", content="x\n", authority=SYSTEM)).success

        with seams.installed("write:before-apply", through_the_other):
            assert (await session.write(path="/c.md", content="c\n")).success
        assert other_storage.lives() == [("write", None, None)]
        assert await record(other_storage) == []
    finally:
        await other.close()


async def test_a_line_through_a_handle_records_each_verb_it_runs_under_the_lines_turn(
    fs: AsyncVirtualFileSystem, storage: Filed
) -> None:
    assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
    session = await fs.session("thread-7", principal="ann")
    del storage.filings[:]
    await session.start_turn("msg_1")
    turn = await session.start_turn("msg_2")
    ran = await session.cli("mkdir /d && cp /a.md /d/a.md && mv /d/a.md /d/b.md")
    assert ran.success, ran.errors
    standing = await life(fs, session)
    assert [(op, found, number) for op, found, number in storage.lives()] == [
        ("mkdir", standing, turn.number),
        ("copy", standing, turn.number),
        ("move", standing, turn.number),
    ]
    assert [(number, what, path) for _, number, what, path in await record(storage)] == [
        (2, "made", "/d"),
        (2, "made", "/d/a.md"),
        (2, "moved", "/d/b.md"),
    ]


async def test_a_copy_across_two_mounts_is_recorded_on_the_mount_it_wrote(
    fs: AsyncVirtualFileSystem, storage: Filed, session: AsyncSession
) -> None:
    docs = Filed()
    await fs.add_mount(docs, "/docs")
    copied = await session.copy("/a.md", "/docs/a.md")
    assert copied.success, copied.errors
    standing = await life(fs, session)
    assert await record(storage) == []
    assert await record(docs) == [(standing, 0, "made", "/a.md")]
    assert [found for _, found, _ in docs.lives()] == [standing]


# ---------------------------------------------------------------------------
# A session that is not stored, and a storage that keeps no record
# ---------------------------------------------------------------------------


async def test_a_change_through_a_handle_whose_session_was_removed_is_not_found_and_calls_no_storage(
    fs: AsyncVirtualFileSystem, storage: Filed
) -> None:
    session = await opened(fs, storage, write_guard=False)
    assert await fs.remove_session("system", "thread-7", authority=SYSTEM) is True
    del storage.filings[:]
    sent = mount_statements(storage)

    error = lone(await session.write(path="/b.md", content="b\n"))

    assert error.kind is ErrorKind.not_found and error.message.endswith(SESSION_NOT_STORED)
    assert storage.filings == []
    assert [sql for sql in sent if not sql.startswith(("BEGIN", "COMMIT", "ROLLBACK"))] == []
    assert (await fs.stat("/b.md", authority=SYSTEM)).success is False


async def test_a_change_reads_the_life_once_for_each_storage_it_reaches(
    fs: AsyncVirtualFileSystem, storage: Filed
) -> None:
    """Guards a read of the life per entry or per call, where the rule is one for each storage call."""
    session = await opened(fs, storage, write_guard=False)
    docs = Filed()
    await fs.add_mount(docs, "/docs")
    del storage.filings[:]
    sent = statements_of(fs._kernel_store)

    def life_reads() -> int:
        reads = [item for item in sent if item.sql.startswith("SELECT") and "vfs_sessions.life" in item.sql]
        del sent[:]
        return len(reads)

    assert (await session.write(path="/b.md", content="b\n")).success
    # One read before the storage is called, and the confirm inside the change.
    assert life_reads() == 2
    wrote = await session.write([Entry(path="/c.md", content="c\n"), Entry(path="/docs/c.md", content="c\n")])
    assert wrote.success, wrote.errors
    assert life_reads() == 4
    assert len(storage.filings) + len(docs.filings) == 3


async def test_a_read_through_such_a_handle_is_not_refused_by_this_part(
    fs: AsyncVirtualFileSystem, storage: Filed
) -> None:
    session = await opened(fs, storage, write_guard=False)
    assert await fs.remove_session("system", "thread-7", authority=SYSTEM) is True
    read = await session.read("/a.md")
    assert read.success and read.rows[0].content == "first\n"


async def test_a_session_removed_and_made_again_during_a_call_is_refused_at_the_confirm_and_leaves_nothing(
    fs: AsyncVirtualFileSystem, storage: Filed, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a change filed under the life read before the storage was called, after that life ended."""
    session = await opened(fs, storage, write_guard=False)
    old = await life(fs, session)
    dispatch = vfs.base.dispatch_storage

    async def remade_first(*arguments: Any) -> Any:
        monkeypatch.setattr(vfs.base, "dispatch_storage", dispatch)
        assert await fs.remove_session("system", "thread-7", authority=SYSTEM) is True
        await opened(fs, storage)
        return await dispatch(*arguments)

    monkeypatch.setattr(vfs.base, "dispatch_storage", remade_first)
    error = lone(await session.write(path="/b.md", content="b\n"))

    assert error.kind is ErrorKind.not_found and error.message.endswith(SESSION_NOT_STORED)
    assert storage.lives() == [("write", old, 0)]
    assert await record(storage) == []
    assert (await fs.stat("/b.md", authority=SYSTEM)).success is False


async def test_a_storage_without_the_trait_refuses_a_change_through_a_handle_and_serves_a_read() -> None:
    storage = NoRecord()
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    try:
        assert (await fs.write(path="/a.md", content="first\n", authority=SYSTEM)).success
        session = await opened(fs, storage)
        sent = statements_of(fs._kernel_store)

        error = lone(await session.write(path="/b.md", content="b\n"))

        assert (error.kind, error.path) == (ErrorKind.unsupported, "/")
        assert error.message.endswith(KEEPS_NO_RECORD)
        assert storage.filings == []
        assert [item.sql for item in sent if "vfs_sessions.life" in item.sql] == []
        assert (await session.read("/a.md")).success
        assert (await fs.write(path="/b.md", content="b\n", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_a_store_that_cannot_be_read_refuses_the_change_and_calls_no_storage(
    fs: AsyncVirtualFileSystem, storage: Filed, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = await opened(fs, storage, write_guard=False)
    away = classified(ErrorKind.unavailable, detail="the store is away", retryable=True)

    async def failing(_fn: Any) -> Any:
        raise KernelStoreUnavailable(away)

    monkeypatch.setattr(fs._kernel_store, "query", failing)
    error = lone(await session.write(path="/b.md", content="b\n"))

    assert (error.kind, error.retryable) == (away.kind, True) and error.message == away.message
    assert storage.filings == []


async def test_a_confirm_that_outlives_its_deadline_refuses_the_change_after_one_try(
    fs: AsyncVirtualFileSystem, storage: Filed, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a confirm that waits out a store that stopped answering, inside the change's own transaction."""
    assert vfs.base.CONFIRM_DEADLINE >= 1.0
    monkeypatch.setattr(vfs.base, "CONFIRM_DEADLINE", 0.05)
    session = await opened(fs, storage, write_guard=False)
    store = fs._kernel_store
    tries: list[float | None] = []

    async def held_open(_fn: Any, *, deadline: Any) -> Any:
        tries.append(deadline.remaining())
        await asyncio.sleep(vfs.base.CONFIRM_DEADLINE * 2)
        late = classified(ErrorKind.unavailable, detail="the store did not answer in time", retryable=True)
        raise KernelStoreUnavailable(late)

    monkeypatch.setattr(store, "query_once", held_open)
    error = lone(await session.write(path="/b.md", content="b\n"))

    assert (error.kind, error.retryable) == (ErrorKind.unavailable, True)
    assert error.message.endswith(CONFIRM_LATE)
    assert len(tries) == 1 and tries[0] is not None and tries[0] <= vfs.base.CONFIRM_DEADLINE
    assert await record(storage) == []
    assert (await fs.stat("/b.md", authority=SYSTEM)).success is False


async def test_a_confirm_the_store_fails_refuses_the_change_with_the_stores_fact(
    fs: AsyncVirtualFileSystem, storage: Filed, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = await opened(fs, storage, write_guard=False)
    away = classified(ErrorKind.backend_unavailable, detail="the store is away", retryable=True)

    async def failing(_fn: Any, *, deadline: Any) -> Any:
        raise KernelStoreUnavailable(away)

    monkeypatch.setattr(fs._kernel_store, "query_once", failing)
    error = lone(await session.write(path="/b.md", content="b\n"))

    assert (error.kind, error.retryable) == (away.kind, True) and error.message == away.message
    assert await record(storage) == []


# ---------------------------------------------------------------------------
# The ending
# ---------------------------------------------------------------------------


async def test_remove_session_ends_the_record_on_every_mount_after_the_free_and_before_the_marker_is_deleted(
    fs: AsyncVirtualFileSystem, storage: Filed, session: AsyncSession
) -> None:
    docs = Filed()
    await fs.add_mount(docs, "/docs")
    assert (await session.write(path="/b.md", content="b\n")).success
    assert (await session.write(path="/docs/b.md", content="b\n")).success
    order: list[str] = []
    engines = {
        "store": fs._kernel_store.engine.sync_engine,
        "root": storage._host.engine.sync_engine,
        "docs": docs._host.engine.sync_engine,
    }
    for name, engine in engines.items():

        def note(_conn: Any, _cursor: Any, statement: str, *_rest: Any, name: str = name) -> None:
            order.append(f"{name}: {statement}")

        event.listen(engine, "before_cursor_execute", note)

    assert await fs.remove_session("system", "thread-7", authority=SYSTEM) is True

    def first(*needles: str) -> int:
        return next(n for n, sql in enumerate(order) if all(needle in sql for needle in needles))

    freed = first("store: UPDATE", "vfs_sessions", "id=")
    ended_root = first("root: DELETE", "vfs_session_changes")
    ended_docs = first("docs: DELETE", "vfs_session_changes")
    deleted = max(n for n, sql in enumerate(order) if sql.startswith("store: DELETE") and "vfs_sessions " in sql)
    assert freed < ended_root < ended_docs < deleted
    assert await record(storage) == [] and await record(docs) == []
    assert await markers(fs) == 0


async def test_a_mount_whose_ending_fails_is_answered_and_the_other_mounts_are_ended(
    fs: AsyncVirtualFileSystem, storage: Filed, session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    refusing = Unending()
    await fs.add_mount(refusing, "/docs")
    assert (await session.write(path="/b.md", content="b\n")).success
    assert (await session.write(path="/docs/b.md", content="b\n")).success
    standing = await life(fs, session)

    with caplog.at_level(logging.WARNING, logger="vfs.base"), pytest.raises(VFSError) as raised:
        await fs.remove_session("system", "thread-7", authority=SYSTEM)

    assert raised.value.result is not None
    [error] = raised.value.result.errors
    assert error.kind is ErrorKind.unavailable and "the mount is of another format" in error.message
    assert await record(storage) == []
    assert await record(refusing) == [(standing, 0, "made", "/b.md")]
    assert refusing.handed == [[standing]]
    assert await markers(fs) == 1
    assert [entry.getMessage() for entry in caplog.records if entry.name == "vfs.base"] == [
        "the record of what sessions changed could not be ended on the mount at /docs (vfs.unavailable.schema);"
        " 1 sessions keep their markers until it can"
    ]
    assert standing not in caplog.text and "thread-7" not in caplog.text


async def test_an_ending_that_fails_on_every_mount_raises(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    refusing = Unending()
    await fs.add_mount(refusing, "/docs")
    standing = await life(fs, session)

    with pytest.raises(VFSError) as raised:
        await fs._end_session_changes([standing])
    assert raised.value.result is not None
    assert [error.kind for error in raised.value.result.errors] == [ErrorKind.schema_mismatch]
    assert await fs._end_session_changes([]) == frozenset()
    refusing.refuses = False
    assert await fs._end_session_changes([standing]) == frozenset()


async def test_an_ending_that_fails_for_one_life_of_two_answers_that_life_and_does_not_raise(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    partial = Unending()
    await fs.add_mount(partial, "/docs")
    standing = await life(fs, session)
    other = "0" * 26
    fact = classified(ErrorKind.unavailable, detail="the connection fell")

    async def one_fails(lives: Sequence[str]) -> dict[str, ResultError]:
        return {standing: fact} if standing in lives else {}

    monkeypatch.setattr(partial, "end_session_changes", one_fails)
    assert await fs._end_session_changes([standing, other]) == frozenset({standing})


async def test_a_mount_that_raises_from_its_ending_answers_every_life_and_a_mount_with_no_record_is_passed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    raising, plain = Unending(), NoRecord()
    await fs.add_mount(raising, "/docs")
    await fs.add_mount(plain, "/plain")
    standing = await life(fs, session)
    other = "0" * 26

    async def raises(_lives: Sequence[str]) -> Any:
        raise VFSError("the mount is closed")

    monkeypatch.setattr(raising, "end_session_changes", raises)
    with pytest.raises(VFSError, match="the mount is closed"):
        await fs._end_session_changes([standing, other])


async def test_a_mount_that_refuses_every_ending_keeps_every_marker_and_is_named_in_one_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage, refusing = Filed(), Unending()
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    clock = SteppedClock()
    fs._kernel_store.clock = clock
    try:
        await fs.add_mount(refusing, "/docs")
        lives = []
        for name in ("one", "two"):
            session = await fs.session(name, authority=SYSTEM)
            assert (await session.write(path=f"/{name}.md", content="x\n")).success
            lives.append(await life(fs, session))
            with pytest.raises(VFSError):
                await fs.remove_session("system", name, authority=SYSTEM)
        assert await markers(fs) == 2
        clock.step(SESSION_CLOSE_GRACE.total_seconds())
        caplog.clear()

        with caplog.at_level(logging.WARNING, logger="vfs.base"):
            warned = await fs.destroy("/trash", authority=SYSTEM)

        assert warned.success is True
        assert await markers(fs) == 2
        assert [entry.getMessage() for entry in caplog.records if entry.name == "vfs.base"] == [
            "the record of what sessions changed could not be ended on the mount at /docs (vfs.unavailable.schema);"
            " 2 sessions keep their markers until it can"
        ]
        assert all(found not in caplog.text for found in lives)
        refusing.refuses = False
        assert (await fs.destroy("/trash", authority=SYSTEM)).errors == []
        assert await markers(fs) == 0
    finally:
        await fs.close()


async def test_the_destroy_pass_ends_an_expired_sessions_record_from_its_marker() -> None:
    storage = Filed()
    fs = AsyncVirtualFileSystem(storage=storage, log=False, session_lifetime=timedelta(days=10))
    clock = SteppedClock()
    fs._kernel_store.clock = clock
    try:
        old = await fs.session("old", authority=SYSTEM)
        assert (await old.write(path="/old.md", content="x\n")).success
        await fs._kernel_store.drain()
        clock.step(30 * DAY)
        young = await fs.session("young", authority=SYSTEM)
        assert (await young.write(path="/young.md", content="x\n")).success
        kept = await life(fs, young)

        assert (await fs.destroy("/trash", authority=SYSTEM)).errors == []

        assert await record(storage) == [(kept, 0, "made", "/young.md")]
        assert await markers(fs) == 0
        assert (await fs.stat("/old.md", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_first_session_change_warms_confirm_engine_before_entering_storage_transaction(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first change through a session warms the confirm pool outside the storage write transaction."""
    storage = SQLiteStorage(path=tmp_path / "root.db")
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    try:
        session = await fs.session("s1", authority=SYSTEM)
        assert fs._kernel_store._confirm_core is None

        seen_at_write: list[tuple[bool, int]] = []
        real_write = storage.write

        async def _observe_write(*args: Any, **kwargs: Any) -> Any:
            confirms = fs._kernel_store._confirm_core
            if confirms is None:
                seen_at_write.append((False, 0))
            else:
                pool = confirms.engine.sync_engine.pool
                assert isinstance(pool, AsyncAdaptedQueuePool)
                seen_at_write.append((True, pool.checkedin()))
            return await real_write(*args, **kwargs)

        monkeypatch.setattr(storage, "write", _observe_write)
        assert (await session.write(path="/a.md", content="hello\n")).success
        assert seen_at_write == [(True, 1)]
    finally:
        await fs.close()
