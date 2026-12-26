"""Write-vs-topology coherence — the two-sided guards on the parent row.

Seam-staged one-shot repros for every closed window: each test stages a
rival effect on the verb's own session at a named seam, then asserts the
guard that owns that window either aborts the batch or refuses the row.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import Select, delete, insert, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from tests.support.database_helpers import _ReturningSession, _staged_material, _url, begin_as_writer, purge
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.vids import TEST_MINT
from vfs.authority import Authority
from vfs.models import Entry, EntryRow
from vfs.models.rows import build_vfs_tables
from vfs.offload import offload_pool
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.descent import hinted
from vfs.storage.backends.database.dialects import (
    GENERIC,
    POSTGRESQL,
    PROFILES,
    SQLITE,
    StaleSnapshot,
    profile_for,
    statement_budget,
)
from vfs.storage.backends.database.integrity import BodyCheck
from vfs.storage.backends.database.seams import clear, installed
from vfs.storage.backends.database.serialized import claim
from vfs.storage.backends.database.staging import PreImage, StagedEntry, WritePlan
from vfs.storage.backends.database.topology import transfer_rows
from vfs.storage.backends.database.trash import (
    delete_rows,
    destroy_plan,
    destroy_rows,
    restore_plan,
    restore_rows,
)
from vfs.storage.backends.database.writes import (
    _CLOBBER_COLUMNS,
    _bump_by_values,
    _bump_parents,
    _bump_values_stmt,
    _classify_arbitration_loss,
    _classify_guard_misses,
    _entry_values,
    _resolve_rows,
    _update_materials,
    _upsert_layer,
    _values_update_stmt,
    edit_rows,
    write_rows,
)
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

# A profile whose zero-row guard redrives, as the floor's does, over the live SQLite session.
REDRIVE = replace(SQLITE, guard_miss="redrive")


# ---------------------------------------------------------------------------
# Write-vs-topology coherence — the two-sided guards on the parent row
# ---------------------------------------------------------------------------


class TestWriteVsTopologyCoherence:
    """Seam-staged one-shot repros for every closed window.

    Handlers run on the verb's own session, so their effects are exactly
    what the guards' current reads would see from a committed rival —
    SQLite's single-writer lock rules out a genuine second connection,
    which is what the engine-leg race suite is for.
    """

    async def test_bump_guard_aborts_when_a_parent_relocates_mid_batch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                stmt = update(entry).where(entry.c.path == "/d").values(path="/d-moved", name="d-moved")
                await session.execute(stmt)

            with installed("write:before-apply", rival), pytest.raises(StaleSnapshot):
                await write_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    entries=[Entry(path=Path("/d/f.txt"), content="x")],
                    overwrite=True,
                    parents=False,
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        # Nothing committed: no torn child, and the parent stands untouched.
        assert (await storage.stat(path=Path("/d/f.txt"))).success is False
        assert (await storage.stat(path=Path("/d"))).success is True
        await storage.close()

    async def test_bump_guard_aborts_when_a_parent_is_destroyed_mid_batch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                await session.execute(delete(entry).where(entry.c.path == "/d"))

            with installed("write:before-apply", rival), pytest.raises(StaleSnapshot):
                await write_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    entries=[Entry(path=Path("/d/f.txt"), content="x")],
                    overwrite=True,
                    parents=False,
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        assert (await storage.stat(path=Path("/d/f.txt"))).success is False
        await storage.close()

    async def test_backend_redrives_a_stale_snapshot_and_classifies_exhaustion(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        monkeypatch.setattr(storage._host, "_retry_base_delay", 0.0)  # the classification is pinned, not the backoff
        await storage.mkdir(path=Path("/d"))
        fired = 0

        async def once() -> None:
            nonlocal fired
            fired += 1
            if fired == 1:
                raise StaleSnapshot("staged miss")

        with installed("write:before-apply", once):
            result = await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")])
        assert result.success is True
        assert fired == 2  # attempt one raised, the redrive landed

        async def always() -> None:
            raise StaleSnapshot("staged miss")

        with installed("write:before-apply", always):
            exhausted = await storage.write(entries=[Entry(path=Path("/d/g.txt"), content="x")])
        assert exhausted.success is False
        [error] = exhausted.errors
        assert error.kind == ErrorKind.conflict
        assert error.retryable is True
        assert error.data is None  # an in-band stale snapshot has no engine code behind it
        await storage.close()

    async def test_edit_conflicts_when_an_ancestor_relocated_mid_window(self, tmp_path) -> None:
        # A subtree rewrite moves descendant paths without bumping their
        # versions — the path predicate, not the version, must miss.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="old")], parents=True)
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                stmt = update(entry).where(entry.c.path == "/d/f.txt").values(path="/gone/f.txt")
                await session.execute(stmt)

            with installed("write:before-apply", rival):
                result = await edit_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    edits=[EditOperation(old="old", new="new")],
                    targets=[Path("/d/f.txt")],
                    authority=None,
                    executor=offload_pool(),
                    mint=host.mint,
                    check=BodyCheck(offload_pool()),
                )
            await session.rollback()
        assert result.success is False
        [error] = result.errors
        assert error.kind == ErrorKind.conflict
        assert (await storage.read(path=Path("/d/f.txt"))).rows[0].content == "old"
        await storage.close()

    async def test_write_never_adopts_a_row_whose_stored_path_disagrees(self, tmp_path) -> None:
        # The ghost name-squat: a row matched by (parent_id, name) whose
        # stored path contradicts the requested address absorbs nothing.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        ghost_id = str(ULID())
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            d_id = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/d"))).scalar_one()
            await conn.execute(
                insert(entry).values(
                    entry_id=ghost_id,
                    parent_id=d_id,
                    path="/elsewhere/late.txt",
                    name="late.txt",
                    kind="file",
                    version=5,
                    everyone_level=LEVEL_RANK["read_write"],
                    size_bytes=4,
                    lines=1,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
        result = await storage.write(entries=[Entry(path=Path("/d/late.txt"), content="mine")])
        assert result.success is False
        [error] = result.errors
        assert error.kind == ErrorKind.conflict
        assert error.retryable is True
        async with host.session_factory() as session:
            conn = await session.connection()
            row = (await conn.execute(select(entry.c.version, entry.c.path).where(entry.c.entry_id == ghost_id))).one()
        assert (row.version, row.path) == (5, "/elsewhere/late.txt")
        await storage.close()

    async def test_copy_refuses_a_torn_pair_when_a_rival_lands_between_its_reads(self, tmp_path) -> None:
        # Metadata is read narrow, bodies in bounded pages afterwards; a
        # rival between the two reads is a redrive, never a torn pair.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/src.txt"), content="original body")])
        host = storage._host
        tables = host.tables
        entry = tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                src = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/src.txt"))).scalar_one()
                await session.execute(
                    update(entry).where(entry.c.entry_id == src).values(content_hash="rival-hash", size_bytes=10)
                )
                await session.execute(delete(tables.content).where(tables.content.c.entry_id == src))
                await session.execute(
                    insert(tables.content).values(entry_id=src, created_at=datetime.now(UTC), content="rival body")
                )

            with installed("transfer:post-collect", rival), pytest.raises(StaleSnapshot, match="under the copy"):
                await transfer_rows(
                    session,
                    tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    op="copy",
                    operations=[ResolvedPair(src=Path("/src.txt"), dest=Path("/copy.txt"))],
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        # Nothing landed under the torn observation; the redrive copies the rival's coherent pair.
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/src.txt"), dest=Path("/copy.txt"))])
        assert copied.success is True
        back = await storage.read(path=Path("/copy.txt"), columns=frozenset({"content", "content_hash"}))
        assert back.rows[0].content == "original body"
        await storage.close()

    async def test_delete_claim_misses_when_a_rival_lands_post_collect(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                # A rival create's parent bump: the descendant list is stale.
                stmt = update(entry).where(entry.c.path == "/d").values(version=entry.c.version + 1)
                await session.execute(stmt)

            with installed("delete:post-collect", rival), pytest.raises(StaleSnapshot):
                await delete_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    targets=[Path("/d")],
                    cascade=True,
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        # The verb redrives clean once the rival is out of the window.
        assert (await storage.delete(path=Path("/d"))).success is True
        await storage.close()

    async def test_move_claim_misses_when_a_rival_lands_post_collect(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                stmt = update(entry).where(entry.c.path == "/d").values(version=entry.c.version + 1)
                await session.execute(stmt)

            with installed("transfer:post-collect", rival), pytest.raises(StaleSnapshot):
                await transfer_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    op="move",
                    operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))],
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        assert (await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))])).success is True
        await storage.close()

    async def test_restore_guard_misses_a_rival_that_restored_the_row(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                # An unserialized rival restores the row after the ladder ran: the clear's guard must miss.
                await session.execute(
                    update(entry)
                    .where(entry.c.path == "/d/f.txt")
                    .values(deleted_at=None, trash_root_id=None, name_generation=0, version=entry.c.version + 1)
                )

            async def _judge_restore(s):
                plan = await restore_plan(
                    s,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    targets=[Path("/d/f.txt")],
                    authority=None,
                    hint=lambda s2, errors: hinted(s2, entry, errors, host.profile, host.membership_budget),
                    mint=host.mint,
                )
                return plan.refusals, plan

            with installed("restore:post-resolve", rival), pytest.raises(StaleSnapshot):
                await restore_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    judge=_judge_restore,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_restore_claim_loses_to_a_rival_create_at_the_name(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)
            gone = (await session.execute(select(entry).where(entry.c.path == "/d/f.txt"))).mappings().one()

            async def rival() -> None:
                # A new file takes the name after the ladder ran: the claim breaks the name key.
                made = {key: value for key, value in gone.items() if key != "id"}
                made |= {"entry_id": str(ULID()), "deleted_at": None, "trash_root_id": None}
                await session.execute(insert(entry).values({**made, "name_generation": 0}))

            async def _judge_restore(s):
                plan = await restore_plan(
                    s,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    targets=[Path("/d/f.txt")],
                    authority=None,
                    hint=lambda s2, errors: hinted(s2, entry, errors, host.profile, host.membership_budget),
                    mint=host.mint,
                )
                return plan.refusals, plan

            with installed("restore:post-resolve", rival), pytest.raises(StaleSnapshot, match="took the name"):
                await restore_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    judge=_judge_restore,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_purge_deletes_entries_first_so_a_rival_body_cannot_leak(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        assert (await storage.delete(path=Path("/d"))).success is True
        host = storage._host
        tables = host.tables
        entry = tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)
            f_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/d/f.txt"))).scalar_one()

            async def rival() -> None:
                clear("purge:pre-entry-delete")
                # The rival's content replace: delete-then-insert of the body.
                await session.execute(delete(tables.content).where(tables.content.c.entry_id == f_id))
                await session.execute(
                    insert(tables.content).values(entry_id=f_id, created_at=datetime.now(UTC), content="fresh")
                )

            async def _judge_destroy(s):
                plan = await destroy_plan(
                    s,
                    tables,
                    host.profile,
                    host.membership_budget,
                    path=Path("/.vfs/trash/d"),
                    authority=Authority.system(),
                    shows=None,
                    trash_days=90,
                )
                return plan.refusals, plan

            with installed("purge:pre-entry-delete", rival):
                result = await destroy_rows(
                    session,
                    tables,
                    host.profile,
                    host.membership_budget,
                    path=Path("/.vfs/trash/d"),
                    authority=Authority.system(),
                    judge=_judge_destroy,
                    mint=host.mint,
                )
            assert result.success is True
            leftovers = (await session.execute(select(tables.content.c.entry_id))).all()
            await session.rollback()
        # The side-table pass ran after the entry delete over the same ids:
        # the rival's fresh body rode out with the subtree.
        assert leftovers == []
        await storage.close()

    async def test_a_retention_pass_reclaims_only_aged_orphan_bodies(self, tmp_path) -> None:
        # Both body tables drain the same way: an aged orphan text row and
        # an aged orphan blob row go, the young ones stay for a later pass.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        host = storage._host
        tables = host.tables
        old_id, young_id, old_blob, young_blob = (str(ULID()) for _ in range(4))
        aged, fresh = datetime.now(UTC) - timedelta(hours=25), datetime.now(UTC) - timedelta(hours=1)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(insert(tables.content).values(entry_id=old_id, created_at=aged, content="old orphan"))
            await conn.execute(insert(tables.content).values(entry_id=young_id, created_at=fresh, content="young"))
            await conn.execute(insert(tables.blobs).values(entry_id=old_blob, created_at=aged, data=b"\x00old"))
            await conn.execute(insert(tables.blobs).values(entry_id=young_blob, created_at=fresh, data=b"\x00new"))
            await session.commit()
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True  # reclaims are warnings, not failures
        warnings = [e for e in result.errors if e.severity == Severity.warning]
        assert [w.data["entry_id"] for w in warnings if w.data] == [old_id, old_blob]
        assert {w.kind for w in warnings} == {ErrorKind.internal}
        assert "vfs_content row" in warnings[0].message and "vfs_blobs row" in warnings[1].message
        async with host.session_factory() as session:
            conn = await session.connection()
            texts = {row.entry_id for row in await conn.execute(select(tables.content.c.entry_id))}
            blobs = {row.entry_id for row in await conn.execute(select(tables.blobs.c.entry_id))}
        assert (texts, blobs) == ({young_id}, {young_blob})
        await storage.close()

    async def test_bump_values_arm_is_a_guarded_join_and_verifies_the_count(self) -> None:
        # The set-based arm SQLite cannot execute (postgres): the
        # statement joins (entry_id, path) and the RETURNING count is the
        # proof — one short row raises for the whole batch.
        tables = build_vfs_tables()
        pairs = [("A" * 26, "/a"), ("B" * 26, "/b")]
        double = _ReturningSession([{"entry_id": pairs[0][0]}])
        with pytest.raises(StaleSnapshot):
            await _bump_by_values(cast("AsyncSession", double), tables.entry, 32_000, 900, pairs)
        sql = str(double.statements[0].compile(dialect=postgresql.dialect()))
        assert "FROM (VALUES" in sql
        assert "incoming.v_path" in sql  # the address guard joins the VALUES row
        assert "RETURNING" in sql

    async def test_the_values_arm_bumps_no_parent_deleted_mid_batch(self) -> None:
        """Guards a file filed live beneath a directory a rival sent to the trash, on the arm Postgres runs.

        The deleted parent keeps its id and its path, so its liveness alone tells it from the live one.
        Only its SQL is read, since SQLite cannot parse the statement and so no row can be judged without a server.
        """
        sql = str(_bump_values_stmt(build_vfs_tables().entry, [("A" * 26, "/a")]).compile(dialect=postgresql.dialect()))
        assert "vfs_entries.deleted_at IS NULL" in sql.partition("WHERE")[2]

    async def test_guard_miss_mode_is_declared_per_dialect(self) -> None:
        assert GENERIC.guard_miss == "redrive"
        assert PROFILES["sqlite"].guard_miss == "reprobe"
        # A Postgres file write reads the latest commit, so a miss is a rival's commit inside the attempt.
        assert PROFILES["postgresql"].guard_miss == "redrive"
        # Unknown dialects inherit the conservative floor.
        assert profile_for("exotic").guard_miss == "redrive"

    async def test_redrive_mode_raises_instead_of_classifying_off_the_probe(self, tmp_path) -> None:
        # The redrive declaration through the live aggregate arm: a
        # zero-row guard must not be blamed off a probe the isolation
        # level would falsify — the whole method retries instead.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)
            found = await session.execute(select(entry.c.entry_id, entry.c.version).where(entry.c.path == "/a.txt"))
            row = found.one()
            stale = StagedEntry(
                path=Path("/a.txt"),
                parent=Path("/"),
                kind="file",
                persistence="update",
                entry_id=row.entry_id,
                content="a2",
                base=PreImage(version=999_999),
                version=1_000_000,
            )
            with pytest.raises(StaleSnapshot):
                await _update_materials(
                    session,
                    entry,
                    REDRIVE,
                    host.parameter_budget,
                    host.membership_budget,
                    [stale],
                    now=datetime.now(UTC),
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_move_address_race_redrives(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                root_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=root_id,
                        path="/e",
                        name="e",
                        kind="file",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("transfer:post-collect", rival), pytest.raises(StaleSnapshot):
                await transfer_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    op="move",
                    operations=[ResolvedPair(src=Path("/d"), dest=Path("/e"))],
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_copy_address_race_redrives(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/src.txt"), content="x")])
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                root_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=root_id,
                        path="/copy.txt",
                        name="copy.txt",
                        kind="file",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("transfer:post-collect", rival), pytest.raises(StaleSnapshot):
                await transfer_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    op="copy",
                    operations=[ResolvedPair(src=Path("/src.txt"), dest=Path("/copy.txt"))],
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_purge_raises_when_a_collected_row_vanishes(self, tmp_path) -> None:
        # Collected entries cannot lawfully vanish under the serialization
        # point — a shortfall on the entry delete is a stale list, redriven.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(
            entries=[Entry(path=Path("/d/a.txt"), content="a"), Entry(path=Path("/d/b.txt"), content="b")],
            parents=True,
        )
        assert (await storage.delete(path=Path("/d"))).success is True
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                clear("purge:pre-entry-delete")
                await session.execute(delete(entry).where(entry.c.path == "/d/a.txt"))

            async def _judge_destroy(s):
                plan = await destroy_plan(
                    s,
                    host.tables,
                    host.profile,
                    host.membership_budget,
                    path=Path("/.vfs/trash/d"),
                    authority=Authority.system(),
                    shows=None,
                    trash_days=90,
                )
                return plan.refusals, plan

            with installed("purge:pre-entry-delete", rival), pytest.raises(StaleSnapshot):
                await destroy_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.membership_budget,
                    path=Path("/.vfs/trash/d"),
                    authority=Authority.system(),
                    judge=_judge_destroy,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_upsert_path_index_escape_redrives(self, tmp_path) -> None:
        # A rival claims the path with a different (parent_id, name): the
        # declared arbitration index never fires, the raw unique violation
        # is caught at the chunk savepoint, and the row-wise redrive blames
        # the exact row with the ladder's own conflict.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                root_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=root_id,
                        path="/d/late.txt",
                        name="squatter",
                        kind="file",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("write:before-apply", rival), pytest.raises(StaleSnapshot):
                await write_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    entries=[Entry(path=Path("/d/late.txt"), content="mine")],
                    overwrite=True,
                    parents=False,
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_resolve_rows_refuses_a_ghost_instead_of_absorbing(self, tmp_path) -> None:
        # The catch-retry arm's occupant probe: the matched row's stored
        # path contradicts the request — never absorbed, retryable conflict.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            d_id = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/d"))).scalar_one()
            await conn.execute(
                insert(entry).values(
                    entry_id=str(ULID()),
                    parent_id=d_id,
                    path="/elsewhere/late.txt",
                    name="late.txt",
                    kind="file",
                    version=1,
                    everyone_level=LEVEL_RANK["read_write"],
                    size_bytes=0,
                    lines=0,
                    created_at=now,
                    updated_at=now,
                )
            )
            staged = StagedEntry(
                path=Path("/d/late.txt"),
                parent=Path("/d"),
                kind="file",
                persistence="insert",
                entry_id=str(ULID()),
                content="mine",
            )
            rows = [_entry_values(staged, d_id, None, now, 2)]
            errors = await _resolve_rows(session, entry, [staged], rows, overwrite=True, mint=TEST_MINT)
            await session.rollback()
        [error] = errors
        assert error.kind == ErrorKind.conflict
        assert error.retryable is True
        assert staged.persistence == "insert"  # never rewritten to absorb
        await storage.close()

    async def test_arbitration_loss_with_a_vanished_occupant_redrives(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        async with host.session_factory() as session:
            await session.connection()
            staged = _staged_material("/x.txt", str(ULID()))
            with pytest.raises(StaleSnapshot):
                await _classify_arbitration_loss(
                    session,
                    host.tables.entry,
                    staged,
                    {"parent_id": str(ULID()), "name": "x.txt"},
                    clobber=False,
                    mint=host.mint,
                )
        await storage.close()

    async def test_classifier_redrive_mode_raises_for_any_miss(self) -> None:
        tables = build_vfs_tables()
        staged = _staged_material("/x.txt", str(ULID()))
        double = _ReturningSession([])
        with pytest.raises(StaleSnapshot):
            await _classify_guard_misses(
                cast("AsyncSession", double), tables.entry, REDRIVE, 900, [staged], mint=TEST_MINT
            )

    async def test_bump_parents_dispatches_by_declared_capability(self) -> None:
        tables = build_vfs_tables()
        parent_id = "D" * 26

        def plan() -> WritePlan:
            committed = {"/d": {"entry_id": parent_id, "path": "/d"}}
            built = WritePlan(committed, authority=None, budget=4_096, mint=TEST_MINT)  # ty: ignore[invalid-argument-type]
            built.stage_create(Path("/d/f.txt"), kind="file", content="x")
            return built

        # The set-based arm: a guarded VALUES join, verified by RETURNING.
        values_double = _ReturningSession([{"entry_id": parent_id}])
        errors = await _bump_parents(cast("AsyncSession", values_double), tables.entry, POSTGRESQL, 32_000, 900, plan())
        assert errors == []
        assert "FROM (VALUES" in str(values_double.statements[0].compile(dialect=postgresql.dialect()))
        # The per-row floor: no sane aggregate, each statement's own rowcount.
        floor_double = _ReturningSession([{"entry_id": parent_id}])
        errors = await _bump_parents(cast("AsyncSession", floor_double), tables.entry, SQLITE, 32_000, 900, plan())
        assert errors == []
        # Nothing verifiable: the classified refusal, never a blind bump.
        blind = _ReturningSession([])
        blind.get_bind = lambda: SimpleNamespace(
            dialect=SimpleNamespace(
                update_returning=False,
                update_returning_multifrom=False,
                supports_sane_rowcount=False,
                supports_sane_multi_rowcount=False,
            )
        )
        errors = await _bump_parents(cast("AsyncSession", blind), tables.entry, GENERIC, 32_000, 900, plan())
        assert [e.kind for e in errors] == [ErrorKind.unsupported]

    async def test_new_seams_fire_inside_their_verbs(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(
            entries=[Entry(path=Path("/d/f.txt"), content="x"), Entry(path=Path("/m.txt"), content="y")],
            parents=True,
        )
        fired: list[str] = []

        def recorder(name: str):
            async def handler() -> None:
                fired.append(name)

            return handler

        with installed("delete:post-collect", recorder("delete:post-collect")):
            assert (await storage.delete(path=Path("/d"))).success is True
        with installed("transfer:post-collect", recorder("transfer:post-collect")):
            assert (await storage.move(operations=[ResolvedPair(src=Path("/m.txt"), dest=Path("/n.txt"))])).success
        with installed("restore:post-resolve", recorder("restore:post-resolve")):
            assert (await storage.restore(path=Path("/d"))).success is True
        with installed("purge:pre-entry-delete", recorder("purge:pre-entry-delete")):
            assert (await purge(storage, "/n.txt")).success is True
        assert fired == [
            "delete:post-collect",
            "transfer:post-collect",
            "restore:post-resolve",
            "purge:pre-entry-delete",
        ]
        await storage.close()

    async def test_claim_verifies_by_returning_when_rowcount_is_insane(self) -> None:
        tables = build_vfs_tables()
        entry = tables.entry
        stmt = update(entry).where(entry.c.entry_id == "X" * 26, entry.c.version == 1).values(version=2)

        def insane_bind(*, returning: bool) -> SimpleNamespace:
            dialect = SimpleNamespace(
                supports_sane_rowcount=False, update_returning=returning, delete_returning=returning
            )
            return SimpleNamespace(dialect=dialect)

        proven = _ReturningSession([{"entry_id": "X" * 26}])
        proven.get_bind = lambda: insane_bind(returning=True)
        assert await claim(cast("AsyncSession", proven), GENERIC, stmt, entry.c.entry_id, miss="m") is None
        missed = _ReturningSession([])
        missed.get_bind = lambda: insane_bind(returning=True)
        with pytest.raises(StaleSnapshot):
            await claim(cast("AsyncSession", missed), GENERIC, stmt, entry.c.entry_id, miss="m")
        # Nothing verifiable: the classified refusal, never a blind claim —
        # for the DELETE shape too, which consults delete_returning.
        blind = _ReturningSession([])
        blind.get_bind = lambda: insane_bind(returning=False)
        refused = await claim(cast("AsyncSession", blind), GENERIC, stmt, entry.c.entry_id, miss="m")
        assert refused is not None and refused.kind == ErrorKind.unsupported
        destroy = delete(entry).where(entry.c.entry_id == "X" * 26)
        refused = await claim(cast("AsyncSession", blind), GENERIC, destroy, entry.c.entry_id, miss="m")
        assert refused is not None and refused.kind == ErrorKind.unsupported

    async def test_unverifiable_claims_refuse_the_topology_verbs(self, tmp_path, monkeypatch) -> None:
        # An insane-rowcount, no-RETURNING dialect must refuse each claim
        # site with unsupported — never pass a guard it cannot prove.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        await storage.mkdir(path=Path("/b"))
        await storage.mkdir(path=Path("/d"))
        assert (await storage.write(entries=[Entry(path=Path("/t.txt"), content="y")])).success
        assert (await storage.delete(path=Path("/t.txt"))).success
        host = storage._host
        dialect = host.engine.sync_engine.dialect
        monkeypatch.setattr(dialect, "supports_sane_rowcount", False)
        monkeypatch.setattr(dialect, "update_returning", False)
        monkeypatch.setattr(dialect, "delete_returning", False)
        # The delete's tombstone claim.
        result = await storage.delete(path=Path("/a.txt"))
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.unsupported]
        # The move source claim, no occupant in the way.
        result = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/c.txt"))])
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.unsupported]
        # The restore claim, through the shared executor.
        result = await storage.restore(path=Path("/t.txt"))
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.unsupported]
        await storage.close()

    async def test_delete_marks_a_child_landed_after_its_snapshot(self, tmp_path) -> None:
        # The depth-2 window: a rival lands under a subdirectory after the
        # snapshot; the cascade statement runs later and marks it too.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/sub/keep.txt"), content="x")], parents=True)
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                sub_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/d/sub"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=sub_id,
                        path="/d/sub/new.txt",
                        name="new.txt",
                        kind="file",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("delete:post-collect", rival):
                result = await delete_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    targets=[Path("/d")],
                    cascade=True,
                    authority=None,
                    mint=host.mint,
                )
            assert result.success is True, result.errors
            live = (
                (
                    await session.execute(
                        select(entry.c.path).where(entry.c.path.like("/d/%"), entry.c.deleted_at.is_(None))
                    )
                )
                .scalars()
                .all()
            )
            late = (await session.execute(select(entry.c.deleted_at).where(entry.c.name == "new.txt"))).scalar_one()
            await session.rollback()
        # The late row was marked with its subtree: nothing live is stranded under the tombstone.
        assert live == []
        assert late is not None
        await storage.close()

    async def test_late_arrival_over_the_byte_budget_redrives_the_move(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/sub/keep.txt"), content="x")], parents=True)
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        # Fits MAX_STORED_PATH_LENGTH (1,005 B); moved under /mmmmmmmmmmmm (13 B) -> 1,016 B (<=1,024, >1,013).
        long_tail = "/d/sub/" + "/".join(["é" * 99] * 5) + "/x.t"
        assert len(long_tail) < 1013 and len(long_tail.encode()) == 1005
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def rival() -> None:
                sub_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/d/sub"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=sub_id,
                        path=long_tail,
                        name=long_tail.rsplit("/", 1)[-1],
                        kind="file",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("transfer:post-collect", rival), pytest.raises(StaleSnapshot):
                await transfer_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    op="move",
                    operations=[ResolvedPair(src=Path("/d"), dest=Path("/mmmmmmmmmmmm"))],
                    authority=None,
                    mint=host.mint,
                )
            await session.rollback()
        await storage.close()

    async def test_directory_adopting_its_rival_reports_unchanged(self, tmp_path) -> None:
        # Concurrent ancestor minting: the loser adopts the standing
        # directory and the batch converges to success, mkdir -p parity.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            await begin_as_writer(session)
            rival_id = str(ULID())

            async def rival() -> None:
                root_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=rival_id,
                        parent_id=root_id,
                        path="/x",
                        name="x",
                        kind="directory",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("write:before-apply", rival):
                result = await write_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    entries=[
                        Entry(path=Path("/x"), kind="directory"),
                        Entry(path=Path("/x/f.txt"), content="mine"),
                    ],
                    overwrite=False,
                    parents=True,
                    authority=None,
                    mint=host.mint,
                )
            stored = (await session.execute(select(entry.c.version).where(entry.c.path == "/x"))).scalar_one()
            await session.rollback()
        assert result.success is True, result.errors
        by_path = {str(o.path): o for o in result.rows}
        assert by_path["/x"].status == "unchanged"
        assert by_path["/x/f.txt"].status == "created"
        # The adopted parent is affirmed: attaching f.txt bumped the
        # rival's row, and the observation equals the stored state.
        assert stored == 2
        assert by_path["/x"].version == 2
        await storage.close()

    async def test_adopting_without_attaching_children_bumps_nothing(self, tmp_path) -> None:
        # An adopted create that changed no membership registers no bump:
        # neither the rival's row nor the grandparent moves — the same
        # versions a sequential exist_ok mkdir would leave.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        entry = host.tables.entry
        now = datetime.now(UTC)
        async with host.session_factory() as session:
            await begin_as_writer(session)
            root_before = (await session.execute(select(entry.c.version).where(entry.c.path == "/"))).scalar_one()

            async def rival() -> None:
                root_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=root_id,
                        path="/x",
                        name="x",
                        kind="directory",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        size_bytes=0,
                        lines=0,
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("write:before-apply", rival):
                result = await write_rows(
                    session,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    entries=[Entry(path=Path("/x"), kind="directory")],
                    overwrite=False,
                    parents=False,
                    authority=None,
                    mint=host.mint,
                )
            root_after = (await session.execute(select(entry.c.version).where(entry.c.path == "/"))).scalar_one()
            adopted = (await session.execute(select(entry.c.version).where(entry.c.path == "/x"))).scalar_one()
            await session.rollback()
        assert result.success is True, result.errors
        assert result.rows[0].status == "unchanged"
        assert result.rows[0].version == 1
        assert adopted == 1
        assert root_after == root_before
        await storage.close()

    async def test_write_refuses_when_the_parent_bump_cannot_be_verified(self, tmp_path, monkeypatch) -> None:
        # The writes-side twin of the topology capability test: a dialect
        # that can prove nothing refuses the whole write — never a child
        # committed under an unaffirmed parent.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.mkdir(path=Path("/d"))).success
        parent_version = (await storage.stat(path=Path("/d"))).rows[0].version
        dialect = storage._host.engine.sync_engine.dialect
        monkeypatch.setattr(dialect, "supports_sane_rowcount", False)
        monkeypatch.setattr(dialect, "supports_sane_multi_rowcount", False)
        result = await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")])
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.unsupported]
        monkeypatch.undo()
        assert (await storage.stat(path=Path("/d/f.txt"))).success is False
        assert (await storage.stat(path=Path("/d"))).rows[0].version == parent_version
        await storage.close()

    async def test_read_retry_exhaustion_classifies_conflict(self, tmp_path, monkeypatch) -> None:
        # Both retry channels exhaust identically on the read path too:
        # a retryable conflict with clean text, never raw driver output.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()

        async def exhausted(fn: object) -> Rows[EntryRow]:
            raise StaleSnapshot("a retryable engine conflict outlived 3 attempts")

        monkeypatch.setattr(storage._host, "with_retry", exhausted)
        result = await storage.stat(path=Path("/"))
        assert result.success is False
        error = result.errors[0]
        assert error.kind == ErrorKind.conflict
        assert error.retryable is True
        assert "outlived 3 attempts" in error.message
        await storage.close()

    async def test_first_touch_retry_exhaustion_classifies_conflict(self, tmp_path, monkeypatch) -> None:
        # The third with_retry caller: exhaustion during lazy first touch
        # is the same classified conflict, never a raw internal raise.
        storage = DatabaseStorage(url=_url(tmp_path))

        async def exhausted(fn: object) -> Rows[EntryRow]:
            raise StaleSnapshot("a retryable engine conflict outlived 3 attempts")

        monkeypatch.setattr(storage._host, "with_retry", exhausted)
        result = await storage.stat(path=Path("/"))
        assert result.success is False
        error = result.errors[0]
        assert error.kind == ErrorKind.conflict
        assert error.retryable is True
        assert "first touch kept losing to concurrent changes" in error.message
        assert "outlived 3 attempts" in error.message
        monkeypatch.undo()
        recovered = await storage.stat(path=Path("/"))
        assert recovered.success is True  # exhaustion never wedged readiness
        await storage.close()

    def test_statement_budget_measures_fixed_binds_and_caps_width(self) -> None:
        # The bump statement carries one fixed bind (the SQL-side
        # increment); the helper measures it off the compiled statement
        # and keeps the reserve clear of the engine cap.
        tables = build_vfs_tables()
        entry = tables.entry
        pair = ("A" * 26, "/a")
        dialect = postgresql.dialect()
        rows = statement_budget(
            lambda probe: _bump_values_stmt(entry, probe),
            pair,
            dialect,
            parameter_budget=2_099,
            row_width=2,
        )
        assert rows == (2_099 - 1 - 8) // 2
        assert rows * 2 + 1 <= 2_099 - 8
        # An even budget distinguishes the fixed-bind subtraction the
        # odd 2,099 pin arithmetically absorbs (1,045 vs 1,046).
        even = statement_budget(
            lambda probe: _bump_values_stmt(entry, probe),
            pair,
            dialect,
            parameter_budget=2_100,
            row_width=2,
        )
        assert even == (2_100 - 1 - 8) // 2
        capped = statement_budget(
            lambda probe: _bump_values_stmt(entry, probe),
            pair,
            dialect,
            parameter_budget=2_099,
            row_width=2,
            row_cap=100,
        )
        assert capped == 100
        # An understated width is drift: it must fail loudly at the
        # helper, never at row N of a production batch.
        with pytest.raises(AssertionError, match="row width"):
            statement_budget(
                lambda probe: _bump_values_stmt(entry, probe),
                pair,
                dialect,
                parameter_budget=2_099,
                row_width=1,
            )

    def test_statement_budget_charges_sparse_rows_at_the_declared_width(self) -> None:
        # NULL cells compile inline, so a sparse probe row measures a
        # smaller delta; the chunk is charged at the declared ceiling
        # regardless, or a mixed batch overflows the engine cap mid-run.
        tables = build_vfs_tables()
        entry = tables.entry
        dialect = postgresql.dialect()
        width = len(_CLOBBER_COLUMNS) + 6
        now = datetime.now(UTC)
        # The eight render-state columns ride between the flags and the stamp; the bit follows the address.
        render = ("text", None, None, None, None, None, None, None)
        full = (
            *(str(ULID()), 1, 2, 2, "/full.txt", True, "file", "h" * 64, "text/plain", "txt", 1, 4),
            *(False, False, False, *render, now),
        )
        sparse = (
            *(str(ULID()), 1, 2, None, "/sparse", None, "file", None, None, None, 0, 0, False, False, False),
            *(*render, now),
        )

        def budget(row: tuple[object, ...]) -> int:
            return statement_budget(
                lambda probe: _values_update_stmt(entry, probe),
                row,
                dialect,
                parameter_budget=2_099,
                row_width=width,
            )

        # The premise: the sparse probe really undershoots the ceiling.
        one = len(_values_update_stmt(entry, [sparse]).compile(dialect=dialect).bind_names)
        two = len(_values_update_stmt(entry, [sparse, sparse]).compile(dialect=dialect).bind_names)
        assert two - one < width
        assert budget(sparse) == budget(full)

    async def test_upsert_escape_that_classifies_keeps_the_chunk_loop_going(self) -> None:
        # An IntegrityError escaping ON CONFLICT re-drives row-wise; when
        # the probe classifies (a ghost refusal, not a vanished occupant)
        # the layer keeps its errors and moves to the next chunk.
        tables = build_vfs_tables()
        staged = StagedEntry(
            path=Path("/d/late.txt"),
            parent=Path("/d"),
            kind="file",
            persistence="insert",
            entry_id=str(ULID()),
            content="mine",
        )
        rows = [_entry_values(staged, "P" * 26, None, datetime.now(UTC), 2)]
        ghost = SimpleNamespace(entry_id="G" * 26, kind="file", path="/elsewhere/late.txt", version=1)

        class _Nested:
            async def __aenter__(self) -> _Nested:
                return self

            async def __aexit__(self, *exc: object) -> bool:
                return False

        class _ProbeResult:
            def one_or_none(self) -> SimpleNamespace:
                return ghost

        class _EscapeSession:
            def begin_nested(self) -> _Nested:
                return _Nested()

            async def execute(self, stmt: Any, params: Any = None) -> _ProbeResult:
                if isinstance(stmt, Select):
                    return _ProbeResult()
                raise IntegrityError("stmt", None, Exception("duplicate"))

        errors = await _upsert_layer(
            cast("AsyncSession", _EscapeSession()),
            tables.entry,
            SQLITE,
            [staged],
            rows,
            50,
            overwrite=True,
            mint=TEST_MINT,
        )
        [error] = errors
        assert error.kind == ErrorKind.conflict
        assert error.retryable is True
        assert "may not adopt" in error.message
        assert error.path == "/d/late.txt"  # distinct refusals stay distinct facts, told apart by their locus
        assert staged.persistence == "insert"  # the ghost was never absorbed


def _version_row(entry_id: str, version_number: int, created_at: datetime | None) -> dict[str, object]:
    """Minimal valid vfs_versions row for orphan-reclaim tests."""
    return {
        "entry_id": entry_id,
        "version_number": version_number,
        "payload_kind": "snapshot",
        "content_hash": "a" * 64,
        "lines": 1,
        "size_bytes": 1,
        "created_at": created_at,
        "source": "text",
        "content": "x",
    }


async def _seed_three_families(storage: DatabaseStorage) -> tuple[list[str], list[str]]:
    """Insert aged and young orphans across content, blobs, and versions; return (aged_ids, young_ids)."""
    host = storage._host
    tables = host.tables
    aged = datetime.now(UTC) - timedelta(hours=25)
    fresh = datetime.now(UTC) - timedelta(hours=1)
    old_c, young_c = str(ULID()), str(ULID())
    old_b, young_b = str(ULID()), str(ULID())
    old_v, young_v = str(ULID()), str(ULID())
    async with host.session_factory() as session:
        conn = await begin_as_writer(session)
        await conn.execute(insert(tables.content).values(entry_id=old_c, created_at=aged, content="old"))
        await conn.execute(insert(tables.content).values(entry_id=young_c, created_at=fresh, content="young"))
        await conn.execute(insert(tables.blobs).values(entry_id=old_b, created_at=aged, data=b"\x00old"))
        await conn.execute(insert(tables.blobs).values(entry_id=young_b, created_at=fresh, data=b"\x00new"))
        await conn.execute(insert(tables.versions).values(_version_row(old_v, 1, aged)))
        await conn.execute(insert(tables.versions).values(_version_row(old_v, 2, aged)))
        await conn.execute(
            insert(tables.version_subjects).values(entry_id=old_v, version_number=1, principal_id="alice")
        )
        await conn.execute(insert(tables.versions).values(_version_row(young_v, 1, fresh)))
        await conn.execute(
            insert(tables.version_subjects).values(entry_id=young_v, version_number=1, principal_id="bob")
        )
        await session.commit()
    return [old_c, old_b, old_v], [young_c, young_b, young_v]


class TestOrphanWindows:
    """Windowed orphan reclaim across vfs_content, vfs_blobs, and vfs_versions (with vfs_version_subjects)."""

    async def test_a_pass_reclaims_aged_orphan_version_rows_with_their_subjects(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        host = storage._host
        tables = host.tables
        old_v, null_v, young_v = str(ULID()), str(ULID()), str(ULID())
        aged = datetime.now(UTC) - timedelta(hours=25)
        fresh = datetime.now(UTC) - timedelta(hours=1)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(insert(tables.versions).values(_version_row(old_v, 1, aged)))
            await conn.execute(insert(tables.versions).values(_version_row(old_v, 2, aged)))
            await conn.execute(
                insert(tables.version_subjects).values(entry_id=old_v, version_number=1, principal_id="alice")
            )
            await conn.execute(
                insert(tables.version_subjects).values(entry_id=old_v, version_number=2, principal_id="bob")
            )
            # Null created_at counts as aged and is reclaimed without subjects too.
            await conn.execute(insert(tables.versions).values(_version_row(null_v, 1, None)))
            await conn.execute(insert(tables.versions).values(_version_row(young_v, 1, fresh)))
            await conn.execute(
                insert(tables.version_subjects).values(entry_id=young_v, version_number=1, principal_id="carol")
            )
            await session.commit()
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        warnings = [e for e in result.errors if e.severity == Severity.warning]
        assert {w.data["entry_id"] for w in warnings if w.data} == {old_v, null_v}
        assert all("vfs_versions row" in w.message and w.kind == ErrorKind.internal for w in warnings)
        async with host.session_factory() as session:
            remaining_versions = set((await session.execute(select(tables.versions.c.entry_id))).scalars())
            remaining_subjects = set((await session.execute(select(tables.version_subjects.c.entry_id))).scalars())
        assert remaining_versions == {young_v}
        assert remaining_subjects == {young_v}
        await storage.close()

    async def test_the_orphan_phases_walk_three_families_in_windows(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        host = storage._host
        tables = host.tables
        aged = datetime.now(UTC) - timedelta(hours=25)
        content_ids = sorted(str(ULID()) for _ in range(5))
        blob_ids = sorted(str(ULID()) for _ in range(5))
        version_ids = sorted(str(ULID()) for _ in range(5))
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            for eid in content_ids:
                await conn.execute(insert(tables.content).values(entry_id=eid, created_at=aged, content="c"))
            for eid in blob_ids:
                await conn.execute(insert(tables.blobs).values(entry_id=eid, created_at=aged, data=b"b"))
            for eid in version_ids:
                await conn.execute(insert(tables.versions).values(_version_row(eid, 1, aged)))
                await conn.execute(insert(tables.versions).values(_version_row(eid, 2, aged)))
            await session.commit()
        monkeypatch.setattr(type(host), "membership_budget", property(lambda _self: 2))
        seams_hit = 0

        async def count_slice() -> None:
            nonlocal seams_hit
            seams_hit += 1

        with installed("retention:after-slice", count_slice):
            result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        warnings = [e for e in result.errors if e.severity == Severity.warning]
        assert [w.data["entry_id"] for w in warnings if w.data] == [*content_ids, *blob_ids, *version_ids]
        # 1 empty roots slice + 3 content + 3 blobs + 3 versions + 1 empty history slice = 11 slices (10 seams).
        assert seams_hit == 10
        async with host.session_factory() as session:
            for table in (tables.content, tables.blobs, tables.versions):
                assert (await session.execute(select(table.c.entry_id))).all() == []
        await storage.close()

    async def test_a_file_with_one_young_version_row_keeps_all_its_rows(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        host = storage._host
        tables = host.tables
        mixed_id = str(ULID())
        aged = datetime.now(UTC) - timedelta(hours=25)
        fresh = datetime.now(UTC) - timedelta(hours=1)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(insert(tables.versions).values(_version_row(mixed_id, 1, aged)))
            await conn.execute(insert(tables.versions).values(_version_row(mixed_id, 2, fresh)))
            await conn.execute(
                insert(tables.version_subjects).values(entry_id=mixed_id, version_number=1, principal_id="alice")
            )
            await session.commit()
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        assert result.errors == []
        async with host.session_factory() as session:
            versions = sorted((await session.execute(select(tables.versions.c.version_number))).scalars())
            subjects = list((await session.execute(select(tables.version_subjects.c.entry_id))).scalars())
        assert versions == [1, 2]
        assert subjects == [mixed_id]
        await storage.close()

    @pytest.mark.parametrize("env_var", ENGINE_LEGS)
    async def test_aged_orphans_of_three_families_are_reclaimed_on_every_server_engine(self, env_var: str) -> None:
        async with server_storage(env_var) as storage:
            assert (await storage.first_touch()).success is True
            aged_ids, young_ids = await _seed_three_families(storage)
            result = await storage.destroy(path=Path("/.vfs/trash"))
            assert result.success is True
            warnings = [e for e in result.errors if e.severity == Severity.warning]
            assert [w.data["entry_id"] for w in warnings if w.data] == aged_ids
            tables = storage._host.tables
            async with storage._host.session_factory() as session:
                left_c = list((await session.execute(select(tables.content.c.entry_id))).scalars())
                left_b = list((await session.execute(select(tables.blobs.c.entry_id))).scalars())
                left_v = list((await session.execute(select(tables.versions.c.entry_id))).scalars())
                left_s = list((await session.execute(select(tables.version_subjects.c.entry_id))).scalars())
            assert (left_c, left_b, left_v, left_s) == ([young_ids[0]], [young_ids[1]], [young_ids[2]], [young_ids[2]])
