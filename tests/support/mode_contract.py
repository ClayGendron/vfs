"""The mode contract: a file keeps one executable bit, ``chmod`` sets and clears it, and every verb keeps it.

Mixed into each conformance leg beside the storage contract, so every
test runs on SQLite and on Postgres under both drivers. The bit is
stored on the entries row: ``chmod`` changes it at the rung of an edit
or by the owner floor, a write that states it sets it, and a copy, a
move, an overwrite, an edit, an append, a delete and a restore keep it.
No caller below ``contribute`` changes another's bit by any door.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

import pytest
from sqlalchemy import func, select

from tests.support.commit_worlds import row_at
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.models import Entry, Observation
from vfs.models.entry import APPEND_STATES_NO_BIT
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage import (
    ResolvedPair,
    StorageBackend,
    SupportsClose,
    SupportsGrants,
    SupportsModes,
    SupportsMutation,
    SupportsRebuild,
)
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from vfs.results import Result
    from vfs.storage.grants import GrantLevel

needs = pytest.mark.needs

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))

# The 10,000-target call: one lock and one update, whatever the engine.
TEN_THOUSAND = 10_000


class ModeBackend(
    StorageBackend, SupportsMutation, SupportsModes, SupportsGrants, SupportsRebuild, SupportsClose, Protocol
):
    """The verb surface the mode contract calls."""


async def _file(storage: ModeBackend, path: str, body: str = "echo hi\n", **kwargs: Any) -> None:
    entry = Entry(path=Path(path), content=body, executable=kwargs.pop("executable", None))
    result = await storage.write(entries=[entry], parents=True, **kwargs)
    assert result.success is True, result.errors


async def _bit(storage: ModeBackend, path: str) -> bool | None:
    """The executable bit a ``stat`` as the system actor reports at *path*."""
    return (await storage.stat(path=Path(path))).one().executable


async def _row(storage: Any, path: str) -> dict[str, Any]:
    found = await row_at(storage, path)
    assert found is not None, path
    return found


async def _versions(storage: Any) -> int:
    """How many rows ``vfs_versions`` holds, read on a session of its own."""
    async with storage._host.session_factory() as session:
        return (await session.execute(select(func.count()).select_from(storage._host.tables.versions))).scalar_one()


async def _held(storage: ModeBackend, path: str, principal: str, level: GrantLevel) -> None:
    """A private root, and *principal* holding *level* on *path* and below."""
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    granted = await storage.grant(path=Path(path), principal=principal, level=level, authority=SYSTEM)
    assert granted.success is True, granted.errors


def _kind(result: Result) -> ErrorKind | str | None:
    assert result.success is False, result
    return result.errors[0].kind


def _rows(result: Result) -> list[tuple[str, str | None, bool | None, int | None]]:
    assert result.success is True, result.errors
    return [(str(o.path), o.status, o.executable, o.version) for o in result.observations]


class ModeContract:
    """Every storage that declares ``chmod`` keeps one executable bit per file, the same way."""

    # ------------------------------------------------------------------
    # chmod
    # ------------------------------------------------------------------

    @needs("chmod", "write", "mkdir", "stat")
    async def test_a_new_file_is_not_executable_and_a_directory_carries_no_bit(self, storage: ModeBackend) -> None:
        await _file(storage, "/d/s.sh", "#!/bin/sh\necho hi\n")
        stat = (await storage.stat(path=Path("/d/s.sh"))).one()
        assert (stat.executable, "executable" in stat.populated) == (False, True)
        directory = (await storage.stat(path=Path("/d"))).one()
        assert (directory.executable, "executable" in directory.populated) == (None, True)
        assert (await _row(storage, "/d"))["executable"] is False

    @needs("chmod", "write", "stat")
    async def test_chmod_sets_and_clears_the_bit_and_adds_one_to_the_version_each_time(
        self, storage: ModeBackend
    ) -> None:
        await _file(storage, "/s.sh")
        before = (await storage.stat(path=Path("/s.sh"))).one()
        set_ = await storage.chmod(path=Path("/s.sh"), executable=True)
        assert _rows(set_) == [("/s.sh", "updated", True, 2)]
        assert set_.one().vid is not None and set_.one().vid != before.vid
        assert set_.one().kind == "file"
        assert await _bit(storage, "/s.sh") is True
        assert _rows(await storage.chmod(path=Path("/s.sh"), executable=False)) == [("/s.sh", "updated", False, 3)]
        after = (await storage.stat(path=Path("/s.sh"))).one()
        assert (after.executable, after.version) == (False, 3)
        assert after.updated_at is not None and before.updated_at is not None
        assert after.updated_at >= before.updated_at
        rows = [Observation(path=Path("/s.sh"))]
        assert _rows(await storage.chmod(observations=rows, executable=True)) == [("/s.sh", "updated", True, 4)]

    @needs("chmod", "write", "stat")
    async def test_chmod_to_the_bit_a_file_holds_is_unchanged_and_issues_no_update(self, storage: Any) -> None:
        await _file(storage, "/s.sh", executable=True)
        statements = recorded(storage)
        result = await storage.chmod(path=Path("/s.sh"), executable=True)
        assert _rows(result) == [("/s.sh", "unchanged", True, 1)]
        assert [sql for sql in statements if sql.startswith("UPDATE") and "vfs_entries" in sql] == []
        assert (await storage.chmod(path=Path("/s.sh"), executable=True)).one().status == "unchanged"
        assert (await storage.stat(path=Path("/s.sh"))).one().version == 1

    @needs("chmod", "write", "mkdir", "stat")
    async def test_chmod_of_a_directory_is_wrong_kind_and_changes_nothing_on_the_mount(
        self, storage: ModeBackend
    ) -> None:
        await _file(storage, "/d/s.sh")
        rows = [Observation(path=Path("/d/s.sh")), Observation(path=Path("/d"))]
        result = await storage.chmod(observations=rows, executable=True)
        assert [(e.kind, e.path, e.data) for e in result.errors] == [
            (ErrorKind.wrong_kind, "/d", {"kind": "directory"})
        ]
        stat = (await storage.stat(path=Path("/d/s.sh"))).one()
        assert (stat.executable, stat.version) == (False, 1)

    @needs("chmod", "write", "delete", "stat")
    async def test_chmod_of_a_missing_or_deleted_path_is_not_found_with_the_trashed_hint(
        self, storage: ModeBackend
    ) -> None:
        missing = await storage.chmod(path=Path("/nope.sh"), executable=True)
        assert _kind(missing) == ErrorKind.not_found
        assert not (missing.errors[0].data or {}).get("vfs.trashed")
        await _file(storage, "/gone.sh")
        assert (await storage.delete(path=Path("/gone.sh"))).success is True
        deleted = await storage.chmod(path=Path("/gone.sh"), executable=True)
        assert [(e.kind, (e.data or {}).get("vfs.trashed")) for e in deleted.errors] == [(ErrorKind.not_found, True)]

    @needs("chmod", "write", "stat")
    async def test_chmod_mints_no_version_row_and_clears_no_index_stamp(self, storage: Any) -> None:
        await _file(storage, "/s.sh")
        assert (await storage.rebuild()).success is True
        stamps = ("chunked", "encoded", "indexable")
        before = await _row(storage, "/s.sh")
        assert before["chunked"] and before["encoded"], before
        versions = await _versions(storage)
        assert (await storage.chmod(path=Path("/s.sh"), executable=True)).success is True
        after = await _row(storage, "/s.sh")
        assert [after[stamp] for stamp in stamps] == [before[stamp] for stamp in stamps]
        assert (after["executable"], after["content"]) == (True, before["content"])
        assert await _versions(storage) == versions

    @needs("chmod", "write", "edit", "stat")
    async def test_an_overwrite_an_edit_and_an_append_keep_the_bit(self, storage: ModeBackend) -> None:
        await _file(storage, "/s.sh", executable=True)
        await _file(storage, "/s.sh", "echo two\n")
        assert await _bit(storage, "/s.sh") is True
        edited = await storage.edit(path=Path("/s.sh"), edits=[EditOperation("two", "three")])
        assert edited.success is True, edited.errors
        assert await _bit(storage, "/s.sh") is True
        tail = await storage.write(entries=[Entry(path=Path("/s.sh"), content="echo four\n")], append=True)
        assert tail.success is True, tail.errors
        stat = (await storage.stat(path=Path("/s.sh"))).one()
        assert (stat.executable, stat.version) == (True, 4)
        created = await storage.write(entries=[Entry(path=Path("/new.sh"), content="x")], append=True)
        assert created.success is True and await _bit(storage, "/new.sh") is False

    @needs("chmod", "write", "stat")
    async def test_a_write_that_states_the_bit_sets_or_clears_it(self, storage: Any) -> None:
        await _file(storage, "/a.sh", executable=True)
        assert await _bit(storage, "/a.sh") is True
        await _file(storage, "/a.sh", "echo two\n", executable=False)
        assert await _bit(storage, "/a.sh") is False
        versions = await _versions(storage)
        same = await storage.write(entries=[Entry(path=Path("/a.sh"), content="echo two\n", executable=True)])
        assert [(o.status, o.version) for o in same.observations] == [("updated", 3)]
        assert await _bit(storage, "/a.sh") is True
        assert await _versions(storage) == versions
        quiet = await storage.write(entries=[Entry(path=Path("/a.sh"), content="echo two\n")])
        stated = await storage.write(entries=[Entry(path=Path("/a.sh"), content="echo two\n", executable=True)])
        assert [o.status for o in (*quiet.observations, *stated.observations)] == ["unchanged", "unchanged"]

    @needs("chmod", "write", "stat")
    async def test_a_batch_that_names_one_path_twice_leaves_the_bit_two_writes_in_turn_leave(
        self, storage: ModeBackend
    ) -> None:
        # (the bit stored before, or None for no file; first stated; second stated; the bit after)
        orders = [
            (None, True, None, True),
            (None, None, True, True),
            (None, True, False, False),
            (True, False, None, False),
            (True, None, None, True),
            (False, True, None, True),
        ]
        for n, (before, first, second, after) in enumerate(orders):
            batch, serial = f"/batch/{n}.sh", f"/serial/{n}.sh"
            if before is not None:
                await _file(storage, batch, "zero\n", executable=before)
                await _file(storage, serial, "zero\n", executable=before)
            bodies = (("one\n", first), ("two\n", second))
            entries = [Entry(path=Path(batch), content=body, executable=bit) for body, bit in bodies]
            folded = await storage.write(entries=entries, parents=True)
            assert folded.success is True, folded.errors
            for body, bit in bodies:
                await _file(storage, serial, body, executable=bit)
            assert (await _bit(storage, batch), await _bit(storage, serial)) == (after, after), (before, first, second)

    @needs("chmod", "write", "copy", "move", "stat")
    async def test_copy_carries_the_bit_through_a_tree_and_move_keeps_it(self, storage: ModeBackend) -> None:
        await _file(storage, "/t/run.sh", executable=True)
        await _file(storage, "/t/sub/deep.sh", executable=True)
        await _file(storage, "/t/plain.txt", "x")
        copied = await storage.copy(operations=[ResolvedPair(Path("/t"), Path("/u"))])
        assert copied.success is True, copied.errors
        bits = [await _bit(storage, p) for p in ("/u/run.sh", "/u/sub/deep.sh", "/u/plain.txt")]
        assert bits == [True, True, False]
        moved = await storage.move(operations=[ResolvedPair(Path("/u/run.sh"), Path("/u/go.sh"))])
        assert moved.success is True, moved.errors
        assert await _bit(storage, "/u/go.sh") is True

    @needs("chmod", "write", "copy", "move", "stat")
    async def test_a_copy_or_move_batch_that_names_one_destination_twice_is_refused_whole(
        self, storage: ModeBackend
    ) -> None:
        await _file(storage, "/x.sh", executable=True)
        await _file(storage, "/y.sh")
        for verb in (storage.copy, storage.move):
            for first, second in (("/x.sh", "/y.sh"), ("/y.sh", "/x.sh")):
                pairs = [ResolvedPair(Path(first), Path("/dst")), ResolvedPair(Path(second), Path("/dst"))]
                assert _kind(await verb(operations=pairs)) == ErrorKind.exists
                assert (await storage.stat(path=Path("/dst"))).success is False
        assert [await _bit(storage, p) for p in ("/x.sh", "/y.sh")] == [True, False]

    @needs("chmod", "write", "delete", "restore", "stat")
    async def test_delete_and_restore_keep_the_bit(self, storage: ModeBackend) -> None:
        await _file(storage, "/s.sh", executable=True)
        assert (await storage.delete(path=Path("/s.sh"))).success is True
        assert (await storage.restore(path=Path("/s.sh"))).success is True
        assert await _bit(storage, "/s.sh") is True

    @needs("chmod", "write", "delete", "stat")
    async def test_a_write_at_a_deleted_path_starts_without_the_bit(self, storage: ModeBackend) -> None:
        await _file(storage, "/s.sh", executable=True)
        assert (await storage.delete(path=Path("/s.sh"))).success is True
        await _file(storage, "/s.sh", "new\n")
        assert await _bit(storage, "/s.sh") is False

    # ------------------------------------------------------------------
    # Rights: the rung of an edit, the owner floor, and every other door
    # ------------------------------------------------------------------

    @needs("chmod", "write", "grant", "stat")
    async def test_contribute_or_the_owner_may_chmod_and_read_or_add_may_not(self, storage: ModeBackend) -> None:
        await _file(storage, "/w/f.sh")
        await _file(storage, "/w/own.sh", authority=ANN)
        await _held(storage, "/w", "bob", "contribute")
        assert _rows(await storage.chmod(path=Path("/w/f.sh"), executable=True, authority=BOB))[0][1] == "updated"
        assert (await storage.grant(path=Path("/w"), principal="ann", level="read", authority=SYSTEM)).success
        assert _rows(await storage.chmod(path=Path("/w/own.sh"), executable=True, authority=ANN))[0][1] == "updated"
        assert _kind(await storage.chmod(path=Path("/w/f.sh"), executable=False, authority=ANN)) == (
            ErrorKind.permission_denied
        )
        carol = Authority.of(Principal("carol"))
        assert (await storage.grant(path=Path("/w"), principal="carol", level="add", authority=SYSTEM)).success
        assert _kind(await storage.chmod(path=Path("/w/f.sh"), executable=False, authority=carol)) == (
            ErrorKind.permission_denied
        )
        dave = Authority.of(Principal("dave"))
        assert _kind(await storage.chmod(path=Path("/w/f.sh"), executable=False, authority=dave)) == (
            ErrorKind.not_found
        )
        assert await _bit(storage, "/w/f.sh") is True

    @needs("chmod")
    async def test_chmod_by_the_system_actor_of_a_missing_path_is_not_found(self, storage: ModeBackend) -> None:
        result = await storage.chmod(path=Path("/nowhere/s.sh"), executable=True, authority=SYSTEM)
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.not_found, "/nowhere/s.sh")]

    @needs("chmod", "write", "grant", "stat")
    async def test_a_caller_at_add_cannot_change_anothers_bit(self, storage: ModeBackend) -> None:
        await _file(storage, "/w/f.sh", executable=True)
        await _file(storage, "/w/g.sh")
        await _held(storage, "/w", "bob", "add")
        tail = await storage.write(entries=[Entry(path=Path("/w/f.sh"), content="more\n")], append=True, authority=BOB)
        assert tail.success is True, tail.errors
        for path, held in (("/w/f.sh", True), ("/w/g.sh", False)):
            stated = Entry(path=Path(path), content="more\n", executable=not held)
            refused = await storage.write(entries=[stated], append=True, authority=BOB)
            assert [(e.kind, e.message.endswith(APPEND_STATES_NO_BIT)) for e in refused.errors] == [
                (ErrorKind.invalid, True)
            ]
            assert _kind(await storage.chmod(path=Path(path), executable=not held, authority=BOB)) == (
                ErrorKind.permission_denied
            )
        stat = (await storage.stat(path=Path("/w/f.sh"))).one()
        assert (stat.executable, stat.version) == (True, 2)
        plain = (await storage.stat(path=Path("/w/g.sh"))).one()
        assert (plain.executable, plain.version) == (False, 1)

    @needs("chmod", "write", "grant", "stat")
    async def test_a_caller_at_add_may_create_a_file_with_the_bit(self, storage: ModeBackend) -> None:
        assert (await storage.mkdir(path=Path("/w"), authority=SYSTEM)).success is True
        await _held(storage, "/w", "bob", "add")
        assert (await storage.set_posture(path=Path("/w"), posture="add", authority=SYSTEM)).success is True
        for who, name in ((BOB, "bob"), (ANON, "anon")):
            for if_absent in (False, True):
                path = f"/w/{name}-{if_absent}.sh"
                entry = Entry(path=Path(path), content="x", executable=True)
                made = await storage.write(entries=[entry], if_absent=if_absent, authority=who)
                assert made.success is True, (path, made.errors)
                assert await _bit(storage, path) is True

    @needs("chmod", "write", "grant", "stat")
    async def test_a_write_at_add_that_states_the_bit_over_anothers_file_is_refused(self, storage: ModeBackend) -> None:
        await _file(storage, "/w/f.sh", executable=True)
        await _held(storage, "/w", "bob", "add")
        for executable in (None, False, True):
            entry = Entry(path=Path("/w/f.sh"), content="mine\n", executable=executable)
            result = await storage.write(entries=[entry], authority=BOB)
            assert _kind(result) == ErrorKind.permission_denied, executable
        stat = (await storage.stat(path=Path("/w/f.sh"))).one()
        assert (stat.executable, stat.version) == (True, 1)

    @needs("chmod", "write", "copy", "grant", "stat")
    async def test_a_copy_at_add_carries_the_bit_to_a_new_path_and_is_refused_over_anothers_file(
        self, storage: ModeBackend
    ) -> None:
        await _file(storage, "/w/src.sh", executable=True)
        await _file(storage, "/w/theirs.sh")
        await _held(storage, "/w", "bob", "add")
        made = await storage.copy(operations=[ResolvedPair(Path("/w/src.sh"), Path("/w/mine.sh"))], authority=BOB)
        assert made.success is True, made.errors
        assert await _bit(storage, "/w/mine.sh") is True
        over = await storage.copy(operations=[ResolvedPair(Path("/w/src.sh"), Path("/w/theirs.sh"))], authority=BOB)
        assert over.success is False
        stat = (await storage.stat(path=Path("/w/theirs.sh"))).one()
        assert (stat.executable, stat.version) == (False, 1)

    @needs("chmod", "write", "grant", "stat")
    async def test_a_batch_at_add_that_states_the_bit_creates_but_never_changes_anothers_file(
        self, storage: ModeBackend
    ) -> None:
        await _file(storage, "/w/theirs.sh")
        await _held(storage, "/w", "bob", "add")
        batch = [
            Entry(path=Path("/w/new.sh"), content="x", executable=True),
            Entry(path=Path("/w/theirs.sh"), content="echo hi\n", executable=True),
        ]
        assert _kind(await storage.write(entries=batch, authority=BOB)) == ErrorKind.permission_denied
        assert _kind(await storage.write(entries=batch, if_absent=True, authority=BOB)) == ErrorKind.exists
        assert (await storage.stat(path=Path("/w/new.sh"))).success is False
        stat = (await storage.stat(path=Path("/w/theirs.sh"))).one()
        assert (stat.executable, stat.version) == (False, 1)

    @needs("chmod", "write", "grant", "ls", "stat")
    async def test_a_caller_holding_list_is_shown_no_bit(self, storage: ModeBackend) -> None:
        await _file(storage, "/w/f.sh", executable=True)
        await _held(storage, "/w", "bob", "list")
        for result in (
            await storage.ls(path=Path("/w"), authority=BOB),
            await storage.stat(path=Path("/w/f.sh"), authority=BOB),
        ):
            row = result.one()
            assert (row.path, row.executable, "executable" in row.populated) == ("/w/f.sh", None, False)

    # ------------------------------------------------------------------
    # Scale
    # ------------------------------------------------------------------

    @pytest.mark.slow
    @needs("chmod", "write")
    async def test_chmod_of_ten_thousand_files_is_one_lock_and_one_update(self, storage: Any) -> None:
        paths = [Path(f"/bulk/f{i:05d}.sh") for i in range(TEN_THOUSAND)]
        made = await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True)
        assert made.success is True, made.errors
        statements = recorded(storage)
        rows = [Observation(path=p) for p in paths]
        result = await storage.chmod(observations=rows, executable=True)
        assert result.success is True, result.errors
        assert sum(o.status == "updated" for o in result.observations) == TEN_THOUSAND
        updates = [sql for sql in statements if sql.startswith("UPDATE") and "vfs_entries" in sql]
        locks = [sql for sql in statements if _is_lock(sql)]
        assert (len(updates), len(locks)) == (1, 1)


def _is_lock(sql: str) -> bool:
    """The lock of a ``chmod``: ``FOR UPDATE`` where the engine has it, else the select that reads the bit."""
    flat = " ".join(sql.split())
    selected, _, rest = flat.partition(" FROM ")
    if not selected.startswith("SELECT") or "vfs_entries" not in rest.partition(" WHERE ")[0]:
        return False
    return "FOR UPDATE" in flat or "executable" in selected
