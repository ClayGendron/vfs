"""The fs mirror and the authored-edge cascade — the write-path battery.

The mirror invariant: after every verb, the fs edge rows equal the
``parent_id`` pointers of every stored entry — every kind, trash
included — one row per non-root entry, ``provenance='system'``, payload
NULL. Authored edges die in exactly two ways: removed by triple, or an
endpoint is deleted — soft delete included. The battery drives the
public verbs and asserts both after each step; the rebuild tests seed
drift directly and prove the re-convergence repairs it loudly.
"""

from __future__ import annotations

import asyncio
import random
import sqlite3
from contextlib import closing
from dataclasses import replace
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import delete, event, insert, select
from sqlalchemy.dialects import postgresql
from ulid import ULID

from tests.support.commit_worlds import BOB, EVE, SYSTEM, attempts, authored_edges, clearing, drop_world, row_at
from tests.support.commit_worlds import replace as replace_row
from tests.support.database_helpers import _url, _waits_out_every_lock, begin_as_writer, purge
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Maintenance, Severity
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database.edges import (
    _endpoint_rows,
    _touch_rows,
    mkedge_rows,
)
from vfs.storage.backends.database.maintenance import claim_index_lease
from vfs.storage.backends.database.seams import installed
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


@pytest.fixture
async def storage(tmp_path) -> AsyncIterator[DatabaseStorage]:
    mount = DatabaseStorage(url=_url(tmp_path))
    yield mount
    await mount.close()


async def _mirror_sets(storage: DatabaseStorage) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """(stored fs pairs, recomputed truth) as ``(parent_id, entry_id)`` pairs.

    Also asserts the row shape: system provenance, NULL payload, and at
    most one fs in-edge per entry.
    """
    tables = storage._host.tables
    entry, edges = tables.entry, tables.edges
    async with storage._host.session_factory() as session:
        entries = (await session.execute(select(entry.c.entry_id, entry.c.parent_id))).all()
        fs_rows = (await session.execute(select(edges).where(edges.c.edge_type == "fs"))).mappings().all()
    truth = {(row.parent_id, row.entry_id) for row in entries if row.parent_id is not None}
    assert all(r["provenance"] == "system" and r["weight"] is None and r["distance"] is None for r in fs_rows)
    targets = [r["target_id"] for r in fs_rows]
    assert len(targets) == len(set(targets))
    return {(r["source_id"], r["target_id"]) for r in fs_rows}, truth


async def _assert_mirror(storage: DatabaseStorage) -> None:
    stored, truth = await _mirror_sets(storage)
    assert stored == truth


async def _seed_edge(storage: DatabaseStorage, source: str, target: str, *, edge_type: str = "ref") -> None:
    """Plant one authored edge at the row layer, bypassing ``mkedge``; a writer, so it waits on the lock as a verb."""
    tables = storage._host.tables
    entry = tables.entry
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        rows = (
            await session.execute(select(entry.c.path, entry.c.entry_id).where(entry.c.path.in_([source, target])))
        ).all()
        ids = {row.path: row.entry_id for row in rows}
        await session.execute(
            insert(tables.edges).values(
                source_id=ids[source], target_id=ids[target], edge_type=edge_type, provenance="user"
            )
        )
        await session.commit()


async def _entry_ids(storage: DatabaseStorage) -> dict[str, str]:
    """Every stored ``path → entry id`` — fetched before trash rewrites paths."""
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(entry.c.path, entry.c.entry_id))).all()
    return {row.path: row.entry_id for row in rows}


async def _weights(storage: DatabaseStorage) -> dict[tuple[str, str, str], float | None]:
    """Every non-fs edge's stored weight, by triple."""
    edges = storage._host.tables.edges
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(edges).where(edges.c.edge_type != "fs"))).mappings().all()
    return {(r["source_id"], r["target_id"], r["edge_type"]): r["weight"] for r in rows}


async def _authored(storage: DatabaseStorage) -> set[tuple[str, str, str]]:
    """Every non-fs edge as ``(source_id, target_id, edge_type)``."""
    edges = storage._host.tables.edges
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(edges).where(edges.c.edge_type != "fs"))).mappings().all()
    return {(r["source_id"], r["target_id"], r["edge_type"]) for r in rows}


# ---------------------------------------------------------------------------
# The mirror battery — every verb, fs rows == parent_id
# ---------------------------------------------------------------------------


class TestWriteFamilyMirror:
    async def test_batch_writes_mint_one_row_per_entry(self, storage: DatabaseStorage) -> None:
        entries = [
            Entry(path=Path("/top.txt"), content="root level"),
            Entry(path=Path("/src/app/main.py"), content="deep"),
            Entry(path=Path("/src/app/util/helpers.py"), content="deeper"),
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        stored, truth = await _mirror_sets(storage)
        assert stored == truth
        # Six entries (three files, three minted dirs), six fs rows.
        assert len(stored) == 6

    async def test_overwrite_is_a_mirror_no_op(self, storage: DatabaseStorage) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="v1")], parents=True)).success
        before, _ = await _mirror_sets(storage)
        assert (await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="v2")])).success
        after, truth = await _mirror_sets(storage)
        assert after == before == truth

    async def test_mkdir_parents_mirror(self, storage: DatabaseStorage) -> None:
        assert (await storage.mkdir(path=Path("/a/b/c"), parents=True)).success is True
        await _assert_mirror(storage)

    async def test_edit_touches_no_edges(self, storage: DatabaseStorage) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="one two")], parents=True)).success
        assert (await storage.edit(edits=[EditOperation(old="one", new="three")], path=Path("/d/f.txt"))).success
        await _assert_mirror(storage)


class TestTopologyMirror:
    async def _tree(self, storage: DatabaseStorage) -> None:
        entries = [
            Entry(path=Path("/a/x/a/f.txt"), content="recurring name"),
            Entry(path=Path("/a/x/g.txt"), content="plain"),
            Entry(path=Path("/a/y/h.txt"), content="sibling"),
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True

    async def test_move_repoints_the_root_only(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        edges = storage._host.tables.edges
        async with storage._host.session_factory() as session:
            before = {r["id"]: r for r in (await session.execute(select(edges))).mappings()}
        assert (await storage.move(operations=[ResolvedPair(src=Path("/a/x"), dest=Path("/moved"))])).success is True
        await _assert_mirror(storage)
        async with storage._host.session_factory() as session:
            after = {r["id"]: r for r in (await session.execute(select(edges))).mappings()}
        # The same rows survive — one changed source, no mint, no delete.
        assert set(after) == set(before)
        changed = [i for i in after if dict(after[i]) != dict(before[i])]
        assert len(changed) == 1

    async def test_a_batch_move_mirrors_every_pair(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        pairs = [
            ResolvedPair(src=Path("/a/x"), dest=Path("/m1")),
            ResolvedPair(src=Path("/a/y"), dest=Path("/m2")),
        ]
        assert (await storage.move(operations=pairs)).success is True
        await _assert_mirror(storage)

    async def test_copy_mints_rows_for_the_fresh_tree(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/a"), dest=Path("/copy"))])).success is True
        await _assert_mirror(storage)

    async def test_copy_never_copies_authored_edges(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        await _seed_edge(storage, "/a/x/g.txt", "/a/y/h.txt")
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/a"), dest=Path("/copy"))])).success is True
        await _assert_mirror(storage)
        assert len(await _authored(storage)) == 1

    async def test_delete_keeps_the_mirror_where_it_sits(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        assert (await storage.delete(path=Path("/a"))).success is True
        # Nothing moved: every row keeps its parent and its fs row.
        await _assert_mirror(storage)

    async def test_restore_returns_the_mirror_home(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        assert (await storage.delete(path=Path("/a/x"))).success is True
        assert (await storage.restore(path=Path("/a/x"))).success is True
        await _assert_mirror(storage)

    async def test_destroy_drops_the_deleted_sets_rows(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        await _seed_edge(storage, "/a/x/g.txt", "/a/y/h.txt")
        assert (await purge(storage, "/a")).success is True
        await _assert_mirror(storage)
        assert await _authored(storage) == set()

    async def test_a_retention_pass_keeps_the_mirror(self, storage: DatabaseStorage) -> None:
        await self._tree(storage)
        assert (await storage.delete(path=Path("/a/y"))).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash"))).success is True
        await _assert_mirror(storage)


# ---------------------------------------------------------------------------
# Authored-edge lifetime — removed by triple or the purge, never by a delete
# ---------------------------------------------------------------------------


class TestAuthoredEdgeLifetime:
    async def _corpus(self, storage: DatabaseStorage) -> None:
        entries = [
            Entry(path=Path("/proj/inner/a.md"), content="a"),
            Entry(path=Path("/proj/inner/b.md"), content="b"),
            Entry(path=Path("/proj/c.md"), content="c"),
            Entry(path=Path("/other/d.md"), content="d"),
            Entry(path=Path("/other/e.md"), content="e"),
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True

    async def test_a_delete_cascades_nothing_in_either_direction(self, storage: DatabaseStorage) -> None:
        await self._corpus(storage)
        await _seed_edge(storage, "/proj/inner/a.md", "/proj/inner/b.md")  # internal
        await _seed_edge(storage, "/other/d.md", "/proj/inner/a.md")  # inbound
        await _seed_edge(storage, "/proj/inner/b.md", "/other/d.md")  # outbound
        await _seed_edge(storage, "/other/d.md", "/other/e.md")  # unrelated
        before = await _authored(storage)
        assert (await storage.delete(path=Path("/proj/inner"))).success is True
        await _assert_mirror(storage)
        assert await _authored(storage) == before  # every edge waits with its endpoint

    async def test_a_file_delete_keeps_its_own_edges_and_a_restore_finds_them(self, storage: DatabaseStorage) -> None:
        await self._corpus(storage)
        await _seed_edge(storage, "/proj/c.md", "/other/d.md")
        assert (await storage.delete(path=Path("/proj/c.md"))).success is True
        await _assert_mirror(storage)
        assert len(await _authored(storage)) == 1
        edge = Edge(source=Path("/proj/c.md"), target=Path("/other/d.md"), edge_type="ref")
        hidden = await storage.rmedge(edges=[edge])
        assert hidden.rows == () and hidden.errors[0].kind == ErrorKind.not_found
        assert (await storage.restore(path=Path("/proj/c.md"))).success is True
        assert [o.status for o in (await storage.rmedge(edges=[edge])).rows] == ["deleted"]
        assert await _authored(storage) == set()

    async def test_a_move_is_not_a_delete(self, storage: DatabaseStorage) -> None:
        await self._corpus(storage)
        await _seed_edge(storage, "/proj/inner/a.md", "/other/d.md")
        assert (await storage.move(operations=[ResolvedPair(src=Path("/proj"), dest=Path("/renamed"))])).success
        await _assert_mirror(storage)
        assert len(await _authored(storage)) == 1


class TestMkedgeArbitration:
    """A racing duplicate create redrives and lands as the touch it raced."""

    async def test_a_racing_duplicate_create_lands_as_a_touch(self, storage: DatabaseStorage) -> None:
        entries = [Entry(path=Path("/a.md"), content="a"), Entry(path=Path("/b.md"), content="b")]
        assert (await storage.write(entries=entries, parents=True)).success is True
        tables = storage._host.tables
        edge = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref", weight=1.0)
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            entry = tables.entry
            rows = (
                await session.execute(
                    select(entry.c.path, entry.c.entry_id).where(entry.c.path.in_(["/a.md", "/b.md"]))
                )
            ).all()
            ids = {row.path: row.entry_id for row in rows}

            async def rival() -> None:
                await session.execute(
                    insert(tables.edges).values(
                        source_id=ids["/a.md"],
                        target_id=ids["/b.md"],
                        edge_type="ref",
                        provenance="user",
                        weight=9.0,
                    )
                )

            with installed("mkedge:before-insert", rival):
                result = await mkedge_rows(
                    session,
                    tables,
                    storage._host.profile,
                    storage._host.parameter_budget,
                    storage._host.membership_budget,
                    edges=[edge],
                    provenance="system",
                    authority=None,
                )
            await session.commit()
        assert result.success is True
        assert result.rows[0].status == "updated"
        assert await _authored(storage) == {(ids["/a.md"], ids["/b.md"], "ref")}
        assert await _weights(storage) == {(ids["/a.md"], ids["/b.md"], "ref"): 1.0}
        await _assert_mirror(storage)


# ---------------------------------------------------------------------------
# Hub-bounded statements — the probe names the batch's own triples; touches
# and deletes key on the row id
# ---------------------------------------------------------------------------


async def _fan_out(storage: DatabaseStorage, fan: int) -> list[Edge]:
    """A hub with *fan* out-edges, authored through the verb."""
    entries = [Entry(path=Path("/hub.py"), content="h")]
    entries += [Entry(path=Path(f"/s{i:03}.py"), content=str(i)) for i in range(fan)]
    assert (await storage.write(entries=entries)).success is True
    edges = [Edge(source=Path("/hub.py"), target=Path(f"/s{i:03}.py"), edge_type="imports") for i in range(fan)]
    assert (await storage.mkedge(edges=edges)).success is True
    return edges


class TestHubBoundedStatements:
    """A small batch against a high-degree hub reads and writes only its own rows."""

    async def test_the_probe_touch_and_delete_name_only_the_batch(self, storage: DatabaseStorage) -> None:
        await _fan_out(storage, 40)
        ids = await _entry_ids(storage)
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        one = Edge(source=Path("/hub.py"), target=Path("/s007.py"), edge_type="imports", weight=2.0)
        touched = await storage.mkedge(edges=[one])
        assert touched.success is True and touched.rows[0].status == "updated"
        (probe,) = [s for s in statements if s.startswith("SELECT") and "_edges" in s]
        assert all(term in probe for term in ("source_id IN", "target_id IN", "edge_type IN"))
        (touch,) = [s for s in statements if s.startswith("UPDATE")]
        assert touch.endswith("_edges.id = ?") and "source_id" not in touch.split("WHERE")[1]
        assert (await _weights(storage))[(ids["/hub.py"], ids["/s007.py"], "imports")] == 2.0
        statements.clear()
        removed = await storage.rmedge(edges=[one])
        assert removed.success is True and removed.rows[0].status == "deleted"
        (deletion,) = [s for s in statements if s.startswith("DELETE")]
        assert "_edges.id IN" in deletion and "source_id" not in deletion
        assert len(await _authored(storage)) == 39

    async def test_the_probe_shares_the_bind_budget_among_its_three_lists(self, storage: DatabaseStorage) -> None:
        edges = await _fan_out(storage, 5)
        tables = storage._host.tables
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            result = await mkedge_rows(
                session, tables, storage._host.profile, 64, 6, edges=edges, provenance="user", authority=None
            )
            await session.commit()
        assert result.success is True and {o.status for o in result.rows} == {"updated"}
        probes = [s for s in statements if s.startswith("SELECT") and "_edges" in s]
        # A budget of 6 binds is 2 triples a probe: 5 edges take 3 statements.
        assert len(probes) == 3

    async def test_a_values_join_profile_touches_by_one_statement_per_chunk(self, storage: DatabaseStorage) -> None:
        table = storage._host.tables.edges
        statements = []

        async def execute(stmt, params=None):
            statements.append(stmt)

        spy = SimpleNamespace(get_bind=lambda: storage._host.engine.sync_engine, execute=execute)
        touches: list[tuple[int, dict[str, object]]] = [
            (i, {"weight": None, "distance": None, "provenance": "user"}) for i in range(5)
        ]
        profile = replace(storage._host.profile, values_join=True)
        await _touch_rows(cast("Any", spy), table, profile, 64, 2, touches)
        assert len(statements) == 3
        sql = str(statements[0].compile(dialect=postgresql.asyncpg.dialect()))
        assert sql.startswith("UPDATE") and "FROM (VALUES" in sql and sql.endswith("_edges.id = incoming.v_id")
        # Bare NULL payloads would type as text; every assignment casts.
        assert "SET weight=CAST(incoming.v_weight AS FLOAT)" in sql


class TestEndpointLocks:
    """A rival delete serializes behind mkedge's endpoint resolve."""

    async def test_a_rival_delete_converges_after_the_window(self, storage: DatabaseStorage, tmp_path) -> None:
        # The rival begins its writer transaction mid-window, while mkedge holds the file's write lock,
        # so it cannot commit inside it; after mkedge commits, the fresh edge waits with the deleted endpoint.
        entries = [Entry(path=Path("/src.py"), content="x"), Entry(path=Path("/dst.py"), content="x")]
        assert (await storage.write(entries=entries)).success is True
        rival = DatabaseStorage(url=_url(tmp_path))
        _waits_out_every_lock(rival)
        assert (await rival.first_touch()).success is True
        pending: dict[str, asyncio.Task] = {}
        reached = asyncio.Event()

        # A writer's options are set on its connection just before its BEGIN IMMEDIATE waits on the lock.
        @event.listens_for(rival._host.engine.sync_engine, "set_connection_execution_options")
        def writer_reached(conn: Any, options: dict[str, Any]) -> None:
            if options.get("vfs_writer"):
                reached.set()

        async def handler() -> None:
            pending["delete"] = asyncio.ensure_future(rival.delete(path=Path("/dst.py")))
            await reached.wait()
            probe = closing(sqlite3.connect(tmp_path / "vfs.sqlite", timeout=0, isolation_level=None))
            with probe as connection, pytest.raises(sqlite3.OperationalError, match="locked"):
                connection.execute("BEGIN IMMEDIATE")
            assert not pending["delete"].done(), "the rival delete committed inside mkedge's window"

        edge = Edge(source=Path("/src.py"), target=Path("/dst.py"), edge_type="imports")
        try:
            with installed("mkedge:before-insert", handler):
                created = await storage.mkedge(edges=[edge])
            assert created.success is True
            assert created.rows[0].status == "created"
            deleted = await pending["delete"]
            assert deleted.success is True
        finally:
            await rival.close()
        assert len(await _authored(storage)) == 1
        await _assert_mirror(storage)


class TestRandomizedMirror:
    async def test_a_seeded_verb_sequence_never_breaks_the_mirror(self, storage: DatabaseStorage) -> None:
        rng = random.Random(11)
        names = ["alpha", "beta", "gamma", "delta"]
        step = 0
        for _ in range(30):
            verb = rng.choice(["write", "mkdir", "move", "copy", "delete", "restore"])
            source = "/" + "/".join(rng.sample(names, rng.randint(1, 3)))
            dest = "/" + "/".join(rng.sample(names, rng.randint(1, 3)))
            if verb == "write":
                step += 1
                entry = Entry(path=Path(f"{source}/f{step}.txt"), content=f"body {step}")
                await storage.write(entries=[entry], parents=True)
            elif verb == "mkdir":
                await storage.mkdir(path=Path(source), parents=True, exist_ok=True)
            elif verb == "move" and source != dest:
                await storage.move(operations=[ResolvedPair(src=Path(source), dest=Path(dest))])
            elif verb == "copy" and source != dest:
                await storage.copy(operations=[ResolvedPair(src=Path(source), dest=Path(dest))])
            elif verb == "delete":
                targets = [Path(source)]
                if rng.random() < 0.4 and dest != source:
                    targets.append(Path(dest))
                await storage.delete(paths=targets)
            elif verb == "restore":
                await storage.restore(path=Path(source))
            await _assert_mirror(storage)


# ---------------------------------------------------------------------------
# Rebuild re-convergence — drift repaired loudly, guards honored
# ---------------------------------------------------------------------------


class TestEdgeRebuild:
    async def test_a_clean_store_rebuilds_without_warnings(self, storage: DatabaseStorage) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/a/b/f.txt"), content="x")], parents=True)).success
        result = await storage.rebuild()
        assert result.success is True
        assert result.errors == []
        await _assert_mirror(storage)

    async def test_seeded_drift_is_repaired_and_reported(self, storage: DatabaseStorage) -> None:
        assert (await storage.write(entries=[Entry(path=Path("/a/b/f.txt"), content="x")], parents=True)).success
        tables = storage._host.tables
        entry, edges = tables.entry, tables.edges
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            victim = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/a/b/f.txt"))).scalar_one()
            root = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/"))).scalar_one()
            top = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/a"))).scalar_one()
            # Four drift shapes: a missing fs row, a mispointed fs row, an
            # fs row targeting the root, and a dangling authored edge.
            await session.execute(delete(edges).where(edges.c.target_id == victim, edges.c.edge_type == "fs"))
            await session.execute(delete(edges).where(edges.c.target_id == top, edges.c.edge_type == "fs"))
            await session.execute(
                insert(edges).values(source_id=victim, target_id=top, edge_type="fs", provenance="system")
            )
            await session.execute(
                insert(edges).values(source_id=top, target_id=root, edge_type="fs", provenance="system")
            )
            await session.execute(
                insert(edges).values(source_id=victim, target_id=str(ULID()), edge_type="ref", provenance="user")
            )
            await session.commit()
        result = await storage.rebuild()
        assert result.success is True
        warnings = [error for error in result.errors if error.severity == Severity.warning]
        messages = " | ".join(w.message for w in warnings)
        assert "rebuild repaired the fs mirror" in messages
        assert "rebuild reclaimed" in messages and "no entry row" in messages
        await _assert_mirror(storage)
        # The dangling authored edge is gone with the drift.
        assert await _authored(storage) == set()

    async def test_a_lease_lost_before_edge_repair_stops_the_run(self, storage: DatabaseStorage) -> None:
        # Segments are clean, edge drift is found, and the lease dies at
        # the gram phases' last boundary: the run stops honestly.
        assert (await storage.write(entries=[Entry(path=Path("/a/f.txt"), content="x")], parents=True)).success
        tables = storage._host.tables
        entry, edges = tables.entry, tables.edges
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            victim = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/a/f.txt"))).scalar_one()
            await session.execute(delete(edges).where(edges.c.target_id == victim, edges.c.edge_type == "fs"))
            await session.commit()
        lost = asyncio.Event()

        async def flag() -> None:
            lost.set()

        claimed = await storage._execute_maintenance(
            "rebuild", lambda s: claim_index_lease(s, tables, "MINE"), Maintenance
        )
        assert claimed.success is True
        with installed("rebuild:before-reclaim", flag):
            result = await maintenance_module._rebuild_phases(storage._maintenance(), tables, lost, "MINE")
        assert result.success is False
        assert "expired mid-run" in result.errors[0].message


# ---------------------------------------------------------------------------
# Rights at the endpoints an edge verb resolves
# ---------------------------------------------------------------------------


class TestEndpointsAreJudged:
    """The endpoint rows an edge verb resolves after its gate are judged on what the resolve returned."""

    @pytest.mark.parametrize("verb", ["mkedge", "rmedge"])
    async def test_an_endpoint_replaced_before_the_resolve_is_judged(self, monkeypatch, verb: str) -> None:
        """A source replaced by another owner's row after the gate redrives; no edge is written from it.

        Guards the ``admit`` calls in ``mkedge_rows`` and ``rmedge_rows``:
        deleted, mkedge writes its edge from alice's row in one attempt.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        edge = Edge(source=Path("/drop/b.txt"), target=Path("/drop/e/f.txt"), edge_type="ref")
        if verb == "rmedge":
            assert (await storage.mkedge(edges=[edge], authority=SYSTEM)).success is True
        bobs = await row_at(storage, "/drop/b.txt")
        target = await row_at(storage, "/drop/e/f.txt")
        assert bobs is not None and target is not None
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        seam_name = f"{verb}:before-resolve"
        act = clearing(seam_name, lambda: replace_row(sessions[-1], tables, "/drop/b.txt", "alice", "add"))
        with installed(seam_name, act):
            if verb == "mkedge":
                result = await storage.mkedge(edges=[edge], authority=BOB)
            else:
                result = await storage.rmedge(edges=[edge], authority=BOB)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        expected = [(bobs["entry_id"], target["entry_id"])] if verb == "mkedge" else []
        assert await authored_edges(storage) == expected

    @pytest.mark.parametrize("trashed", [False, True], ids=["live-road", "trash-road"])
    async def test_an_mkedge_to_a_directory_on_the_callers_road_runs_once(self, monkeypatch, trashed: bool) -> None:
        """A target the gate passes as a directory on eve's road passes the endpoint judgment too, in one attempt.

        Guards the trash road in ``admit_passed``: read the live road alone,
        a directory on the road only through the trash view redrives forever.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        written = await storage.write(entries=[Entry(path=Path("/drop/h/pub/f.txt"), content="p")], parents=True)
        assert written.success is True
        assert (await storage.set_posture(path=Path("/drop/h"), posture="none", authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/drop/h/pub"), posture="list", authority=SYSTEM)).success is True
        if trashed:
            assert (await storage.delete(path=Path("/drop/h/pub"), authority=SYSTEM)).success is True
        sessions = attempts(monkeypatch, storage)
        edge = Edge(source=Path("/drop/e/f.txt"), target=Path("/drop/h"), edge_type="in")
        result = await storage.mkedge(edges=[edge], authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 1

    async def test_a_target_replaced_by_a_row_the_caller_may_not_name_redrives(self, monkeypatch) -> None:
        """A target replaced after the gate by a row bob may not even list is judged, never linked to.

        Guards the passing judgment of mkedge's targets: dropped, the edge
        lands on a row bob cannot name, in one attempt.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        target = await row_at(storage, "/drop/e/f.txt")
        bobs = await row_at(storage, "/drop/b.txt")
        assert target is not None and bobs is not None
        sessions = attempts(monkeypatch, storage)
        tables = storage._host.tables
        name = "mkedge:before-resolve"
        act = clearing(name, lambda: replace_row(sessions[-1], tables, "/drop/e/f.txt", "alice", "none"))
        edge = Edge(source=Path("/drop/b.txt"), target=Path("/drop/e/f.txt"), edge_type="ref")
        with installed(name, act):
            result = await storage.mkedge(edges=[edge], authority=BOB)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        assert await authored_edges(storage) == [(bobs["entry_id"], target["entry_id"])]


async def test_an_edge_made_at_a_path_with_deleted_rows_reads_one_row(tmp_path) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])).success is True
    host = storage._host
    entry = host.tables.entry
    async with host.session_factory() as session:
        await begin_as_writer(session)
        live = (await session.execute(select(entry).where(entry.c.path == "/a.txt"))).mappings().one()
        stamp = {key: live[key] for key in ("parent_id", "path", "name", "kind", "version", "everyone_level")}
        deleted_at = live["created_at"]
        gone = [
            {**stamp, "entry_id": str(ULID()), "deleted_at": deleted_at, "name_generation": n + 1} for n in range(2_000)
        ]
        await session.execute(
            insert(entry), [{**row, "created_at": deleted_at, "updated_at": deleted_at} for row in gone]
        )
        await session.commit()
    returned: list[int] = []
    async with host.session_factory() as session:
        real = session.execute

        async def counted(statement: Any, *args: Any, **kwargs: Any) -> Any:
            result = await real(statement, *args, **kwargs)
            rows = result.mappings().all()
            returned.append(len(rows))
            return SimpleNamespace(mappings=lambda: rows)

        session.execute = counted  # ty: ignore[invalid-assignment]
        edge = Edge(source=Path("/a.txt"), target=Path("/a.txt"), edge_type="ref")
        found = await _endpoint_rows(session, host.tables, host.profile, host.membership_budget, [edge])
    assert (list(found), returned) == (["/a.txt"], [1])
    await storage.close()


async def test_finite_edge_values_round_trip_across_sqlite_and_json(storage: DatabaseStorage) -> None:
    """Finite weight/distance values round-trip identically across mkedge, SQLite traverse, and JSON."""
    assert (
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a"), Entry(path=Path("/b.txt"), content="b")])
    ).success
    cases = [
        ("zero", 0.0, -0.0),
        ("normal", 0.5, -2.5),
        ("extremes", 1.7976931348623157e308, 5e-324),
        ("none", None, None),
    ]
    edges = [
        Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type=name, weight=weight, distance=dist)
        for name, weight, dist in cases
    ]
    created = await storage.mkedge(edges=edges)
    assert created.success is True
    by_type_answer = {row.type: (row.weight, row.distance) for row in created.rows}

    walked = await storage.traverse(method="outbound", path=Path("/a.txt"), depth=1)
    assert walked.success is True
    by_type_stored = {row.type: (row.weight, row.distance) for row in walked.edges if row.type != "fs"}

    restored = type(created).model_validate_json(created.model_dump_json())
    by_type_json = {row.type: (row.weight, row.distance) for row in restored.rows}

    for name, weight, dist in cases:
        expected = (weight, dist)
        assert by_type_answer[name] == expected
        assert by_type_stored[name] == expected
        assert by_type_json[name] == expected
