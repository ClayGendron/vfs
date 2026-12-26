"""Write mechanics beyond the conformance suite.

The conformance suite proves the verbs; this file holds the write-side
DB contract: one transaction per batch with statements bounded by tables
rather than entries, both arbitration arms (catch-retry and upsert)
resolving conflicts the plan could not see, the guarded-attribution
ladder past what SQLite executes natively, and trash as an ordinary
write target with no trash-specific arm.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import fields, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

import pytest
from sqlalchemy import Select, event, insert, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import asyncpg as asyncpg_dialect
from ulid import ULID

from tests.support.commit_worlds import (
    BOB,
    CAROL,
    attempts,
    clearing,
    drop_world,
    label_world,
    land,
    row_at,
    version_count,
)
from tests.support.commit_worlds import replace as replace_row
from tests.support.database_helpers import _ReturningSession, _staged_material, _url, begin_as_writer, writer_engine
from tests.support.integrity_contract import plant_rewrite
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement, sqlite_steps
from tests.support.vids import TEST_MINT, vid_in, vids_in
from vfs import AsyncVirtualFileSystem
from vfs import offload as offload_module
from vfs.authority import Authority, Principal
from vfs.models import MEASURED_BODY, BodyMetrics, Change, Entry, measure_bytes
from vfs.models.rows import build_vfs_tables, vid_at
from vfs.paths import ObjectKind, Path
from vfs.results import ErrorKind, ResultError, Severity
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import write_checks as write_checks_module
from vfs.storage.backends.database import writes as writes_module
from vfs.storage.backends.database.dialects import (
    POSTGRESQL,
    SQLITE,
    StaleSnapshot,
    statement_budget,
    supports_values_update,
)
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.integrity import BodyCheck
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.database.staging import PreImage, StagedEntry, WritePlan
from vfs.storage.backends.database.writes import (
    _CLOBBER_COLUMNS,
    _catch_retry_layer,
    _entry_values,
    _fetch_committed,
    _finish,
    _material_values,
    _resolve_rows,
    _update_materials,
    _upsert_layer,
    _values_update_stmt,
    edit_rows,
)
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT, VidMint

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable
    from pathlib import Path as FsPath
    from typing import Any

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.results import Rows


# ---------------------------------------------------------------------------
# Mutation core — DB-specific contract beyond the conformance suite
# ---------------------------------------------------------------------------


SYSTEM = Authority.system()

# An update of the entries table, on SQLite and in a server leg's own schema (``vfs_t_<hex>.vfs_entries``).
_ENTRIES_UPDATE = re.compile(r"UPDATE (?:\w+\.)?vfs_entries SET")


class TestWriteMechanics:
    """One transaction per batch, bounded statements, per-entry versions."""

    def test_material_values_and_clobber_columns_stay_in_lockstep(self) -> None:
        # Two encodings of the material-column set, one invariant: a key
        # added to either alone silently diverges create vs overwrite.
        staged = StagedEntry(
            path=Path("/f.txt"), parent=Path("/"), kind="file", persistence="insert", entry_id=str(ULID()), content="x"
        )
        material = _material_values(staged, datetime.now(UTC))
        assert set(material) == set(_CLOBBER_COLUMNS)

    def test_the_values_join_row_carries_the_bit_as_one_bind(self) -> None:
        """A row is 24 cells: its address, its bit and its material; each cell that is not NULL is one bind."""
        entry = build_vfs_tables().entry
        dialect = asyncpg_dialect.dialect()

        def binds(rows: list[tuple[object, ...]]) -> int:
            return len(_values_update_stmt(entry, rows).compile(dialect=dialect).params)

        staged = _staged_material("/f.txt", str(ULID()))
        quiet = _values_row(staged)
        stating = _values_row(replace(staged, executable=True))
        assert len(stating) == 24 == 5 + 1 + len(_CLOBBER_COLUMNS)
        # A NULL cell renders as a literal, so one more row costs the binds of its stated cells.
        assert binds([stating] * 2) - binds([stating]) == sum(cell is not None for cell in stating)
        assert binds([stating]) - binds([quiet]) == 1
        sql = str(_values_update_stmt(entry, [stating]).compile(dialect=dialect))
        # A NULL cell keeps the stored bit: the SET reads the column back, never the cell alone.
        assert "executable=coalesce(CAST(incoming.v_executable AS BOOLEAN), vfs_entries.executable)" in sql

    @pytest.mark.slow
    @pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
    async def test_a_ten_thousand_file_overwrite_issues_the_updates_the_budget_names(
        self, env_var: str | None, tmp_path: FsPath
    ) -> None:
        """An overwrite that states no bit: one update on SQLite, and budget pages of the values join elsewhere."""
        async with _plain_store(env_var, tmp_path) as storage:
            paths = [Path(f"/o/f{i:05d}.txt") for i in range(10_000)]
            made = await storage.write(entries=[Entry(path=p, content="one") for p in paths], parents=True)
            assert made.success is True, made.errors
            statements: list[str] = []
            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", lambda conn, cursor, sql, *rest: statements.append(sql))
            result = await storage.write(entries=[Entry(path=p, content="two") for p in paths])
            assert result.success is True, result.errors
            updates = [sql for sql in statements if _ENTRIES_UPDATE.match(" ".join(sql.split()))]
            host = storage._host
            if not supports_values_update(host.profile, engine.dialect):
                assert len(updates) == 1
                return
            row = _values_row(_staged_material("/o/f00000.txt", str(ULID())))
            rows = statement_budget(
                lambda probe: _values_update_stmt(host.tables.entry, probe),
                row,
                engine.dialect,
                parameter_budget=host.parameter_budget,
                row_width=len(row),
                row_cap=host.membership_budget,
            )
            assert len(updates) == math.ceil(len(paths) / rows)

    async def test_failed_batch_commits_nothing(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        good = await storage.write(entries=[Entry(path=Path("/keep.txt"), content="x")])
        assert good.success is True
        tables = storage._host.tables
        async with storage._host.engine.connect() as conn:
            rows_before = len((await conn.execute(select(tables.entry.c.id))).all())
        bad = await storage.write(
            entries=[Entry(path=Path("/new.txt"), content="y"), Entry(path=Path("/ghost/deep.txt"), content="z")]
        )
        assert bad.success is False
        async with storage._host.engine.connect() as conn:
            rows_after = len((await conn.execute(select(tables.entry.c.id))).all())
            orphans = (await conn.execute(select(tables.content.c.entry_id))).all()
        assert rows_after == rows_before
        assert len(orphans) == 1  # /keep.txt only
        await storage.close()

    async def test_batch_statement_count_is_bounded_by_tables_not_entries(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        entries = [Entry(path=Path(f"/f{i:03}.txt"), content=f"body {i}") for i in range(100)]
        result = await storage.write(entries=entries)
        assert result.success is True
        assert len(result.rows) == 100
        await storage._host.settle_statistics()
        # BEGIN + session PRAGMAs + plan select + the stamp watch + one insert
        # chunk + version mint (revision read + live rows) + content insert +
        # parent bump + the stamp hold — O(tables), never O(entries).
        own = [statement for statement in statements if not is_statistics_statement(statement)]
        assert len(own) <= 14, own
        # A 1,100-row layer exceeds SQLAlchemy's default 1,000-row insertmanyvalues page size
        # yet fits one 28-column statement (budget 1,167), so it must still issue one INSERT.
        statements.clear()
        wide = [Entry(path=Path(f"/w{i:04}.txt"), content="x") for i in range(1_100)]
        assert (await storage.write(entries=wide)).success is True
        entry_inserts = [s for s in statements if s.lstrip().upper().startswith("INSERT INTO VFS_ENTRIES")]
        assert len(entry_inserts) == 1, len(entry_inserts)
        await storage.close()

    async def test_write_statement_counts_are_pinned(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        def mutations() -> list[str]:
            control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE")
            return [s for s in statements if not s.startswith(control) and not is_statistics_statement(s)]

        created = await storage.write(entries=[Entry(path=Path("/pin.txt"), content="a")])
        assert created.success is True
        # The round-trip budget is a contract: fetch, the stamp watch, the
        # posture rows read for the label, insert, fs mirror insert, version
        # mint (revision read + live v1 insert), content insert, parent bump,
        # the stamp hold. A fresh row has no body to clear, so no delete runs,
        # and a text of one byte has no trigram, so no signature is stored.
        assert len(mutations()) == 10, mutations()
        assert not [s for s in mutations() if s.startswith("DELETE")], mutations()
        statements.clear()
        overwritten = await storage.write(entries=[Entry(path=Path("/pin.txt"), content="b")])
        assert overwritten.success is True
        # Fetch, guarded update, the version mint (revision read, body read,
        # in-place completion update via body_version, live v2 insert), the
        # content delete + content insert, and the delete of the signature a longer text
        # would have left — no blob delete, entry read-back, or version SELECT.
        assert len(mutations()) == 9, mutations()
        statements.clear()
        longer = await storage.write(entries=[Entry(path=Path("/pin.txt"), content="a longer text")])
        assert longer.success is True
        # The same statements, its signature's upsert in place of that delete.
        assert len(mutations()) == 9, mutations()
        assert [s.split()[0] for s in mutations() if "vfs_fresh" in s] == ["INSERT"]
        statements.clear()
        made = await storage.write(entries=[Entry(path=Path("/long.txt"), content="a longer text")])
        assert made.success is True
        assert len(mutations()) == 11, mutations()
        await storage.close()

    async def test_a_one_file_keyed_create_adds_three_statements(self, tmp_path) -> None:
        """Breaks if a keyed miss adds a statement past its lookup, its claim and its one page, or sends a SET."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
        created = await storage.write(entries=[Entry(path=Path("/pin.txt"), content="a")], request_key="k")
        assert created.success is True
        counted = [s for s in statements if not s.startswith(control) and not is_statistics_statement(s)]
        assert len(counted) == 13, counted
        added = [s for s in counted if "vfs_replay" in s]
        assert [s.split()[0] for s in added] == ["SELECT", "INSERT", "INSERT"], added
        assert "vfs_replay_pages" in added[0] and "INTO vfs_replay_pages" in added[2]
        assert not [s for s in statements if s.startswith("SET")]
        await storage.close()

    async def test_an_identical_rewrite_runs_the_snapshot_and_nothing_else(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        await storage._host.settle_statistics()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        again = await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])
        assert [(o.status, o.version) for o in again.rows] == [("unchanged", 1)]
        control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
        own = [s for s in statements if not s.startswith(control) and not is_statistics_statement(s)]
        # The snapshot and the byte proof are the whole call: no guarded update, no mint, no body replaced.
        assert len(own) == 2 and all(s.startswith("SELECT") for s in own), own
        versions = storage._host.tables.versions
        async with storage._host.session_factory() as peek:
            assert (await peek.execute(select(versions.c.version_number, versions.c.payload_kind))).all() == [
                (1, "live")
            ]
        await storage.close()

    async def test_an_unchanged_row_keeps_its_index_marks(self, tmp_path) -> None:
        # A rewrite clears the marks the index passes set, which sends the
        # file through the index again. An unchanged row must not.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        entry = storage._host.tables.entry
        marks = select(entry.c.chunked, entry.c.encoded, entry.c.indexable).where(entry.c.path == "/a.txt")
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await session.execute(update(entry).where(entry.c.path == "/a.txt").values(chunked=True, encoded=True))
            await session.commit()
            indexed = (await session.execute(marks)).one()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        async with storage._host.session_factory() as peek:
            assert (await peek.execute(marks)).one() == indexed
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="two")])).success is True
        async with storage._host.session_factory() as peek:
            assert (await peek.execute(marks)).one() != indexed
        await storage.close()

    @pytest.mark.parametrize("files", [100, pytest.param(10_000, marks=pytest.mark.slow)])
    async def test_an_identical_batch_rewrite_writes_no_row(self, files: int, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        entries = [Entry(path=Path(f"/f{i:05}.txt"), content=f"body {i}") for i in range(files)]
        assert (await storage.write(entries=entries)).success is True
        await storage._host.settle_statistics()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        again = await storage.write(entries=entries)
        assert again.success is True
        assert {(o.status, o.version) for o in again.rows} == {("unchanged", 1)}
        assert len(again.rows) == files
        written = [s for s in statements if s.startswith(("INSERT", "UPDATE", "DELETE"))]
        assert written == [], written[:3]
        await storage.close()

    async def test_edit_statement_count_is_pinned_and_probes_no_misses(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        assert (await storage.write(entries=[Entry(path=Path("/docs/b.md"), content="xyz")], parents=True)).success
        statements: list[tuple[str, object]] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            if not is_statistics_statement(statement):  # the write's pass may land in the window
                statements.append((statement, parameters))

        edited = await storage.edit(path=Path("/docs/b.md"), edits=[EditOperation(old="y", new="z")])
        assert edited.success is True
        control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE")
        mutations = [(s, p) for s, p in statements if not s.startswith(control)]
        # Row lock, snapshot with content, guarded update, the version mint
        # (revision read, completion update via body_version, live v2 insert),
        # content delete, content insert, its signature's upsert. When every target is found no miss
        # probe runs, and the mint keeps the snapshot's body and reads no
        # version row: three SELECTs in all.
        assert len(mutations) == 9, [s for s, _ in mutations]
        assert len([s for s, _ in mutations if s.startswith("SELECT")]) == 3, [s for s, _ in mutations]
        assert not [p for s, p in mutations if s.startswith("SELECT") and p == ("/",)], mutations
        # v1 holds the replaced snapshot measured by the one law; v2 is the live-body row.
        versions = storage._host.tables.versions
        async with storage._host.session_factory() as peek:
            kept = (
                await peek.execute(
                    select(
                        versions.c.version_number,
                        versions.c.content,
                        versions.c.content_hash,
                        versions.c.payload_kind,
                    ).order_by(versions.c.version_number)
                )
            ).all()
        assert kept == [
            (1, "xyz", hashlib.sha256(b"xyz").hexdigest(), "snapshot"),
            (2, None, hashlib.sha256(b"xzz").hexdigest(), "live"),
        ]
        await storage.close()

    async def test_an_edit_of_many_targets_takes_no_lock_first(self, tmp_path) -> None:
        """Single-target edit emits ``FOR UPDATE`` on Postgres; multi-target edit emits none."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        assert (
            await storage.write(
                entries=[
                    Entry(path=Path("/a.txt"), content="old"),
                    Entry(path=Path("/b.txt"), content="old"),
                    Entry(path=Path("/c.txt"), content="old"),
                ]
            )
        ).success
        pg_dialect = postgresql.dialect()
        compiled_sql: dict[str, list[str]] = {"single": [], "multi": []}

        class _SpySession:
            def __init__(self, real: Any, bucket: list[str]) -> None:
                self._real = real
                self._bucket = bucket
                self.info = real.info

            async def execute(self, stmt: Any, *args: Any, **kwargs: Any) -> Any:
                if isinstance(stmt, Select):
                    self._bucket.append(str(stmt.compile(dialect=pg_dialect)))
                return await self._real.execute(stmt, *args, **kwargs)

            def __getattr__(self, name: str) -> Any:
                return getattr(self._real, name)

        host = storage._host
        tables = host.tables

        # Run single-target edit_rows and multi-target edit_rows; compile captured SELECTs under Postgres dialect.
        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            spy = _SpySession(session, compiled_sql["single"])
            res = await edit_rows(
                cast("Any", spy),
                tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                edits=[EditOperation("old", "new1")],
                targets=[Path("/a.txt")],
                authority=None,
                executor=offload_module.offload_pool(),
                mint=host.mint,
                check=BodyCheck(offload_module.offload_pool()),
            )
            assert res.success is True, res.errors

        async with host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            spy = _SpySession(session, compiled_sql["multi"])
            res = await edit_rows(
                cast("Any", spy),
                tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                edits=[EditOperation("old", "new2")],
                targets=[Path("/b.txt"), Path("/c.txt")],
                authority=None,
                executor=offload_module.offload_pool(),
                mint=host.mint,
                check=BodyCheck(offload_module.offload_pool()),
            )
            assert res.success is True, res.errors

        assert any("FOR UPDATE" in sql for sql in compiled_sql["single"]), compiled_sql["single"]
        assert not any("FOR UPDATE" in sql for sql in compiled_sql["multi"]), compiled_sql["multi"]
        await storage.close()

    async def test_entry_rows_are_addressed_in_path_order(self, tmp_path) -> None:
        # One lock order for every pass: a batch given its rows in any
        # order inserts and updates them sorted by path, so two batches
        # that meet on the same rows cannot each hold what the other wants.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        await storage.mkdir(path=Path("/d"))
        await storage.mkdir(path=Path("/e"))
        addressed: list[list[str]] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            head = " ".join(statement.split())[:24]
            if not head.startswith(("INSERT INTO vfs_entries", "UPDATE vfs_entries")):
                return
            nested = (
                executemany
                and isinstance(parameters, (list, tuple))
                and bool(parameters)
                and isinstance(parameters[0], (tuple, list, dict))
            )
            rows = parameters if nested else [parameters]
            paths = [
                v
                for row in rows
                for v in (row.values() if isinstance(row, dict) else row)
                if isinstance(v, str) and v.startswith("/") and v.count("/") > 1
            ]
            if paths:
                addressed.append(paths)

        scrambled = ["/d/c.txt", "/e/z.txt", "/d/a.txt", "/e/y.txt", "/d/b.txt"]
        created = await storage.write(entries=[Entry(path=Path(p), content="v1") for p in scrambled])
        assert created.success is True
        assert addressed, "no entry insert was observed"
        assert all(paths == sorted(paths) for paths in addressed), addressed
        addressed.clear()
        overwritten = await storage.write(entries=[Entry(path=Path(p), content="v2") for p in scrambled])
        assert overwritten.success is True
        assert addressed, "no guarded update was observed"
        assert all(paths == sorted(paths) for paths in addressed), addressed
        await storage.close()

    async def test_revisions_are_per_entry_and_survive_restart(self, tmp_path) -> None:
        first = DatabaseStorage(url=_url(tmp_path))
        created = await first.write(entries=[Entry(path=Path("/docs/a.txt"), content="1")], parents=True)
        assert created.rows[0].version == 1
        minted = (await first.stat(path=Path("/docs"))).rows[0]
        assert minted.version == 1  # minted ancestors are fresh rows too
        await first.close()
        second = DatabaseStorage(url=_url(tmp_path))
        overwritten = await second.write(entries=[Entry(path=Path("/docs/a.txt"), content="2")])
        assert overwritten.rows[0].version == 2  # base + 1 off the row, no mount state
        await second.close()

    async def test_unchanged_directory_reports_the_sibling_bump(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/docs"))
        result = await storage.write(
            entries=[Entry(path=Path("/docs"), kind="directory"), Entry(path=Path("/docs/new.txt"), content="x")]
        )
        assert result.success is True
        by_path = {str(o.path): o for o in result.rows}
        assert by_path["/docs"].status == "unchanged"
        stat = (await storage.stat(path=Path("/docs"))).rows[0]
        assert by_path["/docs"].version == stat.version
        await storage.close()

    async def test_overwrite_keeps_the_owner(self, tmp_path) -> None:
        # A later writer contributes to the row; the floor stays with its
        # creator, so a contributor never turns an overwrite into a trash.
        storage = DatabaseStorage(url=_url(tmp_path))
        alice, bob = Authority.of(Principal("alice")), Authority.of(Principal("bob"))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="a")], authority=alice)
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="b")], authority=bob)
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            owner = (await conn.execute(select(entry.c.owner_id).where(entry.c.path == "/f.txt"))).scalar_one()
        assert owner == "alice"
        await storage.close()

    async def test_ownership_derives_from_the_authority_not_the_payload(self, tmp_path) -> None:
        # One subject owns what it makes and the payload's owner_id is
        # ignored; a set owns nothing (the container governs); the system
        # actor — named, or implied by a direct call naming no authority —
        # stamps whatever the payload declared; an edit keeps the owner.
        storage = DatabaseStorage(url=_url(tmp_path))
        alice = Authority.of(Principal("alice"))
        room = Authority.on_behalf_of({Principal("alice"), Principal("bob")}, actor=Principal("bot", kind="service"))
        await storage.write(entries=[Entry(path=Path("/mine.txt"), content="a", owner_id="mallory")], authority=alice)
        await storage.write(entries=[Entry(path=Path("/ours.txt"), content="a", owner_id="alice")], authority=room)
        await storage.write(entries=[Entry(path=Path("/etl.txt"), content="a", owner_id="carol")], authority=SYSTEM)
        await storage.write(entries=[Entry(path=Path("/direct.txt"), content="a", owner_id="carol")])
        await storage.write(entries=[Entry(path=Path("/bare.txt"), content="a")], authority=SYSTEM)
        await storage.write(entries=[Entry(path=Path("/anon.txt"), content="a")], authority=Authority.anonymous())
        await storage.mkdir(path=Path("/shared"), authority=room)
        await storage.edit(path=Path("/etl.txt"), edits=[EditOperation(old="a", new="b")], authority=alice)
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            rows = (await conn.execute(select(entry.c.path, entry.c.owner_id))).all()
        owners = {row.path: row.owner_id for row in rows}
        assert owners["/mine.txt"] == "alice"
        assert owners["/ours.txt"] is None
        assert owners["/etl.txt"] == "carol"  # alice's edit left carol's row carol's
        assert owners["/direct.txt"] == "carol"
        assert owners["/bare.txt"] is None
        assert owners["/anon.txt"] is None
        assert owners["/shared"] is None
        await storage.close()

    @pytest.mark.parametrize("owner", ["*", "anon", "system", "group:eng"])
    async def test_the_system_actor_never_stamps_a_reserved_owner(self, tmp_path, owner: str) -> None:
        # The kernel refuses such a write; a direct storage call still stamps no reserved name.
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [Entry(path=Path("/etl.txt"), content="a", owner_id=owner)]
        assert (await storage.write(entries=entries, authority=SYSTEM)).success is True
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            stamped = (await conn.execute(select(entry.c.owner_id).where(entry.c.path == "/etl.txt"))).scalar_one()
        assert stamped is None
        await storage.close()

    async def test_overwrite_preserves_entry_identity(self, tmp_path) -> None:
        # Durable references (versions, chunks, edges) hang off entry_id:
        # an overwrite must update the row in place, never re-mint it.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="a")])
        entry = storage._host.tables.entry
        async with storage._host.engine.connect() as conn:
            minted = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/f.txt"))).scalar_one()
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="b")])).success is True
        async with storage._host.engine.connect() as conn:
            rows = (await conn.execute(select(entry.c.entry_id, entry.c.version).where(entry.c.path == "/f.txt"))).all()
        assert rows == [(minted, 2)]  # same row, only the version moved
        await storage.close()

    async def test_content_writes_reset_the_index_flags(self, tmp_path) -> None:
        # The grep overlay's dirty set: new rows start unindexed, and
        # every content write (overwrite, edit) resets both flags.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="a")])
        entry = storage._host.tables.entry
        flags = select(entry.c.chunked, entry.c.encoded).where(entry.c.path == "/f.txt")

        async def flags_now() -> tuple[bool, bool]:
            async with storage._host.engine.connect() as conn:
                return (await conn.execute(flags)).one()._tuple()

        async def mark_indexed() -> None:
            async with writer_engine(storage._host.engine).begin() as conn:
                await conn.execute(update(entry).values(chunked=True, encoded=True))

        assert await flags_now() == (False, False)
        await mark_indexed()
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="b")])).success is True
        assert await flags_now() == (False, False)
        await mark_indexed()
        edited = await storage.edit(edits=[EditOperation(old="b", new="c")], path=Path("/f.txt"))
        assert edited.success is True
        assert await flags_now() == (False, False)
        await storage.close()

    async def test_move_preserves_the_index_flags(self, tmp_path) -> None:
        # Doc ids key on chunk identity, never path: a rename
        # invalidates nothing and must not re-dirty the row.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        entry = storage._host.tables.entry
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(update(entry).values(chunked=True, encoded=True))
        moved = await storage.move(operations=[ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))])
        assert moved.success is True
        async with storage._host.engine.connect() as conn:
            row = (await conn.execute(select(entry.c.chunked, entry.c.encoded).where(entry.c.path == "/b.txt"))).one()
        assert row._tuple() == (True, True)
        await storage.close()

    async def test_a_directory_is_created_encoded(self, tmp_path) -> None:
        # The flag means "nothing of this row awaits the gram index": true
        # of every directory from its creation, the provisioned root included.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        entry = storage._host.tables.entry

        async def encoded() -> dict[str, bool]:
            async with storage._host.engine.connect() as conn:
                rows = await conn.execute(select(entry.c.path, entry.c.encoded))
                return {row.path: row.encoded for row in rows}

        assert await encoded() == {"/": True}
        assert (await storage.mkdir(path=Path("/d"))).success is True
        written = await storage.write(entries=[Entry(path=Path("/e/f.txt"), content="x")], parents=True)
        assert written.success is True
        assert await encoded() == {"/": True, "/d": True, "/e": True, "/e/f.txt": False}
        await storage.close()

    async def test_over_key_byte_budget_classifies_unaddressable(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        storage._host._profile = replace(storage._host.profile, key_byte_budget=32)
        long_path = Path("/" + "x" * 60 + ".txt")
        written = await storage.write(entries=[Entry(path=long_path, content="x")])
        assert written.success is False
        assert written.errors[0].kind == ErrorKind.unaddressable
        made = await storage.mkdir(path=Path("/" + "d" * 60))
        assert made.success is False
        assert made.errors[0].kind == ErrorKind.unaddressable
        await storage.close()

    async def test_edit_of_a_missing_target_classifies_at_the_failing_component(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        result = await storage.edit(edits=[EditOperation(old="a", new="b")], path=Path("/ghost/a.txt"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/ghost"
        await storage.close()

    async def test_unchanged_directory_observation_reads_back_its_bump(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        result = await storage.write(
            entries=[Entry(path=Path("/d"), kind="directory"), Entry(path=Path("/d/f.txt"), content="x")]
        )
        assert result.success is True
        observed = {str(o.path): o for o in result.rows}
        assert observed["/d"].status == "unchanged"
        stat = await storage.stat(path=Path("/d"))
        assert observed["/d"].version == stat.rows[0].version == 2
        await storage.close()

    def test_stage_create_folds_a_repeat_target_into_one_row(self) -> None:
        plan = WritePlan({}, authority=None, budget=SQLITE.key_byte_budget, mint=TEST_MINT)
        target = Path("/f.txt")
        plan.stage_create(target, kind="file", content="one", content_hash="h1", size_bytes=3, lines=1)
        minted = plan.staged[target].entry_id
        plan.stage_create(target, kind="file", content="two", content_hash="h2", size_bytes=3, lines=1)
        assert list(plan.staged) == [target]
        assert plan.staged[target].entry_id == minted
        assert plan.staged[target].persistence == "insert"
        assert (plan.staged[target].content, plan.staged[target].content_hash) == ("two", "h2")


class TestTrashWritability:
    """The trash view is read-only grammar: nothing is written into it; meta paths beside it write as ever."""

    async def test_nothing_is_written_into_the_trash_view(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        for target in (Path("/.vfs/trash"), Path("/.vfs/trash/x.txt"), Path("/.vfs/trash/d/y.txt")):
            written = await storage.write(entries=[Entry(path=target, kind="file", content="x")], parents=True)
            assert written.success is False
            assert written.errors[0].kind == ErrorKind.invalid and written.errors[0].path == target
            made = await storage.mkdir(path=target, parents=True)
            assert made.success is False and made.errors[0].kind == ErrorKind.invalid
        assert (await storage.stat(path=Path("/.vfs"))).success is False
        await storage.close()

    async def test_meta_paths_beside_trash_still_write(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        doc = Path("/.vfs/docs/a.txt")
        result = await storage.write(entries=[Entry(path=doc, kind="file", content="v1")], parents=True)
        assert result.success is True
        assert (await storage.read(path=doc)).rows[0].content == "v1"
        await storage.close()


class TestArbitration:
    """Both arbitration arms resolve conflicts the plan could not see."""

    async def test_catch_retry_arm_serves_the_write_family(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        storage._host._profile = replace(storage._host.profile, arbitration="catch_retry")
        result = await storage.write(
            entries=[Entry(path=Path("/d"), kind="directory"), Entry(path=Path("/d/f.txt"), content="x")]
        )
        assert result.success is True
        assert (await storage.read(path=Path("/d/f.txt"))).rows[0].content == "x"
        again = await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="y")])
        assert again.rows[0].status == "updated"
        await storage.close()

    async def test_catch_retry_serves_engines_without_multirow_insert(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        storage._host._profile = replace(storage._host.profile, arbitration="catch_retry")
        # An engine with no multirow VALUES: the insert must take
        # driver executemany; identity is minted at staging, nothing read back.
        monkeypatch.setattr(storage._host.engine.sync_engine.dialect, "supports_multivalues_insert", False)
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        entries = [Entry(path=Path(f"/bulk/d{i // 10}/f{i:03}.txt"), content=f"v{i}") for i in range(50)]
        written = await storage.write(entries=entries, parents=True)
        assert written.success is True, written.errors[:3]
        created = [o for o in written.rows if str(o.path).endswith(".txt")]
        assert len(created) == 50
        # "Nothing read back" is a pin: one plan-fetch SELECT, the stamp watch
        # and the posture rows SELECT that label the creates, three depth-layer
        # inserts, the segment-posting and fs-mirror inserts riding the creates,
        # the content insert (fresh rows clear no bodies), the signatures' upsert,
        # the parent bump, and the stamp hold that proves the labels, last.
        own = [s for s in statements if not s.startswith(("BEGIN", "SAVEPOINT", "RELEASE"))]
        shapes = [s.split(None, 1)[0] for s in own if not is_statistics_statement(s)]
        expected = ["SELECT", "SELECT", "SELECT", "INSERT", "INSERT", "INSERT", "INSERT", "INSERT"]
        expected.extend(["SELECT", "INSERT", "INSERT", "INSERT", "UPDATE", "SELECT"])
        assert shapes == expected, statements
        assert (await storage.read(path=Path("/bulk/d0/f007.txt"))).rows[0].content == "v7"
        again = await storage.write(entries=[Entry(path=Path("/bulk/d0/f007.txt"), content="y")])
        assert again.rows[0].status == "updated"
        await storage.close()

    async def test_conflicted_chunk_resolves_alone_not_the_layer(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f005.txt"), content="rival")])
        entry = storage._host.tables.entry
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            if not is_statistics_statement(statement):  # the first write's pass may land in the window
                statements.append(statement)

        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            root_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
            now = datetime.now(UTC)
            layer = [
                StagedEntry(
                    path=Path(f"/f{i:03}.txt"),
                    parent=Path("/"),
                    kind="file",
                    persistence="insert",
                    entry_id=str(ULID()),
                    content="mine",
                )
                for i in range(12)
            ]
            rows = [_entry_values(s, root_key, None, now, 2) for s in layer]
            statements.clear()
            errors = await _catch_retry_layer(session, entry, layer, rows, 4, overwrite=False, mint=TEST_MINT)
        assert [(e.kind, str(e.path)) for e in errors] == [(ErrorKind.exists, "/f005.txt")]
        assert all(s.persistence == "insert" for s in layer)
        # One conflict re-drives its own 4-row chunk, never the 12-row layer:
        # three chunk inserts, four row retries, one occupant probe.
        inserts = [s for s in statements if s.startswith("INSERT INTO")]
        # The first write's statistics pass may land in the window; its reads are not the layer's.
        probes = [s for s in statements if s.lstrip().startswith("SELECT") and not is_statistics_statement(s)]
        assert len(inserts) == 3 + 4, statements
        assert len(probes) == 1, statements
        await storage.close()

    async def test_conflicts_in_separate_chunks_all_classify(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(
            entries=[Entry(path=Path("/f001.txt"), content="rival"), Entry(path=Path("/f009.txt"), content="rival")]
        )
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            root_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
            now = datetime.now(UTC)
            layer = [
                StagedEntry(
                    path=Path(f"/f{i:03}.txt"),
                    parent=Path("/"),
                    kind="file",
                    persistence="insert",
                    entry_id=str(ULID()),
                    content="mine",
                )
                for i in range(12)
            ]
            rows = [_entry_values(s, root_key, None, now, 2) for s in layer]
            errors = await _catch_retry_layer(session, entry, layer, rows, 4, overwrite=False, mint=TEST_MINT)
        # Rivals sit in chunks 1 and 3: both classify — errors accumulate
        # across conflicted chunks, the last chunk never wins alone.
        assert sorted((e.kind, str(e.path)) for e in errors) == [
            (ErrorKind.exists, "/f001.txt"),
            (ErrorKind.exists, "/f009.txt"),
        ]
        await storage.close()

    async def test_resolve_rows_converts_or_classifies_per_occupant(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="rival")])
        await storage.mkdir(path=Path("/dir"))
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            root_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
            rival_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/f.txt"))).scalar_one()
            now = datetime.now(UTC)

            def staged_for(path: str, kind: ObjectKind) -> StagedEntry:
                return StagedEntry(
                    path=Path(path),
                    parent=Path("/"),
                    kind=kind,
                    persistence="insert",
                    entry_id=str(ULID()),
                    content="mine",
                )

            # overwrite=True over a rival file redrives so the fresh snapshot sees its rights and recorded hash.
            clobber = staged_for("/f.txt", "file")
            with pytest.raises(StaleSnapshot):
                await _resolve_rows(
                    session,
                    entry,
                    [clobber],
                    [_entry_values(clobber, root_key, None, now, 2)],
                    overwrite=True,
                    mint=TEST_MINT,
                )
            assert clobber.persistence == "insert" and clobber.entry_id != rival_key

            # overwrite=False over a rival file: a definite exists outcome.
            refused = staged_for("/f.txt", "file")
            errors = await _resolve_rows(
                session,
                entry,
                [refused],
                [_entry_values(refused, root_key, None, now, 2)],
                overwrite=False,
                mint=TEST_MINT,
            )
            assert [(e.kind, sorted((e.data or {}).keys())) for e in errors] == [
                (ErrorKind.exists, ["content_hash", "kind", "version", "vid"])
            ]

            # overwrite=True where the rival is a directory: wrong_kind.
            blocked = staged_for("/dir", "file")
            errors = await _resolve_rows(
                session,
                entry,
                [blocked],
                [_entry_values(blocked, root_key, None, now, 2)],
                overwrite=True,
                mint=TEST_MINT,
            )
            assert [e.kind for e in errors] == [ErrorKind.wrong_kind]

            # a directory create losing to a directory at the matching
            # address adopts it: mkdir-p forgiveness, no error.
            dir_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/dir"))).scalar_one()
            dir_adopt = staged_for("/dir", "directory")
            errors = await _resolve_rows(
                session,
                entry,
                [dir_adopt],
                [_entry_values(dir_adopt, root_key, None, now, 2)],
                overwrite=True,
                mint=TEST_MINT,
            )
            assert errors == []
            assert dir_adopt.persistence == "adopt" and dir_adopt.entry_id == dir_key

            # a directory create losing to a file occupant: exists.
            dir_loss = staged_for("/f.txt", "directory")
            errors = await _resolve_rows(
                session,
                entry,
                [dir_loss],
                [_entry_values(dir_loss, root_key, None, now, 2)],
                overwrite=False,
                mint=TEST_MINT,
            )
            assert [e.kind for e in errors] == [ErrorKind.exists]
        await storage.close()

    async def test_resolve_rows_redrives_when_no_occupant_is_observable(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="rival")])
        await storage.mkdir(path=Path("/dir"))
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            dir_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/dir"))).scalar_one()
            # The unique path index collides while (parent_id, name) is
            # vacant: the insert fails yet the occupant probe sees nothing.
            phantom = StagedEntry(
                path=Path("/f.txt"),
                parent=Path("/dir"),
                kind="file",
                persistence="insert",
                entry_id=str(ULID()),
                content="mine",
            )
            minted = phantom.entry_id
            with pytest.raises(StaleSnapshot):
                await _resolve_rows(
                    session,
                    entry,
                    [phantom],
                    [_entry_values(phantom, dir_key, None, datetime.now(UTC), 2)],
                    overwrite=True,
                    mint=TEST_MINT,
                )
        assert phantom.persistence == "insert" and phantom.entry_id == minted  # no conversion happened
        await storage.close()

    async def test_create_to_clobber_conversion_flows_through_apply(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        profile = replace(host.profile, arbitration="catch_retry")
        target = Path("/f.txt")

        # Snapshot and plan while the site is vacant: a routine create.
        async with host.session_factory() as reader:
            committed = await _fetch_committed(reader, host.tables, host.profile, host.membership_budget, {target})
        mine = Entry(path=target, content="mine")
        plan = WritePlan(committed, authority=None, budget=profile.key_byte_budget, mint=TEST_MINT)
        status = plan.put_file(
            target,
            kind=mine.kind,
            content=mine.content,
            content_hash=mine.content_hash,
            size_bytes=mine.size_bytes,
            lines=mine.lines,
            mime_type=mine.mime_type,
            overwrite=True,
            parents=False,
        )
        assert status == "created" and plan.errors == []
        plan.pending.append((target, status))

        # A rival lands between the snapshot and execution.
        assert (await storage.write(entries=[Entry(path=target, content="rival")])).success is True
        entry = host.tables.entry
        async with host.session_factory() as peek:
            rival_key = (await peek.execute(select(entry.c.entry_id).where(entry.c.path == str(target)))).scalar_one()

        async with host.session_factory() as writer:
            await begin_as_writer(writer)
            with pytest.raises(StaleSnapshot):
                await _finish(
                    writer,
                    host.tables,
                    profile,
                    host.parameter_budget,
                    host.membership_budget,
                    plan,
                    op="write",
                    overwrite=True,
                )
            await writer.rollback()

        # The rival row is untouched until a fresh snapshot sees its recorded hash.
        assert (await storage.read(path=target)).rows[0].content == "rival"
        assert rival_key is not None
        await storage.close()

    async def test_upsert_clobber_stays_insert_through_apply(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        assert host.profile.arbitration == "upsert"
        target = Path("/f.txt")

        # Snapshot and plan while the site is vacant: a routine create.
        async with host.session_factory() as reader:
            committed = await _fetch_committed(reader, host.tables, host.profile, host.membership_budget, {target})
        mine = Entry(path=target, content="mine")
        plan = WritePlan(committed, authority=None, budget=host.profile.key_byte_budget, mint=host.mint)
        status = plan.put_file(
            target,
            kind=mine.kind,
            content=mine.content,
            content_hash=mine.content_hash,
            size_bytes=mine.size_bytes,
            lines=mine.lines,
            mime_type=mine.mime_type,
            overwrite=True,
            parents=False,
        )
        assert status == "created" and plan.errors == []
        plan.pending.append((target, status))

        # A rival lands between the snapshot and execution.
        assert (await storage.write(entries=[Entry(path=target, content="rival")])).success is True
        entry = host.tables.entry
        async with host.session_factory() as peek:
            rival_key = (await peek.execute(select(entry.c.entry_id).where(entry.c.path == str(target)))).scalar_one()

        async with host.session_factory() as writer:
            await begin_as_writer(writer)
            with pytest.raises(StaleSnapshot):
                await _finish(
                    writer,
                    host.tables,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    plan,
                    op="write",
                    overwrite=True,
                )
            await writer.rollback()

        # The rival row is untouched until a fresh snapshot sees its recorded hash.
        assert (await storage.read(path=target)).rows[0].content == "rival"
        assert rival_key is not None
        await storage.close()

    async def test_upsert_layer_adopts_identity_or_classifies_per_rival(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="rival")])
        await storage.mkdir(path=Path("/dir"))
        entry = storage._host.tables.entry
        profile = storage._host.profile
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            root_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
            rival = (
                await conn.execute(select(entry.c.entry_id, entry.c.version).where(entry.c.path == "/f.txt"))
            ).one()
            now = datetime.now(UTC)

            def staged_for(path: str, kind: ObjectKind) -> StagedEntry:
                return StagedEntry(
                    path=Path(path),
                    parent=Path("/"),
                    kind=kind,
                    persistence="insert",
                    entry_id=str(ULID()),
                    content="mine",
                )

            async def run(layer: list[StagedEntry], *, overwrite: bool) -> list[ResultError]:
                rows = [_entry_values(s, root_key, None, now, 2) for s in layer]
                return await _upsert_layer(
                    session, entry, profile, layer, rows, 50, overwrite=overwrite, mint=TEST_MINT
                )

            # overwrite=True over a rival file redrives via StaleSnapshot so the next attempt sees its hash.
            clobber = staged_for("/f.txt", "file")
            fresh = staged_for("/new.txt", "file")
            minted = fresh.entry_id
            with pytest.raises(StaleSnapshot):
                await run([clobber, fresh], overwrite=True)
            assert clobber.entry_id != rival.entry_id
            assert fresh.entry_id == minted and fresh.version == 1
            assert fresh.persistence == "insert"

            # overwrite=False over a rival file: DO NOTHING, a definite exists.
            refused = staged_for("/f.txt", "file")
            errors = await run([refused], overwrite=False)
            assert [e.kind for e in errors] == [ErrorKind.exists]

            # overwrite=True where the rival is a directory: the clobber's
            # kind guard refuses to update it — wrong_kind.
            blocked = staged_for("/dir", "file")
            errors = await run([blocked], overwrite=True)
            assert [e.kind for e in errors] == [ErrorKind.wrong_kind]

            # a directory create losing to a directory at the matching
            # address adopts it — no clobber, no error.
            dir_key = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/dir"))).scalar_one()
            dir_adopt = staged_for("/dir", "directory")
            errors = await run([dir_adopt], overwrite=True)
            assert errors == []
            assert dir_adopt.persistence == "adopt" and dir_adopt.entry_id == dir_key

            # a directory create losing to a file occupant never clobbers: exists.
            dir_loss = staged_for("/f.txt", "directory")
            errors = await run([dir_loss], overwrite=False)
            assert [e.kind for e in errors] == [ErrorKind.exists]
        await storage.close()

    async def test_stale_guard_classifies_conflict(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="a")])
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            row = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/f.txt"))).one()
            stale = StagedEntry(
                path=Path("/f.txt"),
                parent=Path("/"),
                kind="file",
                persistence="update",
                entry_id=row.entry_id,
                content="b",
                base=PreImage(version=999_999),  # a rival moved the row past our snapshot
                version=1_000_000,
            )
            host = storage._host
            errors = await _update_materials(
                session,
                entry,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                [stale],
                now=datetime.now(UTC),
                mint=host.mint,
            )
        assert [e.kind for e in errors] == [ErrorKind.conflict]
        assert errors[0].retryable is True
        assert errors[0].message == "Conflict: concurrent modification"
        await storage.close()

    async def test_losing_create_without_overwrite_fails_the_batch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        profile = replace(host.profile, arbitration="catch_retry")
        target = Path("/f.txt")

        # Snapshot and plan while the site is vacant: a routine create.
        async with host.session_factory() as reader:
            committed = await _fetch_committed(reader, host.tables, host.profile, host.membership_budget, {target})
        mine = Entry(path=target, content="mine")
        plan = WritePlan(committed, authority=None, budget=profile.key_byte_budget, mint=TEST_MINT)
        status = plan.put_file(
            target,
            kind=mine.kind,
            content=mine.content,
            content_hash=mine.content_hash,
            size_bytes=mine.size_bytes,
            lines=mine.lines,
            mime_type=mine.mime_type,
            overwrite=False,
            parents=False,
        )
        assert status == "created" and plan.errors == []
        plan.pending.append((target, status))

        # A rival lands between the snapshot and execution; without
        # overwrite the losing create cannot clobber — the batch fails.
        assert (await storage.write(entries=[Entry(path=target, content="rival")])).success is True

        async with host.session_factory() as writer:
            await begin_as_writer(writer)
            result = await _finish(
                writer,
                host.tables,
                profile,
                host.parameter_budget,
                host.membership_budget,
                plan,
                op="write",
                overwrite=False,
            )
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.exists]
        assert (await storage.read(path=target)).rows[0].content == "rival"
        await storage.close()

    async def test_guarded_update_losing_its_row_fails_the_batch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="v1")])
        host = storage._host
        target = Path("/f.txt")

        # Snapshot at version 1 and stage a guarded update over it.
        async with host.session_factory() as reader:
            committed = await _fetch_committed(reader, host.tables, host.profile, host.membership_budget, {target})
        mine = Entry(path=target, content="mine")
        plan = WritePlan(committed, authority=None, budget=host.profile.key_byte_budget, mint=host.mint)
        status = plan.put_file(
            target,
            kind=mine.kind,
            content=mine.content,
            content_hash=mine.content_hash,
            size_bytes=mine.size_bytes,
            lines=mine.lines,
            mime_type=mine.mime_type,
            overwrite=True,
            parents=False,
        )
        assert status == "updated" and plan.errors == []
        plan.pending.append((target, status))

        # Two rival writes move the row past base + 1, so the read-back
        # can attribute the guarded update's miss unambiguously.
        assert (await storage.write(entries=[Entry(path=target, content="v2")])).success is True
        assert (await storage.write(entries=[Entry(path=target, content="v3")])).success is True

        async with host.session_factory() as writer:
            await begin_as_writer(writer)
            result = await _finish(
                writer,
                host.tables,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                plan,
                op="write",
                overwrite=True,
            )
        assert result.success is False
        assert [e.kind for e in result.errors] == [ErrorKind.conflict]
        assert result.errors[0].retryable is True
        assert result.errors[0].message == "Conflict: concurrent modification"
        assert (await storage.read(path=target)).rows[0].content == "v3"
        await storage.close()


# The RETURNING arm under a re-probing classifier: Postgres now redrives a miss, and the classifier is SQLite's too.
_REPROBING_RETURNING = replace(POSTGRESQL, guard_miss="reprobe")


class TestGuardedAttribution:
    """The statement-attribution ladder beyond what SQLite executes natively.

    The default suite drives the aggregate fast path and its per-row
    fallback on every guarded overwrite; these tests cover the set-based
    RETURNING arm through a session double — SQLite rejects the
    column-aliased VALUES join, which is why ``values_join`` is a
    declared profile bit — plus the forced per-row floor and the
    classified refusal. The VALUES arm itself is proven live by the
    postgres conformance leg.
    """

    async def test_returning_arm_attributes_guarded_success_by_membership(self) -> None:
        tables = build_vfs_tables()
        won = _staged_material("/won.txt", str(ULID()))
        lost = _staged_material("/lost.txt", str(ULID()))
        # The re-probe finds the lost row present: an honest conflict.
        probed: list[dict[str, object]] = [
            {"entry_id": lost.entry_id, "path": "/lost.txt", "version": 3, "content_hash": "a rival's body"}
        ]
        double = _ReturningSession([{"entry_id": won.entry_id, "version": 2}], probed=probed)
        errors = await _update_materials(
            cast("AsyncSession", double),
            tables.entry,
            _REPROBING_RETURNING,
            32_000,
            900,
            [won, lost],
            now=datetime.now(UTC),
            mint=TEST_MINT,
        )
        assert [e.kind for e in errors] == [ErrorKind.conflict]
        assert errors[0].path == lost.path
        updates = [s for s in double.statements if not isinstance(s, Select)]
        assert len(updates) == 1  # both rows rode one chunk

    async def test_returning_arm_guard_miss_reprobes_a_vanished_row_to_not_found(self) -> None:
        tables = build_vfs_tables()
        gone = _staged_material("/gone.txt", str(ULID()))
        double = _ReturningSession([], probed=[])
        errors = await _update_materials(
            cast("AsyncSession", double),
            tables.entry,
            _REPROBING_RETURNING,
            32_000,
            900,
            [gone],
            now=datetime.now(UTC),
            mint=TEST_MINT,
        )
        assert [e.kind for e in errors] == [ErrorKind.not_found]
        assert errors[0].path == gone.path

    async def test_returning_arm_statement_is_a_guarded_values_join(self) -> None:
        tables = build_vfs_tables()
        staged = _staged_material("/f.txt", str(ULID()))
        double = _ReturningSession([{"entry_id": staged.entry_id, "version": 2}])
        await _update_materials(
            cast("AsyncSession", double),
            tables.entry,
            POSTGRESQL,
            32_000,
            900,
            [staged],
            now=datetime.now(UTC),
            mint=TEST_MINT,
        )
        sql = str(double.statements[0].compile(dialect=postgresql.dialect()))
        assert "FROM (VALUES" in sql
        assert "RETURNING" in sql
        assert "incoming.v_base" in sql  # the version guard joins the VALUES row

    async def test_values_arm_chunks_by_parameter_budget_and_merges_attribution(self) -> None:
        # A budget of 2*width - 1 fits exactly one VALUES tuple per statement:
        # three staged rows must ride three statements, and attribution
        # must merge across the chunks — statement size never grows with
        # batch size.
        tables = build_vfs_tables()
        staged = [_staged_material(f"/f{i}.txt", str(ULID())) for i in range(3)]
        width = len(_CLOBBER_COLUMNS) + 5
        double = _ReturningSession([{"entry_id": s.entry_id, "version": 2} for s in staged])
        errors = await _update_materials(
            cast("AsyncSession", double),
            tables.entry,
            POSTGRESQL,
            2 * width - 1,
            900,
            staged,
            now=datetime.now(UTC),
            mint=TEST_MINT,
        )
        assert errors == []
        assert len(double.statements) == 3

    async def test_aggregate_arm_rolls_back_before_the_per_row_redrive(self, tmp_path) -> None:
        # A mixed batch through the NATURAL aggregate arm: without the
        # savepoint rollback the re-drive would judge already-applied
        # state, and the fresh row would false-conflict beside the stale.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a"), Entry(path=Path("/b.txt"), content="b")])
        host = storage._host
        entry = host.tables.entry
        async with host.session_factory() as session:
            await begin_as_writer(session)
            found = await session.execute(select(entry.c.entry_id, entry.c.path, entry.c.version))
            rows = {m["path"]: m for m in found.mappings()}
            fresh = StagedEntry(
                path=Path("/a.txt"),
                parent=Path("/"),
                kind="file",
                persistence="update",
                entry_id=rows["/a.txt"]["entry_id"],
                content="a2",
                base=PreImage(version=rows["/a.txt"]["version"]),
                version=rows["/a.txt"]["version"] + 1,
            )
            stale = StagedEntry(
                path=Path("/b.txt"),
                parent=Path("/"),
                kind="file",
                persistence="update",
                entry_id=rows["/b.txt"]["entry_id"],
                content="b2",
                base=PreImage(version=999_999),
                version=1_000_000,
            )
            errors = await _update_materials(
                session,
                entry,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                [fresh, stale],
                now=datetime.now(UTC),
                mint=host.mint,
            )
            after = await session.execute(select(entry.c.path, entry.c.version))
            versions = {m["path"]: m["version"] for m in after.mappings()}
        assert [e.kind for e in errors] == [ErrorKind.conflict]
        assert errors[0].path == stale.path
        # The fresh row applied exactly once; the stale row never moved.
        assert versions["/a.txt"] == rows["/a.txt"]["version"] + 1
        assert versions["/b.txt"] == rows["/b.txt"]["version"]
        await storage.close()

    async def test_forced_per_row_floor_attributes_each_rowcount(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a"), Entry(path=Path("/b.txt"), content="b")])
        host = storage._host
        entry = host.tables.entry
        # No sane aggregate: the ladder must land on per-row rowcounts.
        monkeypatch.setattr(host.engine.sync_engine.dialect, "supports_sane_multi_rowcount", False)
        async with host.session_factory() as session:
            await begin_as_writer(session)
            found = await session.execute(select(entry.c.entry_id, entry.c.path, entry.c.version))
            rows = {m["path"]: m for m in found.mappings()}
            fresh = StagedEntry(
                path=Path("/a.txt"),
                parent=Path("/"),
                kind="file",
                persistence="update",
                entry_id=rows["/a.txt"]["entry_id"],
                content="a2",
                base=PreImage(version=rows["/a.txt"]["version"]),
                version=rows["/a.txt"]["version"] + 1,
            )
            stale = StagedEntry(
                path=Path("/b.txt"),
                parent=Path("/"),
                kind="file",
                persistence="update",
                entry_id=rows["/b.txt"]["entry_id"],
                content="b2",
                base=PreImage(version=999_999),
                version=1_000_000,
            )
            errors = await _update_materials(
                session,
                entry,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                [fresh, stale],
                now=datetime.now(UTC),
                mint=host.mint,
            )
        assert [e.kind for e in errors] == [ErrorKind.conflict]
        assert errors[0].path == stale.path
        await storage.close()

    async def test_unverifiable_guard_classifies_instead_of_guessing(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        dialect = host.engine.sync_engine.dialect
        monkeypatch.setattr(dialect, "supports_sane_multi_rowcount", False)
        monkeypatch.setattr(dialect, "supports_sane_rowcount", False)
        staged = _staged_material("/f.txt", str(ULID()))
        async with host.session_factory() as session:
            await begin_as_writer(session)
            errors = await _update_materials(
                session,
                host.tables.entry,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                [staged],
                now=datetime.now(UTC),
                mint=host.mint,
            )
        assert [e.kind for e in errors] == [ErrorKind.unsupported]
        assert "cannot be verified" in errors[0].message
        await storage.close()


# ---------------------------------------------------------------------------
# Bytes bodies — the blob row, the source switch, the render stamp
# ---------------------------------------------------------------------------


class TestBytesBodies:
    """A bytes write lands a blob row and a pending stamp; text and bytes never share a row."""

    async def test_a_bytes_write_lands_the_blob_and_no_content_row(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        body = b"%PDF-1.4\x00\xff" * 100
        written = await storage.write(entries=[Entry(path=Path("/r.pdf"), data=body)])
        assert written.success is True
        assert written.rows[0].size_bytes == len(body)
        inserts = [s for s in statements if s.startswith("INSERT INTO vfs_")]
        assert any("vfs_blobs" in s for s in inserts) and not any("vfs_content" in s for s in inserts)
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            blob = (await session.execute(select(tables.blobs.c.data))).scalar_one()
            texts = (await session.execute(select(tables.content.c.entry_id))).all()
            row = (await session.execute(select(tables.entry).where(tables.entry.c.path == "/r.pdf"))).one()
        assert blob == body and texts == []
        assert (row.source, row.render_status, row.render_source_hash, row.render_generation) == (
            "bytes",
            "pending",
            None,
            None,
        )
        assert row.mime_type == "application/pdf" and row.lines == 0
        await storage.close()

    async def test_wasm_core_module_reads_back_application_wasm(self, tmp_path) -> None:
        """Mutant: omit the core-module magic row, and a written .wasm reads back application/octet-stream."""
        storage = DatabaseStorage(url=_url(tmp_path))
        body = b"\x00asm\x01\x00\x00\x00"
        written = await storage.write(entries=[Entry(path=Path("/prog.wasm"), data=body)])
        assert written.success is True
        stated = await storage.stat(path=Path("/prog.wasm"))
        assert stated.success is True
        assert stated.one().mime_type == "application/wasm"
        await storage.close()

    async def test_switching_the_source_leaves_one_body_and_clears_the_other(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        tables = storage._host.tables

        async def bodies() -> tuple[list[str], list[bytes]]:
            async with storage._host.session_factory() as session:
                texts = (await session.execute(select(tables.content.c.content))).scalars().all()
                blobs = (await session.execute(select(tables.blobs.c.data))).scalars().all()
            return list(texts), list(blobs)

        assert (await storage.write(entries=[Entry(path=Path("/f"), content="text")])).success is True
        assert await bodies() == (["text"], [])
        assert (await storage.write(entries=[Entry(path=Path("/f"), data=b"\x00bytes")])).success is True
        assert await bodies() == ([], [b"\x00bytes"])
        stat = (await storage.stat(path=Path("/f"))).rows[0]
        assert (stat.source, stat.render_status, stat.version) == ("bytes", "pending", 2)
        assert (await storage.write(entries=[Entry(path=Path("/f"), content="again")])).success is True
        assert await bodies() == (["again"], [])
        stat = (await storage.stat(path=Path("/f"))).rows[0]
        assert (stat.source, stat.render_status, stat.version) == ("text", None, 3)
        await storage.close()

    async def test_overwriting_bytes_drops_the_rendering_and_restarts_the_stamp(self, tmp_path) -> None:
        # Slice B writes the rendering and the stamp; a later write of new
        # bytes must leave neither behind, or a stale text would be served.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=b"%PDF-1")])).success is True
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            key = (
                await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/r.pdf"))
            ).scalar_one()
            await conn.execute(
                update(tables.entry)
                .where(tables.entry.c.entry_id == key)
                .values(render_status="ok", render_source_hash="h" * 64, render_generation="pdf/1", lines=3)
            )
            await conn.execute(insert(tables.content).values(entry_id=key, created_at=datetime.now(UTC), content="x"))
            await session.commit()
        assert (await storage.read(path=Path("/r.pdf"))).rows[0].content == "x"
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=b"%PDF-2")])).success is True
        async with storage._host.session_factory() as session:
            row = (await session.execute(select(tables.entry).where(tables.entry.c.path == "/r.pdf"))).one()
            texts = (await session.execute(select(tables.content.c.entry_id))).all()
        assert (row.render_status, row.render_source_hash, row.render_generation, row.lines) == (
            "pending",
            None,
            None,
            0,
        )
        assert texts == []
        await storage.close()

    async def test_blob_inserts_page_by_bytes_in_flight(self, tmp_path, monkeypatch) -> None:
        # Ten 1 KB bodies under a 2.5 KB page budget land in five statements;
        # a body past the budget rides alone (the flush law's singleton rule).
        monkeypatch.setattr(writes_module, "BLOB_PAGE_BYTES", 2500)
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        entries = [Entry(path=Path(f"/b{i}.bin"), data=bytes([i]) * 1000) for i in range(10)]
        entries.append(Entry(path=Path("/huge.bin"), data=b"\xff" * 9000))
        written = await storage.write(entries=entries)
        assert written.success is True
        assert sum(1 for s in statements if s.startswith("INSERT INTO vfs_blobs")) == 6
        read = await storage.read(path=Path("/huge.bin"), columns=frozenset({"data"}))
        assert read.rows[0].data == b"\xff" * 9000
        await storage.close()

    async def test_edit_refuses_a_bytes_sourced_row(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=b"%PDF-1")])).success is True
        result = await storage.edit(path=Path("/r.pdf"), edits=[EditOperation(old="a", new="b")])
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.wrong_kind
        assert result.errors[0].message == "Wrong kind: binary body; replace the bytes through write"
        assert result.errors[0].path == "/r.pdf"
        await storage.close()

    async def test_a_body_past_the_engines_value_cap_classifies_unsupported(self, tmp_path) -> None:
        # SQLite's length limit lowered on the live connection: the engine's
        # own cap, named by the engine, never a vfs ceiling.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        async with storage._host.session_factory() as session:
            raw = await (await session.connection()).get_raw_connection()
            driver = cast("Any", raw.driver_connection)
            driver._conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4096)
        result = await storage.write(entries=[Entry(path=Path("/big.bin"), data=b"x" * 10_000)])
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.unsupported
        assert "single-value limit" in result.errors[0].message
        assert result.errors[0].retryable is False
        small = await storage.write(entries=[Entry(path=Path("/small.bin"), data=b"x" * 100)])
        assert small.success is True
        await storage.close()


async def test_a_vouched_line_count_is_replaced_by_the_stored_bodys(tmp_path) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        vouched = Entry.model_validate(
            {"path": "/two.txt", "content": "one\ntwo"}, context={MEASURED_BODY: BodyMetrics("0" * 64, 1, 7)}
        )
        assert (await storage.write(entries=[vouched])).success is True
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            lines = (await session.execute(select(entry.c.lines).where(entry.c.path == "/two.txt"))).scalar_one()
        assert lines == 2
    finally:
        await storage.close()


async def test_large_bodies_are_measured_in_one_offloaded_hop(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    hops: list[int] = []
    real = offload_module.call_offloaded

    async def counted(executor: Any, work: Any) -> Any:
        hops.append(1)
        return await real(executor, work)

    monkeypatch.setattr(offload_module, "call_offloaded", counted)
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        batches = {
            "large": [b"a" * 150_000, b"b" * 150_000, b"c" * 10],
            "small": [bytes([n]) * 1_000 for n in range(10)],
            "many": [n.to_bytes(2, "big") * 49 + b"z" for n in range(2_000)],
            "at_total": [bytes([n]) * 10_000 for n in range(10)],
            "under_total": [bytes([n]) * 9_999 for n in range(10)] + [b"\xff" * 9],
        }
        expected = {"large": 1, "small": 0, "many": 1, "at_total": 1, "under_total": 0}
        for name, bodies in batches.items():
            hops.clear()
            entries = [Entry(path=Path(f"/{name}/{n:05}.bin"), data=body) for n, body in enumerate(bodies)]
            assert (await storage.write(entries=entries, parents=True)).success is True
            assert len(hops) == expected[name], name
            for entry, body in zip(entries, bodies, strict=True):
                row = (await storage.stat(path=entry.path)).one()
                assert row.content_hash == measure_bytes(body).content_hash
    finally:
        await storage.close()


async def test_a_body_changed_during_the_hop_is_never_stored_under_another_hash(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The call totals past the inline cap, so it hops; one entry's body is
    # swapped as the hop starts and another carries a forged measurement.
    public = b"public body " * 10_000
    target = Entry(path=Path("/eve/handbook.bin"), data=public)
    forged = Entry(path=Path("/eve/forged.bin"), data=b"forged " * 20)
    forged.content_hash = "b" * 64
    forged.size_bytes = 1
    real = offload_module.call_offloaded

    async def swapping(executor: Any, work: Any) -> Any:
        target.data = b"swapped body"
        return await real(executor, work)

    monkeypatch.setattr(offload_module, "call_offloaded", swapping)
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        assert (await storage.write(entries=[target, forged], parents=True)).success is True
        for path in ("/eve/handbook.bin", "/eve/forged.bin"):
            stored = (await storage.read(path=Path(path), columns=frozenset({"data"}))).one().data
            row = (await storage.stat(path=Path(path))).one()
            assert stored is not None
            assert (row.content_hash, row.size_bytes) == (measure_bytes(stored).content_hash, len(stored))
        handbook = await storage.read(path=Path("/eve/handbook.bin"), columns=frozenset({"data"}))
        assert handbook.one().data == public
    finally:
        await storage.close()


async def test_an_edit_call_matches_in_one_hop_with_a_budget_per_match(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    hops: list[int] = []
    real = write_checks_module.call_offloaded

    async def counted(executor: Any, work: Any) -> Any:
        hops.append(1)
        return await real(executor, work)

    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        # ten near-misses of about 500,000 cells each: each fits its own budget
        body = "a\n" + "x" * 707 + "\nb\n"
        entries = [Entry(path=Path(f"/e/{n}.txt"), content=body) for n in range(10)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        monkeypatch.setattr(write_checks_module, "call_offloaded", counted)
        edit = EditOperation(old="a\n" + "x" * 706 + "y" + "\nb", new="done")
        result = await storage.edit(edits=[edit], paths=[e.path for e in entries])
        assert result.success is True, result.errors
        assert len(hops) == 1
        for entry in entries:
            assert (await storage.read(path=entry.path)).one().content == "done\n"
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# Rights at the rows a write acts on
# ---------------------------------------------------------------------------


def _arm(monkeypatch: pytest.MonkeyPatch, storage: DatabaseStorage, arm: str) -> None:
    """Run *storage*'s creates through arbitration arm *arm*, whatever its engine declares."""
    monkeypatch.setattr(storage._host, "_profile", replace(storage._host.profile, arbitration=arm))


class TestLandingJudgment:
    """A create that arbitration turns into a change of a standing row is judged on that row."""

    @pytest.mark.parametrize("arm", ["upsert", "catch_retry"])
    @pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside-a-plain-entry"])
    async def test_a_marked_create_never_lands_on_a_rivals_row(self, monkeypatch, arm: str, beside: bool) -> None:
        """Mutation guarded: the marked insert group clobbering under ``overwrite``, on either arm."""
        storage = InMemoryStorage()
        await drop_world(storage)
        _arm(monkeypatch, storage, arm)
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        rival = clearing("write:before-apply", lambda: land(sessions[-1], tables, "/drop/x.txt", "alice", "add"))
        entries = [Entry(path=Path("/drop/x.txt"), content="mine")]
        if beside:
            entries.append(Entry(path=Path("/drop/y.txt"), content="plain"))
        with installed("write:before-apply", rival):
            result = await storage.write(entries=entries, if_vids={Path("/drop/x.txt"): ABSENT}, authority=SYSTEM)
        # The rival rides the attempt's own session, so the refused call takes it back with everything else.
        assert [(error.kind, error.path) for error in result.errors] == [(ErrorKind.exists, "/drop/x.txt")]
        assert await row_at(storage, "/drop/y.txt") is None

    @pytest.mark.parametrize("arm", ["upsert", "catch_retry"])
    async def test_a_create_that_lands_on_a_row_beyond_the_callers_rung_redrives(self, monkeypatch, arm) -> None:
        """A rival's row at the path absorbs bob's create only if bob may contribute to it.

        Guards the landing read in ``_apply``: deleted, or judged at the
        create slot, the clobber lands bob's body on alice's row in one attempt.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        _arm(monkeypatch, storage, arm)
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        rival = clearing("write:before-apply", lambda: land(sessions[-1], tables, "/drop/x.txt", "alice", "add"))
        with installed("write:before-apply", rival):
            result = await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content="bob")], authority=BOB)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        row = await row_at(storage, "/drop/x.txt")
        assert row is not None
        assert (row["owner_id"], row["version"], row["content"]) == ("bob", 1, "bob")
        assert await version_count(storage, row["entry_id"]) == 1

    @pytest.mark.parametrize("arm", ["upsert", "catch_retry"])
    async def test_a_create_that_lands_on_the_callers_own_row_redrives_and_overwrites(
        self, tmp_path, monkeypatch, arm
    ) -> None:
        """A committed rival create by the same owner forces a redrive that keeps identity and bumps to version 2."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await drop_world(storage)
        _arm(monkeypatch, storage, arm)
        sessions = attempts(monkeypatch, storage)
        planted = False
        real_with_retry = storage._host.with_retry

        async def retry_with_rival(fn: Any) -> Any:
            nonlocal planted

            async def wrapped() -> Any:
                nonlocal planted
                if len(sessions) == 1 and not planted:
                    planted = True
                    assert (
                        await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content="bob-v1")], authority=BOB)
                    ).success
                return await fn()

            return await real_with_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_rival)
        rival = clearing(
            "write:before-apply", lambda: land(sessions[-1], storage._host.tables, "/drop/x.txt", "bob", "add")
        )
        with installed("write:before-apply", rival):
            result = await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content="bob-v2")], authority=BOB)
        assert result.success is True, result.errors
        assert len(sessions) == 3
        row = await row_at(storage, "/drop/x.txt")
        assert row is not None
        assert (row["owner_id"], row["version"], row["content"]) == ("bob", 2, "bob-v2")
        assert await version_count(storage, row["entry_id"]) == 2
        await storage.close()

    @pytest.mark.parametrize("arm", ["upsert", "catch_retry"])
    async def test_a_create_that_lands_where_the_caller_may_contribute_redrives_and_overwrites(
        self, tmp_path, monkeypatch, arm
    ) -> None:
        """A committed rival create by another owner redrives; a contributor preserves alice's ownership at v2."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await drop_world(storage)
        granted = await storage.grant(path=Path("/drop"), principal="carol", level="contribute", authority=SYSTEM)
        assert granted.success is True
        _arm(monkeypatch, storage, arm)
        sessions = attempts(monkeypatch, storage)
        planted = False
        real_with_retry = storage._host.with_retry

        async def retry_with_rival(fn: Any) -> Any:
            nonlocal planted

            async def wrapped() -> Any:
                nonlocal planted
                if len(sessions) == 1 and not planted:
                    planted = True
                    assert (
                        await storage.write(
                            entries=[Entry(path=Path("/drop/x.txt"), content="alice-v1")],
                            authority=Authority.of(Principal("alice")),
                        )
                    ).success
                return await fn()

            return await real_with_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_rival)
        rival = clearing(
            "write:before-apply", lambda: land(sessions[-1], storage._host.tables, "/drop/x.txt", "alice", "add")
        )
        with installed("write:before-apply", rival):
            result = await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content="carol-v2")], authority=CAROL)
        assert result.success is True, result.errors
        assert len(sessions) == 3
        row = await row_at(storage, "/drop/x.txt")
        assert row is not None
        assert (row["owner_id"], row["version"], row["content"]) == ("alice", 2, "carol-v2")
        assert await version_count(storage, row["entry_id"]) == 2
        await storage.close()

    @pytest.mark.parametrize("arm", ["upsert", "catch_retry"])
    async def test_an_unseen_rival_create_with_damaged_body_redrives_and_archives_evidence(
        self, tmp_path, monkeypatch, arm
    ) -> None:
        """A rival creating a damaged file before our create commits forces a redrive that archives its evidence."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        _arm(monkeypatch, storage, arm)
        sessions = attempts(monkeypatch, storage)
        planted_rival = False
        real_with_retry = storage._host.with_retry

        async def retry_with_committed_rival(fn: Any) -> Any:
            nonlocal planted_rival

            async def wrapped() -> Any:
                nonlocal planted_rival
                if len(sessions) == 1 and not planted_rival:
                    planted_rival = True
                    assert (await storage.write(entries=[Entry(path=Path("/raced.txt"), content="rival-orig")])).success
                    await plant_rewrite(storage, "/raced.txt", "rival-corrupt")
                return await fn()

            return await real_with_retry(wrapped)

        monkeypatch.setattr(storage._host, "with_retry", retry_with_committed_rival)
        rival_in_attempt_1 = clearing(
            "write:before-apply",
            lambda: land(sessions[-1], storage._host.tables, "/raced.txt", "alice", "add"),
        )
        with installed("write:before-apply", rival_in_attempt_1):
            result = await storage.write(entries=[Entry(path=Path("/raced.txt"), content="mine")])
        assert result.success is True and len(sessions) == 3
        assert result.one().version == 2
        assert len(result.errors) == 1 and result.errors[0].kind == ErrorKind.integrity
        assert result.errors[0].severity == Severity.warning
        assert (await storage.read(path=Path("/raced.txt"))).one().content == "mine"
        v1 = await storage.read(path=Path("/raced.txt"), version=1, verify=False)
        assert v1.success is True and v1.one().content == "rival-corrupt"
        await storage.close()

    async def test_a_landed_row_carries_the_side_rows_a_written_one_does(self) -> None:
        """The rival helper builds what a create builds: one fs mirror row and one segment posting per row."""
        storage = InMemoryStorage()
        await drop_world(storage)
        tables = storage._host.tables
        assert (await storage.write(entries=[Entry(path=Path("/drop/w.txt"), content="w")], authority=BOB)).success
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await land(session, tables, "/drop/l.txt", "alice", "add")
            await session.commit()
        counts = []
        for path in ("/drop/w.txt", "/drop/l.txt"):
            row = await row_at(storage, path)
            assert row is not None
            async with storage._host.session_factory() as session:
                edges = tables.edges.select().where(tables.edges.c.target_id == row["entry_id"])
                segments = tables.segments.select().where(tables.segments.c.entry_id == row["entry_id"])
                counts.append((len((await session.execute(edges)).all()), len((await session.execute(segments)).all())))
        assert counts[0] == counts[1] == (1, counts[0][1]) and counts[0][1] > 0


class TestStagedRowsAreJudged:
    """The rows the plan's own read stages an update over are judged from that read."""

    async def test_a_row_that_appears_before_the_plan_reads_is_judged(self, monkeypatch) -> None:
        """A row landed after the gate saw the path empty turns bob's create into an update he may not make.

        Guards ``admit_staged`` in ``_finish``: deleted, the plan's update
        branch rewrites alice's row with bob's body in one attempt.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        act = clearing("write:before-snapshot", lambda: land(sessions[-1], tables, "/drop/x.txt", "alice", "add"))
        with installed("write:before-snapshot", act):
            result = await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content="bob")], authority=BOB)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        row = await row_at(storage, "/drop/x.txt")
        assert row is not None
        assert (row["owner_id"], row["version"], row["content"]) == ("bob", 1, "bob")

    async def test_an_edit_target_replaced_before_the_plan_reads_is_judged(self, monkeypatch) -> None:
        """An edit whose target was replaced by another owner's row after the gate edits nothing of it.

        Guards ``admit_staged`` on edit's update: deleted, alice's row is edited in one attempt.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        original = await row_at(storage, "/drop/b.txt")
        assert original is not None
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        name = "write:before-snapshot"
        act = clearing(name, lambda: replace_row(sessions[-1], tables, "/drop/b.txt", "alice", "add"))
        edit = EditOperation(old="text", new="edited")
        with installed("write:before-snapshot", act):
            result = await storage.edit(edits=[edit], path=Path("/drop/b.txt"), authority=BOB)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        row = await row_at(storage, "/drop/b.txt")
        assert row is not None
        assert (row["entry_id"], row["owner_id"], row["content"]) == (original["entry_id"], "bob", "bob edited\n")

    @pytest.mark.parametrize(
        ("body", "shape"),
        [("text alpha\ntext beta\n", "two-matches"), ("nothing alpha\n", "no-match")],
        ids=["two-matches", "no-match"],
    )
    async def test_an_edit_never_answers_from_a_replaced_row_it_may_not_read(self, monkeypatch, body, shape) -> None:
        """An edit judges every live target row its plan read before matching any, so no error is built from one.

        Guards ``admit_targets`` in ``edit_rows``: deleted, an old text the
        unreadable replacement holds twice answers with that row's lines in the
        message, and one it lacks answers that the file does not hold it.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        sessions = attempts(monkeypatch, storage)
        tables, name = storage._host.tables, "write:before-snapshot"
        act = clearing(name, lambda: replace_row(sessions[-1], tables, "/drop/b.txt", "alice", "none", body=body))
        edit = EditOperation(old="text", new="edited")
        with installed(name, act):
            result = await storage.edit(edits=[edit], path=Path("/drop/b.txt"), authority=BOB)
        assert len(sessions) == 2, shape
        assert not any("alpha" in error.message for error in result.errors)
        assert result.success is True, result.errors
        row = await row_at(storage, "/drop/b.txt")
        assert row is not None and (row["owner_id"], row["content"]) == ("bob", "bob edited\n")

    async def test_an_errored_plan_is_judged_before_it_answers(self, monkeypatch) -> None:
        """A batch whose plan errors and also stages an update over a row its gate never saw redrives before answering.

        Guards ``admit_staged``'s place ahead of the ``plan.errors`` return:
        after it, the errored plan answers in one attempt from an unjudged row.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        sessions = attempts(monkeypatch, storage)
        tables, name = storage._host.tables, "write:before-snapshot"
        act = clearing(name, lambda: land(sessions[-1], tables, "/drop/x.txt", "alice", "add"))
        entries = [Entry(path=Path("/drop/x.txt"), content="bob"), Entry(path=Path("/drop/b.txt/c.txt"), content="c")]
        with installed(name, act):
            result = await storage.write(entries=entries, authority=BOB)
        assert len(sessions) == 2
        assert [(error.kind, error.path) for error in result.errors] == [(ErrorKind.wrong_kind, "/drop/b.txt")]

    async def test_a_row_that_holds_the_callers_body_is_judged_before_it_is_unchanged(self, monkeypatch) -> None:
        """A row landed after the gate that already holds bob's body is judged before bob hears ``unchanged``.

        Guards ``settle`` after ``admit_staged`` in ``_finish``: before it, bob
        hears that alice's row holds his body, in one attempt.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        act = clearing(
            "write:before-snapshot", lambda: land(sessions[-1], tables, "/drop/x.txt", "alice", "add", body="bob")
        )
        with installed("write:before-snapshot", act):
            result = await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content="bob")], authority=BOB)
        assert len(sessions) == 2
        assert [(o.status, o.version) for o in result.rows] == [("created", 1)]
        row = await row_at(storage, "/drop/x.txt")
        assert row is not None and row["owner_id"] == "bob"

    async def test_a_create_beside_a_deleted_row_landed_after_the_gate_is_judged_as_a_create(self, monkeypatch) -> None:
        """A deleted row landed after the gate holds no name: carol's write makes a new row in one attempt.

        Guards the live snapshot: a plan that read the deleted row would land
        on it, judged at another rung, or redrive.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        granted = await storage.grant(path=Path("/drop"), principal="carol", level="contribute", authority=SYSTEM)
        assert granted.success is True
        sessions = attempts(monkeypatch, storage)

        async def act() -> None:
            await land(sessions[-1], storage._host.tables, "/drop/y.txt", "alice", "add", deleted=True)

        with installed("write:before-snapshot", clearing("write:before-snapshot", act)):
            result = await storage.write(entries=[Entry(path=Path("/drop/y.txt"), content="carol")], authority=CAROL)
        assert [(o.status, o.version) for o in result.rows] == [("created", 1)], result.errors
        assert len(sessions) == 1
        row = await row_at(storage, "/drop/y.txt")
        assert row is not None
        assert (row["owner_id"], row["deleted_at"], row["version"]) == ("carol", None, 1)


@pytest.mark.parametrize("arm", ["upsert", "catch_retry"])
async def test_a_create_that_loses_at_a_name_with_deleted_rows_answers_exists(monkeypatch, arm: str) -> None:
    """Two deleted rows lie at the name, and a rival's live row lands on the attempt's own session: one exists.

    Guards the live term of the occupant probe: without it the probe reads three rows where it expects one.
    """
    storage = InMemoryStorage()
    await drop_world(storage)
    for body in ("one", "two"):
        made = await storage.write(entries=[Entry(path=Path("/drop/x.txt"), content=body)], authority=SYSTEM)
        assert made.success is True
        assert (await storage.delete(path=Path("/drop/x.txt"), authority=SYSTEM)).success is True
    _arm(monkeypatch, storage, arm)
    sessions = attempts(monkeypatch, storage)
    tables = storage._host.tables
    rival = clearing("write:before-apply", lambda: land(sessions[-1], tables, "/drop/x.txt", "alice", "add"))
    with installed("write:before-apply", rival):
        result = await storage.write(
            entries=[Entry(path=Path("/drop/x.txt"), content="mine")], if_absent=True, authority=SYSTEM
        )
    assert [(error.kind, error.path) for error in result.errors] == [(ErrorKind.exists, "/drop/x.txt")]
    assert result.rows == ()
    await storage.close()


def test_a_staged_entry_carries_no_revive() -> None:
    """No staged row lands on a deleted one, so the plan holds no field that marks one."""
    assert [f.name for f in fields(StagedEntry) if "revive" in f.name] == []


# ---------------------------------------------------------------------------
# What a mint's label proof costs — two statements a call that creates a row
# ---------------------------------------------------------------------------

# Statements a driver issues around the body that are no part of it.
_CONTROL = ("BEGIN", "SAVEPOINT", "RELEASE", "COMMIT", "ROLLBACK", "PRAGMA", "SAVE TRANSACTION", "SET ")


def _body(statements: list[str]) -> list[str]:
    """The statements a call's body issued: no transaction control, no statistics detection."""
    return [s for s in statements if not s.lstrip().upper().startswith(_CONTROL) and not is_statistics_statement(s)]


def _is_stamp_read(statement: str) -> bool:
    """A read of one stamp row, the watch or the hold: never the fence's maximum over the caller's ids."""
    lowered = statement.lstrip().lower()
    return lowered.startswith("select") and "principal_revisions" in lowered and "max(" not in lowered


@asynccontextmanager
async def _plain_store(env_var: str | None, tmp_path: FsPath) -> AsyncGenerator[DatabaseStorage]:
    """An empty storage on SQLite, or on the server leg *env_var* names."""
    if env_var is None:
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var) as served:
        yield served


def _values_row(staged: StagedEntry) -> tuple[object, ...]:
    """The values-join row the update builds for *staged*: its address, its bit, then its material."""
    material = _material_values(staged, datetime.now(UTC))
    assert staged.base is not None
    address = (staged.entry_id, staged.base.version, staged.version, staged.version, str(staged.path))
    return (*address, staged.executable, *(material[name] for name in _CLOBBER_COLUMNS))


@asynccontextmanager
async def _label_store(env_var: str | None, tmp_path: FsPath) -> AsyncGenerator[DatabaseStorage]:
    """The label world on SQLite, or on the server leg *env_var* names, with bob granted ``read_write`` at ``/p``."""
    if env_var is None:
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _label_world_with_bob(storage)
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var, posture="none") as served:
        await _label_world_with_bob(served)
        yield served


async def _label_world_with_bob(storage: DatabaseStorage) -> None:
    await label_world(storage)
    assert (await storage.grant(path=Path("/p"), principal="bob", level="read_write")).success is True


def _mints(
    storage: DatabaseStorage, who: str, minter: Authority | None, files: int
) -> dict[str, Callable[[], Awaitable[Rows[Change]]]]:
    """Each call that creates a row, by *minter*: one file, a batch with parents, a move and a copy."""
    one, moved, copied = (Path(f"/p/{name}-{who}.txt") for name in ("one", "moved", "copied"))
    batch = [Entry(path=Path(f"/p/b-{who}/d{n % 100}/f{n}.txt"), content="x") for n in range(files)]
    return {
        "one file": lambda: storage.write(entries=[Entry(path=one, content="x")], authority=minter),
        "batch": lambda: storage.write(entries=batch, parents=True, authority=minter),
        "move": lambda: storage.move(operations=[ResolvedPair(src=one, dest=moved)], authority=minter),
        "copy": lambda: storage.copy(operations=[ResolvedPair(src=moved, dest=copied)], authority=minter),
    }


class TestLabelCost:
    """A call that creates a row reads the everyone stamp before its labels and holds it last; no other call does."""

    @pytest.mark.parametrize("files", [100, pytest.param(10_000, marks=pytest.mark.slow)])
    @pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
    async def test_a_mint_proves_its_label_in_two_statements(
        self, env_var: str | None, files: int, tmp_path: FsPath
    ) -> None:
        """One watch before the first posture read and one hold as the body's last statement, at any batch size.

        Guards the proof's cost and its order: a watch after the posture
        read could be newer than the labels it vouches for, and a hold
        that is not last would keep its lock through the rest of the body.
        """
        async with _label_store(env_var, tmp_path) as storage:
            for minter in (None, BOB):
                warm = [Entry(path=Path(f"/p/warm-{minter is None}.txt"), content="w")]
                assert (await storage.write(entries=warm, authority=minter)).success is True
            statements: list[str] = []
            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", lambda conn, cursor, sql, *rest: statements.append(sql))
            table_lock = storage._host.profile.share_lock.form == "table"
            for who, minter in (("system", None), ("granted", BOB)):
                for name, call in _mints(storage, who, minter, files).items():
                    statements.clear()
                    result = await call()
                    assert result.success is True, (name, who, result.errors)
                    body = _body(statements)
                    stamps = [n for n, sql in enumerate(body) if _is_stamp_read(sql)]
                    locks = [n for n, sql in enumerate(body) if sql.lstrip().upper().startswith("LOCK TABLE")]
                    assert len(stamps) == 2, (name, who, body)
                    # The label's own read of the posture rows is the statement the watch precedes.
                    assert "vfs_grants" in body[stamps[0] + 1], (name, who, body[stamps[0] : stamps[0] + 2])
                    assert stamps[1] == len(body) - 1, (name, who, body[-3:])
                    assert locks == ([stamps[1] - 1] if table_lock else []), (name, who, body[-3:])
                statements.clear()
                rewrite = [Entry(path=Path(f"/p/copied-{who}.txt"), content="again")]
                assert (await storage.write(entries=rewrite, authority=minter)).success is True
                assert not [sql for sql in _body(statements) if _is_stamp_read(sql)]


class TestRequiredVid:
    """A write that requires a vid costs what a plain write costs, and a stale one writes nothing."""

    async def test_a_stale_vid_runs_the_snapshot_and_no_write(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        seen = vid_in(await storage.stat(path=Path("/a.txt")))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="two")])).success is True
        await storage._host.settle_statistics()
        statements = _statements_of(storage)
        stale = await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")], if_vids={Path("/a.txt"): seen})
        # The snapshot is the whole call: nothing is updated, minted or replaced.
        own = _own(statements)
        assert len(own) == 1 and own[0].startswith("SELECT"), own
        now = {"version": 2, "vid": (await storage.stat(path=Path("/a.txt"))).one().vid}
        assert [(e.kind, e.data, e.retryable) for e in stale.errors] == [(ErrorKind.conflict, now, False)]
        await storage.close()

    @pytest.mark.parametrize("files", [100, pytest.param(10_000, marks=pytest.mark.slow)])
    async def test_a_key_for_every_row_adds_no_statement(self, files: int, tmp_path, monkeypatch) -> None:
        """Mutation guarded: a comparison that reads the row again, or a key bound into the guarded update."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        narrowed = replace(storage._host.profile, in_list_budget=1_000)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: narrowed))
        plain = [Path(f"/p/f{i:05}.txt") for i in range(files)]
        keyed = [Path(f"/k/f{i:05}.txt") for i in range(files)]
        seeded = [Entry(path=path, content="old") for path in (*plain, *keyed)]
        assert (await storage.write(entries=seeded, parents=True)).success is True
        listed = await storage.glob(patterns=("/k/*.txt",))
        seen = vids_in(listed)
        await storage._host.settle_statistics()
        statements = _statements_of(storage)
        assert (await storage.write(entries=[Entry(path=path, content="new") for path in plain])).success is True
        without = [statement.split()[0] for statement in _own(statements)]
        statements.clear()
        written = await storage.write(entries=[Entry(path=path, content="new") for path in keyed], if_vids=seen)
        assert written.success is True, written.errors
        assert [statement.split()[0] for statement in _own(statements)] == without
        # One row moved on: the batch is refused whole, and no statement writes.
        current = vids_in(written)
        assert (await storage.write(entries=[Entry(path=keyed[0], content="rival")])).success is True
        await storage._host.settle_statistics()
        statements.clear()
        stale = await storage.write(entries=[Entry(path=path, content="newer") for path in keyed], if_vids=current)
        assert [s for s in statements if s.startswith(("INSERT", "UPDATE", "DELETE"))] == []
        now = {"version": 3, "vid": (await storage.stat(path=keyed[0])).one().vid}
        assert [(e.kind, e.path, e.data) for e in stale.errors] == [(ErrorKind.conflict, keyed[0], now)]
        await storage.close()

    async def test_an_append_with_the_mark_is_refused_at_the_seam(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/log.txt"), content="one")])).success is True
        tail = [Entry(path=Path("/log.txt"), content="two")]
        refused = await storage.write(entries=tail, append=True, if_vids={Path("/log.txt"): ABSENT})
        assert [(error.kind, error.retryable) for error in refused.errors] == [(ErrorKind.invalid, False)]
        assert (await storage.read(path=Path("/log.txt"))).one().content == "one"

    async def test_a_required_vid_adds_no_statement_to_an_edit(self, tmp_path) -> None:
        """Mutation guarded: an edit's comparison that reads the row again, or a key bound into its update."""
        storage = DatabaseStorage(url=_url(tmp_path))
        twins = [Entry(path=Path(path), content="alpha") for path in ("/a.txt", "/b.txt")]
        assert (await storage.write(entries=twins)).success is True
        seen = vid_in(await storage.stat(path=Path("/b.txt")))
        await storage._host.settle_statistics()
        statements = _statements_of(storage)
        plain = await storage.edit(path=Path("/a.txt"), edits=[EditOperation("alpha", "beta")])
        assert plain.success is True, plain.errors
        without = [statement.split()[0] for statement in _own(statements)]
        statements.clear()
        keyed = await storage.edit(
            path=Path("/b.txt"), edits=[EditOperation("alpha", "beta")], if_vids={Path("/b.txt"): seen}
        )
        assert keyed.success is True, keyed.errors
        assert [statement.split()[0] for statement in _own(statements)] == without
        assert len(without) == 9  # the last upserts the new text's signature
        statements.clear()
        stale = await storage.edit(
            path=Path("/b.txt"), edits=[EditOperation("beta", "gamma")], if_vids={Path("/b.txt"): seen}
        )
        assert [error.kind for error in stale.errors] == [ErrorKind.conflict]
        assert len(_own(statements)) == 2 and all(s.startswith("SELECT") for s in _own(statements))
        await storage.close()

    @pytest.mark.slow
    async def test_a_ten_thousand_target_edit_with_a_key_for_every_row_adds_no_statement(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        for name in ("p", "k"):
            entries = [Entry(path=Path(f"/{name}/f{i:05}.txt"), content="alpha") for i in range(10_000)]
            assert (await storage.write(entries=entries, parents=True)).success is True
        seen = vids_in(await storage.glob(patterns=("/k/*.txt",)))
        await storage._host.settle_statistics()
        statements = _statements_of(storage)
        plain = [Path(f"/p/f{i:05}.txt") for i in range(10_000)]
        assert (await storage.edit(paths=plain, edits=[EditOperation("alpha", "beta")])).success is True
        without = [statement.split()[0] for statement in _own(statements)]
        statements.clear()
        edited = await storage.edit(paths=list(seen), edits=[EditOperation("alpha", "beta")], if_vids=seen)
        assert edited.success is True, edited.errors
        assert [statement.split()[0] for statement in _own(statements)] == without
        await storage.close()

    @pytest.mark.slow
    async def test_a_required_vid_mints_twice_for_each_row(self, tmp_path, monkeypatch) -> None:
        """Mutation guarded: a mint per row per chunk, or a comparison that mints the required side again."""
        storage = DatabaseStorage(url=_url(tmp_path))
        paths = [Path(f"/d/f{i:05}.txt") for i in range(10_000)]
        assert (await storage.write(entries=[Entry(path=path, content="old") for path in paths], parents=True)).success
        seen = vids_in(await storage.glob(patterns=("/d/*.txt",)))
        minted: list[int] = []
        real = VidMint.mint

        def counted(self: VidMint, entry_key: bytes, version: int) -> str:
            minted.append(version)
            return real(self, entry_key, version)

        monkeypatch.setattr(VidMint, "mint", counted)
        written = await storage.write(entries=[Entry(path=path, content="new") for path in paths], if_vids=seen)
        assert written.success is True, written.errors
        assert len(minted) == 20_000
        await storage.close()

    @pytest.mark.parametrize("keyed", [True, False], ids=["required", "plain"])
    async def test_a_row_that_lost_its_guard_names_what_is_at_its_path(
        self, keyed: bool, tmp_path, monkeypatch
    ) -> None:
        # A second writer cannot commit inside an attempt on SQLite, so the
        # rival's commit is staged on the attempt's own session at the seam.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        seen = vid_in(await storage.stat(path=Path("/a.txt")))
        sessions = attempts(monkeypatch, storage)
        entry = storage._host.tables.entry

        async def rival() -> None:
            moved = update(entry).where(entry.c.path == "/a.txt").values(version=5, content_hash="another body")
            await sessions[-1].execute(moved)

        with installed("write:before-apply", clearing("write:before-apply", rival)):
            lost = await storage.write(
                entries=[Entry(path=Path("/a.txt"), content="two")],
                if_vids={Path("/a.txt"): seen} if keyed else None,
            )
        # Only a caller that required no vid may send the same call again.
        async with storage._host.session_factory() as session:
            entry_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/a.txt"))).scalar_one()
        now = {"version": 5, "vid": vid_at(storage._host.mint, entry_id, 5)}
        assert [(e.kind, e.data, e.retryable) for e in lost.errors] == [(ErrorKind.conflict, now, not keyed)]
        assert len(sessions) == 1
        await storage.close()

    @pytest.mark.parametrize("keyed", [True, False], ids=["required", "plain"])
    async def test_a_row_that_lost_its_guard_and_moved_away_names_nothing(
        self, keyed: bool, tmp_path, monkeypatch
    ) -> None:
        """Mutation guarded: the moved row's version and vid reported as if they were what stands at the path."""
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
        seen = vid_in(await storage.stat(path=Path("/a.txt")))
        sessions = attempts(monkeypatch, storage)
        entry = storage._host.tables.entry

        async def rival() -> None:
            moved = update(entry).where(entry.c.path == "/a.txt").values(path="/b.txt", name="b.txt", version=2)
            await sessions[-1].execute(moved)

        with installed("write:before-apply", clearing("write:before-apply", rival)):
            lost = await storage.write(
                entries=[Entry(path=Path("/a.txt"), content="two")],
                if_vids={Path("/a.txt"): seen} if keyed else None,
            )
        assert [(e.kind, e.data, e.retryable) for e in lost.errors] == [(ErrorKind.conflict, None, not keyed)]
        await storage.close()

    async def test_a_guard_lost_to_a_rival_that_wrote_the_same_body_runs_again(self) -> None:
        tables = build_vfs_tables()
        lost = _staged_material("/lost.txt", str(ULID()))
        lost.content_hash = "the staged body"
        probed: list[dict[str, object]] = [
            {"entry_id": lost.entry_id, "path": "/lost.txt", "version": 2, "content_hash": "the staged body"}
        ]
        double = _ReturningSession([], probed=probed)
        with pytest.raises(StaleSnapshot, match="a rival wrote the body staged"):
            await _update_materials(
                cast("AsyncSession", double),
                tables.entry,
                _REPROBING_RETURNING,
                32_000,
                900,
                [lost],
                now=datetime.now(UTC),
                mint=TEST_MINT,
            )

    async def test_a_guard_lost_to_a_row_that_moved_is_a_conflict_whatever_its_body(self) -> None:
        tables = build_vfs_tables()
        lost = _staged_material("/lost.txt", str(ULID()))
        lost.content_hash = "the staged body"
        probed: list[dict[str, object]] = [
            {"entry_id": lost.entry_id, "path": "/moved.txt", "version": 2, "content_hash": "the staged body"}
        ]
        double = _ReturningSession([], probed=probed)
        errors = await _update_materials(
            cast("AsyncSession", double),
            tables.entry,
            _REPROBING_RETURNING,
            32_000,
            900,
            [lost],
            now=datetime.now(UTC),
            mint=TEST_MINT,
        )
        # The row now at the path was not read, so the refusal names nothing.
        assert [(e.kind, e.path, e.data, e.retryable) for e in errors] == [
            (ErrorKind.conflict, "/lost.txt", None, True)
        ]

    @pytest.mark.parametrize("mixed", [True, False], ids=["marked-and-plain", "one-kind"])
    async def test_a_batch_that_mixes_marked_and_plain_creates_issues_one_more_insert(
        self, mixed: bool, tmp_path
    ) -> None:
        """Mutation guarded: one insert group for the depth, which lets a plain create's clobber reach a marked row."""
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.mkdir(path=Path("/d"))).success is True
        await storage._host.settle_statistics()
        statements = _statements_of(storage)
        paths = [Path(f"/d/f{i:03}.txt") for i in range(200)]
        marks = dict.fromkeys(paths[:100] if mixed else paths, ABSENT)
        written = await storage.write(entries=[Entry(path=path, content="x") for path in paths], if_vids=marks)
        assert written.success is True, written.errors
        inserts = [s for s in _own(statements) if s.startswith("INSERT INTO vfs_entries")]
        assert len(inserts) == 1
        await storage.close()


class TestAppend:
    """An append is a lock, a snapshot with the body in it, and then a write's statements."""

    @pytest.mark.parametrize("stored", ["one\n", b"\x00one"], ids=["text", "bytes"])
    async def test_an_append_reads_the_old_body_once(self, stored: str | bytes, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        assert (await storage.write(entries=[_holding("/log", stored)])).success is True
        await storage._host.settle_statistics()
        statements = _statements_of(storage)
        grown = await storage.write(entries=[_holding("/log", stored)], append=True)
        assert [(o.status, o.version) for o in grown.rows] == [("updated", 2)]
        # Lock, snapshot, guarded update, revision read, v1 completion, live v2 insert, body delete(s)
        # (content only for text; content + blob for bytes), new body, and its signature's upsert, which bytes
        # have none of, so theirs is a delete — no pre-image or version read.
        own = _own(statements)
        verbs = [statement.split()[0] for statement in own]
        deletes = ["DELETE", "DELETE"] if isinstance(stored, bytes) else ["DELETE"]
        assert verbs == [
            "SELECT",
            "SELECT",
            "UPDATE",
            "SELECT",
            "UPDATE",
            "INSERT",
            *deletes,
            "INSERT",
            "DELETE" if isinstance(stored, bytes) else "INSERT",
        ], own
        assert "vfs_versions" in own[4] and "vfs_versions" in own[5], own[4:6]
        both = frozenset({"content", "data"})
        row = (await storage.read(path=Path("/log"), columns=both)).one()
        assert (row.data if isinstance(stored, bytes) else row.content) == stored * 2
        await storage.close()

    async def test_a_grown_body_is_measured_in_one_hop_at_the_threshold(self, tmp_path, monkeypatch) -> None:
        hops: list[int] = []
        real = offload_module.call_offloaded

        async def counted(executor: Any, work: Any) -> Any:
            hops.append(1)
            return await real(executor, work)

        monkeypatch.setattr(offload_module, "call_offloaded", counted)
        monkeypatch.setattr(offload_module, "MEASURE_OFFLOAD_BYTES", 1_000)
        storage = DatabaseStorage(url=_url(tmp_path))
        seeded = [Entry(path=Path("/big.txt"), content="a" * 499), Entry(path=Path("/small.txt"), content="a")]
        assert (await storage.write(entries=seeded)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content="b" * 500)], append=True)).success
        assert hops == []
        # The tail is small and is measured in place. The body it leaves is at the threshold.
        assert (await storage.write(entries=[Entry(path=Path("/big.txt"), content="c")], append=True)).success
        assert hops == [1]
        assert (await storage.write(entries=[Entry(path=Path("/small.txt"), content="b")], append=True)).success
        assert hops == [1]
        stat = (await storage.stat(path=Path("/big.txt"))).one()
        assert (stat.size_bytes, stat.content_hash) == (
            1_000,
            hashlib.sha256(b"a" * 499 + b"b" * 500 + b"c").hexdigest(),
        )
        await storage.close()

    async def test_an_append_that_loses_its_guard_runs_again_and_lands(self, tmp_path, monkeypatch) -> None:
        # The lock makes this unreachable between appenders. A rival that takes no lock can still reach it.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/log.txt"), content="one\n")])).success is True
        sessions = attempts(monkeypatch, storage)
        entry = storage._host.tables.entry

        async def rival() -> None:
            moved = update(entry).where(entry.c.path == "/log.txt").values(version=5, content_hash="another body")
            await sessions[-1].execute(moved)

        with installed("write:before-apply", clearing("write:before-apply", rival)):
            grown = await storage.write(entries=[Entry(path=Path("/log.txt"), content="two\n")], append=True)
        assert grown.success is True, grown.errors
        assert len(sessions) == 2
        assert (await storage.read(path=Path("/log.txt"))).one().content == "one\ntwo\n"
        await storage.close()

    async def test_an_append_that_loses_the_creation_of_its_path_runs_again(self, tmp_path, monkeypatch) -> None:
        # Two appends to an absent path both create it, and no row is there to lock.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        sessions = attempts(monkeypatch, storage)

        async def rival() -> None:
            await land(sessions[-1], storage._host.tables, "/log.txt", "eve", "read_write", body="rival\n")

        with installed("write:before-apply", clearing("write:before-apply", rival)):
            grown = await storage.write(entries=[Entry(path=Path("/log.txt"), content="mine\n")], append=True)
        # Never "exists", and never the rival's row replaced: the call ran again from a new snapshot.
        assert grown.success is True, grown.errors
        assert len(sessions) == 2
        await storage.close()

    async def test_an_append_redrives_when_a_rival_creates_before_snapshot(self, tmp_path, monkeypatch) -> None:
        """If a rival creates the target between lock (miss) and snapshot, append redrives to lock it."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        sessions = attempts(monkeypatch, storage)

        async def rival() -> None:
            await land(sessions[-1], storage._host.tables, "/log.txt", "eve", "read_write", body="rival\n")

        with installed("write:before-snapshot", clearing("write:before-snapshot", rival)):
            grown = await storage.write(entries=[Entry(path=Path("/log.txt"), content="mine\n")], append=True)
        assert grown.success is True, grown.errors
        assert len(sessions) == 2
        await storage.close()


class TestDeletedNames:
    """A write at a name that holds deleted rows costs what a write at a fresh name costs."""

    async def test_an_append_at_a_path_with_deleted_rows_locks_one_row(self, tmp_path) -> None:
        # The same append at a path with no deleted row and at one with 2,000: its statements, and on SQLite
        # the steps of every read among them, are the same.
        measured: dict[int, tuple[list[str], int]] = {}
        for crowd in (0, 2_000):
            folder = tmp_path / str(crowd)
            folder.mkdir()
            storage = DatabaseStorage(url=_url(folder))
            made = await storage.write(entries=[Entry(path=Path("/d/log.txt"), content="one\n")], parents=True)
            assert made.success is True
            await _deleted_twins(storage, "/d/log.txt", crowd)
            # A write commits, so the statistics take the twins in before the append is counted.
            assert (await storage.write(entries=[Entry(path=Path("/d/other.txt"), content="x")])).success is True
            await storage._host.settle_statistics()
            seen = _with_parameters(storage)
            grown = await storage.write(entries=[Entry(path=Path("/d/log.txt"), content="two\n")], append=True)
            assert [(o.status, o.version) for o in grown.rows] == [("updated", 2)]
            await storage._host.settle_statistics()
            database = storage._host.engine.url.database
            assert database is not None
            reads = [(sql, tuple(parameters)) for sql, parameters in seen if sql.startswith("SELECT")]
            steps = sum([await asyncio.to_thread(sqlite_steps, database, sql, params) for sql, params in reads])
            measured[crowd] = ([sql.split()[0] for sql, _parameters in seen], steps)
            await storage.close()
        assert measured[0] == measured[2_000]

    @pytest.mark.slow
    async def test_a_ten_thousand_file_batch_at_deleted_names_issues_what_a_fresh_batch_issues(self, tmp_path) -> None:
        files = [Entry(path=Path(f"/d/f{n:05}.txt"), content="x") for n in range(10_000)]
        counts: dict[bool, list[str]] = {}
        for deleted in (False, True):
            folder = tmp_path / str(deleted)
            folder.mkdir()
            storage = DatabaseStorage(url=_url(folder))
            assert (await storage.mkdir(path=Path("/d"))).success is True
            if deleted:
                assert (await storage.write(entries=files)).success is True
                gone = await storage.delete(paths=[entry.path for entry in files])
                assert gone.success is True
            await storage._host.settle_statistics()
            seen = _with_parameters(storage)
            made = await storage.write(entries=files)
            assert {o.status for o in made.rows} == {"created"} and len(made.rows) == 10_000
            counts[deleted] = [sql.split()[0] for sql, _parameters in seen]
            await storage.close()
        assert counts[True] == counts[False]


async def _deleted_twins(storage: DatabaseStorage, path: str, count: int) -> None:
    """Insert *count* deleted rows at *path*, each a copy of the live row's address under a new id."""
    host = storage._host
    entry = host.tables.entry
    async with host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        live = (await session.execute(select(entry).where(entry.c.path == path))).mappings().one()
        stamp = {key: live[key] for key in ("parent_id", "path", "name", "kind", "version", "everyone_level")}
        when = live["created_at"]
        rows = [
            {**stamp, "entry_id": str(ULID()), "deleted_at": when, "name_generation": n + 1, "created_at": when}
            for n in range(count)
        ]
        for start in range(0, len(rows), 500):
            await session.execute(insert(entry), [{**row, "updated_at": when} for row in rows[start : start + 500]])


def _with_parameters(storage: DatabaseStorage) -> list[tuple[str, Any]]:
    """Each statement *storage* sends from now on, with its parameters, control and statistics aside."""
    seen: list[tuple[str, Any]] = []
    control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if not is_statistics_statement(statement) and not statement.startswith(control):
            seen.append((statement, parameters))

    return seen


async def test_edit_with_lone_surrogate_returns_invalid_in_every_form(tmp_path) -> None:
    """edit with a lone surrogate in new answers vfs.invalid (never raises UnicodeEncodeError) across all forms."""
    system = Authority.system()
    storage = DatabaseStorage(url=_url(tmp_path))
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=system)
    try:
        assert (await fs.write(path="/a.txt", content="hello world\n", authority=system)).success is True
        assert (await fs.write(path="/b.txt", content="hello hello\n", authority=system)).success is True
        assert (await fs.grant("/", "alice", "read_write", authority=system)).success is True

        for label, who in (("system", system), ("alice", Authority.of(Principal("alice")))):
            single = await fs.edit(path="/a.txt", old="hello", new="\ud800", authority=who)
            assert single.success is False
            assert [e.kind for e in single.errors] == [ErrorKind.invalid]

            all_rep = await fs.edit(path="/b.txt", old="hello", new="\ud800", replace_all=True, authority=who)
            assert all_rep.success is False
            assert [e.kind for e in all_rep.errors] == [ErrorKind.invalid]

            multi = await fs.edit(
                paths=["/a.txt", "/b.txt"], old="hello", new="\ud800", replace_all=True, authority=who
            )
            assert multi.success is False
            assert {e.kind for e in multi.errors} == {ErrorKind.invalid}

            keyed = await fs.edit(
                path="/a.txt", old="hello", new="\ud800", request_key=f"surrogate-{label}", authority=who
            )
            assert keyed.success is False
            assert [e.kind for e in keyed.errors] == [ErrorKind.invalid]

        assert (await fs.read("/a.txt", authority=system)).one().content == "hello world\n"
        assert (await fs.read("/b.txt", authority=system)).one().content == "hello hello\n"
    finally:
        await fs.close()


def _holding(path: str, body: str | bytes) -> Entry:
    """A file entry at *path* that holds *body*, as text or as bytes."""
    return Entry(path=Path(path), data=body) if isinstance(body, bytes) else Entry(path=Path(path), content=body)


def _statements_of(storage: DatabaseStorage) -> list[str]:
    """A list that fills with every statement *storage* sends from now on, the statistics pass's left out."""
    statements: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if not is_statistics_statement(statement):
            statements.append(statement)

    return statements


def _own(statements: list[str]) -> list[str]:
    """*statements* without the ones that open, close or configure a transaction."""
    control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
    return [statement for statement in statements if not statement.startswith(control)]
