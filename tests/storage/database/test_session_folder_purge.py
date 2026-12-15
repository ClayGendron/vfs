"""A keeper's five members: a folder's life, its make, its delete by a life, and its purge in slices."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import func, select

from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import Change, ErrorKind, ResultError, Rows, classified, refused
from vfs.storage import SupportsSessionFolders
from vfs.storage.backends.database import backend
from vfs.storage.backends.database.judgements import Judged
from vfs.storage.backends.database.session_folders import claim_folder
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
FOLDER = "/tmp/ann/s1"
LIFE = "a" * 26
OTHER_LIFE = "b" * 26


@pytest.fixture
async def keeper() -> AsyncIterator[InMemoryStorage]:
    storage = InMemoryStorage()
    storage.keep_session_folders()
    yield storage
    await storage.close()


async def rows_at(storage: DatabaseStorage, path: str) -> list[tuple[str, bool, str | None, int]]:
    """Every row at or beneath *path*, live or deleted: its path, whether it is deleted, its life and its label."""
    entry = storage._host.tables.entry
    beneath = (entry.c.path > path + "/") & (entry.c.path < path + "0")
    statement = (
        select(entry.c.path, entry.c.deleted_at, entry.c.external_id, entry.c.everyone_level)
        .where((entry.c.path == path) | beneath)
        .order_by(entry.c.path, entry.c.deleted_at)
    )
    async with storage._host.session_factory() as session:
        found = (await session.execute(statement)).all()
    return [(row.path, row.deleted_at is not None, row.external_id, row.everyone_level) for row in found]


async def postures_at_tmp(storage: DatabaseStorage) -> list[tuple[str, str | None]]:
    listed = await storage.grants(path=Path("/tmp"), authority=SYSTEM)
    assert listed.grants is not None
    return [(grant.principal_id, grant.level) for grant in listed.grants if grant.path_prefix == "/tmp"]


async def made(storage: DatabaseStorage, folder: str = FOLDER, life: str = LIFE) -> None:
    assert await storage.make_session_folder(folder, life=life) == life


async def filled(storage: DatabaseStorage, count: int, folder: str = FOLDER) -> None:
    entries = [Entry(path=Path(f"{folder}/d{n % 7}/f{n:05d}.txt"), content=f"body {n}") for n in range(count)]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success


async def purged(storage: DatabaseStorage, path: str, limit: int) -> tuple[int, str]:
    removed, left = await storage.purge_session_folder(path, limit=limit)
    assert removed.success, removed.errors
    return len(removed.rows), left


# ---------------------------------------------------------------------------
# The protocol
# ---------------------------------------------------------------------------


def test_a_database_storage_is_a_keeper() -> None:
    assert isinstance(InMemoryStorage(), SupportsSessionFolders)


# ---------------------------------------------------------------------------
# The make and the life
# ---------------------------------------------------------------------------


async def test_a_make_writes_tmp_the_owners_directory_and_the_folder_with_its_life(keeper: InMemoryStorage) -> None:
    assert await keeper.session_folder_life(FOLDER) is None

    assert await keeper.make_session_folder(FOLDER, life=LIFE) == LIFE

    assert await keeper.session_folder_life(FOLDER) == LIFE
    assert await rows_at(keeper, "/tmp") == [
        ("/tmp", False, None, 0),
        ("/tmp/ann", False, None, 0),
        (FOLDER, False, LIFE, 0),
    ]
    assert await postures_at_tmp(keeper) == [(EVERYONE_NAME, "none")]


async def test_a_second_folder_is_made_in_one_transaction_of_at_most_three_rows(keeper: InMemoryStorage) -> None:
    await made(keeper)
    statements = recorded(keeper)

    assert await keeper.make_session_folder("/tmp/ann/s2", life=OTHER_LIFE) == OTHER_LIFE
    assert await keeper.make_session_folder("/tmp/zed/z1", life=LIFE) == LIFE

    begins = [text for text in statements if text.upper().startswith("BEGIN")]
    assert len(begins) == 2, statements
    assert len(await rows_at(keeper, "/tmp")) == 6
    assert await postures_at_tmp(keeper) == [(EVERYONE_NAME, "none")]


async def test_a_make_over_a_live_folder_writes_nothing_and_answers_its_life(keeper: InMemoryStorage) -> None:
    await made(keeper)
    before = await rows_at(keeper, "/tmp")

    assert await keeper.make_session_folder(FOLDER, life=OTHER_LIFE) == LIFE

    assert await rows_at(keeper, "/tmp") == before


async def test_a_claim_never_writes_over_the_life_a_folder_carries(keeper: InMemoryStorage) -> None:
    """Mutant: claim a folder whatever it carries, and the loser of a race writes its life over the winner's."""
    await made(keeper)
    entry = keeper._host.tables.entry

    async with keeper._host.session_factory() as session, session.begin():
        await claim_folder(session, entry, FOLDER, OTHER_LIFE)

    assert await keeper.session_folder_life(FOLDER) == LIFE


async def test_a_folder_is_made_only_where_no_row_stands_at_or_beneath_its_path(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 3)
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success
    assert await keeper.session_folder_life(FOLDER) is None

    assert await keeper.make_session_folder(FOLDER, life=OTHER_LIFE) is None

    assert all(deleted for _path, deleted, _life, _level in await rows_at(keeper, FOLDER))
    while (await purged(keeper, FOLDER, 2))[1] == "deleted_rows":
        pass
    assert await keeper.make_session_folder(FOLDER, life=OTHER_LIFE) == OTHER_LIFE


async def test_a_row_written_beneath_tmp_is_labelled_none(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 2)

    assert {level for _path, _deleted, _life, level in await rows_at(keeper, "/tmp")} == {0}


async def test_a_storage_failure_of_a_folder_read_or_make_is_classified_and_returned(
    keeper: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await made(keeper)

    async def away(*_args: object, **_kwargs: object) -> None:
        raise OSError("the database is away")

    monkeypatch.setattr(keeper._host, "with_retry", away)

    found = await keeper.session_folder_life(FOLDER)
    remade = await keeper.make_session_folder("/tmp/ann/s2", life=OTHER_LIFE)

    for answer in (found, remade):
        assert isinstance(answer, ResultError)
        assert "the database is away" in answer.message
    removed, left = await keeper.purge_session_folder(FOLDER, limit=5)
    assert (removed.success, left) == (False, "deleted_rows")


async def test_a_folder_read_on_a_storage_that_is_not_ready_answers_its_refusal(
    keeper: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    refusal = classified(ErrorKind.unavailable, detail="the schema is of another format")

    async def not_ready() -> ResultError:
        return refusal

    monkeypatch.setattr(keeper._host, "ensure_ready", not_ready)

    assert await keeper.session_folder_life(FOLDER) is refusal


async def test_a_first_make_that_cannot_seal_tmp_answers_the_seals_refusal_and_makes_no_folder(
    keeper: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    refusal = classified(ErrorKind.unavailable, detail="the database is away")

    async def refuse(**_kwargs: object) -> Rows[Change]:
        return refused("mkdir", refusal)

    monkeypatch.setattr(keeper, "mkdir", refuse)

    assert await keeper.make_session_folder(FOLDER, life=LIFE) is refusal

    monkeypatch.undo()
    assert await rows_at(keeper, "/tmp") == []


async def test_a_make_that_finds_no_posture_after_the_seal_answers_unavailable(
    keeper: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a make that loops, or makes a folder under an open ``/tmp``, when the posture is removed beside it."""

    async def seals_nothing() -> None:
        return None

    monkeypatch.setattr(keeper, "_seal_tmp", seals_nothing)

    answer = await keeper.make_session_folder(FOLDER, life=LIFE)

    assert isinstance(answer, ResultError)
    assert (answer.kind, answer.message) == (
        ErrorKind.unavailable,
        "Unavailable: the posture at /tmp was removed while a folder was made",
    )
    assert await rows_at(keeper, "/tmp") == []


async def test_a_make_under_a_file_answers_the_mkdirs_own_refusal(keeper: InMemoryStorage) -> None:
    await made(keeper)
    assert (await keeper.write(entries=[Entry(path=Path("/tmp/bob"), content="a file")], authority=SYSTEM)).success

    answer = await keeper.make_session_folder("/tmp/bob/s1", life=OTHER_LIFE)

    assert isinstance(answer, ResultError)
    assert answer.kind is ErrorKind.wrong_kind, answer
    assert [row[0] for row in await rows_at(keeper, "/tmp/bob")] == ["/tmp/bob"]


async def test_a_make_the_gate_refuses_answers_the_refusal(
    keeper: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await made(keeper)
    refusal = classified(ErrorKind.permission_denied, Path("/tmp/ann/s2"))

    async def refuse(*_args: object, **_kwargs: object) -> Judged[None]:
        return Judged(None, (refusal,))

    monkeypatch.setattr(backend, "judge_mkdir", refuse)

    assert await keeper.make_session_folder("/tmp/ann/s2", life=OTHER_LIFE) is refusal


async def test_a_make_that_finds_a_rivals_folder_gone_before_it_reads_it_is_run_again(
    keeper: InMemoryStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a make that answers no life, or another's, when a rival's folder is removed between its two reads."""
    await made(keeper)
    mkdir_rows = backend.mkdir_rows
    runs: list[str] = []

    async def exists_once(*args: Any, **kwargs: Any) -> Rows[Change]:
        runs.append("mkdir")
        if len(runs) == 1:
            return refused("mkdir", classified(ErrorKind.exists, Path("/tmp/ann/s2")))
        return await mkdir_rows(*args, **kwargs)

    monkeypatch.setattr(backend, "mkdir_rows", exists_once)

    assert await keeper.make_session_folder("/tmp/ann/s2", life=OTHER_LIFE) == OTHER_LIFE

    assert len(runs) == 2
    assert await keeper.session_folder_life("/tmp/ann/s2") == OTHER_LIFE


# ---------------------------------------------------------------------------
# The delete by a life
# ---------------------------------------------------------------------------


async def test_a_delete_by_a_life_stamps_the_folder_and_every_row_beneath(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 5)

    deleted = await keeper.delete_session_folder(FOLDER, life=LIFE)

    assert deleted.success
    assert Path(FOLDER) in {row.path for row in deleted.rows}
    rows = await rows_at(keeper, FOLDER)
    assert len(rows) == 1 + 5 + 5 and all(gone for _path, gone, _life, _level in rows)
    assert [(path, gone) for path, gone, _life, _level in await rows_at(keeper, "/tmp") if not gone] == [
        ("/tmp", False),
        ("/tmp/ann", False),
    ]


async def test_a_delete_by_a_life_leaves_a_folder_of_another_life(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 2)
    before = await rows_at(keeper, "/tmp")

    deleted = await keeper.delete_session_folder(FOLDER, life=OTHER_LIFE)
    missing = await keeper.delete_session_folder("/tmp/ann/never", life=LIFE)

    assert deleted.success and not deleted.rows
    assert missing.success and not missing.rows
    assert await rows_at(keeper, "/tmp") == before


async def test_a_delete_run_twice_changes_nothing_the_second_time(keeper: InMemoryStorage) -> None:
    await made(keeper)
    assert len((await keeper.delete_session_folder(FOLDER, life=LIFE)).rows) == 1

    again = await keeper.delete_session_folder(FOLDER, life=LIFE)

    assert again.success and not again.rows


# ---------------------------------------------------------------------------
# The purge in slices
# ---------------------------------------------------------------------------


async def test_a_slice_removes_at_most_its_limit_deepest_first(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 10)
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success
    standing = [path for path, _gone, _life, _level in await rows_at(keeper, FOLDER)]

    removed, left = await keeper.purge_session_folder(FOLDER, limit=4)

    assert left == "deleted_rows"
    assert [str(row.path).removeprefix("/.vfs/trash") for row in removed.rows] == sorted(standing, reverse=True)[:4]
    assert {row.status for row in removed.rows} == {"destroyed"}
    kept = [path for path, _gone, _life, _level in await rows_at(keeper, FOLDER)]
    assert kept == sorted(standing)[: len(standing) - 4]
    for path in kept:
        parent = path.rsplit("/", 1)[0]
        assert parent in kept or parent == "/tmp/ann", "no row is left without its ancestors"


async def test_a_purge_ends_empty_and_removes_every_family_row(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 6)
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success
    tables = keeper._host.tables

    slices = []
    while True:
        count, left = await purged(keeper, FOLDER, 5)
        slices.append((count, left))
        if left != "deleted_rows":
            break

    assert slices == [(5, "deleted_rows"), (5, "deleted_rows"), (3, "empty")]
    assert await rows_at(keeper, FOLDER) == []
    assert await purged(keeper, FOLDER, 5) == (0, "empty")
    async with keeper._host.session_factory() as session:
        live = select(tables.entry.c.entry_id)
        for family in (tables.content, tables.versions, tables.segments):
            orphans = select(func.count()).select_from(family).where(family.c.entry_id.not_in(live))
            assert (await session.execute(orphans)).scalar_one() == 0, family.name


@pytest.mark.slow
async def test_a_folder_of_ten_thousand_files_is_purged_in_the_slices_the_limit_cuts(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await filled(keeper, 10_000)
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success
    rows = len(await rows_at(keeper, FOLDER))
    assert rows == 10_000 + 7 + 1
    statements = recorded(keeper)

    counts = []
    while True:
        count, left = await purged(keeper, FOLDER, 1_000)
        counts.append(count)
        if left != "deleted_rows":
            break

    assert left == "empty"
    assert counts == [1_000] * 10 + [8]
    assert len(statements) < 11 * 40, "a slice is a bounded number of statements, whatever the folder holds"


async def test_a_purge_takes_what_the_session_deleted_itself(keeper: InMemoryStorage) -> None:
    ann = Authority.of(Principal("ann")).in_session(FOLDER)
    await made(keeper)
    assert (await keeper.write(entries=[Entry(path=Path(f"{FOLDER}/a.txt"), content="x")], authority=ann)).success
    assert (await keeper.delete(path=Path(f"{FOLDER}/a.txt"), authority=ann)).success
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success

    assert await purged(keeper, FOLDER, 10) == (2, "empty")


async def test_a_purge_leaves_a_live_row(keeper: InMemoryStorage) -> None:
    await made(keeper)
    await made(keeper, "/tmp/ann/s2", OTHER_LIFE)
    await filled(keeper, 2, "/tmp/ann/s2")
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success

    assert await purged(keeper, FOLDER, 10) == (1, "empty")

    assert len([row for row in await rows_at(keeper, "/tmp/ann/s2") if not row[1]]) == 1 + 2 + 2


async def test_a_slice_removes_nothing_while_a_live_folder_stands_at_its_path(keeper: InMemoryStorage) -> None:
    ann = Authority.of(Principal("ann")).in_session(FOLDER)
    await made(keeper)
    assert (await keeper.write(entries=[Entry(path=Path(f"{FOLDER}/a.txt"), content="x")], authority=ann)).success
    assert (await keeper.delete(path=Path(f"{FOLDER}/a.txt"), authority=ann)).success
    before = await rows_at(keeper, FOLDER)

    assert await purged(keeper, FOLDER, 10) == (0, "live_folder")

    assert await rows_at(keeper, FOLDER) == before
    assert (await keeper.restore(path=Path(f"/.vfs/trash{FOLDER}/a.txt"), authority=ann)).success


async def test_an_owners_directory_is_purged_once_it_is_deleted_and_empty(keeper: InMemoryStorage) -> None:
    await made(keeper)
    assert (await keeper.delete_session_folder(FOLDER, life=LIFE)).success
    assert await purged(keeper, FOLDER, 10) == (1, "empty")
    assert (await keeper.delete(path=Path("/tmp/ann"), cascade=False, authority=SYSTEM)).success

    assert await purged(keeper, "/tmp/ann", 1) == (1, "empty")

    assert await rows_at(keeper, "/tmp") == [("/tmp", False, None, 0)]


# ---------------------------------------------------------------------------
# The engine leg
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("url_var", ENGINE_LEGS)
async def test_a_folder_is_made_deleted_and_purged_on_a_server_engine(url_var: str) -> None:
    async with server_storage(url_var) as storage:
        storage.keep_session_folders()
        await made(storage)
        assert await storage.make_session_folder(FOLDER, life=OTHER_LIFE) == LIFE
        await filled(storage, 12)
        assert not (await storage.delete_session_folder(FOLDER, life=OTHER_LIFE)).rows
        assert len((await storage.delete_session_folder(FOLDER, life=LIFE)).rows) >= 1
        assert await storage.make_session_folder(FOLDER, life=OTHER_LIFE) is None
        assert await purged(storage, FOLDER, 7) == (7, "deleted_rows")
        assert await purged(storage, FOLDER, 7) == (7, "deleted_rows")
        assert await purged(storage, FOLDER, 7) == (6, "empty")
        assert await storage.make_session_folder(FOLDER, life=OTHER_LIFE) == OTHER_LIFE
        assert await storage.session_folder_life(FOLDER) == OTHER_LIFE


@pytest.mark.parametrize("url_var", ENGINE_LEGS)
async def test_makes_of_one_folder_at_once_all_answer_the_life_that_won(url_var: str) -> None:
    """Guards a make that loses the race for its path and answers a failure, or its own life over the winner's."""
    async with server_storage(url_var) as storage:
        storage.keep_session_folders()
        await made(storage, "/tmp/ann/first")
        lives = [chr(ord("c") + n) * 26 for n in range(6)]

        answers = await asyncio.gather(*(storage.make_session_folder(FOLDER, life=life) for life in lives))

        stands = await storage.session_folder_life(FOLDER)
        assert stands in lives
        assert answers == [stands] * len(lives)
        assert len(await rows_at(storage, FOLDER)) == 1


@pytest.mark.parametrize("url_var", ENGINE_LEGS)
@pytest.mark.parametrize("same", [True, False], ids=["one-folder", "eight-folders"])
async def test_eight_first_makes_at_once_on_a_fresh_root_all_answer_and_seal_tmp_once(url_var: str, same: bool) -> None:
    """Guards a first make that loses the race to seal ``/tmp`` and answers the conflict it lost."""
    for trial in range(3):
        async with server_storage(url_var) as storage:
            storage.keep_session_folders()
            folders = [FOLDER if same else f"/tmp/ann/s{n}" for n in range(8)]
            lives = [chr(ord("c") + n) * 26 for n in range(8)]
            pairs = zip(folders, lives, strict=True)

            answers = await asyncio.gather(*(storage.make_session_folder(folder, life=life) for folder, life in pairs))

            expected = [await storage.session_folder_life(FOLDER)] * 8 if same else lives
            assert answers == expected, trial
            assert await postures_at_tmp(storage) == [("*", "none")]
            assert [row[0] for row in await rows_at(storage, "/tmp")].count("/tmp") == 1
