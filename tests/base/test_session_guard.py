"""A session holds a change to the version of each file it was shown, and refuses one to a file that moved on.

Every count is of statements, rows, calls or preconditions sent to a storage, and none reads a clock.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

import pytest

from tests.base.test_authority import CALLS
from tests.support.base_doubles import RecorderStorage
from tests.support.kernel_store import Gate, besides_filing, filing_reads, statements_of
from vfs import Entry
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import WriteConflictError, exception_for_kind
from vfs.kernel_store.stamps import STAMP_TRIMS, STAMPS, Stamp, TurnStamps, stamps_in_turn
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.kernel_store.turns import SESSION_NOT_STORED
from vfs.models import Change
from vfs.ops import LINE_METHODS, TwoPathOperation
from vfs.paths import Path
from vfs.result_errors import KIND_CONTRACTS, classified
from vfs.results import ErrorKind, Rows, Severity
from vfs.session_guard import SessionGuard
from vfs.shell.invocation import Router
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.request_keys import request_id_of
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable, Generator

    from vfs.ops import Op
    from vfs.session import AsyncSession

SYSTEM = Authority.system()
CHANGES = ("write", "edit", "delete", "move", "copy", "chmod", "restore")


class Recording(InMemoryStorage):
    """An in-memory storage that keeps what each change was sent to require."""

    def __init__(self, *, vid: bool = True) -> None:
        super().__init__()
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self._issues_vids = vid

    def traits(self) -> dict[str, str]:
        declared = dict(super().traits())
        if not self._issues_vids:
            declared.pop("vid", None)
        return declared

    async def read(self, *args: Any, **kwargs: Any) -> Any:
        return self._as_issued(await super().read(*args, **kwargs))

    def _as_issued(self, answer: Any) -> Any:
        """*answer* as a storage that issues no vid gives it: each row with none."""
        if self._issues_vids:
            return answer
        return answer.model_copy(update={"rows": tuple(row.model_copy(update={"vid": None}) for row in answer.rows)})

    def required(self, op: str | None = None) -> list[dict[str, Any]]:
        """What each change of *op*, or each change, was sent to require, in order."""
        return [asked for name, asked in self.sent if op in (None, name)]


def _recorded(op: str) -> Callable[..., Awaitable[Any]]:
    real = getattr(InMemoryStorage, op)

    async def verb(self: Recording, *args: Any, **kwargs: Any) -> Any:
        self.sent.append((op, {name: dict(kwargs[name]) for name in ("if_vids", "if_dest_vids") if kwargs.get(name)}))
        return self._as_issued(await real(self, *args, **kwargs))

    return verb


for _op in CHANGES:
    setattr(Recording, _op, _recorded(_op))


@pytest.fixture
def storage() -> Recording:
    return Recording()


@pytest.fixture
async def fs(storage: Recording) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


async def rival(fs: AsyncVirtualFileSystem, path: str, content: str = "theirs") -> str:
    """Another caller writes *path*, and the vid it left."""
    written = await fs.write(path=path, content=content, parents=True, authority=SYSTEM)
    assert written.success, written.errors
    return written.rows[0].vid or ""


async def body(fs: AsyncVirtualFileSystem, path: str) -> str | None:
    read = await fs.read(path, authority=SYSTEM)
    return read.rows[0].content if read.success else None


async def shown(session: AsyncSession, *paths: str) -> list[str | None]:
    """Read each of *paths* through the session, and the vid it was shown."""
    read = await session.read(paths=list(paths))
    assert read.success, read.errors
    return [row.vid for row in read.rows]


async def held(fs: AsyncVirtualFileSystem, session: AsyncSession, *paths: str) -> dict[str, Stamp]:
    """The session's current stamp of each of *paths*, once everything that waits is stored."""
    await fs._kernel_store.drain()
    return (await stamps_in_turn(fs._kernel_store, session._ref, list(paths), NO_TURN)).stamps


async def stored(fs: AsyncVirtualFileSystem) -> list[tuple[Any, ...]]:
    """Every stamp row of the store, in path order, once everything that waits is stored."""
    store = fs._kernel_store
    await store.drain()
    stamps = store.tables.stamps
    rows = await store.query(lambda transaction: transaction.execute(stamps.select().order_by(stamps.c.path)))
    return [(row.path, row.turn_number, row.vid, row.request_key, row.held) for row in rows]


@contextlib.contextmanager
def flushes_held() -> Generator[None]:
    """Hold the store's flush before it takes a row, so what is put behind waits until the block ends."""
    gate = Gate()
    with seams.installed("kernel-store:before-flush", gate):
        try:
            yield
        finally:
            gate.open()


def refused_as_changed(result: Rows[Change], *paths: str) -> None:
    assert result.success is False and len(result.rows) == 0
    told = [(error.kind, str(error.path), error.message, error.data, error.retryable) for error in result.errors]
    phrase = KIND_CONTRACTS[ErrorKind.changed].phrase
    assert told == [(ErrorKind.changed, path, phrase, None, False) for path in paths]


async def test_remember_leaves_the_stamps_a_read_leaves(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    vid = await rival(fs, "/a.md", "first")
    past = await fs.read(paths=["/a.md", "/gone.md"], authority=session.authority)
    guard = fs._guarded(session._ref, write_guard=True, turn_number=NO_TURN)

    guard.remember(past)

    told = {path: stamp.vid for path, stamp in (await held(fs, session, "/a.md", "/gone.md")).items()}
    assert told == {"/a.md": vid, "/gone.md": None}
    await rival(fs, "/a.md")
    refused_as_changed(await _write(session), "/a.md")


# ---------------------------------------------------------------------------
# The refusal
# ---------------------------------------------------------------------------


async def _write(session: AsyncSession) -> Rows[Change]:
    return await session.write(path="/a.md", content="mine")


async def _edit(session: AsyncSession) -> Rows[Change]:
    return await session.edit("/a.md", "theirs", "mine")


async def _delete(session: AsyncSession) -> Rows[Change]:
    return await session.delete("/a.md")


async def _move(session: AsyncSession) -> Rows[Change]:
    return await session.move("/a.md", "/b.md")


@pytest.mark.parametrize("change", [_write, _edit, _delete, _move])
async def test_a_change_to_a_file_another_caller_changed_is_refused_as_changed_and_nothing_is_written(
    fs: AsyncVirtualFileSystem, session: AsyncSession, change: Callable[[AsyncSession], Awaitable[Rows[Change]]]
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    await rival(fs, "/a.md")

    refused = await change(session)

    refused_as_changed(refused, "/a.md")
    assert await body(fs, "/a.md") == "theirs" and await body(fs, "/b.md") is None
    assert exception_for_kind(ErrorKind.changed) is WriteConflictError


async def test_one_read_clears_the_refusal(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    await rival(fs, "/a.md")
    refused_as_changed(await _write(session), "/a.md")

    await shown(session, "/a.md")

    assert (await _write(session)).success
    assert await body(fs, "/a.md") == "mine"


async def test_a_refusal_moves_no_stamp(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await rival(fs, "/a.md", "first")
    [first] = await shown(session, "/a.md")
    await rival(fs, "/a.md")

    refused_as_changed(await _write(session), "/a.md")
    refused_as_changed(await _delete(session), "/a.md")

    assert await held(fs, session, "/a.md") == {"/a.md": Stamp(first, None, None)}
    refused_as_changed(await _write(session), "/a.md")


async def test_a_read_through_a_handle_in_an_earlier_turn_clears_its_refusal(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a stamp of a higher turn that outlives the read of a handle whose turn is lower."""
    who, store = session.authority, fs._kernel_store
    for number in range(1, 6):
        await session.start_turn(f"msg_{number}")
    await rival(fs, "/a.md", "first")
    later = fs._guarded(session._ref, write_guard=True, turn_number=5)
    await later.read("/a.md", authority=who)
    await store.drain()
    await rival(fs, "/a.md")
    earlier = fs._guarded(session._ref, write_guard=True, turn_number=4)
    refused_as_changed(await earlier.write(path="/a.md", content="mine", authority=who), "/a.md")

    await earlier.read("/a.md", authority=who)
    await store.drain()

    assert [(path, turn) for path, turn, *_ in await stored(fs)] == [("/a.md", 4)]
    assert (await earlier.write(path="/a.md", content="mine", authority=who)).success


async def test_a_rival_between_the_lookup_and_the_dispatch_is_refused_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    await fs._kernel_store.drain()

    async def then_the_rival(*args: Any, **kwargs: Any) -> TurnStamps:
        found = await stamps_in_turn(*args, **kwargs)
        await rival(fs, "/a.md")
        return found

    monkeypatch.setattr("vfs.session_guard.stamps_in_turn", then_the_rival)

    refused_as_changed(await _write(session), "/a.md")
    assert await body(fs, "/a.md") == "theirs"


async def test_the_system_authoritys_session_is_held(fs: AsyncVirtualFileSystem) -> None:
    system = await fs.session("ops", authority=SYSTEM)
    await rival(fs, "/a.md", "first")
    await shown(system, "/a.md")
    await rival(fs, "/a.md")

    assert system.write_guard is True
    refused_as_changed(await _write(system), "/a.md")


async def test_a_batch_with_one_stale_file_is_refused_at_that_path_and_writes_none(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    for path in ("/a.md", "/b.md", "/c.md"):
        await rival(fs, path, "first")
    first = await shown(session, "/a.md", "/b.md")
    await rival(fs, "/b.md")

    entries = [Entry(path=path, content="mine") for path in ("/a.md", "/b.md", "/c.md")]
    refused = await session.write(entries)

    refused_as_changed(refused, "/b.md")
    assert storage.required("write")[-1] == {"if_vids": dict(zip(("/a.md", "/b.md"), first, strict=True))}
    assert [await body(fs, path) for path in ("/a.md", "/b.md", "/c.md")] == ["first", "theirs", "first"]


async def test_a_write_held_to_a_file_another_caller_deleted_is_refused_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    assert (await fs.delete("/a.md", authority=SYSTEM)).success

    refused_as_changed(await _write(session), "/a.md")
    assert await body(fs, "/a.md") is None


async def test_an_edit_of_a_file_another_caller_deleted_is_answered_not_found(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    assert (await fs.delete("/a.md", authority=SYSTEM)).success

    for refused in (await session.edit("/a.md", "first", "mine"), await _delete(session), await _move(session)):
        assert [error.kind for error in refused.errors] == [ErrorKind.not_found]


async def test_a_change_at_a_path_the_caller_may_not_change_is_refused_for_rights_and_never_as_changed(
    fs: AsyncVirtualFileSystem,
) -> None:
    """The leak test: a stale stamp never tells a caller with no right to change a file that it changed."""
    await rival(fs, "/d/a.md", "first")
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    assert (await fs.grant("/d", "bob", "read", authority=SYSTEM)).success
    assert (await fs.grant("/d", "ann", "read_write", authority=SYSTEM)).success
    writer = await fs.session("room", audience=["ann", "bob"], actor="ann-bot")
    await shown(writer, "/d/a.md")
    await rival(fs, "/d/a.md")
    reader = await fs.session("solo", principal="bob")
    await shown(reader, "/d/a.md")
    await rival(fs, "/d/a.md", "again")

    for handle in (writer, reader):
        for refused in (
            await handle.write(path="/d/a.md", content="mine"),
            await handle.edit("/d/a.md", "again", "mine"),
            await handle.delete("/d/a.md"),
            await handle.move("/d/a.md", "/d/b.md"),
        ):
            assert {error.kind for error in refused.errors} == {ErrorKind.permission_denied}, handle.id
    assert await body(fs, "/d/a.md") == "again"


# ---------------------------------------------------------------------------
# What leaves a stamp
# ---------------------------------------------------------------------------


async def test_a_read_through_a_session_sends_no_statement_to_the_store(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Mutant: write a stamp beside its read, and every read of every agent waits for the store."""
    paths = [f"/f{n:03d}.md" for n in range(100)]
    assert (await fs.write([Entry(path=path, content="one\ntwo\n") for path in paths], authority=SYSTEM)).success
    store = fs._kernel_store
    await store.drain()
    sent = statements_of(store)

    with flushes_held():
        for read in (
            session.read(paths[0]),
            session.read(paths=paths),
            session.read(paths[1], range=(0, 2)),
            session.read(paths[2], columns=frozenset({"content"})),
        ):
            assert (await read).success
        assert sent == []
        assert len(store.waiting_behind(STAMPS, scope=session._ref.scope)) == 100

    assert len(await stored(fs)) == 100


async def test_a_read_with_a_range_or_columns_leaves_the_vid_a_whole_read_leaves(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    vid = await rival(fs, "/a.md", "one\ntwo\n")
    await rival(fs, "/b.md", "one\ntwo\n")
    assert (await session.read("/a.md", range=(0, 2))).success
    assert (await session.read("/b.md", columns=frozenset({"content"}))).success

    assert (await held(fs, session, "/a.md"))["/a.md"] == Stamp(vid, None, None)
    assert (await held(fs, session, "/b.md"))["/b.md"].vid is not None


async def test_a_listing_a_stat_a_glob_a_grep_and_a_search_leave_no_stamp(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rival(fs, "/d/a.md", "needle")

    answers = [
        await session.stat("/d/a.md"),
        await session.ls("/d"),
        await session.tree("/"),
        await session.glob("**/*.md"),
        await session.grep("needle", allow_scan=True),
        await session.search("needle"),
        await session.versions("/d/a.md"),
        await session.traverse("outbound", "/d/a.md"),
    ]

    assert [answer.success for answer in answers[:5]] == [True] * 5
    assert await stored(fs) == []


async def test_a_read_of_an_earlier_version_leaves_no_stamp(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    await rival(fs, "/a.md", "first")
    await rival(fs, "/a.md")

    earlier = await session.read("/a.md", version=1)

    assert earlier.success and earlier.rows[0].content == "first"
    assert await stored(fs) == []
    assert (await _write(session)).success


@pytest.mark.parametrize("becomes", ["nothing", "directory", "nothing beneath nothing"])
async def test_a_read_shown_that_nothing_is_there_forgets_the_stamp(
    fs: AsyncVirtualFileSystem, session: AsyncSession, becomes: str
) -> None:
    """Guards a session whose read could never move the stamp of a file that is gone, and so is refused for ever."""
    await rival(fs, "/d/a.md", "first")
    [first] = await shown(session, "/d/a.md")
    gone = "/d" if becomes == "nothing beneath nothing" else "/d/a.md"
    assert (await fs.delete(gone, authority=SYSTEM)).success
    if becomes == "directory":
        assert (await fs.mkdir("/d/a.md", authority=SYSTEM)).success
    assert (await held(fs, session, "/d/a.md"))["/d/a.md"].vid == first

    again = await session.read("/d/a.md")

    kind = ErrorKind.wrong_kind if becomes == "directory" else ErrorKind.not_found
    assert [error.kind for error in again.errors] == [kind]
    assert await held(fs, session, "/d/a.md") == {"/d/a.md": Stamp(None, None, None)}
    if becomes != "directory":
        assert (await session.write(path="/d/a.md", content="mine", parents=True)).success
        assert await body(fs, "/d/a.md") == "mine"


async def test_a_read_refused_for_rights_leaves_a_stamp_that_holds_no_vid(fs: AsyncVirtualFileSystem) -> None:
    """A read masked for rights is answered as a file that is not there, and is remembered as one."""
    await rival(fs, "/d/a.md", "first")
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    session = await fs.session("thread-7", principal="ann")

    refused = await session.read("/d/a.md")

    assert refused.success is False
    assert [vid for _path, _turn, vid, *_ in await stored(fs)] == [None]
    assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
    assert (await session.write(path="/d/a.md", content="mine")).success


async def test_a_sessions_own_changes_never_refuse_its_next(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    changes = [
        await session.write(path="/a.md", content="one"),
        await session.edit("/a.md", "one", "two"),
        await session.chmod("/a.md", executable=True),
        await session.write(path="/a.md", content="two"),
        await session.move("/a.md", "/b.md"),
        await session.write(path="/b.md", content="three"),
        await session.write(path="/a.md", content="back"),
        await session.delete("/b.md"),
        await session.restore("/b.md"),
        await session.edit("/b.md", "three", "four"),
    ]

    assert [(change.success, len(change.errors)) for change in changes] == [(True, 0)] * len(changes)
    statuses = [change.rows[0].status for change in changes]
    assert statuses[3] == "unchanged"
    last = (await fs.stat("/b.md", authority=SYSTEM)).rows[0].vid
    assert (await held(fs, session, "/b.md"))["/b.md"] == Stamp(last, None, None)


async def test_each_change_is_held_to_the_vid_the_one_before_left(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    made = await session.write(path="/a.md", content="one")
    edited = await session.edit("/a.md", "one", "two")
    flipped = await session.chmod("/a.md", executable=True)
    await session.write(path="/a.md", content="three")
    await session.delete("/a.md")
    await session.write(path="/a.md", content="again")

    assert storage.required("write") == [{}, {"if_vids": {"/a.md": flipped.rows[0].vid}}, {}]
    assert storage.required("edit") == [{"if_vids": {"/a.md": made.rows[0].vid}}]
    assert edited.rows[0].vid != flipped.rows[0].vid


async def test_an_append_is_never_held_and_forgets_the_stamp_of_a_file_that_was_there(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/log.md", "one\n")
    await shown(session, "/log.md")
    await rival(fs, "/log.md", "one\ntheirs\n")

    appended = await session.write(path="/log.md", content="mine\n", append=True)

    assert appended.success and appended.rows[0].status == "updated"
    assert await body(fs, "/log.md") == "one\ntheirs\nmine\n"
    assert await held(fs, session, "/log.md") == {"/log.md": Stamp(None, None, None)}
    assert (await session.write(path="/log.md", content="over")).success
    assert storage.required("write")[-2:] == [{}, {}]


async def test_an_append_that_makes_a_file_leaves_its_vid(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    made = await session.write(path="/log.md", content="mine\n", append=True)

    assert made.rows[0].status == "created"
    assert await held(fs, session, "/log.md") == {"/log.md": Stamp(made.rows[0].vid, None, None)}
    await rival(fs, "/log.md")
    refused_as_changed(await session.write(path="/log.md", content="over"), "/log.md")


@pytest.mark.parametrize("verb", ["move", "copy"])
async def test_a_move_and_a_copy_with_replace_hold_the_destination(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, verb: str
) -> None:
    await rival(fs, "/src.md", "mine")
    await rival(fs, "/dest.md", "first")
    [first] = await shown(session, "/dest.md")
    await rival(fs, "/dest.md")

    refused = await getattr(session, verb)("/src.md", "/dest.md", replace=True)

    refused_as_changed(refused, "/dest.md")
    assert storage.required(verb) == [{"if_dest_vids": {"/dest.md": first}}]
    assert (await body(fs, "/src.md"), await body(fs, "/dest.md")) == ("mine", "theirs")
    await shown(session, "/dest.md")
    assert (await getattr(session, verb)("/src.md", "/dest.md", replace=True)).success
    assert await body(fs, "/dest.md") == "mine"


BATCH_SHAPES: dict[str, Callable[[tuple[str, str]], Any]] = {
    "generator": lambda pair: (item for item in [pair]),
    "iterator": lambda pair: iter([pair]),
    "list pair": lambda pair: [list(pair)],
    "named pair": lambda pair: [TwoPathOperation(*pair)],
    "tuple of pairs": lambda pair: (pair,),
}


# One helper reads the batch of both verbs, so copy is asked for the shape that can be read only once.
@pytest.mark.parametrize(("verb", "shape"), [*(("move", shape) for shape in BATCH_SHAPES), ("copy", "generator")])
async def test_a_batch_in_every_shape_the_file_system_takes_is_held(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, verb: str, shape: str
) -> None:
    """Guards a batch the guard cannot read and the file system can: it would be sent unheld, and land."""
    await rival(fs, "/src.md", "first")
    await rival(fs, "/dest.md", "first")
    first = dict(zip(("/src.md", "/dest.md"), await shown(session, "/src.md", "/dest.md"), strict=True))
    await rival(fs, "/src.md", "mine")
    await rival(fs, "/dest.md")
    batch = BATCH_SHAPES[shape](("/src.md", "/dest.md"))

    refused = await getattr(session, verb)(**{"moves" if verb == "move" else "copies": batch}, replace=True)

    # A pair is refused once, at the first of its two paths that is stale.
    stale = "/src.md" if verb == "move" else "/dest.md"
    assert refused.success is False and len(refused.rows) == 0
    assert [(error.kind, str(error.path)) for error in refused.errors] == [(ErrorKind.changed, stale)]
    required = {"if_dest_vids": {"/dest.md": first["/dest.md"]}}
    if verb == "move":
        required["if_vids"] = {"/src.md": first["/src.md"]}
    assert storage.required(verb) == [required]
    assert (await body(fs, "/src.md"), await body(fs, "/dest.md")) == ("mine", "theirs")


async def test_a_move_in_a_shape_read_once_forgets_its_source(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")

    once: Any = (pair for pair in [["/a.md", "/b.md"]])

    moved = await session.move(moves=once)

    assert moved.success
    stamps = await held(fs, session, "/a.md", "/b.md")
    assert stamps["/a.md"] == Stamp(None, None, None) and stamps["/b.md"].vid == moved.rows[0].vid


@pytest.mark.parametrize("verb", ["move", "copy"])
async def test_a_destination_is_held_only_where_replace_would_overwrite_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, verb: str
) -> None:
    """Guards a destination filled without ``replace``: the file system refuses a vid it was not asked to replace."""
    await rival(fs, "/src.md", "mine")
    await rival(fs, "/dest.md", "first")
    await shown(session, "/src.md", "/dest.md")
    await rival(fs, "/dest.md")

    refused = await getattr(session, verb)("/src.md", "/dest.md")

    assert [(error.kind, str(error.path)) for error in refused.errors] == [(ErrorKind.exists, "/dest.md")]
    assert all("if_dest_vids" not in asked for asked in storage.required(verb))
    assert await body(fs, "/dest.md") == "theirs"


async def test_a_conflict_that_may_be_retried_at_a_held_path_is_passed_on_as_it_came(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a writer that lost a race being told to read a file again that did not change."""
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    busy = classified(ErrorKind.conflict, Path("/a.md"), detail="another writer holds the file", retryable=True)

    async def write(*_args: Any, **_kwargs: Any) -> Rows[Change]:
        return Rows[Change](op="write", errors=[busy])

    monkeypatch.setattr(storage, "write", write)

    refused = await session.write(path="/a.md", content="mine")

    assert [(error.kind, error.message, error.retryable) for error in refused.errors] == [
        (ErrorKind.conflict, busy.message, True)
    ]


async def test_a_restore_leaves_the_vid_it_brought_back(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    """Guards a restore sent around the guard: the session would hold what it held before the file was deleted."""
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    await rival(fs, "/a.md")
    assert (await fs.delete("/a.md", authority=SYSTEM)).success

    restored = await session.restore("/a.md")

    assert restored.success
    assert (await held(fs, session, "/a.md"))["/a.md"] == Stamp(restored.rows[0].vid, None, None)
    assert (await session.edit("/a.md", "theirs", "mine")).success


@pytest.mark.parametrize("verb", ["move", "copy"])
async def test_a_replace_held_to_a_destination_another_caller_deleted_is_refused_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, verb: str
) -> None:
    await rival(fs, "/src.md", "mine")
    await rival(fs, "/dest.md", "first")
    await shown(session, "/dest.md")
    assert (await fs.delete("/dest.md", authority=SYSTEM)).success

    refused_as_changed(await getattr(session, verb)("/src.md", "/dest.md", replace=True), "/dest.md")
    assert await body(fs, "/dest.md") is None


async def test_a_copy_does_not_hold_its_source(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/src.md", "first")
    await shown(session, "/src.md")
    await rival(fs, "/src.md")

    copied = await session.copy("/src.md", "/dest.md")

    assert copied.success and storage.required("copy") == [{}]
    assert await body(fs, "/dest.md") == "theirs"
    assert (await held(fs, session, "/dest.md"))["/dest.md"] == Stamp(copied.rows[0].vid, None, None)


async def test_a_move_of_a_file_forgets_its_source_and_holds_its_destination(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    [first] = await shown(session, "/a.md")

    moved = await session.move("/a.md", "/b.md")

    assert storage.required("move") == [{"if_vids": {"/a.md": first}}]
    assert await held(fs, session, "/a.md", "/b.md") == {
        "/a.md": Stamp(None, None, None),
        "/b.md": Stamp(moved.rows[0].vid, None, None),
    }
    await rival(fs, "/a.md", "another file")
    assert (await _write(session)).success


async def test_if_absent_and_a_row_with_no_vid_fill_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    plain = Recording(vid=False)
    await fs.add_mount(plain, "/plain")
    await rival(fs, "/a.md", "first")
    await rival(fs, "/plain/a.md", "first")
    read = await session.read(paths=["/a.md", "/plain/a.md"])
    assert [row.vid is None for row in read.rows] == [False, True]
    await rival(fs, "/a.md")
    await rival(fs, "/plain/a.md")

    refused = await session.write(path="/a.md", content="mine", if_absent=True)
    landed = await session.write(path="/plain/a.md", content="mine")

    assert [error.kind for error in refused.errors] == [ErrorKind.exists]
    assert landed.success and await body(fs, "/plain/a.md") == "mine"
    assert storage.required("write")[-1] == {} and plain.required("write")[-1] == {}
    assert [path for path, *_ in await stored(fs)] == ["/a.md"]


async def test_a_file_the_session_was_not_shown_is_changed_as_written(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    await session.ls("/")
    await session.stat("/a.md")

    changes = [await _write(session), await session.copy("/a.md", "/b.md"), await session.delete("/b.md")]

    assert [change.success for change in changes] == [True, True, True]
    assert await body(fs, "/a.md") == "mine"
    assert storage.required()[1:] == [{}, {}, {"if_vids": {"/b.md": changes[1].rows[0].vid}}]


# ---------------------------------------------------------------------------
# A vid the caller gives
# ---------------------------------------------------------------------------

GIVEN: dict[str, tuple[str, dict[str, Any]]] = {
    "write": ("/a.md", {"path": "/a.md", "content": "mine"}),
    "delete": ("/a.md", {"path": "/a.md"}),
    "move": ("/a.md", {"src": "/a.md", "dest": "/b.md"}),
    "copy": ("/a.md", {"src": "/a.md", "dest": "/b.md"}),
    "move over": ("/b.md", {"src": "/a.md", "dest": "/b.md", "replace": True}),
    "copy over": ("/b.md", {"src": "/a.md", "dest": "/b.md", "replace": True}),
}
"""Each verb that takes a vid of its caller, the path the vid is of, and the call."""


def given(change: str, vid: str) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    """The verb of *change*, the path it is given *vid* for, its call, and what a storage is then asked to require."""
    path, call = GIVEN[change]
    over = change.endswith("over")
    asked = {**call, "if_dest_vid" if over else "if_vid": vid}
    return change.split()[0], path, asked, {"if_dest_vids" if over else "if_vids": {path: vid}}


def guard_of(fs: AsyncVirtualFileSystem, session: AsyncSession) -> SessionGuard:
    """The guard one call through *session* is made with."""
    return fs._guarded(session._ref, write_guard=session.write_guard, turn_number=NO_TURN)


@pytest.mark.parametrize("stamp", ["none", "equal", "another", "unguarded"])
@pytest.mark.parametrize("change", GIVEN)
async def test_a_given_vid_is_sent_and_a_differing_stamp_refuses(
    fs: AsyncVirtualFileSystem, storage: Recording, change: str, stamp: str
) -> None:
    """Guards a caller's own vid that hides a version its session was shown, or a stamp sent in its place."""
    session = await fs.session("thread-7", principal="ann", write_guard=stamp != "unguarded")
    vids = {path: await rival(fs, path, "first") for path in ("/a.md", "/b.md")}
    path = GIVEN[change][0]
    if stamp in ("another", "unguarded"):
        await shown(session, path)
        vids[path] = await rival(fs, path)
    elif stamp == "equal":
        await shown(session, path)
    verb, _, asked, required = given(change, vids[path])
    if "over" not in change and "dest" in asked:
        assert (await fs.delete("/b.md", authority=SYSTEM)).success
    storage.sent.clear()

    answer = await getattr(guard_of(fs, session), verb)(**asked, authority=session.authority)

    if stamp == "another":
        refused_as_changed(answer, path)
        assert storage.sent == [] and await body(fs, path) == "theirs"
    else:
        assert answer.success and storage.required(verb) == [required]


@pytest.mark.parametrize("change", GIVEN)
async def test_a_given_vid_that_the_file_moved_past_is_refused_as_changed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, change: str
) -> None:
    first = {path: await rival(fs, path, "first") for path in ("/a.md", "/b.md")}
    verb, path, asked, required = given(change, first[GIVEN[change][0]])
    await rival(fs, path)

    refused = await getattr(guard_of(fs, session), verb)(**asked, authority=session.authority)

    refused_as_changed(refused, path)
    assert storage.required(verb)[-1] == required and await body(fs, path) == "theirs"


async def test_a_path_given_as_absent_is_refused_where_the_session_holds_a_vid(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    """Guards a file the session was shown, deleted by another caller, made again as if it had never been there."""
    who: Any = {"authority": session.authority}
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    assert (await fs.delete("/a.md", authority=SYSTEM)).success
    storage.sent.clear()

    refused = await guard_of(fs, session).write(path="/a.md", content="mine", if_vid="absent", **who)
    made = await guard_of(fs, session).write(path="/new.md", content="mine", if_vid="absent", **who)

    refused_as_changed(refused, "/a.md")
    assert made.success and storage.required("write") == [{"if_vids": {"/new.md": "absent"}}]


async def test_an_append_is_held_only_to_a_vid_it_is_given(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    who: Any = {"authority": session.authority, "append": True}
    await rival(fs, "/log.md", "one\n")
    await shown(session, "/log.md")
    second = await rival(fs, "/log.md", "two\n")
    storage.sent.clear()

    refused = await guard_of(fs, session).write(path="/log.md", content="mine\n", if_vid=second, **who)
    bare = await guard_of(fs, session).write(path="/log.md", content="mine\n", **who)
    again = await guard_of(fs, session).write(path="/log.md", content="more\n", if_vid=bare.rows[0].vid, **who)

    refused_as_changed(refused, "/log.md")
    assert bare.success and again.success and await body(fs, "/log.md") == "two\nmine\nmore\n"
    assert storage.required("write") == [{}, {"if_vids": {"/log.md": bare.rows[0].vid}}]
    assert (await held(fs, session, "/log.md"))["/log.md"].vid is None


async def test_if_absent_is_sent_past_a_vid_the_session_holds(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    refused = await guard_of(fs, session).write(path="/a.md", content="x", if_absent=True, authority=session.authority)
    assert [error.kind for error in refused.errors] == [ErrorKind.exists]
    assert storage.required("write")[-1] == {}


async def test_a_vid_given_where_none_is_taken_is_left_to_the_gate(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    vid = await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    storage.sent.clear()
    guard: Any = guard_of(fs, session)
    for call in (
        guard.write([Entry(path="/a.md", content="x")], if_vid=vid, authority=session.authority),
        guard.write(path="/a.md", content="x", if_vid="no vid", authority=session.authority),
        guard.delete(paths=["/a.md"], if_vid=vid, authority=session.authority),
        guard.move(moves=[("/a.md", "/b.md")], if_vid=vid, authority=session.authority),
        guard.copy("/a.md", "/b.md", if_dest_vid=vid, authority=session.authority),
    ):
        assert [error.kind for error in (await call).errors] == [ErrorKind.invalid]
    assert storage.sent == []


# ---------------------------------------------------------------------------
# What the lookup costs
# ---------------------------------------------------------------------------


async def test_a_change_whose_stamps_wait_sends_no_statement_but_its_filings(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    """Guards ``sed -i``: a read and a write a moment apart, where the write would wait for the read's flush."""
    store = fs._kernel_store
    await rival(fs, "/a.md", "first")
    await store.drain()
    sent = statements_of(store)

    with flushes_held():
        [first] = await shown(session, "/a.md")
        written = await _write(session)
        again = await session.edit("/a.md", "mine", "more")
        waiting = store.waiting_behind(STAMPS, scope=session._ref.scope)
        assert written.success and again.success and besides_filing(sent) == []
        assert len(filing_reads(sent)) == 4

    assert [row["vid"] for row in waiting] == [again.rows[0].vid]
    assert storage.required()[-2:] == [{"if_vids": {"/a.md": first}}, {"if_vids": {"/a.md": written.rows[0].vid}}]


async def test_a_change_of_paths_that_are_stored_sends_one_read_of_the_key_and_one_of_the_stamps(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    paths = [f"/f{n:02d}.md" for n in range(40)]
    assert (await fs.write([Entry(path=path, content="first") for path in paths], authority=SYSTEM)).success
    await shown(session, *paths)
    store = fs._kernel_store
    await store.drain()
    sent = statements_of(store)

    written = await session.write([Entry(path=path, content="mine") for path in paths])

    assert written.success and len(filing_reads(sent)) == 2
    assert [item.sql.split()[0] for item in besides_filing(sent)] == ["SELECT", "SELECT"]


@pytest.mark.slow
async def test_ten_thousand_files_read_and_then_written_through_a_session(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    paths = [f"/bulk/f{n:05d}.md" for n in range(10_000)]
    made = await fs.write([Entry(path=path, content="first") for path in paths], parents=True, authority=SYSTEM)
    assert made.success
    await shown(session, *paths)
    store = fs._kernel_store
    assert len(await stored(fs)) == 10_000 and store.dropped == 0
    await rival(fs, paths[7_000])
    sent = statements_of(store)

    refused = await session.write([Entry(path=path, content="mine") for path in paths])

    refused_as_changed(refused, paths[7_000])
    assert [item.sql.split()[0] for item in besides_filing(sent)] == ["SELECT", "SELECT"]
    assert await body(fs, paths[0]) == "first"


async def test_a_change_is_refused_with_the_stores_fact_when_the_lookup_cannot_reach_the_store(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, monkeypatch: pytest.MonkeyPatch
) -> None:
    await rival(fs, "/a.md", "first")
    fact = classified(ErrorKind.unavailable, detail="the kernel's records cannot be reached", retryable=True)

    async def down(*_args: Any, **_kwargs: Any) -> Any:
        raise KernelStoreUnavailable(fact)

    monkeypatch.setattr(fs._kernel_store, "query", down)
    before = len(storage.sent)

    for refused in (
        await _write(session),
        await session.edit("/a.md", "first", "mine"),
        await _delete(session),
        await _move(session),
        await session.copy("/a.md", "/b.md", replace=True),
    ):
        assert refused.success is False and refused.errors == [fact]
    assert len(storage.sent) == before
    monkeypatch.undo()
    assert await body(fs, "/a.md") == "first"


async def test_a_read_is_served_and_a_change_is_refused_while_the_store_refuses_every_transaction(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read needs nothing of the store; a change must read its session's life, so it is refused whole."""
    await rival(fs, "/a.md", "first")
    store = fs._kernel_store
    fact = classified(ErrorKind.unavailable, detail="the kernel's records cannot be reached", retryable=True)

    async def down(*_args: Any, **_kwargs: Any) -> Any:
        raise KernelStoreUnavailable(fact)

    monkeypatch.setattr(store, "_transact", down)

    for _ in range(3):
        read = await session.read("/a.md")
        assert read.success and read.rows[0].content == "first"
    before = len(storage.sent)
    refused = await _write(session)
    assert refused.success is False and len(storage.sent) == before
    assert [error.model_copy(update={"source": None}) for error in refused.errors] == [fact]
    monkeypatch.undo()
    assert await body(fs, "/a.md") == "first"


async def test_a_dropped_stamp_costs_the_guard_and_never_a_refusal(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [f"/f{n}.md" for n in range(8)]
    for path in ("/warm.md", *paths):
        await rival(fs, path, "first")
    store = fs._kernel_store
    await shown(session, "/warm.md")
    await store.drain()
    monkeypatch.setattr(store._writer, "_capacity", 4)

    await shown(session, *paths)
    assert store.dropped == 4
    for path in paths:
        await rival(fs, path)
    answers = [await session.write(path=path, content="mine") for path in paths]

    assert [answer.success for answer in answers] == [True] * 4 + [False] * 4
    for answer, path in zip(answers[4:], paths[4:], strict=True):
        refused_as_changed(answer, path)


# ---------------------------------------------------------------------------
# A keyed change sent again
# ---------------------------------------------------------------------------


def _entries(*paths: str) -> list[Entry]:
    return [Entry(path=path, content="mine") for path in paths]


KEYED: dict[str, tuple[str, Callable[[AsyncSession], Awaitable[Rows[Change]]]]] = {
    "write": ("write", lambda s: s.write(path="/a.md", content="mine", request_key="k-1")),
    "write-batch": ("write", lambda s: s.write(_entries("/a.md", "/b.md"), request_key="k-1")),
    "edit": ("edit", lambda s: s.edit("/a.md", "first", "mine", request_key="k-1")),
    "edit-batch": ("edit", lambda s: s.edit(old="first", new="mine", paths=["/a.md", "/b.md"], request_key="k-1")),
    "delete": ("delete", lambda s: s.delete("/a.md", request_key="k-1")),
    "delete-batch": ("delete", lambda s: s.delete(paths=["/a.md", "/b.md"], request_key="k-1")),
    "move": ("move", lambda s: s.move("/a.md", "/x.md", request_key="k-1")),
    "move-batch": ("move", lambda s: s.move(moves=[("/a.md", "/x.md"), ("/b.md", "/y.md")], request_key="k-1")),
    "copy": ("copy", lambda s: s.copy("/s1.md", "/a.md", replace=True, request_key="k-1")),
    "copy-batch": (
        "copy",
        lambda s: s.copy(copies=[("/s1.md", "/a.md"), ("/s2.md", "/b.md")], replace=True, request_key="k-1"),
    ),
}


@pytest.mark.parametrize("case", sorted(KEYED))
async def test_a_keyed_change_sent_twice_through_a_session_is_replayed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, case: str
) -> None:
    """Guards a second send filled with the vid the first one left, which the storage refuses as another call."""
    op, send = KEYED[case]
    for path in ("/a.md", "/b.md", "/s1.md", "/s2.md"):
        await rival(fs, path, "first")
    [first] = await shown(session, "/a.md")

    once = await send(session)
    twice = await send(session)

    assert once.success and once.errors == []
    assert twice.success and [error.kind for error in twice.errors] == [ErrorKind.replayed]
    assert [str(row.path) for row in twice.rows] == [str(row.path) for row in once.rows]
    [first_send, second_send] = storage.required(op)[-2:]
    assert first_send == second_send
    [required] = first_send.values()
    assert required == {"/a.md": first}


async def test_a_keyed_change_sent_a_third_time_after_a_drain_is_replayed(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    await rival(fs, "/b.md", "first")
    [first] = await shown(session, "/a.md")
    request = request_id_of(session.authority, "k-1")

    for _ in range(3):
        moved = await session.move(moves=[("/a.md", "/x.md"), ("/b.md", "/y.md")], request_key="k-1")
        assert moved.success
        await fs._kernel_store.drain()

    assert storage.required("move") == [{"if_vids": {"/a.md": first}}] * 3
    left = await held(fs, session, "/a.md", "/b.md", "/x.md", "/y.md")
    assert left["/a.md"] == Stamp(None, request, first) and left["/b.md"] == Stamp(None, request, None)
    assert [left[path].request_key for path in ("/x.md", "/y.md")] == [request, request]
    assert [left[path].held for path in ("/x.md", "/y.md")] == [None, None]
    assert len(request) == 64


async def test_one_key_sent_through_a_session_by_two_callers_holds_the_second_to_the_stamps_vid(
    fs: AsyncVirtualFileSystem, storage: Recording
) -> None:
    ann = await fs.session("room", audience=["ann", "bob"], actor="ann")
    bob = await fs.session("room", audience=["ann", "bob"], actor="bob")
    await rival(fs, "/a.md", "first")
    [first] = await shown(ann, "/a.md")

    hers = await ann.write(path="/a.md", content="hers", request_key="k-1")
    his = await bob.write(path="/a.md", content="his", request_key="k-1")

    assert (ann.owner_id, hers.success, his.success, his.errors) == (bob.owner_id, True, True, [])
    assert storage.required("write")[-2:] == [{"if_vids": {"/a.md": first}}, {"if_vids": {"/a.md": hers.rows[0].vid}}]
    assert await body(fs, "/a.md") == "his"


async def test_a_keyed_change_that_filled_nothing_is_sent_again_with_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")

    once = await session.edit("/a.md", "first", "mine", request_key="k-3")
    twice = await session.edit("/a.md", "first", "mine", request_key="k-3")

    assert once.success and [error.kind for error in twice.errors] == [ErrorKind.replayed]
    assert storage.required("edit") == [{}, {}]
    request = request_id_of(session.authority, "k-3")
    assert await held(fs, session, "/a.md") == {"/a.md": Stamp(once.rows[0].vid, request, None)}


async def test_another_key_at_a_keyed_stamp_is_held_to_its_vid(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    once = await session.write(path="/a.md", content="mine", request_key="k-1")

    other = await session.write(path="/a.md", content="more", request_key="k-2")
    plain = await session.write(path="/a.md", content="last")

    assert other.success and plain.success
    assert storage.required("write")[-2:] == [
        {"if_vids": {"/a.md": once.rows[0].vid}},
        {"if_vids": {"/a.md": other.rows[0].vid}},
    ]


async def test_a_read_between_two_sends_of_a_key_makes_the_second_a_new_change(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    assert (await session.write(path="/a.md", content="mine", request_key="k-1")).success
    await shown(session, "/a.md")

    again = await session.write(path="/a.md", content="mine", request_key="k-1")

    assert [error.kind for error in again.errors] == [ErrorKind.invalid]


# ---------------------------------------------------------------------------
# A directory
# ---------------------------------------------------------------------------


def counted(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """How often the store is drained and asked for a record after a change, from here on."""
    store, counts = fs._kernel_store, {"drain": 0, "record_after": 0}
    drain, record_after = store.drain, store.record_after

    async def counting_drain(*args: Any, **kwargs: Any) -> Any:
        counts["drain"] += 1
        return await drain(*args, **kwargs)

    async def counting_record(*args: Any, **kwargs: Any) -> Any:
        counts["record_after"] += 1
        return await record_after(*args, **kwargs)

    monkeypatch.setattr(store, "drain", counting_drain)
    monkeypatch.setattr(store, "record_after", counting_record)
    return counts


async def test_a_move_of_a_directory_forgets_beneath_its_source(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in ("/d/a.md", "/d/sub/b.md", "/d.md", "/d0"):
        await rival(fs, path, "first")
    beside = await shown(session, "/d/a.md", "/d/sub/b.md", "/d.md", "/d0")
    counts = counted(fs, monkeypatch)

    moved = await session.move("/d", "/e")

    assert moved.success and moved.errors == [] and counts == {"drain": 1, "record_after": 1}
    monkeypatch.undo()
    left = await held(fs, session, "/d/a.md", "/d/sub/b.md", "/d.md", "/d0", "/e/a.md", "/e/sub/b.md")
    assert left == {
        "/d/a.md": Stamp(None, None, None),
        "/d/sub/b.md": Stamp(None, None, None),
        "/d.md": Stamp(beside[2], None, None),
        "/d0": Stamp(beside[3], None, None),
    }
    await rival(fs, "/d/a.md", "another file")
    assert (await session.write(path="/d/a.md", content="mine")).success
    assert storage.required("move") == [{}] and storage.required("write")[-1] == {}


async def test_a_delete_of_a_directory_forgets_what_is_beneath_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await rival(fs, "/d/a.md", "first")
    await rival(fs, "/keep.md", "first")
    [_, kept] = await shown(session, "/d/a.md", "/keep.md")
    counts = counted(fs, monkeypatch)

    deleted = await session.delete("/d")

    assert deleted.success and counts == {"drain": 1, "record_after": 1}
    monkeypatch.undo()
    assert (await session.mkdir("/d")).success
    assert (await session.write(path="/d/a.md", content="mine")).success
    assert (await held(fs, session, "/keep.md"))["/keep.md"] == Stamp(kept, None, None)


async def test_a_delete_of_files_alone_drains_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await rival(fs, "/a.md", "first")
    await rival(fs, "/b.md", "first")
    counts = counted(fs, monkeypatch)

    deleted = await session.delete(paths=["/a.md", "/b.md"])
    moved = await session.write(path="/c.md", content="mine")

    assert deleted.success and moved.success and counts == {"drain": 0, "record_after": 0}


async def test_a_failed_forgetting_is_one_warning_and_the_change_stands(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await rival(fs, "/d/a.md", "first")
    await shown(session, "/d/a.md")
    store = fs._kernel_store
    fact = classified(ErrorKind.unavailable, detail="the kernel's records cannot be reached", retryable=True)
    transact = store._transact

    async def down(fn: Any, *, writer: bool, **kwargs: Any) -> Any:
        if writer:
            raise KernelStoreUnavailable(fact)
        return await transact(fn, writer=writer, **kwargs)

    monkeypatch.setattr(store, "_transact", down)

    deleted = await session.delete("/d")

    assert deleted.success and [str(row.path) for row in deleted.rows] == ["/d"]
    assert [(error.kind, error.severity) for error in deleted.errors] == [(ErrorKind.unavailable, Severity.warning)]
    assert (await fs.stat("/d", authority=SYSTEM)).success is False


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------


async def test_write_guard_false_fills_nothing_and_still_leaves_stamps(
    fs: AsyncVirtualFileSystem, storage: Recording
) -> None:
    unheld = await fs.session("thread-7", principal="ann", write_guard=False)
    await rival(fs, "/a.md", "first")
    await shown(unheld, "/a.md")
    await rival(fs, "/a.md")
    sent = statements_of(fs._kernel_store)

    landed = await unheld.write(path="/a.md", content="mine")

    assert landed.success and storage.required("write")[-1] == {}
    assert besides_filing(sent) == [] and len(filing_reads(sent)) == 2
    held_handle = await fs.session("thread-7", principal="ann")
    assert (unheld.write_guard, held_handle.write_guard) == (False, True)
    await rival(fs, "/a.md")
    refused_as_changed(await held_handle.write(path="/a.md", content="mine"), "/a.md")
    assert storage.required("write")[-1] == {"if_vids": {"/a.md": landed.rows[0].vid}}


# A falsy value that is no bool, and a truthy one.
@pytest.mark.parametrize("value", [0, "yes"])
async def test_write_guard_is_a_bool(fs: AsyncVirtualFileSystem, value: object) -> None:
    sent = statements_of(fs._kernel_store) if fs._kernel_store.opened else None

    with pytest.raises(TypeError, match=r"^write_guard is True or False$"):
        await fs.session("thread-7", principal="ann", write_guard=value)  # ty: ignore[invalid-argument-type]

    assert not sent and fs._kernel_store.opened is False


async def test_write_guard_is_not_stored(fs: AsyncVirtualFileSystem) -> None:
    one = await fs.session("thread-7", principal="ann", write_guard=False)
    two = await fs.session("thread-7", principal="ann")

    assert (one.write_guard, two.write_guard, one.owner_id, one.id) == (False, True, two.owner_id, two.id)
    with pytest.raises(AttributeError):
        one.write_guard = True  # ty: ignore[invalid-assignment]
    columns = {column.name for table in fs._kernel_store.tables.metadata.tables.values() for column in table.columns}
    assert not {name for name in columns if "guard" in name}


# ---------------------------------------------------------------------------
# A session that ends, and one that is not stored
# ---------------------------------------------------------------------------


async def test_a_removed_sessions_waiting_stamps_are_discarded_and_none_is_stored(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    store = fs._kernel_store
    await rival(fs, "/a.md", "first")
    await store.drain()
    dropped = store.dropped

    with flushes_held():
        await shown(session, "/a.md")
        assert len(store.waiting_behind(STAMPS, scope=session._ref.scope)) == 1
        assert len(store.waiting_behind(STAMP_TRIMS, scope=session._ref.scope)) == 1
        assert await fs.remove_session(session.owner_id, session.id, authority=SYSTEM) is True
        assert store.waiting_behind(STAMPS, scope=session._ref.scope) == []
        assert store.waiting_behind(STAMP_TRIMS, scope=session._ref.scope) == []

    assert await stored(fs) == [] and store.dropped == dropped
    again = await fs.session("thread-7", principal="ann")
    await shown(again, "/a.md")
    assert len(store.waiting_behind(STAMP_TRIMS, scope=again._ref.scope)) == 1


async def test_a_session_removed_and_made_again_holds_no_stamp_of_the_old(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    assert len(await stored(fs)) == 1
    await rival(fs, "/a.md")
    assert await fs.remove_session(session.owner_id, session.id, authority=SYSTEM) is True
    assert await stored(fs) == []

    again = await fs.session("thread-7", principal="ann")
    landed = await again.write(path="/a.md", content="mine")

    assert landed.success and storage.required("write")[-1] == {}


async def test_a_handle_of_a_session_that_is_not_stored_reads_and_its_changes_are_refused_as_not_stored(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    """A change would be filed under a life no marker keeps, so it is refused before the storage is called."""
    await rival(fs, "/a.md", "first")
    await shown(session, "/a.md")
    assert await fs.remove_session(session.owner_id, session.id, authority=SYSTEM) is True
    await rival(fs, "/a.md", "theirs")
    received = len(storage.sent)

    read = await session.read("/a.md")
    written = await session.write(path="/a.md", content="mine")
    gone = await session.delete("/a.md")

    assert read.success and read.rows[0].content == "theirs"
    for refused in (written, gone):
        assert [error.kind for error in refused.errors] == [ErrorKind.not_found]
        assert SESSION_NOT_STORED in refused.errors[0].message
    assert len(storage.sent) == received and await stored(fs) == []
    assert await body(fs, "/a.md") == "theirs"


async def test_a_member_added_to_an_audience_is_held_to_what_the_session_was_shown(
    fs: AsyncVirtualFileSystem,
) -> None:
    room = await fs.session("room", audience=["ann", "bob"], actor="room-bot")
    await rival(fs, "/a.md", "first")
    await shown(room, "/a.md")
    await rival(fs, "/a.md")
    await room.audience.add_member("cy")

    wider = await fs.session("room", audience=["ann", "bob", "cy"], actor="room-bot")

    assert wider.owner_id == room.owner_id
    refused_as_changed(await wider.write(path="/a.md", content="mine"), "/a.md")


# ---------------------------------------------------------------------------
# What the guard leaves to the file system
# ---------------------------------------------------------------------------

FORWARDED: tuple[Op, ...] = (
    "stat",
    "versions",
    "ls",
    "glob",
    "grep",
    "search",
    "traverse",
    "mkdir",
    "mkedge",
    "rmedge",
)
RIGHTS: tuple[Op, ...] = ("grant", "revoke", "grants")


@pytest.mark.parametrize("op", [*FORWARDED, *RIGHTS])
async def test_every_other_verb_of_a_line_is_the_file_systems_own(op: Op) -> None:
    """Guards a verb of a line that the guard answers itself, or sends with another caller."""
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    session = await fs.session("thread-7", principal="ann")
    guard = fs._guarded(session._ref, write_guard=True, turn_number=NO_TURN)

    direct = await getattr(fs, op)(**CALLS[op], authority=session.authority)
    through = await getattr(guard, op)(**CALLS[op], authority=session.authority)

    assert through == direct and len(storage.calls) == 2
    assert storage.calls[0] == storage.calls[1] and storage.authorities == [session.authority] * 2
    await fs.close()


def test_the_guard_answers_every_verb_a_line_can_ask() -> None:
    asked = {name for name in vars(Router) if not name.startswith("_")}
    line_only = {*LINE_METHODS, "hop_budget", "keeps_homes"}
    assert asked == {"read", "write", "edit", "delete", "move", "copy", "chmod", *FORWARDED, *RIGHTS, *line_only}
    assert asked <= set(vars(SessionGuard))


async def outcome(call: Awaitable[Any]) -> Any:
    """What *call* answered, or the type and words of what it raised."""
    try:
        return await call
    except Exception as raised:
        return (type(raised), str(raised))


async def test_what_is_no_path_and_no_entry_is_left_to_the_gate(fs: AsyncVirtualFileSystem) -> None:
    """Guards a guard that raises on, or answers for, an argument the file system's own gate refuses."""
    session = await fs.session("thread-7", principal="ann")
    who: Any = {"authority": session.authority}
    odd: Any = [
        ("write", {"entries": 5}),
        ("write", {"entries": "ab"}),
        ("write", {"path": 5, "content": "x"}),
        ("write", {"entries": [5, Entry(path="/d", kind="directory")]}),
        ("edit", {"paths": "/a.md", "old": "a", "new": "b"}),
        ("edit", {"path": None, "old": "a", "new": "b"}),
        ("delete", {"paths": 5}),
        ("delete", {"paths": [5, None]}),
        ("move", {"moves": "ab"}),
        ("move", {"moves": 5}),
        ("move", {"moves": [("/a.md",), 5, ("/a.md", 5)]}),
        ("copy", {"src": 5, "dest": None, "replace": True}),
        ("write", {"path": "/a.md", "content": "x", "request_key": 5}),
        ("write", {"path": "/a.md", "content": "x", "request_key": "\n"}),
    ]

    for op, asked in odd:
        direct = await outcome(getattr(fs, op)(**asked, **who))
        through = await outcome(getattr(session, op)(**asked))
        assert through == direct, (op, asked)


async def test_entries_read_from_an_iterator_are_held_like_a_list(
    fs: AsyncVirtualFileSystem, session: AsyncSession, storage: Recording
) -> None:
    await rival(fs, "/a.md", "first")
    [first] = await shown(session, "/a.md")
    await rival(fs, "/a.md")

    refused = await session.write(Entry(path=path, content="mine") for path in ("/a.md", "/b.md"))

    refused_as_changed(refused, "/a.md")
    assert storage.required("write")[-1] == {"if_vids": {"/a.md": first}}
    assert await body(fs, "/b.md") is None


@pytest.mark.parametrize("op", ["write", "edit", "delete", "move"])
async def test_a_path_that_is_not_unicode_is_answered_as_the_file_system_answers_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession, op: str
) -> None:
    """Guards a lone surrogate sent to the store as a stamp's path, raised out of a verb as an encoding error."""
    bad = "/\ud800"
    calls: dict[str, Any] = {
        "write": lambda: session.write(path=bad, content="mine"),
        "edit": lambda: session.edit(path=bad, old="a", new="b"),
        "delete": lambda: session.delete(bad),
        "move": lambda: session.move(bad, "/there.md"),
    }

    refused = await calls[op]()

    assert [error.kind for error in refused.errors] == [ErrorKind.invalid]
