"""Topology infrastructure — the plumbing every topology verb rides on.

Four concerns: the execution options a topology connection carries (the
writer marker, and the isolation pin where a dialect declares one), the
advisory-lock key and the mount identity it keys on, the serialization
point each engine takes as the verb's first statement, and the named
seams that let a test stage a rival mid-window.
"""

from __future__ import annotations

import re
from dataclasses import replace as dc_replace
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import delete, event, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.engine.default import DefaultDialect

from tests.support.commit_worlds import (
    ANONYMOUS,
    EVE,
    SYSTEM,
    attempts,
    clearing,
    copy_world,
    dest_world,
    drop_world,
    land,
    paths_under,
    row_at,
    stamp,
)
from tests.support.database_helpers import _url
from tests.support.statements import recorded
from tests.support.vids import vid_in
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models.rows import build_vfs_tables
from vfs.models.version import MEASURE_OFFLOAD_BYTES
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import versions as versions_mod
from vfs.storage.backends.database.dialects import (
    GENERIC,
    POSTGRESQL,
    PROFILES,
    SQLITE,
    op_execution_options,
    topology_execution_options,
)
from vfs.storage.backends.database.engine import EngineHost, advisory_key
from vfs.storage.backends.database.seams import clear, install, installed, seam
from vfs.storage.backends.database.serialized import serialize
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models import Change
    from vfs.results import Rows
    from vfs.storage.grants import Posture


ANN = Authority.of(Principal("ann"))


# ---------------------------------------------------------------------------
# Copy — the rows a copy mints
# ---------------------------------------------------------------------------


class TestCopy:
    """A copied row starts life like a created one: a directory has nothing awaiting the index, a file does."""

    async def test_a_copied_directory_is_encoded_and_a_copied_file_is_not(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        written = await storage.write(entries=[Entry(path=Path("/src/f.txt"), content="needle body")], parents=True)
        assert written.success is True
        assert (await storage.rebuild()).success is True
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/src"), dest=Path("/dst"))])
        assert copied.success is True
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            rows = await conn.execute(select(entry.c.path, entry.c.encoded).where(entry.c.path.like("/dst%")))
            flags = {row.path: row.encoded for row in rows}
        assert flags == {"/dst": True, "/dst/f.txt": False}
        await storage.close()


# ---------------------------------------------------------------------------
# Topology infrastructure — options, keys, serialization point, seams
# ---------------------------------------------------------------------------


class TestTopologyOptions:
    """Topology connections trade the op snapshot for the serialization point."""

    def test_topology_options_carry_the_writer_marker_only_on_unpinned_engines(self) -> None:
        assert topology_execution_options(SQLITE) == {"vfs_writer": True}
        assert topology_execution_options(GENERIC) == {"vfs_writer": True}

    def test_topology_options_pin_read_committed_where_declared(self) -> None:
        for profile in (POSTGRESQL, PROFILES["postgresql"]):
            options = topology_execution_options(profile)
            assert options == {"vfs_writer": True, "isolation_level": "READ COMMITTED"}

    def test_topology_pin_never_borrows_the_op_pin(self) -> None:
        # Postgres ops run REPEATABLE READ; its topology pin must differ.
        assert op_execution_options(POSTGRESQL, writer=True)["isolation_level"] == "REPEATABLE READ"
        assert topology_execution_options(POSTGRESQL)["isolation_level"] == "READ COMMITTED"


class TestAdvisoryKey:
    """First touch's provisioning lock keys on the table name, per schema."""

    def test_advisory_key_is_stable_and_signed_64(self) -> None:
        key = advisory_key("vfs")
        assert key == advisory_key("vfs")
        assert -(2**63) <= key < 2**63
        assert key != advisory_key("other")

    def test_the_table_key_differs_per_schema(self) -> None:
        tenant = EngineHost(url="sqlite+aiosqlite:///:memory:", schema="tenant")
        other = EngineHost(url="sqlite+aiosqlite:///:memory:", schema="other")
        assert tenant._table_key == advisory_key("tenant.vfs_entries")
        assert tenant._table_key != other._table_key


class _StatementCapture:
    """Session double capturing executed statement objects; the test compiles each against a dialect."""

    def __init__(self) -> None:
        self.statements: list[Any] = []

    async def execute(self, stmt: Any, params: Any = None) -> SimpleNamespace:
        self.statements.append(stmt)
        return SimpleNamespace(scalar_one=lambda: 0)


_SPELLINGS = [
    pytest.param(SQLITE, sqlite.dialect(), None, id="sqlite"),
    pytest.param(POSTGRESQL, postgresql.dialect(), "FOR UPDATE", id="postgresql"),
    pytest.param(GENERIC, DefaultDialect(), "FOR UPDATE", id="generic"),
]


class TestSerializationPoint:
    """The point is one locking read of the lock row on every engine, and nothing else reads that row."""

    @pytest.mark.parametrize(("profile", "dialect", "spelling"), _SPELLINGS)
    async def test_one_locking_read_of_the_lock_row(self, profile, dialect, spelling) -> None:
        capture = _StatementCapture()
        del profile
        await serialize(cast("AsyncSession", capture), build_vfs_tables().lock)
        [stmt] = capture.statements
        sql = str(stmt.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))
        assert sql.lstrip().startswith("SELECT") and "vfs_lock" in sql and "vfs_meta" not in sql
        if spelling is None:
            assert "FOR UPDATE" not in sql  # the writer transaction is the lock
        else:
            assert spelling in sql, sql

    async def test_no_hot_path_statement_touches_the_lock_row(self, tmp_path) -> None:
        # The tables an overwrite, an edit, an attributed write and a grep
        # touch never include the one the serialized verbs lock, so no such
        # call can wait behind a delete, restore, destroy, move or copy.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        seen: list[str] = []

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            seen.append(statement)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="two")])).success is True
            edits = [EditOperation(old="two", new="three")]
            assert (await storage.edit(path=Path("/a.txt"), edits=edits)).success is True
            assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")], authority=ANN)).success
            assert (await storage.grep(pattern="three")).success is True
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        touched = {name for statement in seen for name in re.findall(r"\bvfs_\w+", statement)}
        assert "vfs_meta" in touched  # the revision and epoch reads are real reads of the meta row
        assert "vfs_lock" not in touched
        await storage.close()


class TestSeams:
    """Named no-op points; a test-installed handler stages a rival mid-window."""

    async def test_a_seam_with_no_handler_is_a_no_op(self) -> None:
        await seam("never-installed")

    async def test_an_installed_handler_fires_and_clears(self) -> None:
        fired: list[str] = []

        async def handler() -> None:
            fired.append("ran")

        install("test-point", handler)
        await seam("test-point")
        clear("test-point")
        await seam("test-point")
        assert fired == ["ran"]

    async def test_installed_context_clears_on_error(self) -> None:
        async def handler() -> None:
            raise AssertionError("must not fire")

        with pytest.raises(RuntimeError), installed("test-point", handler):
            raise RuntimeError("boom")
        await seam("test-point")

    async def test_clearing_an_absent_seam_is_fine(self) -> None:
        clear("never-installed")

    async def test_the_write_seam_fires_inside_the_verb(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        fired: list[str] = []

        async def handler() -> None:
            fired.append("write")

        with installed("write:before-apply", handler):
            assert (await storage.write(entries=[Entry(path=Path("/x.txt"), content="x")])).success
        assert fired == ["write"]
        await storage.close()

    async def test_the_delete_seam_fires_after_the_snapshot(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/x.txt"), content="x")])
        fired: list[str] = []

        async def handler() -> None:
            fired.append("delete")

        with installed("delete:post-snapshot", handler):
            assert (await storage.delete(path=Path("/x.txt"))).success
        assert fired == ["delete"]
        await storage.close()


# ---------------------------------------------------------------------------
# Rights at the rows a transfer collects and the paths it creates
# ---------------------------------------------------------------------------


# A direct write of the path a transfer into ``/dst/c`` would mint beneath ``/dst/c/sub``.
_DIRECT = [Entry(path=Path("/dst/c/sub/f.txt"), content="x")]

# The grown call: the second pair carries what the first pair copied under its source.
_GROWN = [
    ResolvedPair(src=Path("/src"), dest=Path("/tmp/x/in")),
    ResolvedPair(src=Path("/tmp/x"), dest=Path("/dst/c")),
]


def _pair(src: str, dest: str) -> list[ResolvedPair]:
    return [ResolvedPair(src=Path(src), dest=Path(dest))]


async def _postures(storage: DatabaseStorage, rows: list[tuple[str, Posture]]) -> None:
    for path, level in rows:
        assert (await storage.set_posture(path=Path(path), posture=level, authority=SYSTEM)).success is True


async def _transfer(storage: DatabaseStorage, verb: str, pairs: list[ResolvedPair], who: Authority) -> Rows[Change]:
    if verb == "move":
        return await storage.move(operations=pairs, authority=who)
    return await storage.copy(operations=pairs, authority=who)


class TestCollectedRowsAreJudged:
    """A row landed beneath a transfer's source after its gate is judged where the transfer collects it."""

    @pytest.mark.parametrize("landed", ["/drop/e/late.txt", "/drop/e/sub/late.txt"], ids=["depth1", "depth2"])
    async def test_a_move_redrives_over_a_landed_row_beyond_the_callers_rung(self, monkeypatch, landed) -> None:
        """Alice's row landed under eve's tree is never moved with it: the move runs again without it.

        Guards the ``admit`` call in ``_rewrite_descendants``: deleted, the
        rewrite carries alice's row under ``/drop/f``. The depth-one node is a
        backstop, since a real rival bumps the root and trips its claim.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        act = clearing("transfer:post-collect", lambda: land(sessions[-1], tables, landed, "alice", "add"))
        with installed("transfer:post-collect", act):
            result = await storage.move(operations=_pair("/drop/e", "/drop/f"), authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        assert await paths_under(storage, "/drop/f") == {"/drop/f", "/drop/f/f.txt", "/drop/f/sub", "/drop/f/sub/g.txt"}
        moved = "/drop/f" + landed.removeprefix("/drop/e")
        assert await row_at(storage, landed) is None and await row_at(storage, moved) is None

    async def test_a_copy_redrives_over_a_landed_row_the_caller_may_not_read(self, monkeypatch) -> None:
        """A row eve may not read, landed under the source after the gate, is never copied into her tree.

        Guards the copy's ``admit`` call in ``transfer_rows``: deleted, eve owns a copy of alice's secret.
        """
        storage = InMemoryStorage()
        await copy_world(storage)
        sessions = attempts(monkeypatch, storage)
        secret, tables = "/s/priv/secret.txt", storage._host.tables
        act = clearing("transfer:post-snapshot", lambda: land(sessions[-1], tables, secret, "alice", "none"))
        with installed("transfer:post-snapshot", act):
            result = await storage.copy(operations=_pair("/s", "/t/s"), authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        assert await paths_under(storage, "/t/s") == {"/t/s", "/t/s/a.txt", "/t/s/priv"}

    @pytest.mark.parametrize("verb", ["move", "copy"])
    async def test_a_landed_row_the_caller_may_act_on_rides_in_one_attempt(self, monkeypatch, verb: str) -> None:
        """The judgment refuses nothing the caller may do: a landed row eve may move or read rides with the tree."""
        storage = InMemoryStorage()
        tables = storage._host.tables
        await (drop_world if verb == "move" else copy_world)(storage)
        sessions = attempts(monkeypatch, storage)
        if verb == "move":
            seam_name, landed, owner, level = "transfer:post-collect", "/drop/e/sub/late.txt", "eve", "add"
            pair = _pair("/drop/e", "/drop/f")
        else:
            seam_name, landed, owner, level = "transfer:post-snapshot", "/s/b.txt", "alice", "read"
            pair = _pair("/s", "/t/s")
        with installed(seam_name, clearing(seam_name, lambda: land(sessions[-1], tables, landed, owner, level))):
            result = await _transfer(storage, verb, pair, EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 1
        arrived = await row_at(storage, "/drop/f/sub/late.txt" if verb == "move" else "/t/s/b.txt")
        assert arrived is not None and arrived["owner_id"] == "eve"


class TestDestinationsAreJudged:
    """A transfer may create beneath its destination only what a direct write of each path there could."""

    @pytest.mark.parametrize(
        ("backend", "verb", "anonymous"),
        [
            ("memory", "copy", False),
            ("memory", "move", False),
            ("sqlite", "copy", False),
            ("sqlite", "move", False),
            ("memory", "copy", True),
        ],
        ids=["memory-copy", "memory-move", "sqlite-copy", "sqlite-move", "memory-anonymous-copy"],
    )
    async def test_a_transfer_is_refused_where_a_direct_write_is(self, tmp_path, backend, verb, anonymous) -> None:
        """A copy or move into ``/dst/c`` is refused at ``/dst/c/sub``, where eve's direct write of a path beneath is.

        Guards the ``admit_destinations`` call in ``_execute_transfer``'s
        gate: deleted, the transfer mints ``/dst/c/sub`` in a region the
        posture closes to this caller, with no race at all.
        """
        storage = InMemoryStorage() if backend == "memory" else DatabaseStorage(url=_url(tmp_path))
        who = ANONYMOUS if anonymous else EVE
        kind = ErrorKind.unauthenticated if anonymous else ErrorKind.permission_denied
        try:
            await dest_world(storage)
            direct = await storage.write(entries=_DIRECT, parents=True, authority=who)
            assert [error.kind for error in direct.errors] == [kind]
            if not anonymous:
                assert direct.errors[0].path == "/dst/c/sub"
            before = await paths_under(storage, "/src")
            result = await _transfer(storage, verb, _pair("/src", "/dst/c"), who)
            assert result.success is False
            assert [(error.kind, error.path) for error in result.errors] == [(kind, "/dst/c/sub")]
            assert await paths_under(storage, "/dst") == {"/dst"}
            assert await paths_under(storage, "/src") == before
        finally:
            await storage.close()

    @pytest.mark.parametrize("verb", ["copy", "move"])
    @pytest.mark.parametrize("opening", ["open", "granted"])
    async def test_a_transfer_succeeds_where_a_direct_write_does(self, verb: str, opening: str) -> None:
        """Where a direct write of ``/dst/c/sub/f.txt`` succeeds, the transfer creates it.

        The granted nodes guard the caller's spans in the closed region:
        with the ``subtract`` dropped, eve's own grant at ``/dst/c/sub`` is
        ignored and the transfer refused where her direct write is not.
        """
        stores = [InMemoryStorage(), InMemoryStorage()]
        for storage in stores:
            await dest_world(storage)
            if opening == "open":
                assert (await storage.set_posture(path=Path("/dst/c/sub"), posture="add", authority=SYSTEM)).success
            else:
                granted = await storage.grant(path=Path("/dst/c/sub"), principal="eve", level="add", authority=SYSTEM)
                assert granted.success is True
        direct, transferred = stores
        written = await direct.write(entries=_DIRECT, parents=True, authority=EVE)
        assert written.success is True, written.errors
        result = await _transfer(transferred, verb, _pair("/src", "/dst/c"), EVE)
        assert result.success is True, result.errors
        assert await row_at(transferred, "/dst/c/sub/f.txt") is not None

    @pytest.mark.parametrize("verb", ["copy", "move"])
    async def test_a_source_row_landed_after_the_gate_that_maps_into_a_closed_region_redrives(
        self, monkeypatch, verb: str
    ) -> None:
        """A source row landed after the gate whose mapped path a direct write could not create redrives the call.

        Guards the ``admit_created`` calls in ``transfer_rows`` and
        ``_rewrite_descendants``: deleted, the transfer mints ``/dst/c/closed``.
        """
        storage = InMemoryStorage()
        await dest_world(storage)
        assert (await storage.set_posture(path=Path("/dst/c/sub"), posture="add", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/dst/c/closed"), posture="none", authority=SYSTEM)).success is True
        sessions = attempts(monkeypatch, storage)
        seam_name = "transfer:post-snapshot" if verb == "copy" else "transfer:post-collect"
        act = clearing(seam_name, lambda: land(sessions[-1], storage._host.tables, "/src/closed", "eve", "read_write"))
        with installed(seam_name, act):
            result = await _transfer(storage, verb, _pair("/src", "/dst/c"), EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        assert await row_at(storage, "/dst/c/closed") is None

    async def _grown_world(self, *, sub: Posture) -> InMemoryStorage:
        storage = InMemoryStorage()
        await dest_world(storage)
        assert (await storage.write(entries=[Entry(path=Path("/tmp/x"), kind="directory")], parents=True)).success
        assert (await storage.set_posture(path=Path("/tmp"), posture="add", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/dst/c/in/sub"), posture=sub, authority=SYSTEM)).success is True
        return storage

    async def test_a_pair_whose_source_an_earlier_pair_grew_is_refused_in_place(self, monkeypatch) -> None:
        """A later pair carrying rows an earlier pair of the same call made into a closed region is refused once.

        Guards the own-work test in ``admit_created``: dropped, the call
        redrives into a retryable ``conflict`` that no later state can clear.
        """
        storage = await self._grown_world(sub="none")
        sessions = attempts(monkeypatch, storage)
        result = await storage.copy(operations=_GROWN, authority=EVE)
        assert result.success is False
        assert len(sessions) == 1
        assert [(error.kind, error.path, error.retryable) for error in result.errors] == [
            (ErrorKind.permission_denied, "/dst/c/in/sub", False)
        ]
        assert await paths_under(storage, "/dst/c") == set()
        assert await paths_under(storage, "/tmp/x/in") == set()

    async def test_a_move_pair_whose_source_an_earlier_pair_grew_is_refused_in_place(self, monkeypatch) -> None:
        """The grown call as two moves: the rows the first pair moved are the call's own, refused once in place.

        Guards the own-work set a move keeps: its root and the descendants
        it rewrote. Without them the second pair redrives into a conflict.
        """
        storage = await self._grown_world(sub="none")
        assert (await storage.set_posture(path=Path("/tmp"), posture="read_write", authority=SYSTEM)).success is True
        sessions = attempts(monkeypatch, storage)
        result = await storage.move(operations=_GROWN, authority=EVE)
        assert len(sessions) == 1
        assert [(error.kind, error.path, error.retryable) for error in result.errors] == [
            (ErrorKind.permission_denied, "/dst/c/in/sub", False)
        ]
        assert await paths_under(storage, "/dst/c") == set()
        assert await row_at(storage, "/src/sub/f.txt") is not None

    async def test_a_moved_root_a_later_pair_carries_into_a_closed_region_is_refused_in_place(
        self, monkeypatch
    ) -> None:
        """The root an earlier move pair moved is the call's own work too: refused once, at its mapped path.

        Guards the moved root's id in the own-work set: left out, the second
        pair redrives into a retryable conflict that no later state can clear.
        """
        storage = await self._grown_world(sub="add")
        await _postures(storage, [("/tmp", "read_write"), ("/dst/c/in", "none")])
        sessions = attempts(monkeypatch, storage)
        result = await storage.move(operations=_GROWN, authority=EVE)
        assert len(sessions) == 1
        assert [(error.kind, error.path, error.retryable) for error in result.errors] == [
            (ErrorKind.permission_denied, "/dst/c/in", False)
        ]

    @pytest.mark.parametrize("verb", ["copy", "move"])
    async def test_a_closed_region_holding_only_a_deleted_source_row(self, monkeypatch, verb: str) -> None:
        """A copy and a move each leave a deleted row where it is, and each succeeds.

        Guards the probe's live term: dropped, a row neither verb carries
        refuses the transfer at the gate.
        """
        storage = InMemoryStorage()
        await dest_world(storage)
        assert (await storage.write(entries=[Entry(path=Path("/src/ok.txt"), content="o")])).success is True
        assert (await storage.delete(path=Path("/src/sub"), authority=SYSTEM)).success is True
        sessions = attempts(monkeypatch, storage)
        result = await _transfer(storage, verb, _pair("/src", "/dst/c"), EVE)
        assert len(sessions) == 1
        assert result.success is True, result.errors
        assert await paths_under(storage, "/dst/c") == {"/dst/c", "/dst/c/ok.txt"}
        assert "/src/sub" in await paths_under(storage, "/src")

    async def test_the_same_grown_call_succeeds_where_the_region_is_open(self, monkeypatch) -> None:
        """The grown call's control: with the region open, the same two pairs succeed in one attempt."""
        storage = await self._grown_world(sub="add")
        sessions = attempts(monkeypatch, storage)
        result = await storage.copy(operations=_GROWN, authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 1
        assert await row_at(storage, "/dst/c/in/sub/f.txt") is not None

    async def test_a_moved_basis_redrives_an_in_place_refusal(self, monkeypatch) -> None:
        """An in-place refusal first proves the caller's rights still stand: a moved basis redrives it.

        Guards the ``hold_rights`` before the in-place refusal: without it
        the stamp staged at the second pair is never read, and the call ends in one attempt.
        """
        storage = await self._grown_world(sub="none")
        sessions = attempts(monkeypatch, storage)
        fired: list[int] = []

        async def second_pair_of_the_first_attempt() -> None:
            fired.append(len(sessions))
            if fired == [1, 1]:
                await stamp(sessions[-1], storage._host.tables, "eve")

        with installed("transfer:post-collect", second_pair_of_the_first_attempt):
            result = await storage.copy(operations=_GROWN, authority=EVE)
        assert len(sessions) == 2
        assert [(error.kind, error.path) for error in result.errors] == [(ErrorKind.permission_denied, "/dst/c/in/sub")]


class TestRequiredVid:
    """A move that requires its source's vid costs what a plain move costs, and a stale one moves nothing."""

    async def test_a_required_vid_adds_no_statement(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        twins = [Entry(path=Path(path), content="x") for path in ("/d/p.txt", "/d/k.txt")]
        assert (await storage.write(entries=twins, parents=True)).success is True
        seen = vid_in(await storage.stat(path=Path("/d/k.txt")))
        await storage._host.settle_statistics()
        statements = recorded(storage)
        plain = await storage.move(operations=[ResolvedPair(Path("/d/p.txt"), Path("/d/p2.txt"))])
        assert plain.success is True, plain.errors
        without = statements.verbs()
        statements.clear()
        pair = [ResolvedPair(Path("/d/k.txt"), Path("/d/k2.txt"))]
        keyed = await storage.move(operations=pair, if_vids={Path("/d/k.txt"): seen})
        assert keyed.success is True, keyed.errors
        assert statements.verbs() == without
        assert len(without) == 16
        await storage.close()

    async def test_a_stale_vid_issues_no_mutation_statement(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])).success is True
        statements = recorded(storage)
        pair = [ResolvedPair(Path("/a.txt"), Path("/b.txt"))]
        refused = await storage.move(operations=pair, if_vids={Path("/a.txt"): "0" * 20})
        assert [error.kind for error in refused.errors] == [ErrorKind.conflict]
        assert statements.mutations() == []
        await storage.close()


class TestReplacingTransfers:
    """Database-level invariants and race redrives for replacing moves and copies."""

    async def test_replacing_copy_clears_both_body_tables_across_sources(self) -> None:
        storage = InMemoryStorage()
        assert (await storage.write(entries=[Entry(path=Path("/bin.dat"), data=b"\x00\x01\x02")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/txt.txt"), content="hello")])).success is True
        tables = storage._host.tables
        # Replace bytes occupant with text source -> 0 rows in vfs_blobs, 1 in vfs_content.
        assert (
            await storage.copy(operations=[ResolvedPair(Path("/txt.txt"), Path("/bin.dat"))], replace=True)
        ).success is True
        bin_row = await row_at(storage, "/bin.dat")
        assert bin_row is not None
        async with storage._host.session_factory() as session:
            blob_n = len(
                (
                    await session.execute(
                        select(tables.blobs.c.entry_id).where(tables.blobs.c.entry_id == bin_row["entry_id"])
                    )
                ).all()
            )
            text_n = len(
                (
                    await session.execute(
                        select(tables.content.c.entry_id).where(tables.content.c.entry_id == bin_row["entry_id"])
                    )
                ).all()
            )
        assert (blob_n, text_n) == (0, 1)
        # Replace text occupant with bytes source -> 0 rows in vfs_content, 1 in vfs_blobs.
        assert (await storage.write(entries=[Entry(path=Path("/bin2.dat"), data=b"\xaa\xbb")])).success is True
        assert (
            await storage.copy(operations=[ResolvedPair(Path("/bin2.dat"), Path("/txt.txt"))], replace=True)
        ).success is True
        txt_row = await row_at(storage, "/txt.txt")
        assert txt_row is not None
        async with storage._host.session_factory() as session:
            blob_n2 = len(
                (
                    await session.execute(
                        select(tables.blobs.c.entry_id).where(tables.blobs.c.entry_id == txt_row["entry_id"])
                    )
                ).all()
            )
            text_n2 = len(
                (
                    await session.execute(
                        select(tables.content.c.entry_id).where(tables.content.c.entry_id == txt_row["entry_id"])
                    )
                ).all()
            )
        assert (blob_n2, text_n2) == (1, 0)
        await storage.close()

    async def test_replacing_move_and_copy_preserve_expected_entry_ids_and_reset_index_flags(self) -> None:
        storage = InMemoryStorage()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="alpha")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="beta")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="gamma")])).success is True
        assert (await storage.rebuild()).success is True
        a_before = await row_at(storage, "/a.txt")
        b_before = await row_at(storage, "/b.txt")
        c_before = await row_at(storage, "/c.txt")
        assert a_before is not None and b_before is not None and c_before is not None
        # Replacing copy keeps b's entry_id and resets index flags.
        assert (await storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt"))], replace=True)).success
        b_after = await row_at(storage, "/b.txt")
        assert b_after is not None and b_after["entry_id"] == b_before["entry_id"]
        assert (b_after["chunked"], b_after["encoded"], b_after["indexable"]) == (False, False, False)
        # Replacing move keeps a's entry_id at /c.txt and leaves c's entry_id tombstoned.
        assert (await storage.move(operations=[ResolvedPair(Path("/a.txt"), Path("/c.txt"))], replace=True)).success
        c_live = await row_at(storage, "/c.txt")
        assert c_live is not None and c_live["entry_id"] == a_before["entry_id"]
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            trashed = (
                (
                    await session.execute(
                        select(entry.c.entry_id, entry.c.deleted_at, entry.c.trash_root_id).where(
                            entry.c.path == "/c.txt", entry.c.deleted_at.is_not(None)
                        )
                    )
                )
                .mappings()
                .one()
            )
        assert trashed["entry_id"] == c_before["entry_id"]
        assert trashed["trash_root_id"] == c_before["entry_id"]
        await storage.close()

    async def test_rival_write_to_occupant_at_post_collect_redrives_replacing_move_and_copy(self, monkeypatch) -> None:
        storage = InMemoryStorage()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="moved")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="orig")])).success is True
        entry = storage._host.tables.entry
        sessions = attempts(monkeypatch, storage)
        # Bumping /b.txt inside the post-collect window flips tombstone_roots' version guard -> StaleSnapshot redrive.
        bump_b = clearing(
            "transfer:post-collect",
            lambda: sessions[-1].execute(
                update(entry).where(entry.c.path == "/b.txt").values(version=entry.c.version + 1)
            ),
        )
        with installed("transfer:post-collect", bump_b):
            moved = await storage.move(operations=_pair("/a.txt", "/b.txt"), replace=True)
        assert moved.success is True, moved.errors
        assert len(sessions) == 2
        assert (await storage.read(path=Path("/.vfs/trash/b.txt"))).one().content == "orig"
        # Same for replacing copy: bumping /d.txt flips the guarded claim -> StaleSnapshot redrive.
        assert (await storage.write(entries=[Entry(path=Path("/s.txt"), content="src-body")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/d.txt"), content="orig-d")])).success is True
        sessions.clear()
        bump_d = clearing(
            "transfer:post-collect",
            lambda: sessions[-1].execute(
                update(entry).where(entry.c.path == "/d.txt").values(version=entry.c.version + 1)
            ),
        )
        with installed("transfer:post-collect", bump_d):
            copied = await storage.copy(operations=_pair("/s.txt", "/d.txt"), replace=True)
        assert copied.success is True, copied.errors
        assert len(sessions) == 2
        assert (await storage.read(path=Path("/d.txt"), version=1)).one().content == "orig-d"
        await storage.close()

    async def test_rival_create_at_free_dest_redrives_into_permission_denied_when_caller_holds_add_only(
        self, monkeypatch
    ) -> None:
        storage = InMemoryStorage()
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/src"), authority=SYSTEM)).success is True
        assert (await storage.mkdir(path=Path("/dst"), authority=SYSTEM)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/src/f.txt"), content="mine")], authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/src"), principal="eve", level="read_write", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/dst"), principal="eve", level="add", authority=SYSTEM)).success
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        # Attempt 1 sees /dst/t.txt free and lands a rival row at post-collect -> unique-violation redrive;
        # between attempt 1's rollback and attempt 2, the rival commits /dst/t.txt -> permission_denied.
        original_retry = storage._host.with_retry
        committed_rival = False

        async def retry_with_rival(fn: Any) -> Any:
            nonlocal committed_rival
            calls = 0

            async def wrapped() -> Any:
                nonlocal calls, committed_rival
                calls += 1
                if calls == 2 and not committed_rival:
                    committed_rival = True
                    assert (
                        await storage.write(
                            entries=[Entry(path=Path("/dst/t.txt"), content="system-secret")], authority=SYSTEM
                        )
                    ).success
                return await fn()

            return await original_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_rival)
        rival = clearing(
            "transfer:post-collect",
            lambda: land(sessions[-1], tables, "/dst/t.txt", "system", "add"),
        )
        with installed("transfer:post-collect", rival):
            refused = await storage.move(operations=_pair("/src/f.txt", "/dst/t.txt"), replace=True, authority=EVE)
        assert refused.success is False
        assert [(e.kind, e.path) for e in refused.errors] == [(ErrorKind.permission_denied, "/dst/t.txt")]
        assert len(sessions) >= 2
        assert (await storage.read(path=Path("/dst/t.txt"), authority=SYSTEM)).one().content == "system-secret"
        await storage.close()

    async def test_replacing_copy_never_arms_posture_watch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")], authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/"), principal="eve", level="contribute", authority=SYSTEM)).success
        await storage._host.settle_statistics()
        statements = recorded(storage)
        copied = await storage.copy(operations=_pair("/a.txt", "/b.txt"), replace=True, authority=EVE)
        assert copied.success is True, copied.errors
        # Replacing copy updates an existing row in place without reading vfs_principal_stamps for posture holds.
        assert not any("vfs_principal_stamps" in sql and "'*'" in sql for sql in statements)
        await storage.close()

    async def test_replacing_copy_edge_branches_unverifiable_dialect_and_non_content_bytes(self, monkeypatch) -> None:
        storage = InMemoryStorage()
        tables = storage._host.tables
        # 1. Missing-body occupant and unhashed occupant emit integrity warnings and archive cleanly.
        assert (await storage.write(entries=[Entry(path=Path("/src.txt"), content="fresh")])).success
        assert (await storage.write(entries=[Entry(path=Path("/miss.txt"), content="gone")])).success
        assert (await storage.write(entries=[Entry(path=Path("/unh.txt"), content="old")])).success
        async with storage._host.session_factory() as session, session.begin():
            miss_sub = select(tables.entry.c.entry_id).where(tables.entry.c.path == "/miss.txt").scalar_subquery()
            await session.execute(delete(tables.content).where(tables.content.c.entry_id == miss_sub))
            await session.execute(
                update(tables.entry).where(tables.entry.c.path == "/unh.txt").values(content_hash=None)
            )
        r_miss = await storage.copy(operations=_pair("/src.txt", "/miss.txt"), replace=True)
        r_unh = await storage.copy(operations=_pair("/src.txt", "/unh.txt"), replace=True)
        assert r_miss.success is True and r_miss.errors and r_miss.errors[0].kind == ErrorKind.integrity
        assert r_unh.success is True and r_unh.errors and r_unh.errors[0].kind == ErrorKind.integrity
        # 2. Fallback binary archival when occupant lacks a live version row.
        assert (await storage.write(entries=[Entry(path=Path("/b_src.bin"), data=b"\x01\x02")])).success
        assert (await storage.write(entries=[Entry(path=Path("/b_dst.bin"), data=b"\x03\x04")])).success
        async with storage._host.session_factory() as session, session.begin():
            bd_sub = select(tables.entry.c.entry_id).where(tables.entry.c.path == "/b_dst.bin").scalar_subquery()
            await session.execute(delete(tables.versions).where(tables.versions.c.entry_id == bd_sub))
        assert (await storage.copy(operations=_pair("/b_src.bin", "/b_dst.bin"), replace=True)).success is True
        assert (
            await storage.read(path=Path("/b_dst.bin"), version=1, columns=frozenset({"data"}))
        ).one().data == b"\x03\x04"
        # 3. Rival bumps source mid-window -> _read_guarded_body raises StaleSnapshot and redrives.
        sessions = attempts(monkeypatch, storage)
        bump_src = clearing(
            "transfer:post-collect",
            lambda: sessions[-1].execute(
                update(tables.entry).where(tables.entry.c.path == "/src.txt").values(version=tables.entry.c.version + 1)
            ),
        )
        with installed("transfer:post-collect", bump_src):
            redriven = await storage.copy(operations=_pair("/src.txt", "/unh.txt"), replace=True)
        assert redriven.success is True and len(sessions) == 2
        # 4. Non-content_bytes profile (Postgres code path) handles replacing text copy cleanly.
        assert (await storage.write(entries=[Entry(path=Path("/pg_s.txt"), content="pg-new")])).success
        assert (await storage.write(entries=[Entry(path=Path("/pg_d.txt"), content="pg-old")])).success
        monkeypatch.setattr(storage._host, "_profile", dc_replace(storage._host.profile, content_bytes=False))
        pg_cp = await storage.copy(operations=_pair("/pg_s.txt", "/pg_d.txt"), replace=True)
        assert pg_cp.success is True and (await storage.read(path=Path("/pg_d.txt"))).one().content == "pg-new"
        # 5. Unverifiable dialect (no sane rowcount, no RETURNING) refuses replacing move and copy with unsupported.
        dialect = storage._host.engine.dialect
        monkeypatch.setattr(dialect, "supports_sane_rowcount", False)
        monkeypatch.setattr(dialect, "update_returning", False)
        unsup_cp = await storage.copy(operations=_pair("/src.txt", "/pg_d.txt"), replace=True)
        unsup_mv = await storage.move(operations=_pair("/src.txt", "/pg_d.txt"), replace=True)
        assert [e.kind for e in unsup_cp.errors] == [ErrorKind.unsupported]
        assert [e.kind for e in unsup_mv.errors] == [ErrorKind.unsupported]
        await storage.close()

    async def test_destination_if_vids_redrive_and_self_move_source_vid(self, monkeypatch) -> None:
        storage = InMemoryStorage()
        tables = storage._host.tables
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")])).success
        a_vid = vid_in(await storage.stat(path=Path("/a.txt")))
        # Single-form self-move with replace=True and source if_vid still checks src vid before unchanged.
        stale_self = await storage.move(
            operations=_pair("/a.txt", "/a.txt"), replace=True, if_vids={Path("/a.txt"): "0" * 20}
        )
        assert [e.kind for e in stale_self.errors] == [ErrorKind.conflict]
        ok_self = await storage.move(
            operations=_pair("/a.txt", "/a.txt"), replace=True, if_vids={Path("/a.txt"): a_vid}
        )
        assert ok_self.success is True and ok_self.one().status == "unchanged"
        # Rival write to occupant at post-collect redrives replacing copy/move into stale_vid.
        b_vid = vid_in(await storage.stat(path=Path("/b.txt")))
        sessions = attempts(monkeypatch, storage)
        original_retry = storage._host.with_retry
        rival_ran = False

        async def retry_with_rival_write(fn: Any) -> Any:
            nonlocal rival_ran
            calls = 0

            async def wrapped() -> Any:
                nonlocal calls, rival_ran
                calls += 1
                if calls == 2 and not rival_ran:
                    rival_ran = True
                    assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b-rival")])).success
                return await fn()

            return await original_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_rival_write)
        bump_b = clearing(
            "transfer:post-collect",
            lambda: sessions[-1].execute(
                update(tables.entry).where(tables.entry.c.path == "/b.txt").values(version=tables.entry.c.version + 1)
            ),
        )
        with installed("transfer:post-collect", bump_b):
            stale_cp = await storage.copy(
                operations=_pair("/a.txt", "/b.txt"), replace=True, if_dest_vids={Path("/b.txt"): b_vid}
            )
        assert stale_cp.success is False and [(e.kind, e.path) for e in stale_cp.errors] == [
            (ErrorKind.conflict, "/b.txt")
        ]
        assert rival_ran is True and len(sessions) == 3  # 2 copy attempts + 1 rival write
        # Rival create at free dest under ABSENT redrives into occupant_exists.
        rival_created = False

        async def retry_with_rival_create(fn: Any) -> Any:
            nonlocal rival_created
            calls = 0

            async def wrapped() -> Any:
                nonlocal calls, rival_created
                calls += 1
                if calls == 2 and not rival_created:
                    rival_created = True
                    assert (await storage.write(entries=[Entry(path=Path("/free.txt"), content="r")])).success
                return await fn()

            return await original_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_rival_create)
        sessions.clear()
        land_free = clearing(
            "transfer:post-collect",
            lambda: land(sessions[-1], tables, "/free.txt", "system", "read_write"),
        )
        with installed("transfer:post-collect", land_free):
            occ = await storage.copy(
                operations=_pair("/a.txt", "/free.txt"), replace=True, if_dest_vids={Path("/free.txt"): ABSENT}
            )
        assert occ.success is False and [(e.kind, e.path) for e in occ.errors] == [(ErrorKind.exists, "/free.txt")]
        assert occ.errors[0].data is not None and "vid" in occ.errors[0].data
        assert rival_created is True and len(sessions) == 3  # 2 copy attempts + 1 rival write
        await storage.close()

    async def test_damaged_or_unhashed_source_matching_healthy_occupant_bytes_mints_version(self) -> None:
        """Replacing healthy occ with a damaged or unhashed source of equal bytes must mint v2, not corrupt v1."""
        alice = Authority.of(Principal("alice"))
        bob = Authority.of(Principal("bob"))
        carol = Authority.of(Principal("carol"))
        for mode in ("damaged", "unhashed"):
            storage = InMemoryStorage()
            tables = storage._host.tables
            assert (
                await storage.write(entries=[Entry(path=Path("/occ.txt"), content="hello")], authority=alice)
            ).success
            assert (await storage.write(entries=[Entry(path=Path("/src.txt"), content="hello")], authority=bob)).success
            bad_hash = "0" * 64 if mode == "damaged" else None
            async with storage._host.session_factory() as session:
                await session.execute(
                    update(tables.entry).where(tables.entry.c.path == "/src.txt").values(content_hash=bad_hash)
                )
                await session.commit()
            cp = await storage.copy(operations=_pair("/src.txt", "/occ.txt"), replace=True, authority=bob)
            assert cp.success is True, mode
            vers_after_cp = await storage.versions(path=Path("/occ.txt"), authority=SYSTEM)
            assert [v.version for v in vers_after_cp.rows] == [2, 1], mode
            # Subsequent write by Carol must archive Bob's v2, never corrupt Alice's healthy v1.
            wr = await storage.write(entries=[Entry(path=Path("/occ.txt"), content="world")], authority=carol)
            assert wr.success is True
            assert all(w.data is None or w.data.get("version") != 1 for w in wr.errors), (mode, wr.errors)
            v1_read = await storage.read(path=Path("/occ.txt"), version=1, authority=SYSTEM)
            assert v1_read.success is True and v1_read.rows[0].content == "hello", mode
            await storage.close()

    async def test_rename_to_self_registers_entry_in_own_and_blocks_later_overwrite(self) -> None:
        """A batch [(a, a), (b, a)] with replace=True must refuse invalid rather than corrupting row[0]."""
        for op in ("move", "copy"):
            storage = InMemoryStorage()
            assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="aaa")], authority=SYSTEM)).success
            assert (
                await storage.write(entries=[Entry(path=Path("/b.txt"), content="bbbbbbbb")], authority=SYSTEM)
            ).success
            method = getattr(storage, op)
            res = await method(
                operations=[
                    ResolvedPair(src=Path("/a.txt"), dest=Path("/a.txt")),
                    ResolvedPair(src=Path("/b.txt"), dest=Path("/a.txt")),
                ],
                replace=True,
                authority=SYSTEM,
            )
            assert res.success is False, op
            assert res.errors[0].kind is ErrorKind.invalid, (op, res.errors)
            assert (await storage.read(path=Path("/a.txt"), authority=SYSTEM)).rows[0].content == "aaa"
            await storage.close()

    async def test_replacing_copy_with_unhashed_markdown_clears_stale_extracted_links(self) -> None:
        """Replacing an indexed markdown occupant with an unhashed markdown source re-extracts links on refresh."""
        storage = InMemoryStorage()
        tables = storage._host.tables
        assert (
            await storage.write(
                entries=[
                    Entry(path=Path("/old.md"), content="old"),
                    Entry(path=Path("/new.md"), content="new"),
                    Entry(path=Path("/doc.md"), content="See [old](/old.md)"),
                    Entry(path=Path("/src.md"), content="See [new](/new.md)"),
                ],
                authority=SYSTEM,
            )
        ).success
        assert (await storage.rebuild()).success
        before = await storage.traverse(method="outbound", paths=[Path("/doc.md")], authority=SYSTEM)
        assert [str(e.target) for e in before.edges if e.type == "links"] == ["/old.md"]

        async with storage._host.session_factory() as session:
            await session.execute(
                update(tables.entry).where(tables.entry.c.path == "/src.md").values(content_hash=None)
            )
            await session.commit()
        assert (await storage.copy(operations=_pair("/src.md", "/doc.md"), replace=True, authority=SYSTEM)).success
        assert (await storage.refresh()).success
        after = await storage.traverse(method="outbound", paths=[Path("/doc.md")], authority=SYSTEM)
        assert [str(e.target) for e in after.edges if e.type == "links"] == ["/new.md"]
        await storage.close()

    async def test_replacing_copy_offloads_large_body_hashing_and_measurement(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Bodies at or past MEASURE_OFFLOAD_BYTES offload hashing/measurement off the event loop."""
        storage = InMemoryStorage()
        big_old = "a" * (MEASURE_OFFLOAD_BYTES + 16)
        big_new = "b" * (MEASURE_OFFLOAD_BYTES + 16)
        assert (await storage.write(entries=[Entry(path=Path("/occ.txt"), content=big_old)], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/src.txt"), content=big_new)], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/same.txt"), content=big_old)], authority=SYSTEM)).success

        offload_calls = 0
        real_call_offloaded = versions_mod.call_offloaded
        real_offloaded_per_call = versions_mod.offloaded_per_call

        async def spy_call_offloaded(*args: Any, **kwargs: Any) -> Any:
            nonlocal offload_calls
            offload_calls += 1
            return await real_call_offloaded(*args, **kwargs)

        async def spy_offloaded_per_call(*args: Any, **kwargs: Any) -> Any:
            nonlocal offload_calls
            offload_calls += 1
            return await real_offloaded_per_call(*args, **kwargs)

        monkeypatch.setattr(versions_mod, "call_offloaded", spy_call_offloaded)
        monkeypatch.setattr(versions_mod, "offloaded_per_call", spy_offloaded_per_call)

        # 1. Identical large body hits digest_raw offload in _execute_replace_copy.
        same = await storage.copy(operations=_pair("/same.txt", "/occ.txt"), replace=True, authority=SYSTEM)
        assert same.success is True and same.rows[0].status == "unchanged"
        assert offload_calls >= 1

        # 2. Different large body hits digest_raw + offloaded_per_call in mint_replaced_copy_version.
        offload_calls = 0
        diff = await storage.copy(operations=_pair("/src.txt", "/occ.txt"), replace=True, authority=SYSTEM)
        assert diff.success is True and diff.rows[0].status == "updated"
        assert offload_calls >= 2
        await storage.close()

    async def test_replacing_transfer_regression_corners_src_check_and_add_caller_absent_nondisclosure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Direct storage.copy checks src if_vids and dest if_dest_vids; add-only ABSENT avoids occupant leaks."""
        bob = Authority.of(Principal("bob"))
        ann = Authority.of(Principal("ann"))
        storage = InMemoryStorage()
        tables = storage._host.tables
        assert (await storage.write(entries=[Entry(path=Path("/src.txt"), content="new")], authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/occ.txt"), content="old")], authority=bob)).success
        assert (await storage.write(entries=[Entry(path=Path("/unh.txt"), content="raw")], authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/"), principal="ann", level="add", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/"), principal="bob", level="add", authority=SYSTEM)).success
        src_vid = (await storage.stat(path=Path("/src.txt"), authority=SYSTEM)).rows[0].vid
        occ_vid = (await storage.stat(path=Path("/occ.txt"), authority=SYSTEM)).rows[0].vid
        assert src_vid is not None and occ_vid is not None

        # 1. Direct storage.copy checks src if_vids and dest if_dest_vids independently.
        stale_src = await storage.copy(
            operations=_pair("/src.txt", "/occ.txt"),
            replace=True,
            if_vids={Path("/src.txt"): cast("Any", "0" * 20)},
            if_dest_vids={Path("/occ.txt"): occ_vid},
            authority=SYSTEM,
        )
        assert stale_src.success is False and [(e.kind, e.path) for e in stale_src.errors] == [
            (ErrorKind.conflict, "/src.txt")
        ]
        cp = await storage.copy(
            operations=_pair("/src.txt", "/occ.txt"),
            replace=True,
            if_vids={Path("/src.txt"): src_vid},
            if_dest_vids={Path("/occ.txt"): occ_vid},
            authority=SYSTEM,
        )
        assert cp.success is True

        # 2. Steady-state: add-only caller passing ABSENT over bob's file gets permission_denied (no occupant leak).
        denied = await storage.copy(
            operations=_pair("/src.txt", "/occ.txt"),
            replace=True,
            if_dest_vids={Path("/occ.txt"): ABSENT},
            authority=ann,
        )
        assert denied.success is False and denied.errors[0].kind is ErrorKind.permission_denied

        # 3. Unhashed occupant under ABSENT returns exists with vid/version and omits content_hash.
        async with storage._host.session_factory() as session:
            await session.execute(
                update(tables.entry).where(tables.entry.c.path == "/unh.txt").values(content_hash=None)
            )
            await session.commit()
        unh = await storage.copy(
            operations=_pair("/src.txt", "/unh.txt"),
            replace=True,
            if_dest_vids={Path("/unh.txt"): ABSENT},
            authority=SYSTEM,
        )
        assert unh.success is False and unh.errors[0].kind is ErrorKind.exists
        assert (
            unh.errors[0].data is not None and "vid" in unh.errors[0].data and "content_hash" not in unh.errors[0].data
        )

        # 4. Mid-window rival create at free dest for add-only caller under ABSENT redrives into permission_denied.
        sessions = attempts(monkeypatch, storage)
        original_retry = storage._host.with_retry
        rival_created = False

        async def retry_with_bob_create(fn: Any) -> Any:
            nonlocal rival_created
            calls = 0

            async def wrapped() -> Any:
                nonlocal calls, rival_created
                calls += 1
                if calls == 2 and not rival_created:
                    rival_created = True
                    assert (
                        await storage.write(entries=[Entry(path=Path("/race.txt"), content="b")], authority=bob)
                    ).success
                return await fn()

            return await original_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_bob_create)
        land_race = clearing(
            "transfer:post-snapshot",
            lambda: land(sessions[-1], tables, "/race.txt", "bob", "none"),
        )
        with installed("transfer:post-snapshot", land_race):
            raced = await storage.copy(
                operations=_pair("/src.txt", "/race.txt"),
                replace=True,
                if_dest_vids={Path("/race.txt"): ABSENT},
                authority=ann,
            )
        assert raced.success is False and raced.errors[0].kind is ErrorKind.permission_denied
        assert rival_created is True
        await storage.close()

    async def test_named_source_and_dest_preconditions_on_move_and_copy(self) -> None:
        """if_vids always guards sources; if_dest_vids always guards destinations under replace=True."""
        alice = Authority.of(Principal("alice"))
        bob = Authority.of(Principal("bob"))
        storage = InMemoryStorage()
        for path, body in (("/a.txt", "a"), ("/b.txt", "b"), ("/c.txt", "c")):
            assert (await storage.write(entries=[Entry(path=Path(path), content=body)], authority=SYSTEM)).success
        a_vid = vid_in(await storage.stat(path=Path("/a.txt")))
        b_vid = vid_in(await storage.stat(path=Path("/b.txt")))
        c_vid = vid_in(await storage.stat(path=Path("/c.txt")))
        wrong = cast("Any", "0" * 20)

        # 1. Direct storage refuses if_dest_vids (including {}) when replace=False without claiming request_key.
        for idx, op in enumerate((storage.move, storage.copy)):
            for j, dest_vids in enumerate(({}, {Path("/b.txt"): b_vid})):
                key = f"no-replace-{idx}-{j}"
                bad = await op(
                    operations=_pair("/a.txt", "/b.txt"),
                    replace=False,
                    if_dest_vids=dest_vids,
                    request_key=key,
                )
                assert bad.success is False and bad.errors[0].kind is ErrorKind.invalid
                # Key was never claimed: a subsequent valid call with the same key succeeds.
                ok = await storage.copy(operations=_pair("/a.txt", f"/free-{idx}-{j}.txt"), request_key=key)
                assert ok.success is True

        # 2. Source if_vids on copy (both plain and replace=True): stale -> conflict, ABSENT -> conflict, match -> ok.
        stale_cp = await storage.copy(operations=_pair("/a.txt", "/free.txt"), if_vids={Path("/a.txt"): wrong})
        assert stale_cp.success is False and [(e.kind, e.path) for e in stale_cp.errors] == [
            (ErrorKind.conflict, "/a.txt")
        ]
        assert stale_cp.errors[0].retryable is False and stale_cp.errors[0].data == {"version": 1, "vid": a_vid}
        abs_cp = await storage.copy(operations=_pair("/a.txt", "/free.txt"), if_vids={Path("/a.txt"): ABSENT})
        assert abs_cp.success is False and [(e.kind, e.path) for e in abs_cp.errors] == [(ErrorKind.conflict, "/a.txt")]
        # Duplicate source in copy batch reports one stale_vid conflict per stale source.
        dup_cp = await storage.copy(
            operations=[ResolvedPair(Path("/a.txt"), Path("/x1.txt")), ResolvedPair(Path("/a.txt"), Path("/x2.txt"))],
            if_vids={Path("/a.txt"): wrong},
        )
        assert dup_cp.success is False and [(e.kind, e.path) for e in dup_cp.errors] == [(ErrorKind.conflict, "/a.txt")]

        # 3. Combined source if_vids + destination if_dest_vids on replacing copy.
        ok_cp = await storage.copy(
            operations=_pair("/a.txt", "/b.txt"),
            replace=True,
            if_vids={Path("/a.txt"): a_vid},
            if_dest_vids={Path("/b.txt"): b_vid},
        )
        assert ok_cp.success is True and ok_cp.one().status == "updated"
        b_vid2 = vid_in(await storage.stat(path=Path("/b.txt")))

        # 4. Self-copy with replace=True enforces needs.replaced and checks if_dest_vids without KeyError.
        assert (await storage.write(entries=[Entry(path=Path("/owned.txt"), content="o")], authority=bob)).success
        assert (await storage.set_posture(path=Path("/owned.txt"), posture="read", authority=SYSTEM)).success
        owned_vid = vid_in(await storage.stat(path=Path("/owned.txt")))
        denied_self = await storage.copy(
            operations=_pair("/owned.txt", "/owned.txt"),
            replace=True,
            if_dest_vids={Path("/owned.txt"): ABSENT},
            authority=alice,
        )
        assert denied_self.success is False and denied_self.errors[0].kind is ErrorKind.permission_denied
        # Owner (bob) gets exists on if_dest_vids=ABSENT, conflict on wrong, unchanged on match.
        abs_self = await storage.copy(
            operations=_pair("/owned.txt", "/owned.txt"),
            replace=True,
            if_dest_vids={Path("/owned.txt"): ABSENT},
            authority=bob,
        )
        assert abs_self.success is False and abs_self.errors[0].kind is ErrorKind.exists
        stale_self = await storage.copy(
            operations=_pair("/owned.txt", "/owned.txt"),
            replace=True,
            if_dest_vids={Path("/owned.txt"): wrong},
            authority=bob,
        )
        assert stale_self.success is False and stale_self.errors[0].kind is ErrorKind.conflict
        ok_self = await storage.copy(
            operations=_pair("/owned.txt", "/owned.txt"),
            replace=True,
            if_vids={Path("/owned.txt"): owned_vid},
            if_dest_vids={Path("/owned.txt"): owned_vid},
            authority=bob,
        )
        assert ok_self.success is True and ok_self.one().status == "unchanged"

        # 5. Chained batch: [("/a", "/b"), ("/b", "/c")] with if_vids={"/b": b_vid2} refuses invalid (no synthetic vid).
        mutated_chain = await storage.move(
            operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/b.txt"), Path("/c.txt"))],
            replace=True,
            if_vids={Path("/a.txt"): a_vid, Path("/b.txt"): b_vid2},
            if_dest_vids={Path("/b.txt"): b_vid2, Path("/c.txt"): c_vid},
        )
        assert mutated_chain.success is False and mutated_chain.errors[0].kind is ErrorKind.invalid

        # Valid shift chain [("/b", "/c"), ("/a", "/b")] with both roles succeeds cleanly.
        valid_chain = await storage.move(
            operations=[ResolvedPair(Path("/b.txt"), Path("/c.txt")), ResolvedPair(Path("/a.txt"), Path("/b.txt"))],
            replace=True,
            if_vids={Path("/b.txt"): b_vid2, Path("/a.txt"): a_vid},
            if_dest_vids={Path("/c.txt"): c_vid, Path("/b.txt"): ABSENT},
        )
        assert valid_chain.success is True
        await storage.close()

    async def test_post_gate_revocation_redrives_before_source_and_self_dest_vids(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A posture revocation after gate_transfer redrives instead of leaking post-revocation vids."""
        alice = Authority.of(Principal("alice"))
        storage = InMemoryStorage()
        tables = storage._host.tables
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/open"), authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/open"), principal="alice", level="add", authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/pub"), authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/pub/a.txt"), content="v1")], authority=SYSTEM)).success
        assert (await storage.mkdir(path=Path("/pub2"), authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/pub2"), posture="read_write", authority=SYSTEM)).success
        assert (await storage.write(entries=[Entry(path=Path("/pub2/b.txt"), content="b1")], authority=SYSTEM)).success
        a_vid = vid_in(await storage.stat(path=Path("/pub/a.txt"), authority=SYSTEM))
        b_vid = vid_in(await storage.stat(path=Path("/pub2/b.txt"), authority=SYSTEM))

        sessions = attempts(monkeypatch, storage)
        original_retry = storage._host.with_retry

        async def run_revocation_race(path: str, posture: Any, level_rank: int, call: Any) -> Any:
            revoked = False

            async def retry_with_revoke(fn: Any) -> Any:
                nonlocal revoked
                calls = 0

                async def wrapped() -> Any:
                    nonlocal calls, revoked
                    calls += 1
                    if calls == 2 and not revoked:
                        revoked = True
                        assert (await storage.set_posture(path=Path(path), posture=posture, authority=SYSTEM)).success
                        assert (
                            await storage.write(entries=[Entry(path=Path(path), content="secret")], authority=SYSTEM)
                        ).success
                    return await fn()

                return await original_retry(wrapped)

            monkeypatch.setattr(storage._host, "with_retry", retry_with_revoke)
            narrow = clearing(
                "transfer:post-snapshot",
                lambda: sessions[-1].execute(
                    update(tables.entry)
                    .where(tables.entry.c.path == path)
                    .values(everyone_level=level_rank, version=tables.entry.c.version + 1)
                ),
            )
            with installed("transfer:post-snapshot", narrow):
                res = await call()
            assert revoked is True
            return res

        # 1. Source if_vids race on copy (narrowed to none) redrives into not_found without leaking post-revocation vid.
        res_src = await run_revocation_race(
            "/pub/a.txt",
            "none",
            0,
            lambda: storage.copy(
                operations=_pair("/pub/a.txt", "/open/out.txt"),
                if_vids={Path("/pub/a.txt"): a_vid},
                authority=alice,
            ),
        )
        assert res_src.success is False and [(e.kind, e.path) for e in res_src.errors] == [
            (ErrorKind.not_found, "/pub/a.txt")
        ]
        assert not (res_src.errors[0].data or {}).get("vid")

        # 2. Self-transfer if_dest_vids race (narrowed to read) passes source admit, trips dest admit, redrives cleanly.
        res_self = await run_revocation_race(
            "/pub2/b.txt",
            "read",
            2,
            lambda: storage.copy(
                operations=_pair("/pub2/b.txt", "/pub2/b.txt"),
                replace=True,
                if_dest_vids={Path("/pub2/b.txt"): b_vid},
                authority=alice,
            ),
        )
        assert res_self.success is False and [(e.kind, e.path) for e in res_self.errors] == [
            (ErrorKind.permission_denied, "/pub2/b.txt")
        ]
        assert not (res_self.errors[0].data or {}).get("vid")
        await storage.close()

    async def test_chained_self_transfer_and_descendant_preconditions_refuse_invalid(self) -> None:
        """Chained self-transfers and copied/moved directory descendants never leak rolled-back synthetic vids."""
        storage = InMemoryStorage()
        for path, body in (("/a.txt", "a"), ("/b.txt", "b"), ("/d1/f.txt", "d")):
            assert (
                await storage.write(entries=[Entry(path=Path(path), content=body)], parents=True, authority=SYSTEM)
            ).success
        b_vid = vid_in(await storage.stat(path=Path("/b.txt")))
        wrong = cast("Any", "0" * 20)

        # 1. Chained self-transfer over a pair that moved/copied into /b.txt or created /new.txt refuses invalid.
        for op in (storage.move, storage.copy):
            r_occ = await op(
                operations=[ResolvedPair(Path("/a.txt"), Path("/b.txt")), ResolvedPair(Path("/b.txt"), Path("/b.txt"))],
                replace=True,
                if_dest_vids={Path("/b.txt"): b_vid},
            )
            assert r_occ.success is False and r_occ.errors[0].kind is ErrorKind.invalid
            r_new = await op(
                operations=[
                    ResolvedPair(Path("/a.txt"), Path("/new.txt")),
                    ResolvedPair(Path("/new.txt"), Path("/new.txt")),
                ],
                replace=True,
                if_dest_vids={Path("/new.txt"): ABSENT},
            )
            assert r_new.success is False and r_new.errors[0].kind is ErrorKind.invalid

        # 2. Copied and moved directory descendants referenced by a later pair's if_vids refuse invalid.
        for op in (storage.copy, storage.move):
            r_desc = await op(
                operations=[
                    ResolvedPair(Path("/d1"), Path("/d2")),
                    ResolvedPair(Path("/d2/f.txt"), Path("/out.txt")),
                ],
                if_vids={Path("/d2/f.txt"): wrong},
            )
            assert r_desc.success is False and r_desc.errors[0].kind is ErrorKind.invalid
        await storage.close()
