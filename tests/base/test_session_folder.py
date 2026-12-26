"""A session's folder: made by ``fs.session``, reached only through its session, and ended with it.

Every count is of statements a storage or the kernel's store sent, rows
standing, or calls made, and none reads a clock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select

from tests.support.base_doubles import RecorderStorage
from tests.support.statements import recorded
from vfs import session_temp_path
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import MountError, VFSError
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.results import ErrorKind, classified, refused
from vfs.session_folders import SESSION_FOLDER_SLICE
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.results import Outcome, ResultError
    from vfs.session import AsyncSession

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
THROUGH_NONE = "this call was made through no session, and a temporary directory is reached only through its session"


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    yield kernel
    await kernel.close()


def root_of(fs: AsyncVirtualFileSystem) -> InMemoryStorage:
    storage = fs.mounts()[0].storage
    assert isinstance(storage, InMemoryStorage)
    return storage


async def standing(fs: AsyncVirtualFileSystem, path: str = "/tmp") -> list[tuple[str, bool, str | None]]:
    """Every row at or beneath *path* in the root storage: its path, whether it is deleted, and its life."""
    storage = root_of(fs)
    entry = storage._host.tables.entry
    within = (entry.c.path == path) | ((entry.c.path > path + "/") & (entry.c.path < path + "0"))
    read = select(entry.c.path, entry.c.deleted_at, entry.c.external_id).where(within).order_by(entry.c.path)
    async with storage._host.session_factory() as session:
        return [(row.path, row.deleted_at is not None, row.external_id) for row in await session.execute(read)]


def kinds(result: Outcome) -> list[str]:
    return [error.kind for error in result.errors]


def temp_path_of(result: Outcome) -> object:
    return (result.errors[0].data or {})["temp_path"]


async def life_of_row(fs: AsyncVirtualFileSystem, id: str) -> str:
    sessions = fs._kernel_store.tables.sessions

    async def read(transaction: Any) -> str:
        return (await transaction.execute(select(sessions.c.life).where(sessions.c.id == id))).scalar_one()

    return await fs._kernel_store.query(read)


def one_error(raised: pytest.ExceptionInfo[VFSError]) -> Any:
    """The one error of the result a raised call carries."""
    assert raised.value.result is not None
    [error] = raised.value.result.errors
    return error


async def filled(session: AsyncSession, count: int = 3) -> None:
    for n in range(count):
        assert (await session.write(path=f"{session.temp_path}/d/f{n}.txt", content=f"body {n}", parents=True)).success


# ---------------------------------------------------------------------------
# The folder's path, and the make
# ---------------------------------------------------------------------------


async def test_a_session_is_given_its_folder_and_reads_and_writes_there(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("c", principal="ann")

    assert session.temp_path == "/tmp/ann/c" == session_temp_path(session.owner_id, session.id)
    assert session.authority.session_folder == "/tmp/ann/c"
    assert await standing(fs) == [
        ("/tmp", False, None),
        ("/tmp/ann", False, None),
        ("/tmp/ann/c", False, await life_of_row(fs, "c")),
    ]
    assert (await session.write(path="/tmp/ann/c/a.txt", content="kept")).success
    assert (await session.read("/tmp/ann/c/a.txt")).rows[0].content == "kept"
    assert [str(row.path) for row in (await session.ls("/tmp")).rows] == ["/tmp/ann"]
    assert [str(row.path) for row in (await session.ls("/tmp/ann")).rows] == ["/tmp/ann/c"]


async def test_the_system_authoritys_session_and_an_audiences_have_folders(fs: AsyncVirtualFileSystem) -> None:
    system = await fs.session("s", authority=SYSTEM)
    room = await fs.session("r", audience=["ann", "bob"], actor="bot")

    assert system.temp_path == "/tmp/system/s"
    assert room.temp_path == f"/tmp/{room.owner_id}/r" and room.owner_id.startswith("audience:")
    assert (await room.write(path=f"{room.temp_path}/a.txt", content="shared")).success
    again = await fs.session("r", audience=["bob", "ann"], actor="other")
    assert (await again.read(f"{room.temp_path}/a.txt")).rows[0].content == "shared"


async def test_a_second_call_for_a_session_reads_its_folder_once_and_writes_nothing(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Guards a call every request makes that makes its folder again, or reads the store for it."""
    await fs.session("c", principal="ann")
    await fs._kernel_store.drain()
    sent = recorded(root_of(fs))

    again = await fs.session("c", principal="ann")

    assert again.temp_path == "/tmp/ann/c"
    statements = [text for text in sent if not text.upper().startswith(("BEGIN", "COMMIT", "ROLLBACK"))]
    assert len(statements) == 1 and statements[0].upper().startswith("SELECT"), statements


async def test_a_root_that_keeps_no_folders_gives_no_temp_path() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())

    session = await fs.session("c", principal="ann")

    assert session.temp_path is None and session.authority.session_folder is None
    assert session.authority == ANN
    await fs.close()


def test_the_synchronous_handle_has_the_same_folder() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        session = fs.session("c", principal="ann")

        assert session.temp_path == "/tmp/ann/c"
        assert session.write(path="/tmp/ann/c/a.txt", content="kept").success


# ---------------------------------------------------------------------------
# Who reaches a folder
# ---------------------------------------------------------------------------


async def test_a_folder_is_reached_through_its_session_alone_and_the_refusal_names_the_callers_own(
    fs: AsyncVirtualFileSystem,
) -> None:
    first = await fs.session("s1", principal="ann")
    second = await fs.session("s2", principal="ann")
    other = await fs.session("s1", principal="bob")
    assert (await first.write(path="/tmp/ann/s1/a.txt", content="secret")).success

    through_none = await fs.read("/tmp/ann/s1/a.txt", authority=ANN)
    through_another = await second.read("/tmp/ann/s1/a.txt")
    of_another = await other.read("/tmp/ann/s1/a.txt")

    for answer in (through_none, through_another, of_another):
        assert kinds(answer) == [ErrorKind.not_found] and not answer.rows
    assert through_none.errors[0].message.endswith(THROUGH_NONE)
    assert temp_path_of(through_none) is None
    assert through_another.errors[0].message.endswith("the temporary directory of this session is /tmp/ann/s2")
    assert temp_path_of(through_another) == "/tmp/ann/s2"
    assert temp_path_of(of_another) == "/tmp/bob/s1"
    assert kinds(await fs.ls("/tmp", authority=ANN)) == [ErrorKind.not_found]
    assert [str(row.path) for row in (await fs.read("/tmp/ann/s1/a.txt", authority=SYSTEM)).rows]


async def test_a_refusal_inside_the_callers_own_folder_carries_no_sentence(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("c", principal="ann")

    missing = await session.read("/tmp/ann/c/never.txt")

    assert kinds(missing) == [ErrorKind.not_found]
    assert "temporary directory" not in missing.errors[0].message
    assert "temp_path" not in (missing.errors[0].data or {})


async def test_a_session_changes_what_is_in_its_folder_and_never_the_folder(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("c", principal="ann")
    await filled(session)

    assert (await session.delete("/tmp/ann/c/d/f0.txt")).success
    assert (await session.move("/tmp/ann/c/d/f1.txt", "/tmp/ann/c/moved.txt")).success
    for path in ("/tmp/ann/c", "/tmp/ann", "/tmp"):
        assert kinds(await session.delete(path)) == [ErrorKind.permission_denied], path
    assert set(kinds(await session.move("/tmp/ann/c", "/tmp/ann/d"))) == {ErrorKind.permission_denied}
    assert kinds(await session.mkdir("/tmp/ann/other")) == [ErrorKind.permission_denied]
    assert kinds(await session.mkdir("/tmp/bob")) == [ErrorKind.permission_denied]
    assert len([row for row in await standing(fs, "/tmp/ann/c") if not row[1]]) == 1 + 1 + 2


# One gate serves every rights operation and every path, so each operation is asked once and each path once.
@pytest.mark.parametrize(
    ("verb", "path"),
    [
        *[(verb, "/tmp/ann") for verb in ("grant", "revoke", "set_posture", "grants")],
        *[("grant", path) for path in ("/tmp", "/tmp/ann/c", "/tmp/ann/c/a.txt", "/tmp/never")],
    ],
)
async def test_no_right_is_stored_at_or_beneath_tmp(fs: AsyncVirtualFileSystem, verb: str, path: str) -> None:
    session = await fs.session("c", principal="ann")
    calls: dict[str, Any] = {
        "grant": lambda who: who.grant(path, "bob", "read"),
        "revoke": lambda who: who.revoke(path, "bob"),
        "set_posture": lambda who: who.set_posture(path, "read"),
        "grants": lambda who: who.grants(path),
    }
    sent = recorded(root_of(fs))

    refused = [await calls[verb](session), await getattr(fs, verb)(*_rights_arguments(verb, path), authority=SYSTEM)]

    for answer in refused:
        assert kinds(answer) == [ErrorKind.invalid]
        assert "no right is stored at or beneath /tmp: a session's folder is reached through its session" in (
            answer.errors[0].message
        )
    assert sent == []


def _rights_arguments(verb: str, path: str) -> tuple[Any, ...]:
    return {"grant": (path, "bob", "read"), "revoke": (path, "bob"), "set_posture": (path, "read"), "grants": (path,)}[
        verb
    ]


@pytest.mark.parametrize("path", ["/tmp", "/tmp/data", "/tmp/ann/c/data"])
async def test_no_storage_is_mounted_at_or_beneath_tmp(fs: AsyncVirtualFileSystem, path: str) -> None:
    sent = recorded(root_of(fs))

    with pytest.raises(MountError, match="no storage is mounted at or beneath /tmp") as refused:
        await fs.add_mount(InMemoryStorage(name="data"), path, parents=True, authority=SYSTEM)

    assert refused.value.result is not None
    assert kinds(refused.value.result) == [ErrorKind.invalid]
    assert "every session's folder is kept in the root storage" in str(refused.value)
    assert sent == [] and [str(mount.path) for mount in fs.mounts()] == ["/"]


# ---------------------------------------------------------------------------
# The end of a folder
# ---------------------------------------------------------------------------


async def test_a_mounts_own_tmp_is_an_ordinary_directory(fs: AsyncVirtualFileSystem) -> None:
    """Guards a seal that follows the name ``tmp`` into a mount, where no session's folder is kept."""
    await fs.add_mount(InMemoryStorage(), "/m", authority=SYSTEM)
    assert (await fs.grant("/m", "ann", "read_write", authority=SYSTEM)).success

    written = await fs.write(path="/m/tmp/notes.txt", content="plain", parents=True, authority=ANN)

    assert written.success
    assert (await fs.read("/m/tmp/notes.txt", authority=ANN)).rows[0].content == "plain"


async def test_a_removed_session_leaves_no_row_of_its_folder_and_its_handle_finds_none(
    fs: AsyncVirtualFileSystem,
) -> None:
    session = await fs.session("c", principal="ann")
    kept = await fs.session("kept", principal="ann")
    await filled(session)
    assert (await session.delete("/tmp/ann/c/d/f0.txt")).success

    assert await fs.remove_session("ann", "c", authority=SYSTEM) is True

    assert await standing(fs, "/tmp/ann/c") == []
    assert [path for path, _gone, _life in await standing(fs)] == ["/tmp", "/tmp/ann", "/tmp/ann/kept"]
    assert kinds(await session.read("/tmp/ann/c/d/f1.txt")) == [ErrorKind.not_found]
    assert kinds(await session.write(path="/tmp/ann/c/new.txt", content="x")) == [ErrorKind.not_found]
    with_parents = await session.write(path="/tmp/ann/c/e/new.txt", content="x", parents=True)
    assert kinds(with_parents) == [ErrorKind.not_found]
    assert "temporary directory" not in (await session.read("/tmp/ann/c/d/f1.txt")).errors[0].message
    assert (await kept.write(path="/tmp/ann/kept/a.txt", content="x")).success


async def test_the_owners_directory_goes_with_its_last_folder_and_tmp_stays(fs: AsyncVirtualFileSystem) -> None:
    await fs.session("c", principal="ann")

    assert await fs.remove_session("ann", "c", authority=SYSTEM) is True

    assert await standing(fs) == [("/tmp", False, None)]


async def test_a_name_made_again_is_given_an_empty_folder_of_its_own_life(fs: AsyncVirtualFileSystem) -> None:
    first = await fs.session("c", principal="ann")
    await filled(first)
    old_life = await life_of_row(fs, "c")
    assert await fs.remove_session("ann", "c", authority=SYSTEM) is True

    again = await fs.session("c", principal="ann")

    new_life = await life_of_row(fs, "c")
    assert new_life != old_life
    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, new_life)]
    assert kinds(await again.read("/tmp/ann/c/d/f1.txt")) == [ErrorKind.not_found]
    assert (await first.write(path="/tmp/ann/c/a.txt", content="through the old handle")).success


async def test_a_directory_of_no_life_at_a_sessions_path_is_ended_and_the_session_is_given_its_own(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Guards a name no session can be made under once the system authority made a directory at its folder's path."""
    assert (await fs.write(path="/tmp/ann/c/old.txt", content="old", parents=True, authority=SYSTEM)).success
    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, None), ("/tmp/ann/c/old.txt", False, None)]

    session = await fs.session("c", principal="ann")

    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, await life_of_row(fs, "c"))]
    assert (await session.write(path="/tmp/ann/c/new.txt", content="x")).success


async def test_a_removal_ends_a_directory_of_no_life_that_stands_at_its_sessions_path(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Guards a removed name left closing for good by a folder the system authority deleted and made again."""
    await fs.session("c", principal="ann")
    assert (await fs.delete("/tmp/ann/c", authority=SYSTEM)).success
    assert (await fs.mkdir("/tmp/ann/c", authority=SYSTEM)).success

    assert await fs.remove_session("ann", "c", authority=SYSTEM) is True

    assert await standing(fs) == [("/tmp", False, None)]
    again = await fs.session("c", principal="ann")
    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, await life_of_row(fs, "c"))]
    assert again.temp_path == "/tmp/ann/c"


async def test_a_call_that_opened_a_life_since_ended_never_ends_the_folder_of_the_name_made_again(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Mutant: end a folder of another life with no read of the store, and a late call deletes a live folder."""
    await fs.session("c", principal="ann")
    late = await fs._open_session(ANN, "c")
    assert await fs.remove_session("ann", "c", authority=SYSTEM) is True
    again = await fs.session("c", principal="ann")
    await filled(again)
    before = await standing(fs, "/tmp/ann/c")

    assert await fs._folder_stands(root_of(fs), late, "/tmp/ann/c") is False

    assert await standing(fs, "/tmp/ann/c") == before and len(before) == 5


async def test_a_folder_made_for_a_session_removed_meanwhile_is_ended_by_the_call_that_made_it(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Mutant: keep the folder with no read of the store after the make, and a removed session leaves a folder."""
    late = await fs._open_session(ANN, "c")
    assert await fs.remove_session("ann", "c", authority=SYSTEM) is True

    assert await fs._folder_stands(root_of(fs), late, "/tmp/ann/c") is False

    assert await standing(fs, "/tmp/ann/c") == []


async def test_a_folder_of_an_ended_life_is_ended_before_the_sessions_own_is_made(fs: AsyncVirtualFileSystem) -> None:
    """Guards a session handed the folder, or the trash, of an earlier life of its name."""
    root = root_of(fs)
    ended = "e" * 26
    assert await root.make_session_folder("/tmp/ann/c", life=ended) == ended
    old = ANN.in_session("/tmp/ann/c")  # the handle of the ended life
    assert (await fs.write(path="/tmp/ann/c/old.txt", content="of the ended life", authority=old)).success
    assert (await fs.write(path="/tmp/ann/c/gone.txt", content="deleted by the ended life", authority=old)).success
    assert (await fs.delete("/tmp/ann/c/gone.txt", authority=old)).success

    session = await fs.session("c", principal="ann")

    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, await life_of_row(fs, "c"))]
    assert kinds(await session.read("/tmp/ann/c/old.txt")) == [ErrorKind.not_found]
    assert kinds(await session.restore("/trash/tmp/ann/c/gone.txt")) == [ErrorKind.not_found]


async def test_deleted_rows_of_an_ended_folder_are_purged_before_a_folder_is_made(fs: AsyncVirtualFileSystem) -> None:
    root = root_of(fs)
    ended = "e" * 26
    assert await root.make_session_folder("/tmp/ann/c", life=ended) == ended
    assert (await fs.write(path="/tmp/ann/c/old.txt", content="x", authority=SYSTEM)).success
    assert (await root.delete_session_folder("/tmp/ann/c", life=ended)).success

    session = await fs.session("c", principal="ann")

    assert session.temp_path == "/tmp/ann/c"
    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, await life_of_row(fs, "c"))]


async def test_the_ending_spares_the_folder_of_the_life_that_stands(fs: AsyncVirtualFileSystem) -> None:
    """Guards an ending run late, past the grace, that takes the folder of a session made again under the name."""
    session = await fs.session("c", principal="ann")
    await filled(session)
    before = await standing(fs)

    not_ended = await fs._end_session_folders([("ann", "c"), ("ann", "never")])

    assert not_ended == frozenset()
    assert await standing(fs) == before


async def test_the_ending_removes_a_folder_in_slices_and_answers_no_name(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = root_of(fs)
    ended = "e" * 26
    assert await root.make_session_folder("/tmp/ann/c", life=ended) == ended
    for n in range(7):
        assert (await fs.write(path=f"/tmp/ann/c/f{n}.txt", content="x", authority=SYSTEM)).success
    limits: list[int] = []
    purge = root.purge_session_folder

    async def counted(path: str, *, limit: int) -> Any:
        limits.append(limit)
        return await purge(path, limit=min(limit, 3))

    monkeypatch.setattr(root, "purge_session_folder", counted)

    assert await fs._end_session_folders([("ann", "c")]) == frozenset()

    assert await standing(fs) == [("/tmp", False, None)]
    assert limits == [SESSION_FOLDER_SLICE] * 3 + [1]


async def test_an_ending_the_storage_refuses_answers_its_name_and_raises_when_it_ended_none(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = root_of(fs)
    for id in ("a", "b"):
        assert await root.make_session_folder(f"/tmp/ann/{id}", life="e" * 26) == "e" * 26
    delete = root.delete_session_folder
    refusing = {"/tmp/ann/b"}

    async def refuse_some(folder: str, *, life: str) -> Any:
        if folder in refusing:

            async def away(*_args: object, **_kwargs: object) -> None:
                raise OSError("the database is away")

            with monkeypatch.context() as patched:
                patched.setattr(root._host, "with_retry", away)
                return await delete(folder, life=life)
        return await delete(folder, life=life)

    monkeypatch.setattr(root, "delete_session_folder", refuse_some)

    assert await fs._end_session_folders([("ann", "a"), ("ann", "b")]) == frozenset({("ann", "b")})
    with pytest.raises(VFSError, match="the database is away"):
        await fs._end_session_folders([("ann", "b")])
    refusing.clear()
    assert await fs._end_session_folders([("ann", "b")]) == frozenset()
    assert await standing(fs) == [("/tmp", False, None)]


async def test_a_session_removed_under_every_run_of_its_make_is_answered_unavailable(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs: list[str] = []

    async def never(_keeper: object, _opened: object, folder: str, _op: str) -> bool:
        runs.append(folder)
        return False

    monkeypatch.setattr(fs, "_folder_stands", never)

    with pytest.raises(VFSError, match="the session was removed while its folder was being made") as raised:
        await fs.session("c", principal="ann")

    assert runs == ["/tmp/ann/c", "/tmp/ann/c"]
    error = one_error(raised)
    assert (error.kind, error.retryable) == (ErrorKind.unavailable, True)


async def test_a_storage_that_cannot_read_a_folders_life_fails_the_make_of_its_session_with_its_fact(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    fact = classified(ErrorKind.backend_unavailable, detail="the database is away")

    async def away(_folder: str) -> ResultError:
        return fact

    monkeypatch.setattr(root_of(fs), "session_folder_life", away)

    with pytest.raises(VFSError) as raised:
        await fs.session("c", principal="ann")

    assert one_error(raised) == fact


def away_store(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> ResultError:
    """Make every read of the kernel's store fail with one fact, which is returned."""
    fact = classified(ErrorKind.backend_unavailable, detail="the root database is away")

    async def down(_run: object) -> None:
        raise KernelStoreUnavailable(fact)

    monkeypatch.setattr(fs._kernel_store, "query", down)
    return fact


async def test_a_store_that_cannot_say_which_life_stands_raises_its_fact_and_ends_no_folder(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    await fs.session("c", principal="ann")
    late = await fs._open_session(ANN, "c")
    other = late._replace(life="e" * 26)  # a call that opened a life other than the folder's
    before = await standing(fs)
    fact = away_store(fs, monkeypatch)

    with pytest.raises(VFSError) as raised:
        await fs._folder_stands(root_of(fs), other, "/tmp/ann/c")

    assert one_error(raised) == fact
    monkeypatch.undo()
    assert await standing(fs) == before


async def test_an_ending_stops_at_a_store_that_cannot_be_read_and_answers_every_name(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = root_of(fs)
    assert await root.make_session_folder("/tmp/ann/c", life="e" * 26) == "e" * 26
    fact = away_store(fs, monkeypatch)

    with pytest.raises(VFSError) as raised:
        await fs._end_session_folders([("ann", "c")])

    assert one_error(raised).message == fact.message
    monkeypatch.undo()
    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, "e" * 26)]


async def test_an_ending_stops_at_a_storage_that_cannot_read_a_folders_life(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = root_of(fs)
    assert await root.make_session_folder("/tmp/ann/c", life="e" * 26) == "e" * 26
    fact = classified(ErrorKind.backend_unavailable, detail="the database is away")

    async def away(_folder: str) -> ResultError:
        return fact

    monkeypatch.setattr(root, "session_folder_life", away)

    with pytest.raises(VFSError, match="the database is away"):
        await fs._end_session_folders([("ann", "c")])

    monkeypatch.undo()
    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, "e" * 26)]


async def test_a_purge_the_storage_refuses_ends_the_slices_and_answers_its_error(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = root_of(fs)
    fact = classified(ErrorKind.backend_unavailable, detail="the database is away")
    calls: list[int] = []

    async def refuse(_path: str, *, limit: int) -> Any:
        calls.append(limit)
        return refused("delete", fact), "deleted_rows"

    monkeypatch.setattr(root, "purge_session_folder", refuse)

    assert await fs._purge_path(root, "/tmp/ann/c", 5) is fact
    assert calls == [5]


async def test_a_folder_made_under_an_ending_is_read_once_more_and_spared_when_its_life_stands(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards an ending that answers a name not ended, or ends its folder, when a session is made beside it."""
    root = root_of(fs)
    assert await root.make_session_folder("/tmp/ann/c", life="e" * 26) == "e" * 26
    delete = root.delete_session_folder
    made: list[AsyncSession] = []

    async def made_again(folder: str, *, life: str) -> Any:
        deleted = await delete(folder, life=life)
        if not made:
            assert (await root.purge_session_folder(folder, limit=SESSION_FOLDER_SLICE))[1] == "empty"
            made.append(await fs.session("c", principal="ann"))
        return deleted

    monkeypatch.setattr(root, "delete_session_folder", made_again)

    assert await fs._end_session_folders([("ann", "c")]) == frozenset()

    assert await standing(fs, "/tmp/ann/c") == [("/tmp/ann/c", False, await life_of_row(fs, "c"))]


# ---------------------------------------------------------------------------
# A named caller's retention pass
# ---------------------------------------------------------------------------


async def deleted_file(fs: AsyncVirtualFileSystem, path: str) -> None:
    assert (await fs.write(path=path, content="x", parents=True, authority=SYSTEM)).success
    assert (await fs.delete(path, authority=SYSTEM)).success


async def test_a_named_callers_retention_on_an_open_root_runs_after_the_first_session() -> None:
    """Guards the posture row at /tmp read as a root that is not open, which refuses every named caller's pass."""
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(trash_days=0))
    try:
        assert (await kernel.set_posture("/", "read_write", authority=SYSTEM)).success
        await deleted_file(kernel, "/docs/a.txt")
        before = await kernel.destroy(authority=ANN)
        assert before.success and len(before.rows) == 1

        await kernel.session("c", principal="ann")
        await deleted_file(kernel, "/docs/b.txt")
        after = await kernel.destroy(authority=ANN)

        assert after.success, after.errors
        assert [str(row.path) for row in after.rows] == ["/trash/docs/b.txt"]
    finally:
        await kernel.close()


async def test_a_named_callers_retention_leaves_a_sessions_expired_trash_and_the_systems_takes_it() -> None:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(trash_days=0))
    try:
        assert (await kernel.set_posture("/", "read_write", authority=SYSTEM)).success
        session = await kernel.session("c", principal="ann")
        assert (await session.write(path="/tmp/ann/c/t.txt", content="x")).success
        assert (await session.delete("/tmp/ann/c/t.txt")).success
        await deleted_file(kernel, "/docs/a.txt")

        named = await kernel.destroy(authority=ANN)

        assert named.success, named.errors
        assert [str(row.path) for row in named.rows] == ["/trash/docs/a.txt"]
        assert [row[0] for row in await standing(kernel, "/tmp/ann/c") if row[1]] == ["/tmp/ann/c/t.txt"]
        system = await kernel.destroy(authority=SYSTEM)
        assert [str(row.path) for row in system.rows] == ["/trash/tmp/ann/c/t.txt"]
        assert not [row for row in await standing(kernel, "/tmp/ann/c") if row[1]]
    finally:
        await kernel.close()
