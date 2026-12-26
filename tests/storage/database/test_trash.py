"""The trash arm of DatabaseStorage — a tombstone on the row.

Delete marks the row and its live descendants deleted where they sit;
restore clears a root's set; a write at a tombstoned file's path makes
a new file beside it; an overwrite keeps the replaced body as a
version; destroy expires roots by their time, or removes the newest
deleted root at a trash path. The trash is a view:
``/.vfs/trash`` shows the newest tombstoned row at each path, at its
trash path, and nothing is written there.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import AsyncExitStack
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from math import ceil
from typing import TYPE_CHECKING, Any, NamedTuple, cast

import pytest
from sqlalchemy import delete, event, func, insert, select, text, true, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from tests.storage.database.test_session_changes import plan_as_sent, planted_sets
from tests.support.commit_worlds import ALICE, EVE, attempts, clearing, drop_world, land, paths_under, row_at
from tests.support.database_helpers import _fresh_url, _ReturningSession, _url, begin_as_writer, writer_engine
from tests.support.floor_dialect import FLOOR_NAME
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement, recorded
from tests.support.tokens import lawful_claims, sign, verifier
from tests.support.vids import vid_in, vids_in
from vfs import AsyncVirtualFileSystem, Decision, PostgresStorage, SQLiteStorage, Step, VirtualFileSystem, policy
from vfs.authority import ATTEST_MEMBERS_SCOPE, Authority, Principal, authority_from_attestation, authority_from_token
from vfs.models import Change, Edge, Entry
from vfs.models.rows import SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.paths import MAX_PATH_LENGTH, TRASH_ROOT, Path
from vfs.pattern_matching import compile_gates
from vfs.results import ErrorKind, ResultError, RetentionReport, Rows, Severity, classified
from vfs.results.kinds import DELETED_AT_KEY, TRASHED_KEY
from vfs.storage import DestroyCall, ResolvedPair, RestoreCall
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import authorized as authorized_module
from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import maintenance as maintenance_module
from vfs.storage.backends.database import retention as retention_module
from vfs.storage.backends.database import trash as trash_module
from vfs.storage.backends.database import trash_history as trash_history_module
from vfs.storage.backends.database import versions as versions_module
from vfs.storage.backends.database.commits import CommitInDoubt
from vfs.storage.backends.database.descent import subtree_filter
from vfs.storage.backends.database.dialects import (
    POSTGRESQL,
    StaleSnapshot,
    arm_budget,
    membership_budget,
    op_execution_options,
    rows_per_statement,
    topology_execution_options,
)
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.judgements import judge_restore
from vfs.storage.backends.database.scope import passes_gates
from vfs.storage.backends.database.seams import clear, installed
from vfs.storage.backends.database.segments import path_segments
from vfs.storage.backends.database.serialized import Claim, claim_rows
from vfs.storage.backends.database.signals import collect_graph
from vfs.storage.backends.database.slices import SQL_INT_MAX
from vfs.storage.backends.database.staging import WritePlan
from vfs.storage.backends.database.trash import _purge
from vfs.storage.backends.database.writes import _apply, _fetch_committed, _guarded_stmt
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.grants import GrantLevel

ANN = Authority.of(Principal("ann"))

# Statements the spy ignores: transaction control, never work.
_CONTROL = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK", "ANALYZE")


class Row(NamedTuple):
    """One stored entry row's identity, tombstone, root and version."""

    id: str
    deleted_at: datetime | None
    root: str | None
    version: int


async def _rows(storage: DatabaseStorage) -> dict[str, Row]:
    """Every stored entry row by path."""
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        stmt = select(entry.c.path, entry.c.entry_id, entry.c.deleted_at, entry.c.trash_root_id, entry.c.version)
        rows = await session.execute(stmt)
        return {row.path: Row(row.entry_id, row.deleted_at, row.trash_root_id, row.version) for row in rows}


def _trashed(path: str) -> str:
    """The trash path a deleted row at *path* reports."""
    return "/.vfs/trash" + path


async def _sides(storage: DatabaseStorage, path: str) -> tuple[int, int]:
    """The live and the deleted rows stored at *path*."""
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        flags = list(
            (await session.execute(select(entry.c.deleted_at.is_(None)).where(entry.c.path == path))).scalars()
        )
    return sum(flags), len(flags) - sum(flags)


async def _count(storage: DatabaseStorage, table_name: str) -> int:
    table = getattr(storage._host.tables, table_name)
    async with storage._host.session_factory() as session:
        return (await session.execute(select(func.count()).select_from(table))).scalar_one()


def _hinted(result, kind: ErrorKind = ErrorKind.not_found) -> dict[str, object]:
    """The one error of a refused *result*, asserted to carry the trashed hint; its data."""
    assert result.success is False, result
    [error] = result.errors
    assert error.kind == kind
    data = error.data or {}
    assert data.get(TRASHED_KEY) is True and isinstance(data.get(DELETED_AT_KEY), str), data
    return data


async def _tree(storage: DatabaseStorage) -> None:
    await storage.mkdir(path=Path("/d/sub"), parents=True)
    files = [
        Entry(path=Path("/d/a.txt"), content="alpha needle"),
        Entry(path=Path("/d/sub/b.txt"), content="beta needle"),
        Entry(path=Path("/keep.txt"), content="kept"),
    ]
    assert (await storage.write(entries=files)).success is True


# ---------------------------------------------------------------------------
# Delete — the tombstone
# ---------------------------------------------------------------------------


class TestTombstone:
    """Delete marks the row where it sits; nothing moves, and the row reads as absent."""

    async def test_delete_marks_the_row_and_its_live_descendants_where_they_sit(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        postings = await _count(storage, "segments")
        result = await storage.delete(path=Path("/d"))
        assert result.success is True
        [observed] = result.rows
        assert observed.status == "deleted" and observed.deleted_at is not None and "deleted_at" in observed.populated
        rows = await _rows(storage)
        root = rows["/d"].id
        for path in ("/d", "/d/a.txt", "/d/sub", "/d/sub/b.txt"):
            assert rows[path].deleted_at is not None and rows[path].root == root, path
        assert rows["/keep.txt"].deleted_at is None and rows["/keep.txt"].root is None
        # Nothing moved: the same paths are stored, and the postings never changed.
        assert set(rows) == {"/", "/d", "/d/a.txt", "/d/sub", "/d/sub/b.txt", "/keep.txt"}
        assert await _count(storage, "segments") == postings
        await storage.close()

    async def test_a_descendant_deleted_earlier_keeps_its_own_root_and_time(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        first = await _rows(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        rows = await _rows(storage)
        assert rows["/d/a.txt"] == first["/d/a.txt"]
        assert rows["/d/sub/b.txt"].root == rows["/d"].id != rows["/d/a.txt"].root
        # Restore of the root clears its set alone; the earlier delete restores on its own.
        assert (await storage.restore(path=Path("/d"))).success is True
        rows = await _rows(storage)
        assert rows["/d"].deleted_at is None and rows["/d/sub/b.txt"].deleted_at is None
        assert rows["/d/a.txt"].deleted_at is not None
        assert (await storage.restore(path=Path("/d/a.txt"))).success is True
        assert (await storage.read(path=Path("/d/a.txt"))).rows[0].content == "alpha needle"
        await storage.close()

    async def test_a_tombstoned_row_reads_as_absent_with_the_trashed_hint(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        target = Path("/d/a.txt")
        _hinted(await storage.read(path=target))
        _hinted(await storage.stat(path=target))
        _hinted(await storage.edit(path=target, edits=[EditOperation(old="alpha", new="omega")]))
        _hinted(await storage.move(operations=[ResolvedPair(src=target, dest=Path("/moved.txt"))]))
        _hinted(await storage.copy(operations=[ResolvedPair(src=target, dest=Path("/copied.txt"))]))
        edge = Edge(source=Path("/keep.txt"), target=target, edge_type="ref")
        _hinted(await storage.mkedge(edges=[edge]))
        _hinted(await storage.delete(path=target))
        # Every enumeration and search reads around it.
        assert [str(o.path) for o in (await storage.ls(path=Path("/d"))).rows] == ["/d/sub"]
        assert "/d/a.txt" not in {str(o.path) for o in (await storage.tree(path=Path("/"))).rows}
        assert [str(o.path) for o in (await storage.glob(patterns=("/d/*.txt",))).rows] == []
        found = await storage.grep(pattern="needle")
        assert [str(o.path) for o in found.rows] == ["/d/sub/b.txt"]
        found = await storage.search(query="needle")
        assert [str(o.path) for o in found.rows] == ["/d/sub/b.txt"]
        # A path the caller sends with the batch form answers the same way.
        batch = await storage.read(paths=[target, Path("/keep.txt")])
        assert [str(o.path) for o in batch.rows] == ["/keep.txt"]
        assert _hinted(batch)[TRASHED_KEY] is True
        # The name is free: a directory is made there, beside the deleted file.
        assert [o.status for o in (await storage.mkdir(path=target)).rows] == ["created"]
        await storage.close()

    async def test_a_deleted_ancestor_is_not_found_unless_parents_makes_it_again(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        refused = await storage.write(entries=[Entry(path=Path("/d/new.md"), content="x")])
        assert _hinted(refused) and refused.errors[0].path == "/d"
        assert (refused.errors[0].data or {}).get("vfs.target") == "/d/new.md"
        refused = await storage.mkdir(path=Path("/d/x"))
        assert _hinted(refused) and refused.errors[0].path == "/d"
        moved = await storage.move(operations=[ResolvedPair(src=Path("/keep.txt"), dest=Path("/d/k.txt"))])
        assert _hinted(moved) and moved.errors[0].path == "/d"
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/keep.txt"), dest=Path("/d/sub/k.txt"))])
        assert _hinted(copied) and copied.errors[0].path == "/d"
        rows = await _rows(storage)
        assert "/d/new.md" not in rows and "/d/x" not in rows and rows["/d"].deleted_at is not None
        # With parents the missing directory is made again, a new row beside the deleted one.
        made = await storage.write(entries=[Entry(path=Path("/d/new.md"), content="x")], parents=True)
        assert [(str(o.path), o.status) for o in made.rows] == [("/d/new.md", "created")]
        assert await _sides(storage, "/d") == (1, 1)
        await storage.close()

    async def test_a_directory_and_a_file_are_each_made_at_a_deleted_directorys_path(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        assert [o.status for o in (await storage.mkdir(path=Path("/d"))).rows] == ["created"]
        assert (await storage.delete(path=Path("/d"))).success is True
        file_here = await storage.write(entries=[Entry(path=Path("/d"), content="a file now")])
        assert [(o.status, o.kind) for o in file_here.rows] == [("created", "file")]
        assert await _sides(storage, "/d") == (1, 2)
        await storage.close()

    async def test_without_cascade_occupancy_is_judged_in_request_order(self, tmp_path) -> None:
        # A directory ahead of its last child is occupied; behind it, emptied by the batch.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")])
        reverse = [Path("/d"), Path("/d/f.txt")]
        refused = await storage.delete(paths=reverse, cascade=False)
        assert refused.success is False
        assert [(e.kind, e.path) for e in refused.errors] == [(ErrorKind.not_empty, "/d")]
        assert all(r.deleted_at is None for r in (await _rows(storage)).values())
        assert (await storage.delete(paths=list(reversed(reverse)), cascade=False)).success is True
        assert set(await _rows(storage)) == {"/", "/d", "/d/f.txt"}
        assert all(r.deleted_at is not None for p, r in (await _rows(storage)).items() if p != "/")
        await storage.close()

    async def test_a_delete_in_a_batch_covers_its_descendants_and_classifies_the_rest(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        targets = [Path("/d/sub/b.txt"), Path("/d"), Path("/d")]
        result = await storage.delete(paths=targets)
        assert result.success is True
        assert [str(o.path) for o in result.rows] == ["/d/sub/b.txt", "/d", "/d"]
        assert all(o.status == "deleted" and o.deleted_at is not None for o in result.rows)
        # A covered target already tombstoned is a miss with the hint, and the batch never commits.
        rows = await _rows(storage)
        assert rows["/d"].deleted_at is not None
        assert (await storage.restore(path=Path("/d"))).success is True
        again = await storage.delete(paths=[Path("/d/a.txt"), Path("/d")])
        assert _hinted(again) and again.errors[0].path == "/d/a.txt"
        assert (await _rows(storage))["/d"].deleted_at is None
        await storage.close()

    async def test_a_move_and_a_copy_each_leave_a_deleted_descendant_where_it_was_deleted(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/d"), dest=Path("/c"))])).success is True
        assert (await storage.move(operations=[ResolvedPair(src=Path("/d"), dest=Path("/m"))])).success is True
        rows = await _rows(storage)
        assert rows["/d/a.txt"].deleted_at is not None and "/m/a.txt" not in rows and "/c/a.txt" not in rows
        assert "/c/sub/b.txt" in rows and "/m/sub/b.txt" in rows
        assert (await storage.mkdir(path=Path("/d"))).success is True
        assert (await storage.restore(path=Path("/d/a.txt"))).success is True
        assert (await storage.read(path=Path("/d/a.txt"))).rows[0].content == "alpha needle"
        await storage.close()

    async def test_a_deleted_directory_keeps_encoded_and_a_deleted_file_loses_it(self, tmp_path) -> None:
        # Both delete statements, the root claim and the descendants'
        # stamp, demote the flag for content kinds alone.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.mkdir(path=Path("/d/sub"), parents=True)).success is True
        assert (await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="needle body")])).success is True
        assert (await storage.rebuild()).success is True
        entry = storage._host.tables.entry

        async def encoded() -> dict[str, bool]:
            async with storage._host.session_factory() as session:
                rows = await session.execute(select(entry.c.path, entry.c.encoded).where(entry.c.path.like("/d%")))
                return {row.path: row.encoded for row in rows}

        assert await encoded() == {"/d": True, "/d/sub": True, "/d/f.txt": True}
        assert (await storage.delete(path=Path("/d"))).success is True
        assert all(row.deleted_at is not None for path, row in (await _rows(storage)).items() if path != "/")
        assert await encoded() == {"/d": True, "/d/sub": True, "/d/f.txt": False}
        assert (await storage.restore(path=Path("/d"))).success is True
        assert await encoded() == {"/d": True, "/d/sub": True, "/d/f.txt": False}
        await storage.close()


# ---------------------------------------------------------------------------
# Restore — the root's set
# ---------------------------------------------------------------------------


class TestRestore:
    async def test_restore_clears_the_roots_set_and_bumps_the_parent(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        before = (await storage.stat(path=Path("/"))).rows[0].version
        result = await storage.restore(path=Path("/d"))
        assert result.success is True
        assert str(result.rows[0].path) == "/d" and result.rows[0].status == "created"
        rows = await _rows(storage)
        assert all(rows[p].deleted_at is None and rows[p].root is None for p in rows)
        assert (await storage.stat(path=Path("/"))).rows[0].version == (before or 0) + 1
        assert (await storage.read(path=Path("/d/sub/b.txt"))).rows[0].content == "beta needle"
        await storage.close()

    async def test_a_target_repeated_in_the_batch_is_exists_the_second_time(self, tmp_path) -> None:
        # The first restore brings the set back for the batch; the repeat finds the row live.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        twice = [Path("/d"), Path("/d")]
        result = await storage.restore(paths=twice)
        assert result.success is False
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.exists, "/d")]
        assert (await _rows(storage))["/d"].deleted_at is not None  # a failed batch never commits
        await storage.close()

    async def test_a_root_deleted_before_its_parent_restores_under_it_in_one_batch(self, tmp_path) -> None:
        # The child's parent comes back earlier in the batch, and the child lands under that row.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        both = [Path("/d"), Path("/d/a.txt")]
        result = await storage.restore(paths=both)
        assert result.success is True, result.errors
        assert (await _rows(storage))["/d/a.txt"].deleted_at is None
        listed = await storage.ls(path=Path("/d"))
        assert sorted(str(o.path) for o in listed.rows) == ["/d/a.txt", "/d/sub"]
        await storage.close()

    async def test_a_member_restores_selectively_when_parent_exists_or_parents_is_set(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        refused = await storage.restore(path=Path("/d/sub/b.txt"))
        data = _hinted(refused)
        assert refused.errors[0].path == "/d" and data.get("vfs.target") == "/d/sub/b.txt"
        assert data.get("vfs.trash_path") == "/.vfs/trash/d"
        assert (await _rows(storage))["/d/sub/b.txt"].deleted_at is not None
        restored = await storage.restore(path=Path("/d/sub/b.txt"), parents=True)
        assert restored.success is True and [str(r.path) for r in restored.rows] == ["/d/sub/b.txt"]
        assert (await storage.read(path=Path("/d/sub/b.txt"))).rows[0].content == "beta needle"
        assert (await storage.stat(path=Path("/d/a.txt"))).success is False
        await storage.close()

    async def test_a_root_under_a_tombstoned_parent_is_not_found_at_the_parent(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        refused = await storage.restore(path=Path("/d/a.txt"))
        data = _hinted(refused)
        assert refused.errors[0].path == "/d" and data.get("vfs.target") == "/d/a.txt"
        assert (await storage.restore(path=Path("/d"))).success is True
        assert (await storage.restore(path=Path("/d/a.txt"))).success is True
        await storage.close()

    async def test_a_live_row_at_the_path_is_exists_and_a_missing_one_classifies(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        live = await storage.restore(path=Path("/keep.txt"))
        assert live.success is False and live.errors[0].kind == ErrorKind.exists
        missing = await storage.restore(path=Path("/ghost/deep.txt"))
        assert missing.success is False
        assert missing.errors[0].kind == ErrorKind.not_found and missing.errors[0].path == "/ghost"
        await storage.close()

    async def test_restore_batch_error_fails_the_batch_whole(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        targets = [Path("/d/a.txt"), Path("/ghost.txt")]
        result = await storage.restore(paths=targets)
        assert result.success is False
        assert (await _rows(storage))["/d/a.txt"].deleted_at is not None
        await storage.close()


# ---------------------------------------------------------------------------
# A write at a deleted path, and the version mint
# ---------------------------------------------------------------------------


async def _versions(storage: DatabaseStorage, path: str) -> list[dict[str, Any]]:
    """The kept versions of the live row at *path*, with their subjects."""
    tables = storage._host.tables
    entry, versions, subjects = tables.entry, tables.versions, tables.version_subjects
    async with storage._host.session_factory() as session:
        live = select(entry.c.entry_id).where(entry.c.path == path, entry.c.deleted_at.is_(None))
        entry_id = (await session.execute(live)).scalar_one()
        rows = (
            await session.execute(
                select(versions).where(versions.c.entry_id == entry_id).order_by(versions.c.version_number)
            )
        ).mappings()
        out = [dict(row) for row in rows]
        for row in out:
            stmt = select(subjects.c.principal_id).where(
                subjects.c.entry_id == entry_id, subjects.c.version_number == row["version_number"]
            )
            row["subjects"] = sorted((await session.execute(stmt)).scalars())
    return out


class TestWriteAtADeletedPath:
    async def test_a_write_at_a_deleted_path_mints_no_version_and_leaves_the_deleted_body(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/f.md"), content="one")])).success is True
        assert (await storage.delete(path=Path("/f.md"))).success is True
        parent = (await storage.stat(path=Path("/"))).rows[0].version
        result = await storage.write(entries=[Entry(path=Path("/f.md"), content="two")], if_absent=True, authority=ANN)
        assert [(o.status, o.version) for o in result.rows] == [("created", 1)]
        assert await _sides(storage, "/f.md") == (1, 1)
        assert (await storage.read(path=Path("/f.md"))).rows[0].content == "two"
        assert (await storage.read(path=Path("/.vfs/trash/f.md"))).rows[0].content == "one"
        assert (await storage.stat(path=Path("/"))).rows[0].version == (parent or 0) + 1
        [created_v1] = await _versions(storage, "/f.md")
        assert created_v1["version_number"] == 1 and created_v1["payload_kind"] == "live"
        assert created_v1["actor"] == "ann" and created_v1["content"] is None
        await storage.close()

    async def test_an_edge_overwrite_round_trips_without_its_bearer(
        self, tmp_path, caplog: pytest.LogCaptureFixture
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/f.md"), content="one")])).success is True
        granted = await storage.grant(
            path=Path("/"), principal="member-7", level="read_write", authority=Authority.system()
        )
        assert granted.success is True
        bearer = sign(lawful_claims(act={"sub": "worker", "kind": "service"}, canary="canary-1729"))
        with caplog.at_level(logging.DEBUG):
            verified = await verifier().verify_token(bearer)
            assert not isinstance(verified, ResultError)
            authority = authority_from_token(verified)
            assert isinstance(authority, Authority)
            result = await storage.write(entries=[Entry(path=Path("/f.md"), content="two")], authority=authority)
        assert result.success is True
        payload = result.to_payload()
        assert Rows[Change].from_payload(payload) == result
        v1_before, v2_before = await _versions(storage, "/f.md")
        assert Rows[Change].from_payload(json.loads(json.dumps(payload))) == result
        v1_after, v2_after = await _versions(storage, "/f.md")
        attribution = {name: v2_before[name] for name in ("actor", "provenance", "source_identity", "subjects")}
        assert attribution == {
            "actor": "worker",
            "provenance": "edge",
            "source_identity": "member-7",
            "subjects": ["member-7"],
        }
        assert v1_before == v1_after and v2_before == v2_after
        assert v1_before["content"] == "one" and v1_before["payload_kind"] == "snapshot"
        assert v2_before["content"] is None and v2_before["payload_kind"] == "live"
        shown = json.dumps(payload, default=str) + repr(v1_before) + repr(v2_before) + caplog.text
        assert bearer not in shown and "canary-1729" not in shown
        await storage.close()

    async def test_every_overwrite_keeps_the_body_it_replaced(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        for body in ("one", "two", "three"):
            assert (await storage.write(entries=[Entry(path=Path("/f.md"), content=body)])).success is True
        versions = await _versions(storage, "/f.md")
        assert [(v["version_number"], v["content"], v["payload_kind"]) for v in versions] == [
            (1, "one", "snapshot"),
            (2, "two", "snapshot"),
            (3, None, "live"),
        ]
        # A direct storage write naming no authority is trusted code: the
        # system actor, attributed as such, acting for no subject.
        assert all(v["actor"] == "system" and v["provenance"] == "system" and v["subjects"] == [] for v in versions)
        await storage.close()

    @pytest.mark.parametrize("body", ["same", b"\x00same"])
    async def test_an_identical_body_mints_nothing(self, tmp_path, body: str | bytes) -> None:
        # Nothing was lost: an agent rewriting an unchanged file leaves no
        # history behind — for a text body and for a bytes body alike.
        storage = DatabaseStorage(url=_url(tmp_path))

        def entry(value: str | bytes) -> Entry:
            if isinstance(value, bytes):
                return Entry(path=Path("/f"), data=value)
            return Entry(path=Path("/f"), content=value)

        column = "data" if isinstance(body, bytes) else "content"
        for _ in range(3):
            assert (await storage.write(entries=[entry(body)])).success is True
        [live_v1] = await _versions(storage, "/f")
        assert live_v1["version_number"] == 1 and live_v1["payload_kind"] == "live" and live_v1[column] is None
        changed = b"\x00changed" if isinstance(body, bytes) else "changed"
        assert (await storage.write(entries=[entry(changed)])).success is True
        version, live_v2 = await _versions(storage, "/f")
        encoded = body if isinstance(body, bytes) else body.encode()
        assert version[column] == body and version["content_hash"] == hashlib.sha256(encoded).hexdigest()
        assert version["payload_kind"] == "snapshot" and live_v2["payload_kind"] == "live"
        await storage.close()

    async def test_a_bytes_overwrite_snapshots_the_bytes(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00old")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/b.bin"), data=b"\x00new")])).success is True
        version, live_v2 = await _versions(storage, "/b.bin")
        assert version["data"] == b"\x00old" and version["content"] is None and version["size_bytes"] == 4
        assert version["payload_kind"] == "snapshot" and live_v2["payload_kind"] == "live" and live_v2["data"] is None
        await storage.close()

    async def test_a_row_with_no_body_mints_nothing(self, tmp_path) -> None:
        # The body tables hold nothing for the row (an orphan the retention pass's
        # fence has not reached): there is no pre-image to keep.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/f.md"), content="one")])).success is True
        content = storage._host.tables.content
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(delete(content))
        assert (await storage.write(entries=[Entry(path=Path("/f.md"), content="two")])).success is True
        v1, v2 = await _versions(storage, "/f.md")
        assert (v1["payload_kind"], v1["content"], v2["payload_kind"], v2["content"]) == (
            "snapshot",
            None,
            "live",
            None,
        )
        await storage.close()

    async def test_a_create_and_a_directory_mint_nothing(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        before = await _count(storage, "versions")
        assert before == 3  # three files in _tree, zero for directories
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.restore(path=Path("/d"))).success is True
        assert await _count(storage, "versions") == before
        await storage.close()

    async def test_a_bulk_overwrite_mints_in_bounded_statements(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        count = 2_000
        entries = [Entry(path=Path(f"/d/f{i:04}.txt"), content=f"body {i}") for i in range(count)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        statements: list[str] = []

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            if "vfs_versions" in statement and statement.lstrip().upper().startswith("INSERT"):
                statements.append(statement)

        changed = [Entry(path=Path(f"/d/f{i:04}.txt"), content=f"body {i} changed") for i in range(count)]
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            assert (await storage.write(entries=changed)).success is True
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        assert await _count(storage, "versions") == 2 * count
        host = storage._host
        sample: dict[str, object] = {
            "entry_id": "x" * 26,
            "version_number": 1,
            "payload_kind": "live",
            "content_hash": "h",
            "lines": 1,
            "size_bytes": 1,
            "actor": None,
            "provenance": None,
            "source_identity": None,
            "grant_revision": 0,
            "created_at": None,
            "source": "text",
            "lines_added": 1,
            "lines_removed": 0,
            "content": "x",
            "version_diff": None,
            "data": None,
        }
        per_statement = rows_per_statement(host.parameter_budget, [sample])
        assert len(statements) <= ceil(count / per_statement) + ceil(count / host.membership_budget)
        await storage.close()

    async def test_the_mint_reads_pre_image_bodies_in_byte_bounded_pages(self, tmp_path, monkeypatch) -> None:
        # Six-byte bodies under a ten-byte page: no two fit together, so a
        # five-file overwrite reads its pre-images in five pages, not one.
        monkeypatch.setattr(versions_module, "BLOB_PAGE_BYTES", 10)
        storage = DatabaseStorage(url=_url(tmp_path))
        paths = [Path(f"/f{i}.txt") for i in range(5)]
        assert (await storage.write(entries=[Entry(path=p, content="body 0") for p in paths])).success is True
        reads: list[str] = []

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            upper = statement.lstrip().upper()
            if upper.startswith("SELECT") and "FROM vfs_content" in statement:
                reads.append(statement)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            assert (await storage.write(entries=[Entry(path=p, content="body 1") for p in paths])).success is True
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        assert len(reads) == len(paths)
        assert all(statement.count("?") == 1 for statement in reads)
        assert await _count(storage, "versions") == 2 * len(paths)
        await storage.close()

    async def test_a_new_file_at_a_deleted_path_holds_with_asserts_stripped(self, tmp_path) -> None:
        # Asserts narrow, never validate: the whole arc runs the same with them stripped.
        script = """
import asyncio
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage

async def main():
    storage = InMemoryStorage()
    written = await storage.write(entries=[Entry(path=Path("/f.md"), content="one")])
    deleted = await storage.delete(path=Path("/f.md"))
    made = await storage.write(entries=[Entry(path=Path("/f.md"), content="two")])
    listing = await storage.ls(path=Path("/.vfs/trash"))
    status = made.rows[0].status if made.rows else made.errors
    print(written.success, deleted.success, made.success, status, len(listing.rows))
    await storage.close()

asyncio.run(main())
"""
        done = subprocess.run([sys.executable, "-O", "-c", script], capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == "True True True created 1"


# ---------------------------------------------------------------------------
# The update guard — a stale snapshot never crosses the tombstone
# ---------------------------------------------------------------------------


async def _stale_plan(storage: DatabaseStorage, entry: Entry, *, overwrite: bool, status: str = "updated") -> WritePlan:
    """A write plan staged from the committed state at call time — the victim's snapshot."""
    host = storage._host
    async with host.session_factory() as session:
        committed = await _fetch_committed(session, host.tables, host.profile, host.membership_budget, {entry.path})
    plan = WritePlan(committed, authority=None, budget=host.profile.key_byte_budget, mint=host.mint)
    staged = plan.put_file(
        entry.path,
        kind=entry.kind,
        content=entry.content,
        content_hash=entry.content_hash,
        size_bytes=entry.size_bytes,
        lines=entry.lines,
        mime_type=entry.mime_type,
        overwrite=overwrite,
        parents=False,
        owner_id=entry.owner_id,
        data=entry.data,
        source=entry.source,
    )
    assert staged is not None and staged == status and not plan.errors, plan.errors
    plan.pending.append((entry.path, staged))
    return plan


async def _apply_stale(storage: DatabaseStorage, plan: WritePlan) -> bool:
    """Run *plan*'s statements against committed state; whether the guard refused (classified or redriven).

    The session begins as a verb's writer does, holding the write lock from its first read: a plain read
    transaction that then writes is refused at once if another connection, such as the host's statistics
    pass, committed in between.
    """
    host = storage._host
    async with host.session_factory() as session:
        await begin_as_writer(session)
        try:
            errors, _ = await _apply(
                session, host.tables, host.profile, host.parameter_budget, host.membership_budget, plan, overwrite=True
            )
        except StaleSnapshot:
            await session.rollback()
            return True
        if errors:
            await session.rollback()
            assert {e.kind for e in errors} <= {ErrorKind.conflict, ErrorKind.not_found}, errors
            return True
        await session.commit()
        return False


class TestStaleSnapshotGuards:
    """Writes are not serialized with topology, and a delete rewrites no path and bumps no descendant.

    The version-and-path guard alone would pass after a parent's delete,
    and the clobber would clear the child's tombstone. Each test stages
    the victim's plan from a live snapshot, lets the rival commit, then
    runs the victim's statements against committed state.
    """

    async def test_an_overwrite_whose_snapshot_predates_the_parents_delete_refuses(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        assert (await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="old")], parents=True)).success
        plan = await _stale_plan(storage, Entry(path=Path("/d/f.txt"), content="mine"), overwrite=True)
        assert (await storage.delete(path=Path("/d"))).success is True
        assert await _apply_stale(storage, plan) is True
        rows = await _rows(storage)
        assert rows["/d/f.txt"].deleted_at is not None and rows["/d/f.txt"].root == rows["/d"].id
        assert (await storage.stat(path=Path("/d/f.txt"))).success is False
        assert (await storage.read(path=Path("/.vfs/trash/d/f.txt"))).rows[0].content == "old"
        assert await _count(storage, "versions") == 1  # only the original v1 live-body row
        # Retention purges the root's whole set: no child survives its parent.
        assert (await storage.destroy(path=Path("/.vfs/trash"))).success is True
        assert set(await _rows(storage)) == {"/"}
        await storage.close()

    async def test_a_create_whose_snapshot_predates_the_parents_delete_refuses(self, tmp_path) -> None:
        # A create's own row is new, so only the parent bump can notice the
        # parent went: its guard requires the parent live, and tears the batch.
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        assert (await storage.mkdir(path=Path("/d"))).success is True
        new = Entry(path=Path("/d/new.md"), content="mine")
        plan = await _stale_plan(storage, new, overwrite=False, status="created")
        assert (await storage.delete(path=Path("/d"))).success is True
        assert await _apply_stale(storage, plan) is True
        rows = await _rows(storage)
        assert "/d/new.md" not in rows and rows["/d"].deleted_at is not None
        assert (await storage.destroy(path=Path("/.vfs/trash"))).success is True
        assert set(await _rows(storage)) == {"/"}
        await storage.close()

    def test_every_guarded_update_carries_the_live_term(self) -> None:
        # No staged row lands on a deleted one, so the one guarded statement proves the row live.
        entry = build_vfs_tables().entry
        where = str(_guarded_stmt(entry)).split(" WHERE ")[1]
        assert "deleted_at IS NULL" in where and "version = :b_base" in where

    async def test_a_live_overwrite_and_a_create_beside_a_deleted_row_land_in_one_batch(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        files = [Entry(path=Path("/live.md"), content="one"), Entry(path=Path("/gone.md"), content="one")]
        assert (await storage.write(entries=files)).success is True
        assert (await storage.delete(path=Path("/gone.md"))).success is True
        both = [Entry(path=Path("/live.md"), content="two"), Entry(path=Path("/gone.md"), content="two")]
        result = await storage.write(entries=both)
        assert result.success is True and [o.status for o in result.rows] == ["updated", "created"]
        assert await _sides(storage, "/gone.md") == (1, 1)
        assert [(v["version_number"], v["payload_kind"]) for v in await _versions(storage, "/gone.md")] == [(1, "live")]
        assert [
            (v["version_number"], v["content"], v["payload_kind"]) for v in await _versions(storage, "/live.md")
        ] == [
            (1, "one", "snapshot"),
            (2, None, "live"),
        ]
        await storage.close()


# ---------------------------------------------------------------------------
# The generation — a deleted row's place in the name keys
# ---------------------------------------------------------------------------


async def _generations(storage: DatabaseStorage) -> dict[str, tuple[int, int, bool]]:
    """Every stored entry row by path: its table id, its generation, and whether it is deleted."""
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        stmt = select(entry.c.path, entry.c.id, entry.c.name_generation, entry.c.deleted_at)
        rows = await session.execute(stmt)
        return {row.path: (row.id, row.name_generation, row.deleted_at is not None) for row in rows}


class TestGeneration:
    """A delete stamps the generation with the row's id; every statement that clears the tombstone clears it."""

    async def test_a_delete_stamps_the_generation_and_a_restore_clears_it(self, tmp_path) -> None:
        """Guards: the root claim or the descendant stamp leaving the generation at 0, or a restore leaving it set."""
        storage = DatabaseStorage(url=_url(tmp_path))
        files = [Entry(path=Path(f"/d/f{i}.txt"), content=f"{i}") for i in range(3)]
        assert (await storage.write(entries=files, parents=True)).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        stamped = {p: row for p, row in (await _generations(storage)).items() if p.startswith("/d")}
        assert len(stamped) == 4
        assert all(deleted and generation == row_id for row_id, generation, deleted in stamped.values()), stamped
        assert (await storage.restore(path=Path("/d"))).success is True
        cleared = {p: row for p, row in (await _generations(storage)).items() if p.startswith("/d")}
        assert len(cleared) == 4
        assert all(not deleted and generation == 0 for _, generation, deleted in cleared.values()), cleared
        await storage.close()

    async def test_a_write_at_a_deleted_path_clears_the_generation(self, tmp_path) -> None:
        """Guards: a form of the write that brings a deleted row back without clearing its generation."""
        storage = DatabaseStorage(url=_url(tmp_path))
        paths = [Path(f"/{name}.txt") for name in ("plain", "absent", "marked", "appended")]
        assert (await storage.write(entries=[Entry(path=p, content="one\n") for p in paths])).success is True
        for path in paths:
            assert (await storage.delete(path=path)).success is True
        plain, absent, marked, appended = paths
        results = [
            await storage.write(entries=[Entry(path=plain, content="two\n")]),
            await storage.write(entries=[Entry(path=absent, content="two\n")], if_absent=True),
            await storage.write(entries=[Entry(path=marked, content="two\n")], if_vids={marked: ABSENT}),
            await storage.write(entries=[Entry(path=appended, content="two\n")], append=True),
        ]
        assert [error for result in results for error in result.errors] == []
        rows = await _generations(storage)
        assert [rows[str(p)][1:] for p in paths] == [(0, False)] * 4
        await storage.close()


# ---------------------------------------------------------------------------
# Destroy — retention by time, and the newest deleted root at a trash path
# ---------------------------------------------------------------------------


class TestDestroy:
    async def test_destroy_purges_expired_roots_with_their_sets_and_family_rows(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _tree(storage)
        edge = Edge(source=Path("/keep.txt"), target=Path("/d/a.txt"), edge_type="ref")
        assert (await storage.mkedge(edges=[edge])).success is True
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        counts = {name: await _count(storage, name) for name in ("content", "segments", "edges")}
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        assert [(str(o.path), o.status) for o in result.rows] == [
            ("/.vfs/trash/d", "destroyed"),
            ("/.vfs/trash/d/a.txt", "destroyed"),
        ]
        rows = await _rows(storage)
        assert set(rows) == {"/", "/keep.txt"}
        assert await _count(storage, "content") == counts["content"] - 2
        assert await _count(storage, "segments") < counts["segments"]
        assert await _count(storage, "edges") == counts["edges"] - 5  # four fs rows and the authored edge
        # Idempotent and silent once nothing is tombstoned.
        again = await storage.destroy(path=Path("/.vfs/trash"))
        assert again.success is True and again.rows == () and again.errors == []
        await storage.close()

    async def test_destroy_takes_the_version_rows_of_what_it_purges(self, tmp_path) -> None:
        # An attributed overwrite mints a version row and its subject row; both arms destroy them.
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await storage.mkdir(path=Path("/d"))
        for name in ("expired", "destroyed"):
            path = Path(f"/d/{name}.txt")
            assert (await storage.write(entries=[Entry(path=path, content="one")])).success is True
            assert (await storage.write(entries=[Entry(path=path, content="two")], authority=ANN)).success is True
        assert await _count(storage, "versions") == 4 and await _count(storage, "version_subjects") == 2
        assert (await storage.delete(path=Path("/d/expired.txt"))).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash"))).success is True
        assert await _count(storage, "versions") == 2 and await _count(storage, "version_subjects") == 1
        assert (await storage.delete(path=Path("/d/destroyed.txt"))).success is True
        assert (await storage.destroy(path=Path("/.vfs/trash/d/destroyed.txt"))).success is True
        assert await _count(storage, "versions") == 0 and await _count(storage, "version_subjects") == 0
        await storage.close()

    async def test_destroy_retains_a_young_root(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path), trash_days=90)
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True and result.rows == ()
        assert (await _rows(storage))["/d/a.txt"].deleted_at is not None
        await storage.close()

    async def test_a_retention_pass_by_a_named_caller_stops_at_a_label_that_lags_its_posture(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        entry = storage._host.tables.entry
        # A relabel still in flight leaves a deleted row below read_write while every posture row is read_write.
        async with storage._host.session_factory() as session, session.begin():
            lagging = update(entry).where(entry.c.path == "/d/sub/b.txt").values(everyone_level=LEVEL_RANK["read"])
            await session.execute(lagging)
        refused = await storage.destroy(path=Path("/.vfs/trash"), authority=EVE)
        assert [(error.kind, str(error.path)) for error in refused.errors] == [
            (ErrorKind.permission_denied, "/.vfs/trash")
        ]
        assert refused.rows == ()
        assert {"/d", "/d/a.txt", "/d/sub", "/d/sub/b.txt"} <= set(await _rows(storage))
        assert (await storage.destroy(path=Path("/.vfs/trash"), authority=Authority.system())).success is True
        assert set(await _rows(storage)) == {"/", "/keep.txt"}
        await storage.close()

    async def test_negative_trash_days_refuses_at_construction(self, tmp_path) -> None:
        with pytest.raises(ValueError, match="trash_days"):
            DatabaseStorage(url=_url(tmp_path), trash_days=-1)

    async def test_destroy_of_a_trash_path_that_holds_nothing_is_not_found_there(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        deep = await storage.destroy(path=Path("/.vfs/trash/ghost/deep"))
        assert deep.success is False
        assert deep.errors[0].kind == ErrorKind.not_found
        assert deep.errors[0].path == "/.vfs/trash/ghost/deep"
        wrong = await storage.destroy(path=Path("/.vfs/trash/a.txt/child"))
        assert wrong.success is False
        assert wrong.errors[0].kind == ErrorKind.not_found
        assert wrong.errors[0].path == "/.vfs/trash/a.txt/child"
        await storage.close()


# ---------------------------------------------------------------------------
# The trash view
# ---------------------------------------------------------------------------


class TestTrashView:
    async def test_ls_of_the_head_lists_tombstoned_roots_at_every_depth(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        await storage.write(entries=[Entry(path=Path("/x/y.txt"), content="y")], parents=True)
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.delete(path=Path("/x/y.txt"))).success is True
        roots = await storage.ls(path=Path("/.vfs/trash"))
        assert roots.success is True
        assert [str(o.path) for o in roots.rows] == ["/.vfs/trash/d", "/.vfs/trash/x/y.txt"]
        assert all(o.deleted_at is not None and "deleted_at" in o.populated for o in roots.rows)
        children = await storage.ls(path=Path("/.vfs/trash/d"))
        assert [str(o.path) for o in children.rows] == ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub"]
        head = await storage.stat(path=Path("/.vfs/trash"))
        assert head.rows[0].kind == "directory"
        assert (await storage.read(path=Path("/.vfs/trash"))).errors[0].kind == ErrorKind.wrong_kind
        # The meta root lists the view beside its stored children.
        await storage.write(entries=[Entry(path=Path("/.vfs/docs/a.txt"), content="meta")], parents=True)
        listed = await storage.ls(path=Path("/.vfs"))
        assert [str(o.path) for o in listed.rows] == ["/.vfs/docs", "/.vfs/trash"]
        await storage.close()

    async def test_tree_glob_grep_and_search_under_the_head_match_row_paths(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.rebuild()).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.rebuild()).success is True
        walked = await storage.tree(path=Path("/.vfs/trash"))
        assert [str(o.path) for o in walked.rows] == [_trashed(p) for p in ("/d", "/d/a.txt", "/d/sub", "/d/sub/b.txt")]
        shallow = await storage.tree(path=Path("/.vfs/trash/d"), max_depth=1)
        assert [str(o.path) for o in shallow.rows] == ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub"]
        globbed = await storage.glob(patterns=("/.vfs/trash/**/*.txt",))
        assert [str(o.path) for o in globbed.rows] == ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub/b.txt"]
        both = await storage.glob(patterns=("/**/*.txt", "/.vfs/trash/d/*.txt"))
        assert [str(o.path) for o in both.rows] == ["/.vfs/trash/d/a.txt", "/keep.txt"]
        grepped = await storage.grep(pattern="needle", globs=("/.vfs/trash/**",))
        assert [str(o.path) for o in grepped.rows] == ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub/b.txt"]
        assert (await storage.grep(pattern="needle")).rows == ()
        searched = await storage.search(query="needle", globs=("/.vfs/trash/**",))
        assert {str(o.path) for o in searched.rows} == {"/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub/b.txt"}
        assert (await storage.search(query="needle")).rows == ()
        await storage.close()

    async def test_a_trash_view_search_reports_no_pending_count(self, tmp_path) -> None:
        """Guards: the trash guard removed, so a tombstoned binary no pass renders is counted as retryable."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.rebuild()).success is True
        binary = Entry(path=Path("/d/blob.bin"), data=b"\x00\x01 opaque payload")
        assert (await storage.write(entries=[binary])).success is True
        live = await storage.search(query="needle", globs=("/d/**",))
        pending = [e.data for e in live.errors if (e.data or {}).get("reason") == "pending_rendering"]
        assert pending == [{"reason": "pending_rendering", "unrendered": 1, "exact": True}], live.errors
        assert (await storage.delete(path=Path("/d/blob.bin"))).success is True
        searched = await storage.search(query="needle", globs=("/.vfs/trash/**",))
        assert searched.success is True
        assert [e for e in searched.errors if (e.data or {}).get("reason") == "pending_rendering"] == []
        await storage.close()

    async def test_point_reads_through_the_head_address_the_tombstoned_row(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        read = await storage.read(path=Path("/.vfs/trash/d/a.txt"))
        assert read.rows[0].content == "alpha needle" and read.rows[0].deleted_at is not None
        assert str(read.rows[0].path) == "/.vfs/trash/d/a.txt"
        stat = await storage.stat(path=Path("/.vfs/trash/d"))
        assert stat.rows[0].kind == "directory"
        # A live row has no trash-view address, and the view names no ghosts.
        live = await storage.stat(path=Path("/.vfs/trash/keep.txt"))
        assert live.errors[0].kind == ErrorKind.not_found and live.errors[0].path == "/.vfs/trash/keep.txt"
        ghost = await storage.ls(path=Path("/.vfs/trash/nope"))
        assert ghost.errors[0].kind == ErrorKind.not_found
        await storage.close()

    async def test_nothing_is_written_into_the_view(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        for target in (Path("/.vfs/trash"), Path("/.vfs/trash/x.txt"), Path("/.vfs/trash/d/a.txt")):
            written = await storage.write(entries=[Entry(path=target, content="x")], parents=True)
            assert written.errors[0].kind == ErrorKind.invalid and written.errors[0].path == target
            made = await storage.mkdir(path=target, parents=True)
            assert made.errors[0].kind == ErrorKind.invalid
            as_dir = await storage.write(entries=[Entry(path=target, kind="directory")], parents=True)
            assert as_dir.errors[0].kind == ErrorKind.invalid
        assert set(await _rows(storage)) == {"/", "/d", "/d/a.txt", "/d/sub", "/d/sub/b.txt", "/keep.txt"}
        await storage.close()

    def test_the_row_gate_admits_one_side_of_the_tombstone(self) -> None:
        # The SQL pushdown carries the term too; the gate is the law a row passes.
        live = cast("RowMapping", {"path": "/d/a.txt", "name": "a.txt", "ext": "txt", "deleted_at": None})
        gone = cast("RowMapping", {**live, "deleted_at": datetime(2026, 10, 11, tzinfo=UTC)})
        cases = ((live, False, True), (live, True, False), (gone, False, False), (gone, True, True))
        for mapping, trashed, admitted in cases:
            assert passes_gates(mapping, compile_gates(()), 0, trashed=trashed) is admitted

    async def test_a_search_scope_cannot_mix_the_view_with_live_paths(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        mixed = await storage.grep(pattern="needle", globs=("/.vfs/trash/**", "/d/**"))
        assert mixed.success is False and mixed.errors[0].kind == ErrorKind.invalid
        mixed = await storage.search(query="needle", globs=("/.vfs/trash/**", "/d/**"))
        assert mixed.success is False and mixed.errors[0].kind == ErrorKind.invalid
        await storage.close()

    async def test_the_bare_head_is_no_search_pattern_on_any_verb(self, tmp_path) -> None:
        # The head strips to the bare root, which the live side already
        # refuses as a pattern; the view refuses it the same way on every
        # verb and every channel — an answer, never a raised PatternError.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        attempts = [
            storage.glob(patterns=("/.vfs/trash",)),
            storage.grep(pattern="needle", globs=("/.vfs/trash",)),
            storage.search(query="needle", globs=("/.vfs/trash",)),
            storage.glob(patterns=("/**",), globs_not=("/.vfs/trash",)),
            storage.grep(pattern="needle", globs_not=("/.vfs/trash",)),
            storage.search(query="needle", globs_not=("/.vfs/trash",)),
        ]
        for attempt in attempts:
            result = await attempt
            assert result.success is False and result.errors[0].kind == ErrorKind.invalid, result
            assert "/.vfs/trash" in (result.errors[0].message or "")
        live_root = await storage.grep(pattern="needle", globs=("/",))
        assert live_root.success is False and live_root.errors[0].kind == ErrorKind.invalid
        await storage.close()

    async def test_an_exclusion_excludes_on_the_side_it_addresses(self, tmp_path) -> None:
        # A head-addressed exclusion hides tombstoned rows alone; a bare
        # one hides live rows alone. Neither reaches across the tombstone.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        await storage.write(entries=[Entry(path=Path("/notes/c.txt"), content="live needle")], parents=True)
        assert (await storage.rebuild()).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        assert (await storage.rebuild()).success is True
        live = await storage.glob(patterns=("/**/*.txt",), globs_not=("/.vfs/trash/d/**",))
        assert [str(o.path) for o in live.rows] == ["/keep.txt", "/notes/c.txt"]
        trashed = await storage.glob(patterns=("/.vfs/trash/**/*.txt",), globs_not=("/d/**",))
        assert [str(o.path) for o in trashed.rows] == ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub/b.txt"]
        both = await storage.glob(patterns=("/**/*.txt", "/.vfs/trash/**/*.txt"), globs_not=("/.vfs/trash/d/sub/**",))
        assert [str(o.path) for o in both.rows] == ["/.vfs/trash/d/a.txt", "/keep.txt", "/notes/c.txt"]
        grepped = await storage.grep(pattern="needle", globs_not=("/.vfs/trash/notes/**",))
        assert [str(o.path) for o in grepped.rows] == ["/notes/c.txt"]
        grepped = await storage.grep(pattern="needle", globs=("/.vfs/trash/**",), globs_not=("/d/sub/**",))
        assert [str(o.path) for o in grepped.rows] == ["/.vfs/trash/d/a.txt", "/.vfs/trash/d/sub/b.txt"]
        grepped = await storage.grep(pattern="needle", globs=("/.vfs/trash/**",), globs_not=("/.vfs/trash/d/sub/**",))
        assert [str(o.path) for o in grepped.rows] == ["/.vfs/trash/d/a.txt"]
        searched = await storage.search(query="needle", globs_not=("/.vfs/trash/notes/**",))
        assert {str(o.path) for o in searched.rows} == {"/notes/c.txt"}
        searched = await storage.search(query="needle", globs=("/.vfs/trash/**",), globs_not=("/.vfs/trash/d/sub/**",))
        assert {str(o.path) for o in searched.rows} == {"/.vfs/trash/d/a.txt"}
        await storage.close()

    async def test_a_miss_inside_a_deleted_tree_names_the_deleted_boundary_for_every_verb(self, tmp_path) -> None:
        # Reads climb the same ladder writes do: the first failing boundary
        # is the tombstoned root, hinted, whoever asks and whatever the leaf.
        for authority in (None, ANN):
            home = tmp_path / ("anon" if authority is None else "ann")
            home.mkdir()
            storage = DatabaseStorage(url=_url(home))
            await _tree(storage)
            assert (await storage.delete(path=Path("/d"), authority=authority)).success is True
            for target in ("/d/a.txt", "/d/missing.txt", "/d/sub/b.txt"):
                for result in (
                    await storage.stat(path=Path(target), authority=authority),
                    await storage.read(path=Path(target), authority=authority),
                    await storage.ls(path=Path(target), authority=authority),
                    await storage.tree(path=Path(target), authority=authority),
                    await storage.edit(path=Path(target), edits=[EditOperation(old="a", new="b")], authority=authority),
                ):
                    assert _hinted(result).get("vfs.target") == target, (target, result)
                    assert result.errors[0].path == "/d", (target, result)
            await storage.close()

    async def test_the_view_tells_a_caller_without_rights_nothing_a_missing_row_would_not(self, tmp_path) -> None:
        # ann deletes a file bob may not see. Through the view bob's answer
        # for the deleted row is the answer for a row that never existed —
        # the first component he cannot see, never the synthesized head.
        storage = DatabaseStorage(url=_url(tmp_path))
        bob = Authority.of(Principal("bob"))
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=None)).success is True
        assert (await storage.mkdir(path=Path("/ann"), authority=None)).success is True
        assert (await storage.grant(path=Path("/ann"), principal="ann", level="read_write", authority=None)).success
        assert (await storage.write(entries=[Entry(path=Path("/ann/secret.md"), content="s")], authority=ANN)).success
        assert (await storage.delete(path=Path("/ann/secret.md"), authority=ANN)).success is True
        answers = []
        for target in ("/.vfs/trash/ann/secret.md", "/.vfs/trash/ann/nope.md"):
            for result in (
                await storage.stat(path=Path(target), authority=bob),
                await storage.read(path=Path(target), authority=bob),
                await storage.ls(path=Path(target), authority=bob),
            ):
                [error] = result.errors
                # Beside the target, the refusal carries no fact at all — no hint, no time.
                assert set(error.data or {}) <= {"vfs.target"}, (target, error)
                answers.append((error.kind, error.path))
        assert set(answers) == {(ErrorKind.not_found, "/.vfs/trash/ann")}, answers
        # The owner sees her row at its trash path, so the directory above it is there and a ghost is blamed on itself.
        shown = await storage.stat(path=Path("/.vfs/trash/ann/secret.md"), authority=ANN)
        assert shown.success is True and str(shown.rows[0].path) == "/.vfs/trash/ann/secret.md"
        ghost = await storage.stat(path=Path("/.vfs/trash/ann/nope.md"), authority=ANN)
        assert ghost.errors[0].kind == ErrorKind.not_found and ghost.errors[0].path == "/.vfs/trash/ann/nope.md"
        await storage.close()

    async def test_a_hidden_directory_on_the_road_through_the_view_is_a_step_not_an_answer(self, tmp_path) -> None:
        # bob holds rights on /d/sub alone; /d is deleted over his head. Through
        # the view /d is hidden to him, but it is the road to a row he may see,
        # so a ghost beneath /d/sub is named at the ghost, not at /d.
        storage = DatabaseStorage(url=_url(tmp_path))
        bob = Authority.of(Principal("bob"))
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=None)).success is True
        assert (await storage.mkdir(path=Path("/d"), authority=None)).success is True
        assert (await storage.mkdir(path=Path("/d/sub"), authority=None)).success is True
        assert (await storage.grant(path=Path("/d/sub"), principal="bob", level="read_write", authority=None)).success
        assert (await storage.write(entries=[Entry(path=Path("/d/sub/f.md"), content="f")], authority=None)).success
        assert (await storage.delete(path=Path("/d"), authority=None)).success is True
        shown = await storage.stat(path=Path("/.vfs/trash/d/sub/f.md"), authority=bob)
        assert shown.success is True, shown.errors
        ghost = await storage.stat(path=Path("/.vfs/trash/d/sub/nope.md"), authority=bob)
        [error] = ghost.errors
        assert error.kind == ErrorKind.not_found and error.path == "/.vfs/trash/d/sub/nope.md", error
        await storage.close()


# ---------------------------------------------------------------------------
# Edges survive
# ---------------------------------------------------------------------------


class TestEdges:
    async def test_authored_edges_hide_with_a_tombstoned_endpoint_and_return_with_it(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        edge = Edge(source=Path("/keep.txt"), target=Path("/d/a.txt"), edge_type="ref")
        assert (await storage.mkedge(edges=[edge])).success is True
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        assert await _count(storage, "edges") == 6  # five fs rows and the authored edge, all kept

        async def graph_edges() -> int:
            async with storage._host.session_factory() as session:
                return len((await collect_graph(session, storage._host.tables)).sources)

        assert await graph_edges() == 0
        assert (await storage.restore(path=Path("/d/a.txt"))).success is True
        assert await graph_edges() == 1
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        # A write at the path is a new file: the edge stays with the deleted row it named.
        assert (await storage.write(entries=[Entry(path=Path("/d/a.txt"), content="new")])).success is True
        assert await graph_edges() == 0
        # The rebuild reclaims nothing: a deleted endpoint is an entry like any other.
        assert (await storage.delete(path=Path("/d/a.txt"))).success is True
        rebuilt = await storage.rebuild()
        assert rebuilt.success is True and all("edge" not in e.message for e in rebuilt.errors)
        assert await _count(storage, "edges") == 7
        await storage.close()


# ---------------------------------------------------------------------------
# Scale — statements counted, never timed
# ---------------------------------------------------------------------------


def _spy(storage: DatabaseStorage, statements: list[str]):
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        # The statistics step's statements are left out too: a pass an earlier write asked for may run alongside.
        if not statement.lstrip().upper().startswith(_CONTROL) and not is_statistics_statement(statement):
            statements.append(statement)

    return record


SIZES = [pytest.param(1_000, id="1k"), pytest.param(2_000, id="2k", marks=pytest.mark.slow)]


class TestScale:
    @pytest.mark.parametrize("count", SIZES)
    async def test_delete_and_restore_issue_a_flat_number_of_statements(self, tmp_path, count: int) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [Entry(path=Path(f"/d/f{i:04}.txt"), content="x") for i in range(count)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        postings = await _count(storage, "segments")
        statements: list[str] = []
        record = _spy(storage, statements)
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            assert (await storage.delete(path=Path("/d"))).success is True
            deleted = len(statements)
            statements.clear()
            assert (await storage.restore(path=Path("/d"))).success is True
            restored = len(statements)
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        # Flat in the batch size and far under the move's 45 and 29; the postings never move.
        assert deleted <= 10 and restored <= 10, (deleted, restored)
        assert not any("vfs_segments" in s for s in statements)
        assert await _count(storage, "segments") == postings
        rows = await _rows(storage)
        assert len(rows) == count + 2 and all(r.deleted_at is None for r in rows.values())
        await storage.close()

    async def test_the_trash_cycle_issues_a_pinned_statement_count(self) -> None:
        """Guards: a statement added anywhere a verb writes or reads its row, the write at a deleted name included.

        A write at a deleted name issues what a write at a fresh one does, and a restore reads the two sides
        apart, one statement more than when one lookup read both.

        The counts are the verbs' own, the statistics step's left out: a mutation's fingerprint read of the
        planner statistics rides each commit, and the pass it may start is pinned by its own counts.
        """
        storage = InMemoryStorage()
        fs = AsyncVirtualFileSystem(storage=storage)
        statements: list[str] = []
        record = _spy(storage, statements)

        async def counted(call) -> int:
            statements.clear()
            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
            try:
                result = await call()
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
            assert result.errors == [], result.errors
            return len(statements)

        system = Authority.system()
        assert (await fs.mkdir("/proj", authority=system)).success is True
        assert (await fs.write(path="/proj/warm.txt", content="warm\n", authority=ANN)).success is True
        fresh = await counted(lambda: fs.write(path="/proj/a.txt", content="one\n", authority=ANN))
        first_delete = await counted(lambda: fs.delete("/proj/a.txt", authority=ANN))
        again = await counted(lambda: fs.write(path="/proj/a.txt", content="two\n", authority=ANN))
        second_delete = await counted(lambda: fs.delete("/proj/a.txt", authority=ANN))
        restore = await counted(lambda: fs.restore("/proj/a.txt", authority=ANN))
        made = await counted(lambda: fs.mkdir("/proj/dir", authority=ANN))
        assert (await fs.mkdir("/m0", authority=system)).success is True
        files = [Entry(path=Path(f"/m0/f{i:04d}.txt"), content="x\n") for i in range(100)]
        assert (await fs.write(files, authority=ANN)).success is True
        moved = await counted(lambda: fs.move("/m0", "/m0-moved", authority=system))
        # A directory's move ends with one seek for a live row beneath its old path; a file restore skips set updates.
        # A write of a text ends with the upsert of its fresh row, one statement; no other verb here stores a text.
        # Each named delete/restore adds 3 inserts (vfs_trash_history, subjects, entries); non-replacing move adds 0.
        assert (fresh, first_delete, again, second_delete, restore, made, moved) == (16, 11, 16, 11, 12, 12, 19)
        await fs.close()

    async def test_a_batch_of_targets_deletes_and_restores_in_a_flat_number_of_statements(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        engine = storage._host.engine.sync_engine

        async def statements_for(count: int) -> tuple[int, int]:
            paths = [Path(f"/d{count}/f{i:04}.txt") for i in range(count)]
            assert (await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True)).success
            seen: list[str] = []
            record = _spy(storage, seen)
            event.listen(engine, "before_cursor_execute", record)
            try:
                assert (await storage.delete(paths=paths)).success is True
                deleted = len(seen)
                seen.clear()
                assert (await storage.restore(paths=paths)).success is True
                restored = len(seen)
            finally:
                event.remove(engine, "before_cursor_execute", record)
            return deleted, restored

        # One chunk either way on this engine: the counts are identical, not merely bounded.
        assert await statements_for(1_000) == await statements_for(10)
        await storage.close()

    @pytest.mark.slow
    async def test_a_cascade_checks_beneath_its_directories_in_one_statement_per_arm_chunk(self, tmp_path) -> None:
        # After its stamp a cascade seeks one live row beneath its directories: one statement per chunk of arms.
        storage = DatabaseStorage(url=_url(tmp_path))
        engine = storage._host.engine.sync_engine

        async def statements_for(count: int) -> int:
            folders = [Path(f"/c{count}/d{i:05}") for i in range(count)]
            files = [Entry(path=Path(f"{folder}/f.txt"), content="x") for folder in folders]
            assert (await storage.write(entries=files, parents=True)).success is True
            seen: list[str] = []
            record = _spy(storage, seen)
            event.listen(engine, "before_cursor_execute", record)
            try:
                result = await storage.delete(paths=folders)
            finally:
                event.remove(engine, "before_cursor_execute", record)
            assert result.success is True, result.errors
            return len(seen)

        arms = arm_budget(storage._host.profile, storage._host.parameter_budget, authorized_module._PROBE_ARM_BINDS)
        entry_pages = ceil(10_000 / (storage._host.parameter_budget // 5))
        few, many = await statements_for(10), await statements_for(10_000)
        assert many - few == (ceil(10_000 / arms) - 1) + (entry_pages - 1), (few, many, arms, entry_pages)
        await storage.close()

    async def test_a_retention_pass_issues_a_flat_number_of_statements_in_roots(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        engine = storage._host.engine.sync_engine

        async def statements_for(count: int) -> int:
            paths = [Path(f"/d{count}/f{i:04}.txt") for i in range(count)]
            assert (await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True)).success
            assert (await storage.delete(paths=paths)).success is True
            seen: list[str] = []
            record = _spy(storage, seen)
            event.listen(engine, "before_cursor_execute", record)
            try:
                result = await storage.destroy(path=Path("/.vfs/trash"))
            finally:
                event.remove(engine, "before_cursor_execute", record)
            assert result.success is True and len(result.rows) == count
            return len(seen)

        assert await statements_for(1_000) == await statements_for(10)
        await storage.close()

    async def test_the_covered_check_walks_each_target_once(self, tmp_path, monkeypatch) -> None:
        # One ancestor-chain walk per target: linear in the batch, never a rescan of the whole set.
        storage = DatabaseStorage(url=_url(tmp_path))
        count = 500
        paths = [Path(f"/d/f{i:04}.txt") for i in range(count)]
        assert (await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True)).success
        walks: list[Path] = []
        chain = trash_module.ancestor_chain

        def counting(path: Path) -> list[Path]:
            walks.append(path)
            return chain(path)

        monkeypatch.setattr(trash_module, "ancestor_chain", counting)
        assert (await storage.delete(paths=paths)).success is True
        assert len(walks) == count
        await storage.close()

    @pytest.mark.slow
    async def test_a_read_of_deleted_paths_issues_one_hint_statement_more_than_one_of_live(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        count = 10_000
        paths = [Path(f"/d/f{i:05}.txt") for i in range(count)]
        assert (await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True)).success

        async def statements_for(targets: list[Path]) -> int:
            seen: list[str] = []
            record = _spy(storage, seen)
            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
            try:
                result = await storage.read(paths=targets)
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
            assert all(e.kind == ErrorKind.not_found for e in result.errors)
            return len(seen)

        live = await statements_for(paths)
        assert (await storage.delete(paths=paths[::2])).success is True
        # The misses ask the deleted side for their hint: one driven statement for 5,000 of them.
        assert await statements_for(paths) == live + 1
        await storage.close()

    @pytest.mark.parametrize("who", [None, ANN], ids=["system", "ann"])
    async def test_a_trash_directory_seeks_the_deleted_rows_beneath_it(self, tmp_path, who: Authority | None) -> None:
        # The question whether a path is above a deleted row, and the listing of its children, each read the range
        # beneath the paths asked: planned from the other side they would walk every deleted row of the mount.
        storage = DatabaseStorage(url=_url(tmp_path))
        crowd = [Entry(path=Path(f"/crowd/f{i:04}.txt"), content="x") for i in range(500)]
        files = [*crowd, Entry(path=Path("/d/e/f.txt"), content="x")]
        assert (await storage.write(entries=files, parents=True)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=Authority.system())).success is True
        # Taken before the delete, as a host's are, the statistics count no deleted row and tie the two indexes of them.
        await storage._host.settle_statistics()
        assert (await storage.delete(paths=[Path("/crowd"), Path("/d/e/f.txt")])).success is True
        await storage._host.settle_statistics()
        statements: list[tuple[str, Any]] = []

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append((statement, parameters))

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            listed = await storage.ls(path=Path("/.vfs/trash/d"), authority=who)
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        assert [(str(row.path), row.kind) for row in listed.rows] == [("/.vfs/trash/d/e", "directory")]
        beneath = [(sql, params) for sql, params in statements if "vfs_entries" in sql and "path >" in sql]
        assert len(beneath) == 2
        async with storage._host.engine.connect() as conn:
            for sql, params in beneath:
                plan = [row[-1] for row in (await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, params)).all()]
                [seek] = [step for step in plan if step.startswith("SEARCH vfs_entries ")]
                assert seek.endswith("(path>? AND path<?)") and "ix_vfs_entries_trashed_path" in seek, plan
                # Which index wins a tie turns on the order they were made in, so each statement names its own.
                assert "INDEXED BY ix_vfs_entries_trashed_path" in sql
        await storage.close()

    async def test_an_engine_that_takes_no_index_hint_lists_both_sides(self, tmp_path) -> None:
        """Guards a hint only SQLite reads: the generic floor lists the live rows and the deleted ones without it."""
        seed = DatabaseStorage(url=_url(tmp_path))
        files = [Entry(path=Path(path), content="x") for path in ("/d/kept.txt", "/d/e/gone.txt")]
        assert (await seed.write(entries=files, parents=True)).success is True
        assert (await seed.delete(path=Path("/d/e/gone.txt"))).success is True
        await seed.close()
        storage = DatabaseStorage(url=_url(tmp_path).replace("sqlite+", f"{FLOOR_NAME}+", 1))
        assert storage._host.profile.live_index_hint is None
        children = {
            "/d": ["/d/e", "/d/kept.txt"],
            "/.vfs/trash/d": ["/.vfs/trash/d/e"],
            "/.vfs/trash/d/e": ["/.vfs/trash/d/e/gone.txt"],
        }
        for directory, beneath in children.items():
            listed = await storage.ls(path=Path(directory))
            assert [str(row.path) for row in listed.rows] == beneath, listed.errors
        await storage.close()

    async def test_the_live_visible_read_seeks_an_index(self, tmp_path) -> None:
        # The liveness term rides as a residual beside the seek: a partial
        # caller's subtree read still seeks the entries table by index and
        # never scans it. (SQLite cannot seek ``IS NOT NULL``, so the view's
        # own listing is a bounded walk there; the engine legs pin it under
        # db_test.)
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        crowd = [Entry(path=Path(f"/crowd/f{i:04}.txt"), content="x") for i in range(500)]
        assert (await storage.write(entries=crowd, parents=True)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=Authority.system())).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        await storage._host.settle_statistics()
        statements: list[tuple[str, Any]] = []

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append((statement, parameters))

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            walked = await storage.tree(path=Path("/"), authority=ANN)
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        assert walked.success is True and "/d/a.txt" not in {str(o.path) for o in walked.rows}
        [(subtree, params)] = [
            (s, p) for s, p in statements if "deleted_at IS NULL" in s and "vfs_entries.path < ?" in s
        ]
        literal = subtree
        for value in params or ():
            literal = literal.replace("?", f"'{value}'", 1)
        async with storage._host.session_factory() as session:
            plan = (await session.execute(text("EXPLAIN QUERY PLAN " + literal))).all()
        details = [row[-1] for row in plan]
        assert any(d.startswith("SEARCH vfs_entries USING INDEX") for d in details), details
        assert not any(d.startswith("SCAN vfs_entries") for d in details), details
        # The view's listing carries the flipped term and the root test, and nothing else narrows it.
        listing: list[tuple[str, Any]] = []

        def record_listing(conn, cursor, statement, parameters, context, executemany) -> None:
            listing.append((statement, parameters))

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record_listing)
        try:
            assert (await storage.ls(path=Path("/.vfs/trash"))).success is True
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record_listing)
        [roots] = [s for s, _ in listing if "trash_root_id" in s and s.startswith("SELECT")]
        assert "deleted_at IS NOT NULL" in roots and "trash_root_id = vfs_entries.entry_id" in roots
        await storage.close()


# ---------------------------------------------------------------------------
# Purge hardening and the options stamp
# ---------------------------------------------------------------------------


class TestClaimRows:
    """The guarded claim set's evidence ladder: VALUES join, aggregate rowcount, per-row floor, refusal.

    The default suite drives the aggregate arm on every delete and
    restore; the VALUES arm runs through the session double SQLite
    cannot execute, and the postgres leg proves it live.
    """

    @staticmethod
    def _claim(double: _ReturningSession, claims: list[Claim]):
        entry = build_vfs_tables().entry
        return claim_rows(
            cast("AsyncSession", double),
            entry,
            POSTGRESQL,
            32_000,
            900,
            claims,
            side=entry.c.deleted_at.is_(None),
            assign={"version": entry.c.version + 1},
            miss="stale",
        )

    async def test_the_values_arm_is_a_guarded_join_returning_the_ids_it_matched(self) -> None:
        claims = [Claim(str(ULID()), 3), Claim(str(ULID()), 1)]
        double = _ReturningSession([{"entry_id": claim.entry_id} for claim in claims])
        assert await self._claim(double, claims) is None
        [stmt] = double.statements  # both rows rode one chunk
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        assert "VALUES" in sql and "RETURNING" in sql and "deleted_at IS NULL" in sql

    async def test_the_values_arm_raises_on_a_shortfall(self) -> None:
        claims = [Claim(str(ULID()), 3), Claim(str(ULID()), 1)]
        double = _ReturningSession([{"entry_id": claims[0].entry_id}])
        with pytest.raises(StaleSnapshot, match="stale"):
            await self._claim(double, claims)

    async def test_no_claims_issue_no_statement(self) -> None:
        double = _ReturningSession([])
        assert await self._claim(double, []) is None and double.statements == []

    async def test_the_per_row_floor_proves_each_claim(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="a"), Entry(path=Path("/b.txt"), content="b")])
        host = storage._host
        # No sane aggregate: the ladder must land on per-row rowcounts.
        monkeypatch.setattr(host.engine.sync_engine.dialect, "supports_sane_multi_rowcount", False)
        both = [Path("/a.txt"), Path("/b.txt")]
        assert (await storage.delete(paths=both)).success is True
        rows = await _rows(storage)
        assert rows["/a.txt"].deleted_at is not None and rows["/b.txt"].deleted_at is not None
        entry = host.tables.entry
        async with host.session_factory() as session:
            await session.connection(execution_options=op_execution_options(host.profile, writer=True))
            stale = [Claim(rows["/a.txt"].id, rows["/a.txt"].version + 7)]
            with pytest.raises(StaleSnapshot, match="moved"):
                await claim_rows(
                    session,
                    entry,
                    host.profile,
                    host.parameter_budget,
                    host.membership_budget,
                    stale,
                    side=entry.c.deleted_at.is_not(None),
                    assign={"version": entry.c.version + 1},
                    miss="moved",
                )
            await session.rollback()
        await storage.close()

    @pytest.mark.parametrize("claim", ["root", "covered key"])
    async def test_an_unverifiable_claim_classifies_instead_of_guessing(
        self, claim: str, tmp_path, monkeypatch
    ) -> None:
        """The root claim, and the hold on a covered target with a key, each refuse where no count can prove them."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/d/a.txt"), content="a")], parents=True)
        seen = vid_in(await storage.stat(path=Path("/d/a.txt")))
        dialect = storage._host.engine.sync_engine.dialect
        monkeypatch.setattr(dialect, "supports_sane_multi_rowcount", False)
        monkeypatch.setattr(dialect, "supports_sane_rowcount", False)
        if claim == "root":
            result = await storage.delete(path=Path("/d/a.txt"))
        else:
            batch = [Path("/d"), Path("/d/a.txt")]
            result = await storage.delete(paths=batch, if_vids={Path("/d/a.txt"): seen})
        assert result.success is False and result.errors[0].kind == ErrorKind.unsupported
        assert (await _rows(storage))["/d/a.txt"].deleted_at is None
        await storage.close()


class TestPurgeHardening:
    """The purge re-collects until empty and never doubles a chunk's binds."""

    async def test_purge_recollects_rows_committed_after_the_first_collection(self, tmp_path) -> None:
        # The stale-id-list orphan window: a row appearing between the
        # collect and the deletes must be removed by the second pass.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/d"))
        await storage.write(entries=[Entry(path=Path("/d/base.txt"), content="x")])
        host = storage._host
        tables = host.tables
        entry = tables.entry
        async with host.session_factory() as session:
            await session.connection(execution_options=op_execution_options(host.profile, writer=True))
            parent_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == "/d"))).scalar_one()

            async def straggler() -> None:
                clear("purge:post-collect")
                now = datetime.now(UTC)
                await session.execute(
                    insert(entry).values(
                        entry_id=str(ULID()),
                        parent_id=parent_id,
                        path="/d/straggler.txt",
                        name="straggler.txt",
                        kind="file",
                        version=1,
                        everyone_level=LEVEL_RANK["read_write"],
                        created_at=now,
                        updated_at=now,
                    )
                )

            with installed("purge:post-collect", straggler):
                await _purge(session, tables, host.profile, 1_000, subtree_filter(entry, "/d", host.profile), true())
            subtree = (entry.c.path == "/d") | entry.c.path.like("/d/%")
            remaining = (await session.execute(select(entry.c.path).where(subtree))).all()
            assert remaining == []
            await session.rollback()
        await storage.close()

    async def test_a_root_restored_mid_purge_misses_the_tombstone_proof(self, tmp_path) -> None:
        # The lost-update window: a rival restores the root between the
        # collect and the delete; the delete misses, the destroy redrives.
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await storage.write(entries=[Entry(path=Path("/d/f.txt"), content="x")], parents=True)
        assert (await storage.delete(path=Path("/d/f.txt"))).success is True
        host = storage._host
        tables = host.tables
        entry = tables.entry
        root_id = (await _rows(storage))["/d/f.txt"].id
        async with host.session_factory() as session:
            await session.connection(execution_options=op_execution_options(host.profile, writer=True))

            async def restored() -> None:
                clear("purge:post-collect")
                stmt = (
                    update(entry)
                    .where(entry.c.entry_id == root_id)
                    .values(deleted_at=None, trash_root_id=None, name_generation=0, version=entry.c.version + 1)
                )
                await session.execute(stmt)

            scope = entry.c.trash_root_id == root_id
            with installed("purge:post-collect", restored), pytest.raises(StaleSnapshot):
                await _purge(session, tables, host.profile, 1_000, scope, entry.c.deleted_at.is_not(None))
            await session.rollback()
        assert (await _rows(storage))["/d/f.txt"].deleted_at is not None
        assert await _count(storage, "content") == 1
        await storage.close()

    async def test_purge_statements_never_double_the_membership_chunk(self, tmp_path, monkeypatch) -> None:
        # Tiny budget → membership 16. Every purge DELETE must carry at
        # most one chunk of binds — the edges statement used to OR two
        # lists together, doubling past the tightest engine's cap.
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: 48))
        storage = DatabaseStorage(url=_url(tmp_path))
        paths = [Path(f"/d/f{i:02}.txt") for i in range(40)]
        written = await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True)
        assert written.success is True, written.errors
        tables = storage._host.tables
        entry = tables.entry
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            found = await session.execute(select(entry.c.entry_id).where(entry.c.path.like("/d/%")))
            ids = [row.entry_id for row in found]
            for eid in ids[:20]:
                await session.execute(
                    insert(tables.edges).values(
                        source_id=eid, target_id=str(ULID()), edge_type="ref", provenance="user"
                    )
                )
                await session.execute(
                    insert(tables.edges).values(
                        source_id=str(ULID()), target_id=eid, edge_type="ref", provenance="user"
                    )
                )
            await session.commit()
        assert (await storage.delete(path=Path("/d"))).success is True
        counts: list[int] = []

        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            if statement.lstrip().upper().startswith("DELETE"):
                counts.append(statement.count("?"))

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
        try:
            assert (await storage.destroy(path=Path("/.vfs/trash/d"))).success
        finally:
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        budget = membership_budget(storage._host.profile, 48)
        assert counts and max(counts) <= budget
        # 41 rows at chunk size 16 → three chunks through all six deletes.
        assert len(counts) >= 18
        await storage.close()


class TestTransferObservations:
    async def test_chained_moves_fall_back_to_the_pair_time_observation(self, tmp_path) -> None:
        # Pair 2 moves pair 1's destination away: the re-read finds no row
        # at /b, so pair 1's observation falls back to its captured values.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        result = await storage.move(
            operations=[
                ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt")),
                ResolvedPair(src=Path("/b.txt"), dest=Path("/c.txt")),
            ]
        )
        assert result.success is True
        first, second = result.rows
        assert str(first.path) == "/b.txt" and first.status == "created"
        assert str(second.path) == "/c.txt" and second.status == "created"
        assert (await storage.stat(path=Path("/b.txt"))).success is False
        assert (await storage.read(path=Path("/c.txt"))).rows[0].content == "x"
        await storage.close()


class TestTopologyOptionsStamping:
    """Every topology verb stamps the topology options, never the op pin."""

    async def test_topology_verbs_stamp_the_topology_execution_options(self, tmp_path, monkeypatch) -> None:
        calls: list[object] = []
        real = backend_module.topology_execution_options

        def spy(profile):
            calls.append(profile)
            return real(profile)

        monkeypatch.setattr(backend_module, "topology_execution_options", spy)
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")])
        assert (await storage.delete(path=Path("/a.txt"))).success
        await storage.write(entries=[Entry(path=Path("/b.txt"), content="x")])
        assert (await storage.move(operations=[ResolvedPair(src=Path("/b.txt"), dest=Path("/c.txt"))])).success
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/c.txt"), dest=Path("/d.txt"))])).success
        assert calls == [storage._host.profile] * 3
        await storage.close()


# ---------------------------------------------------------------------------
# Rights at the rows a delete or a destroy acts on
# ---------------------------------------------------------------------------

_EVES = {"/drop/e", "/drop/e/f.txt", "/drop/e/sub", "/drop/e/sub/g.txt"}
_LATE = "/drop/e/sub/late.txt"


class TestActedRowsAreJudged:
    """A row landed beneath a delete's root, or in a destroyed set, after the gate is judged before the verb acts."""

    @pytest.mark.parametrize("landed", ["/drop/e/late.txt", "/drop/e/sub/late.txt"], ids=["depth1", "depth2"])
    async def test_a_delete_redrives_over_a_landed_row_beyond_the_callers_rung(self, monkeypatch, landed) -> None:
        """Alice's row landed under eve's tree is never stamped with it: the delete runs again without it.

        Guards ``admit_beneath`` in ``delete_rows``: deleted, the
        descendant stamp tombstones alice's row in eve's delete. The depth-one
        node is a backstop, since a real rival bumps the root and trips its guard.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        root = await row_at(storage, "/drop/e")
        assert root is not None
        sessions = attempts(monkeypatch, storage)
        act = clearing("delete:post-collect", lambda: land(sessions[-1], storage._host.tables, landed, "alice", "add"))
        with installed("delete:post-collect", act):
            result = await storage.delete(path=Path("/drop/e"), authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        for path in _EVES:
            row = await row_at(storage, path)
            assert row is not None and row["deleted_at"] is not None
            assert row["trash_root_id"] == root["entry_id"]
        assert await row_at(storage, landed) is None

    async def test_a_destroy_redrives_over_a_row_that_joins_the_set_beyond_the_callers_rung(self, monkeypatch) -> None:
        """A row the system actor's rival adds to the set after the collect is judged before it is removed.

        Guards the judgment in ``_purge``'s later rounds: deleted, eve's destroy removes alice's closed row in
        one attempt. The rival writes on the attempt's own session, so the redrive drops it with that attempt.
        """
        storage, root = await _eves_deleted_set()
        sessions = attempts(monkeypatch, storage)
        rival = clearing("purge:post-collect", lambda: _join(sessions[-1], storage, root, "alice", "add"))
        with installed("purge:post-collect", rival):
            result = await storage.destroy(path=Path("/.vfs/trash/drop/e"), authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 2
        assert _trash_paths(_EVES) == {str(seen.path) for seen in result.rows}
        assert await paths_under(storage, "/drop/e") == set()

    async def test_a_cascade_off_delete_of_an_emptied_directory_runs_once(self, monkeypatch) -> None:
        """eve removes her emptied directory, which holds only alice's deleted file, in one attempt.

        Guards the ``if cascade`` on ``admit_beneath``: run without it, the
        second subtree judgment refuses a row the gate never judged, and the
        delete redrives into a retryable conflict that never clears.
        """
        storage = InMemoryStorage()
        await drop_world(storage)
        assert (await storage.write(entries=[Entry(path=Path("/drop/e/a.txt"), content="a")], authority=ALICE)).success
        assert (await storage.delete(path=Path("/drop/e/a.txt"), authority=ALICE)).success is True
        for path in ("/drop/e/f.txt", "/drop/e/sub"):
            assert (await storage.delete(path=Path(path), authority=EVE)).success is True
        sessions = attempts(monkeypatch, storage)
        result = await storage.delete(path=Path("/drop/e"), cascade=False, authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 1

    @pytest.mark.parametrize("verb", ["delete", "destroy"])
    async def test_a_landed_row_the_caller_may_act_on_rides_in_one_attempt(self, monkeypatch, verb: str) -> None:
        """The judgment refuses nothing the caller may do: eve's own late row rides with her tree."""
        if verb == "delete":
            storage = InMemoryStorage()
            await drop_world(storage)
            sessions = attempts(monkeypatch, storage)
            tables = storage._host.tables
            act = clearing("delete:post-collect", lambda: land(sessions[-1], tables, _LATE, "eve", "add"))
            with installed("delete:post-collect", act):
                result = await storage.delete(path=Path("/drop/e"), authority=EVE)
        else:
            storage, root = await _eves_deleted_set()
            sessions = attempts(monkeypatch, storage)
            act = clearing("purge:post-collect", lambda: _join(sessions[-1], storage, root, "eve", "read_write"))
            with installed("purge:post-collect", act):
                result = await storage.destroy(path=Path("/.vfs/trash/drop/e"), authority=EVE)
        assert result.success is True, result.errors
        assert len(sessions) == 1
        late = await row_at(storage, _LATE)
        if verb == "delete":
            assert late is not None and late["deleted_at"] is not None
        else:
            assert late is None


async def _eves_deleted_set() -> tuple[InMemoryStorage, str]:
    """eve's tree at ``/drop/e`` under the open posture, deleted by eve: one set a named caller may destroy."""
    storage = InMemoryStorage()
    eves = [Entry(path=Path("/drop/e/f.txt"), content="eve text\n"), Entry(path=Path("/drop/e/sub/g.txt"), content="g")]
    assert (await storage.write(entries=eves, parents=True, authority=EVE)).success is True
    assert (await storage.delete(path=Path("/drop/e"), authority=EVE)).success is True
    root = await row_at(storage, "/drop/e")
    assert root is not None
    return storage, root["entry_id"]


def _trash_paths(paths: set[str]) -> set[str]:
    return {"/.vfs/trash" + path for path in paths}


async def _join(session: AsyncSession, storage: InMemoryStorage, root: str, owner: str, level: GrantLevel) -> None:
    """Land a row at ``/drop/e/sub/late.txt`` and make it a member of the set *root* names: a rival's write."""
    entry = storage._host.tables.entry
    late = await land(session, storage._host.tables, _LATE, owner, level)
    tombstone = {"deleted_at": datetime.now(UTC), "trash_root_id": root, "name_generation": entry.c.id}
    await session.execute(update(entry).where(entry.c.entry_id == late).values(**tombstone))


class TestRequiredVid:
    """A delete or a restore that requires a vid costs what a plain one costs, and a stale one changes nothing."""

    @pytest.mark.parametrize(
        ("shape", "count"),
        # A cascade's count holds the seek for a live row left beneath its stamp;
        # each system delete adds 2 trash-history inserts (change + entries; 0 subjects).
        [("file", 6), ("cascade", 8), ("empty-without-cascade", 8)],
    )
    async def test_a_required_vid_adds_no_statement(self, shape: str, count: int, tmp_path) -> None:
        """Mutation guarded: a key that reads the row again, or binds itself into the claim."""
        storage = DatabaseStorage(url=_url(tmp_path))
        cascade = shape != "empty-without-cascade"
        for twin in ("p", "k"):
            if shape == "file":
                assert (await storage.write(entries=[Entry(path=Path(f"/{twin}.txt"), content="x")])).success
            elif shape == "cascade":
                entry = Entry(path=Path(f"/{twin}/a.txt"), content="x")
                assert (await storage.write(entries=[entry], parents=True)).success
            else:
                assert (await storage.mkdir(path=Path(f"/{twin}"))).success
        target = {"file": "/{}.txt", "cascade": "/{}", "empty-without-cascade": "/{}"}[shape]
        keyed = Path(target.format("k"))
        seen = vid_in(await storage.stat(path=keyed))
        await storage._host.settle_statistics()
        statements = recorded(storage)
        assert (await storage.delete(path=Path(target.format("p")), cascade=cascade)).success is True
        without = statements.verbs()
        statements.clear()
        assert (await storage.delete(path=keyed, cascade=cascade, if_vids={keyed: seen})).success is True
        assert statements.verbs() == without
        assert len(without) == count
        await storage.close()

    async def test_a_key_on_a_covered_target_adds_one_guarded_update(self, tmp_path) -> None:
        """Mutation guarded: a hold issued without a covered key, or once for each covered key."""
        storage = DatabaseStorage(url=_url(tmp_path))
        for twin in ("p", "r", "k"):
            entries = [Entry(path=Path(f"/{twin}/{name}.txt"), content="x") for name in ("a", "b")]
            assert (await storage.write(entries=entries, parents=True)).success
        seen = {name: vid_in(await storage.stat(path=Path(f"/k/{name}.txt"))) for name in ("a", "b")}
        root = vid_in(await storage.stat(path=Path("/r")))
        await storage._host.settle_statistics()
        statements = recorded(storage)

        def batch(twin: str) -> list[Path]:
            return [Path(path) for path in (f"/{twin}", f"/{twin}/a.txt", f"/{twin}/b.txt")]

        assert (await storage.delete(paths=batch("p"))).success is True
        without = statements.verbs()
        statements.clear()
        assert (await storage.delete(paths=batch("r"), if_vids={Path("/r"): root})).success is True
        assert statements.verbs() == without
        statements.clear()
        keyed = {Path(f"/k/{name}.txt"): vid for name, vid in seen.items()}
        assert (await storage.delete(paths=batch("k"), if_vids=keyed)).success is True
        assert Counter(statements.verbs()) - Counter(without) == Counter({"UPDATE": 1})
        assert len(statements.verbs()) == len(without) + 1
        await storage.close()

    @pytest.mark.parametrize("shape", ["file", "cascade", "empty-without-cascade"])
    async def test_a_stale_vid_issues_no_mutation_statement(self, shape: str, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        path = Path("/a.txt") if shape == "file" else Path("/d")
        if shape == "file":
            assert (await storage.write(entries=[Entry(path=path, content="x")])).success
        elif shape == "cascade":
            assert (await storage.write(entries=[Entry(path=Path("/d/a.txt"), content="x")], parents=True)).success
        else:
            assert (await storage.mkdir(path=path)).success
        stale = "0" * 20
        statements = recorded(storage)
        refused = await storage.delete(path=path, cascade=shape != "empty-without-cascade", if_vids={path: stale})
        assert [error.kind for error in refused.errors] == [ErrorKind.conflict]
        assert statements.mutations() == []
        await storage.close()

    async def test_a_restore_that_requires_a_vid_adds_no_statement(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        for name in ("p", "k"):
            assert (await storage.write(entries=[Entry(path=Path(f"/{name}.txt"), content="x")])).success
            assert (await storage.delete(path=Path(f"/{name}.txt"))).success
        tombstone = vid_in(await storage.stat(path=Path("/.vfs/trash/k.txt")))
        await storage._host.settle_statistics()
        statements = recorded(storage)
        assert (await storage.restore(path=Path("/p.txt"))).success is True
        without = statements.verbs()
        statements.clear()
        keyed = {Path("/k.txt"): tombstone}
        assert (await storage.restore(path=Path("/k.txt"), if_vids=keyed)).success is True
        assert statements.verbs() == without
        # The live side and the deleted side are read apart; a file restore skips the descendant set update
        # and adds 2 trash-history inserts (change + entries; 0 subjects under system).
        assert len(without) == 8
        assert (await storage.delete(path=Path("/k.txt"))).success
        statements.clear()
        refused = await storage.restore(path=Path("/k.txt"), if_vids=keyed)
        assert [error.kind for error in refused.errors] == [ErrorKind.conflict]
        assert statements.mutations() == []
        await storage.close()

    @pytest.mark.slow
    async def test_a_ten_thousand_target_delete_with_a_key_for_every_row_adds_no_statement(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        for name in ("p", "k"):
            entries = [Entry(path=Path(f"/{name}/f{i:05}.txt"), content="x") for i in range(10_000)]
            assert (await storage.write(entries=entries, parents=True)).success is True
        seen = vids_in(await storage.glob(patterns=("/k/*.txt",)))
        await storage._host.settle_statistics()
        statements = recorded(storage)
        plain = [Path(f"/p/f{i:05}.txt") for i in range(10_000)]
        assert (await storage.delete(paths=plain)).success is True
        without = statements.verbs()
        statements.clear()
        assert (await storage.delete(paths=list(seen), if_vids=seen)).success is True
        assert statements.verbs() == without
        await storage.close()


class TestDestroyAndRestoreJudgements:
    """Head pre-purge judgement, shared cutoff, restore_plan agreement, and refused proof read profile."""

    async def test_a_destroy_at_the_head_refuses_before_it_purges(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        assert (await storage.write(entries=[Entry(path=Path("/d/a.txt"), content="a")], parents=True)).success
        assert (await storage.write(entries=[Entry(path=Path("/d/b.txt"), content="b")], parents=True)).success
        assert (await storage.delete(path=Path("/d"))).success
        # Lower one member's label directly while posture stays open, and backdate deleted_at so the set is expired.
        entry = storage._host.tables.entry
        past = datetime.now(UTC) - timedelta(days=2)
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await session.execute(update(entry).where(entry.c.deleted_at.is_not(None)).values(deleted_at=past))
            await session.execute(
                update(entry).where(entry.c.path == "/d/b.txt").values(everyone_level=LEVEL_RANK["read"])
            )
            await session.commit()
        await storage._host.settle_statistics()
        statements = recorded(storage)
        result = await storage.destroy(path=Path(TRASH_ROOT), authority=ANN)
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.permission_denied, TRASH_ROOT)]
        assert "DELETE" not in statements.verbs()
        await storage.close()

    async def test_the_heads_read_and_the_purge_share_one_cutoff(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=30)
        assert (await storage.write(entries=[Entry(path=Path("/old.txt"), content="o")])).success
        assert (await storage.write(entries=[Entry(path=Path("/new.txt"), content="n")])).success
        assert (await storage.delete(path=Path("/old.txt"))).success
        assert (await storage.delete(path=Path("/new.txt"))).success
        pinned = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
        calls: list[int] = []

        def spy_cutoff(_instant: datetime, trash_days: int) -> datetime:
            calls.append(trash_days)
            return pinned

        monkeypatch.setattr(retention_module, "retention_cutoff", spy_cutoff)
        entry = storage._host.tables.entry
        # /old.txt sits before cutoff (expired, open); /new.txt sits after cutoff (unexpired, closed).
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await session.execute(
                update(entry).where(entry.c.path == "/old.txt").values(deleted_at=pinned - timedelta(seconds=1))
            )
            await session.execute(
                update(entry)
                .where(entry.c.path == "/new.txt")
                .values(deleted_at=pinned + timedelta(seconds=1), everyone_level=LEVEL_RANK["read"])
            )
            await session.commit()
        # Because /new.txt is after the shared cutoff, the head's retention purge skips it and removes only /old.txt.
        result = await storage.destroy(path=Path(TRASH_ROOT), authority=ANN)
        assert result.success is True, result.errors
        assert calls == [30, 365]
        assert [str(r.path) for r in result.rows] == ["/.vfs/trash/old.txt"]
        assert await row_at(storage, "/old.txt") is None
        assert await row_at(storage, "/new.txt") is not None
        # Once the shared cutoff moves past /new.txt, the purge's rights check meets it and refuses before purging.
        calls.clear()
        pinned = datetime(2026, 6, 1, 12, 0, 5, tzinfo=UTC)
        refused = await storage.destroy(path=Path(TRASH_ROOT), authority=ANN)
        assert calls == [30]
        assert [(e.kind, e.path) for e in refused.errors] == [(ErrorKind.permission_denied, TRASH_ROOT)]
        assert await row_at(storage, "/new.txt") is not None
        await storage.close()

    async def test_a_restore_plan_and_the_verb_agree(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        system = Authority.system()
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success
        assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")], authority=system)).success
        assert (await storage.write(entries=[Entry(path=Path("/b.txt"), content="b")], authority=system)).success
        assert (await storage.write(entries=[Entry(path=Path("/c.txt"), content="c")], authority=system)).success
        assert (await storage.grant(path=Path("/a.txt"), principal="ann", level="read_write", authority=system)).success
        assert (await storage.grant(path=Path("/b.txt"), principal="ann", level="read", authority=system)).success
        assert (await storage.delete(path=Path("/a.txt"), authority=system)).success
        assert (await storage.delete(path=Path("/b.txt"), authority=system)).success
        assert (await storage.delete(path=Path("/c.txt"), authority=system)).success
        stale = "0" * 20
        cases: list[tuple[Authority, dict[str, Any]]] = [
            (ANN, {"path": Path("/a.txt")}),
            (ANN, {"path": Path("/b.txt")}),
            (ANN, {"path": Path("/c.txt")}),
            (ANN, {"path": Path("/missing.txt")}),
            (ANN, {"paths": [Path("/b.txt"), Path("/a.txt")], "if_vids": {Path("/a.txt"): stale}}),
            (ANN, {"paths": [Path("/a.txt"), Path("/b.txt")], "if_vids": {Path("/a.txt"): stale}}),
            (Authority.anonymous(), {"path": Path("/a.txt")}),
        ]
        for who, kwargs in cases:
            async with storage._host.session_factory() as session:
                judged = await judge_restore(session, storage._host, storage._gate, who, **kwargs)
            actual = await storage.restore(**kwargs, authority=who)
            if actual.success:
                assert judged.refusals == ()
                assert (
                    judged.plan is not None
                    and judged.plan.judged is not None
                    and len(judged.plan.judged.claims) == len(actual.rows)
                )
                # Put back into trash so later cases see the same state.
                assert (await storage.delete(path=Path("/a.txt"), authority=system)).success
            else:
                expected = [(e.kind, e.path, e.severity, e.message, e.retryable) for e in actual.errors]
                got = [(e.kind, e.path, e.severity, e.message, e.retryable) for e in judged.refusals]
                assert got == expected
        await storage.close()

    async def test_a_refused_restore_proof_grows_by_four_reads_a_target(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        system = Authority.system()
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success
        paths = [Path(f"/hidden/f{i:02}.txt") for i in range(10)]
        assert (
            await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True, authority=system)
        ).success
        assert (await storage.delete(paths=paths, authority=system)).success
        # Warm ANN's rights cache first.
        assert (await storage.stat(path=Path("/hidden/f00.txt"), authority=ANN)).success is False
        await storage._host.settle_statistics()
        statements = recorded(storage)

        proof_one = await storage.admits(RestoreCall(paths=paths[:1]), authority=ANN)
        assert [e.kind for e in proof_one.errors] == [ErrorKind.not_found]
        proof_one_count = len(statements.verbs())

        statements.clear()
        verb_one = await storage.restore(paths=paths[:1], authority=ANN)
        assert [e.kind for e in verb_one.errors] == [ErrorKind.not_found]
        verb_one_count = len(statements.verbs())

        statements.clear()
        proof_ten = await storage.admits(RestoreCall(paths=paths), authority=ANN)
        assert [e.kind for e in proof_ten.errors] == [ErrorKind.not_found] * 10
        proof_ten_count = len(statements.verbs())

        assert proof_one_count == 8
        assert proof_ten_count == 44
        assert proof_ten_count - proof_one_count == 36
        assert proof_one_count == verb_one_count - 2
        await storage.close()


async def _assert_room_overwrite_records_attested_proof(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[Entry(path=Path("/shared.txt"), content="v1")])).success is True
    edge_svc = authority_from_token(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
    assert isinstance(edge_svc, Authority)
    room = authority_from_attestation(edge_svc, ["b", "a", "a"])
    assert isinstance(room, Authority)

    assert (await storage.write(entries=[Entry(path=Path("/shared.txt"), content="v2")], authority=edge_svc)).success
    assert (await storage.write(entries=[Entry(path=Path("/shared.txt"), content="v3")], authority=room)).success
    # Identical rewrite mints zero additional version rows.
    assert (await storage.write(entries=[Entry(path=Path("/shared.txt"), content="v3")], authority=room)).success

    rows = await _versions(storage, "/shared.txt")
    assert len(rows) == 3
    assert rows[0]["provenance"] == "system"
    assert rows[0]["actor"] == "system"
    assert rows[0]["subjects"] == []
    assert rows[1]["provenance"] == "edge"
    assert rows[1]["actor"] == "bridge"
    assert rows[1]["source_identity"] == "bridge"
    assert rows[1]["subjects"] == ["bridge"]
    assert rows[2]["provenance"] == "attested"
    assert rows[2]["actor"] == "bridge"
    assert rows[2]["source_identity"] == "bridge"
    assert rows[2]["subjects"] == ["a", "b"]


async def test_room_overwrite_records_attested_proof_and_only_its_members(tmp_path: Any) -> None:
    """Overwriting once as the edge service and once as an attested room records exact provenance and subjects."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await _assert_room_overwrite_records_attested_proof(storage)
    finally:
        await storage.close()


@pytest.mark.postgres
async def test_room_overwrite_records_attested_proof_and_only_its_members_postgres() -> None:
    """PostgreSQL leg: attested room overwrite records provenance='attested' and only its attested members."""
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await _assert_room_overwrite_records_attested_proof(storage)


class _TxLog:
    """Per-transaction SQL statements recorded on a SQLite engine, excluding control and statistics statements."""

    def __init__(self, storage: DatabaseStorage) -> None:
        self._storage = storage
        self._engine = storage._host.engine.sync_engine
        self._active: dict[int, list[tuple[str, Any]]] = {}
        self.committed: list[list[tuple[str, Any]]] = []
        self.rolled_back: list[list[tuple[str, Any]]] = []

    def _on_begin(self, conn: Any) -> None:
        self._active[id(conn)] = []

    def _on_exec(
        self, conn: Any, _cursor: Any, statement: str, parameters: Any, _context: Any, _executemany: bool
    ) -> None:
        stripped = statement.lstrip()
        if stripped.startswith(_CONTROL) or is_statistics_statement(stripped):
            return
        bucket = self._active.setdefault(id(conn), [])
        bucket.append((stripped, parameters))

    def _on_commit(self, conn: Any) -> None:
        stmts = self._active.pop(id(conn), [])
        if stmts:
            self.committed.append(stmts)

    def _on_rollback(self, conn: Any) -> None:
        stmts = self._active.pop(id(conn), [])
        if stmts:
            self.rolled_back.append(stmts)

    def __enter__(self) -> _TxLog:
        event.listen(self._engine, "begin", self._on_begin)
        event.listen(self._engine, "before_cursor_execute", self._on_exec)
        event.listen(self._engine, "commit", self._on_commit)
        event.listen(self._engine, "rollback", self._on_rollback)
        return self

    def __exit__(self, *exc: object) -> None:
        event.remove(self._engine, "begin", self._on_begin)
        event.remove(self._engine, "before_cursor_execute", self._on_exec)
        event.remove(self._engine, "commit", self._on_commit)
        event.remove(self._engine, "rollback", self._on_rollback)

    async def __aenter__(self) -> _TxLog:
        return self.__enter__()

    async def __aexit__(self, *exc: object) -> None:
        await self._storage._host.settle_statistics()
        self.__exit__(*exc)


def _split_retention_txs(
    committed: list[list[tuple[str, Any]]],
) -> tuple[list[list[tuple[str, Any]]], list[list[tuple[str, Any]]]]:
    """Split committed transactions into retention slices (first stmt locks vfs_lock) and replay reclaims."""
    slices = [tx for tx in committed if tx and "vfs_lock" in tx[0][0]]
    replays = [tx for tx in committed if tx and "vfs_replay" in tx[0][0]]
    return slices, replays


async def _seed_expired_files(storage: DatabaseStorage, count: int, *, prefix: str = "f") -> list[Path]:
    """Write and delete *count* files in one batch each so they sit as expired roots (with trash_days=0)."""
    paths = [Path(f"/{prefix}{i:04d}.txt") for i in range(count)]
    entries = [Entry(path=p, content=f"body-{i}") for i, p in enumerate(paths)]
    assert (await storage.write(entries=entries)).success is True
    assert (await storage.delete(paths=paths)).success is True
    return paths


def _pin_budget(monkeypatch: pytest.MonkeyPatch, budget: int) -> None:
    """Pin EngineHost.membership_budget to *budget* for the duration of one test."""
    monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: budget))


class TestRetentionSlices:
    """Sliced trash retention: bounded transactions, covering plans, fault tolerance, and rebuild integration."""

    async def test_a_pass_opens_one_transaction_per_slice(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 300)
        await storage._host.settle_statistics()
        _pin_budget(monkeypatch, 100)
        async with _TxLog(storage) as log:
            result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True and len(result.rows) == 300
        slices, replays = _split_retention_txs(log.committed)
        # 3 roots slices (100 + 100 + 100) + 3 empty orphan phases (content, blobs, versions) + 1 empty history phase.
        assert len(slices) == 7
        assert [len(tx) for tx in slices[3:]] == [2, 2, 2, 3]
        assert len(replays) == 2
        await storage.close()

    async def test_every_statement_of_a_pass_stays_within_one_budget(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 300)
        host = storage._host
        tables = host.tables
        aged = datetime.now(UTC) - timedelta(hours=25)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            for _ in range(150):
                await conn.execute(insert(tables.content).values(entry_id=str(ULID()), created_at=aged, content="c"))
                await conn.execute(insert(tables.blobs).values(entry_id=str(ULID()), created_at=aged, data=b"b"))
                await conn.execute(
                    insert(tables.versions).values(
                        entry_id=str(ULID()),
                        version_number=1,
                        payload_kind="snapshot",
                        content_hash="a" * 64,
                        lines=1,
                        size_bytes=1,
                        created_at=aged,
                        source="text",
                        content="v",
                    )
                )
            await session.commit()
        await host.settle_statistics()
        budget = 100
        _pin_budget(monkeypatch, budget)
        async with _TxLog(storage) as log:
            result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True and len(result.rows) == 300
        slices, _ = _split_retention_txs(log.committed)
        assert len(slices) >= 10
        for tx in slices:
            for sql, params in tx:
                if "LIMIT ?" in sql:
                    # Look-ahead limit is budget + 1 on roots/orphans, or 1/2 on history peek/guard.
                    assert isinstance(params, (list, tuple))
                    if "vfs_trash_history" in sql:
                        assert any(v in (1, 2) for v in params if isinstance(v, int))
                    else:
                        assert any(v == budget + 1 for v in params if isinstance(v, int))
                if " IN (" in sql:
                    # Every IN (...) membership list stays within budget keys.
                    in_part = sql.split(" IN (", 1)[1].split(")", 1)[0]
                    assert in_part.count("?") <= budget, sql
        await storage.close()

    async def test_a_slice_costs_the_same_statements_at_any_garbage_size(self, tmp_path, monkeypatch) -> None:
        async def first_slice_cost(count: int, sub: str) -> int:
            sub_dir = tmp_path / sub
            sub_dir.mkdir()
            storage = DatabaseStorage(url=_fresh_url(sub_dir), trash_days=0)
            await _seed_expired_files(storage, count)
            await storage._host.settle_statistics()
            _pin_budget(monkeypatch, 100)
            async with _TxLog(storage) as log:
                result = await storage.destroy(path=Path("/.vfs/trash"))
            await storage._host.settle_statistics()
            assert result.success is True and len(result.rows) == count
            slices, _ = _split_retention_txs(log.committed)
            await storage.close()
            return len(slices[0])

        assert await first_slice_cost(300, "small") == await first_slice_cost(1_000, "large")

    async def test_a_root_set_larger_than_the_budget_is_destroyed_in_one_slice(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        entries = [Entry(path=Path(f"/big/f{i:04d}.txt"), content=f"v{i}") for i in range(250)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        assert (await storage.delete(path=Path("/big"))).success is True
        await storage._host.settle_statistics()
        _pin_budget(monkeypatch, 100)
        async with _TxLog(storage) as log:
            result = await storage.destroy(path=Path("/.vfs/trash"))
        await storage._host.settle_statistics()
        assert result.success is True
        assert [str(r.path) for r in result.rows] == ["/.vfs/trash/big"]
        slices, _ = _split_retention_txs(log.committed)
        # 1 roots slice for the whole 251-row delete set + 3 empty orphan slices + 1 empty history slice.
        assert len(slices) == 5
        entry_deletes = [sql for sql, _ in slices[0] if sql.startswith("DELETE FROM vfs_entries")]
        assert len(entry_deletes) == 3
        for table_name in ("content", "blobs", "versions", "chunks", "edges"):
            assert await _count(storage, table_name) == 0
        # Only root "/" remains in vfs_entries.
        assert list((await _rows(storage)).keys()) == ["/"]
        await storage.close()

    async def test_a_root_deleted_during_a_pass_waits_for_the_next_pass(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 4)
        assert (await storage.write(entries=[Entry(path=Path("/during.txt"), content="late")])).success is True
        _pin_budget(monkeypatch, 2)

        async def delete_during() -> None:
            clear("retention:after-slice")
            assert (await storage.delete(path=Path("/during.txt"))).success is True

        with installed("retention:after-slice", delete_during):
            first = await storage.destroy(path=Path("/.vfs/trash"))
        assert first.success is True and len(first.rows) == 4
        remaining = await storage.ls(path=Path("/.vfs/trash"))
        assert [str(r.path) for r in remaining.rows] == ["/.vfs/trash/during.txt"]
        second = await storage.destroy(path=Path("/.vfs/trash"))
        assert second.success is True and [str(r.path) for r in second.rows] == ["/.vfs/trash/during.txt"]
        await storage.close()

    async def test_a_pass_answers_slice_by_slice_and_by_trash_path_within_a_slice(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        names = ["/z.txt", "/a.txt", "/m.txt", "/b.txt"]
        assert (await storage.write(entries=[Entry(path=Path(n), content=n) for n in names])).success is True
        for name in names:
            assert (await storage.delete(path=Path(name))).success is True
        # Pin distinct deleted_at timestamps so slice 1 gets (/z.txt, /a.txt) and slice 2 gets (/m.txt, /b.txt).
        base = datetime(2026, 1, 1, tzinfo=UTC)
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            for idx, name in enumerate(names):
                await conn.execute(
                    update(entry).where(entry.c.path == name).values(deleted_at=base + timedelta(seconds=idx))
                )
            await session.commit()
        _pin_budget(monkeypatch, 2)
        result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True
        assert [str(r.path) for r in result.rows] == [
            "/.vfs/trash/a.txt",
            "/.vfs/trash/z.txt",
            "/.vfs/trash/b.txt",
            "/.vfs/trash/m.txt",
        ]
        await storage.close()

    async def test_a_pass_cancelled_between_slices_keeps_whole_slices(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 6)
        _pin_budget(monkeypatch, 2)
        reached = asyncio.Event()
        gate = asyncio.Event()

        async def pause_between() -> None:
            clear("retention:after-slice")
            reached.set()
            await gate.wait()

        with installed("retention:after-slice", pause_between):
            task = asyncio.create_task(storage.destroy(path=Path("/.vfs/trash")))
            await reached.wait()
            task.cancel()
            gate.set()
            with pytest.raises(asyncio.CancelledError):
                await task
        # First slice (2 roots) stayed committed; remaining 4 roots are whole with bodies.
        remaining = await storage.ls(path=Path("/.vfs/trash"))
        assert len(remaining.rows) == 4
        assert await _count(storage, "content") == 4
        resumed = await storage.destroy(path=Path("/.vfs/trash"))
        assert resumed.success is True and len(resumed.rows) == 4
        assert await _count(storage, "content") == 0
        await storage.close()

    async def test_no_statement_the_pass_adds_scans_a_table_on_sqlite(self, tmp_path, monkeypatch) -> None:
        db_file = tmp_path / "plan.db"
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{db_file}", trash_days=0, history_days=0)
        await _seed_expired_files(storage, 5)
        # Seed live files + edges so SQLite's planner sees populated tables for every table touched.
        live_entries = [Entry(path=Path(f"/keep_{i}.txt"), content=f"live-{i}") for i in range(10)]
        assert (await storage.write(entries=live_entries)).success is True
        edges = [
            Edge(source=Path(f"/keep_{i}.txt"), target=Path(f"/keep_{(i + 1) % 10}.txt"), edge_type="ref")
            for i in range(10)
        ]
        assert (await storage.mkedge(edges=edges)).success is True
        host = storage._host
        tables = host.tables
        aged = datetime.now(UTC) - timedelta(hours=25)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            for idx in range(5):
                cid, bid, vid = str(ULID()), str(ULID()), str(ULID())
                await conn.execute(insert(tables.content).values(entry_id=cid, created_at=aged, content="c"))
                await conn.execute(insert(tables.blobs).values(entry_id=bid, created_at=aged, data=b"b"))
                for ver in (1, 2):
                    await conn.execute(
                        insert(tables.versions).values(
                            entry_id=vid,
                            version_number=ver,
                            payload_kind="snapshot",
                            content_hash="a" * 64,
                            lines=1,
                            size_bytes=1,
                            created_at=aged,
                            source="text",
                            content=f"v{ver}",
                        )
                    )
                await conn.execute(
                    insert(tables.version_subjects).values(entry_id=vid, version_number=1, principal_id="alice")
                )
                change = trash_history_module.change_row("delete", ANN, aged + timedelta(seconds=idx))
                chid = str(change["change_id"])
                await trash_history_module.record(
                    session,
                    tables,
                    change,
                    trash_history_module.subject_rows(chid, ANN),
                    trash_history_module.file_rows(
                        chid, [{"entry_id": str(ULID()), "kind": "file", "path": f"/aged_{idx}.txt"}]
                    ),
                )
            await session.commit()
        # The plans below are judged on statistics of the seeded tables: one analysis lands here, and none
        # starts inside the pass, where it would record a table of one or two rows, which SQLite scans.
        host.request_analysis()
        await host.settle_statistics()
        monkeypatch.setattr(host, "request_analysis", lambda: None)
        monkeypatch.setattr(retention_module, "HISTORY_SLICE_LIMIT", 2)
        _pin_budget(monkeypatch, 2)
        async with _TxLog(storage) as log:
            result = await storage.destroy(path=Path("/.vfs/trash"))
        assert result.success is True and len(result.rows) == 5
        slices, _ = _split_retention_txs(log.committed)
        assert len(slices) >= 12
        conn = sqlite3.connect(db_file)
        try:
            checked = 0
            keyed_searches = 0
            history_deletes = 0
            for tx in slices:
                for sql, params in tx:
                    # Inspect the roots selector, all orphan-phase statements, and history-phase selects/deletes.
                    is_history_delete = "vfs_trash_history" in sql and sql.startswith("DELETE")
                    is_added = (
                        sql.startswith("SELECT")
                        or "vfs_content" in sql
                        or "vfs_blobs" in sql
                        or "vfs_versions" in sql
                        or "vfs_version_subjects" in sql
                        or is_history_delete
                    )
                    if not is_added:
                        continue
                    checked += 1
                    if is_history_delete:
                        history_deletes += 1
                    plan_rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
                    details = [row[3] for row in plan_rows]
                    assert not any("USE TEMP B-TREE" in d for d in details), (sql, details)
                    for detail in details:
                        if detail.startswith("SCAN "):
                            assert "USING COVERING INDEX" in detail, (sql, details)
                    if "WHERE " in sql:
                        assert any("SEARCH " in d and ("INDEX" in d or "PRIMARY KEY" in d) for d in details), (
                            sql,
                            details,
                        )
                        keyed_searches += 1
            assert checked >= 25 and keyed_searches >= 20 and history_deletes >= 6
        finally:
            conn.close()
        await storage.close()

    async def test_the_loop_runs_the_same_slices_for_a_caller_that_is_not_the_verb(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 4)
        await storage._host.settle_statistics()
        _pin_budget(monkeypatch, 2)
        advisory = classified(ErrorKind.internal, severity=Severity.warning, detail="held advisory")
        storage._host._advisories.append(advisory)
        top_options = topology_execution_options(storage._host.profile)
        async with _TxLog(storage) as direct_log:
            direct = await retention_module.run_retention(
                lambda fn: storage._mutate("destroy", fn, top_options, Rows[Change]),
                storage._host.tables,
                storage._host.profile,
                storage._host.membership_budget,
                authority=Authority.system(),
                mint=storage._host.mint,
                instant=datetime.now(UTC),
            )
        await storage._host.settle_statistics()
        assert direct.result.success is True and len(direct.result.rows) == 4
        # Direct run_retention leaves held advisories untouched.
        assert list(storage._host._advisories) == [advisory]
        assert direct.result.errors == []
        direct_slices, _ = _split_retention_txs(direct_log.committed)

        # Re-seed 4 roots, re-plant the advisory right before destroy(), and verify it is taken once.
        await _seed_expired_files(storage, 4, prefix="g")
        await storage._host.settle_statistics()
        storage._host._advisories.append(advisory)
        async with _TxLog(storage) as verb_log:
            verb = await storage.destroy(path=Path("/.vfs/trash"))
        await storage._host.settle_statistics()
        assert verb.success is True and len(verb.rows) == 4
        assert [e.message for e in verb.errors] == [advisory.message]
        assert list(storage._host._advisories) == []
        verb_slices, _ = _split_retention_txs(verb_log.committed)
        assert len(verb_slices) == len(direct_slices)
        await storage.close()

    async def test_a_retention_past_the_representable_past_expires_nothing(self, tmp_path) -> None:
        earliest = datetime.min.replace(tzinfo=UTC)
        aware = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
        naive = aware.replace(tzinfo=None)
        assert retention_module.retention_cutoff(naive, 10) == aware - timedelta(days=10)
        assert retention_module.retention_cutoff(aware, 800_000) == earliest
        assert retention_module.retention_cutoff(aware, 10**9) == earliest
        assert retention_module.retention_cutoff(earliest, 0) == earliest
        assert retention_module.retention_cutoff(earliest, 1) == earliest
        pre_epoch = datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=5)))
        assert retention_module.retention_cutoff(pre_epoch, 0) == earliest
        with pytest.raises(ValueError, match="non-negative"):
            retention_module.retention_cutoff(aware, -1)

        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=800_000)
        assert (await storage.write(entries=[Entry(path=Path("/keep.txt"), content="keep")])).success is True
        assert (await storage.delete(path=Path("/keep.txt"))).success is True
        await storage._host.settle_statistics()
        async with _TxLog(storage) as log:
            result = await storage.destroy(path=Path("/.vfs/trash"))
        await storage._host.settle_statistics()
        assert result.success is True and result.rows == ()
        slices, _ = _split_retention_txs(log.committed)
        assert not any(sql.startswith("DELETE") for tx in slices for sql, _ in tx)
        assert [str(r.path) for r in (await storage.ls(path=Path("/.vfs/trash"))).rows] == ["/.vfs/trash/keep.txt"]
        await storage.close()

    async def test_a_slice_in_doubt_ends_the_pass_and_the_next_call_reports_only_what_it_destroys(
        self, tmp_path, monkeypatch
    ) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 6)
        _pin_budget(monkeypatch, 2)
        real_commit = backend_module.commit
        calls = 0

        async def doubtful_second(session: AsyncSession, profile: Any, dialect: Any) -> None:
            nonlocal calls
            calls += 1
            await real_commit(session, profile, dialect)
            if calls == 2:
                raise CommitInDoubt("destroy")

        monkeypatch.setattr(backend_module, "commit", doubtful_second)
        first = await storage.destroy(path=Path("/.vfs/trash"))
        assert first.success is False
        assert [e.kind for e in first.errors] == [ErrorKind.in_doubt]
        # Only slice 1's 2 rows are reported; slice 2 is in doubt so reports zero rows.
        assert len(first.rows) == 2

        # Restore normal commit; slice 2 had actually committed, so the next call destroys only the remaining 2.
        monkeypatch.setattr(backend_module, "commit", real_commit)
        second = await storage.destroy(path=Path("/.vfs/trash"))
        assert second.success is True and len(second.rows) == 2
        assert (await storage.ls(path=Path("/.vfs/trash"))).rows == ()
        await storage.close()

    async def test_a_pass_that_ends_early_reclaims_no_replay_row(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 4)
        # Write one keyed call and age its replay row so it is expired.
        keyed = await storage.write(entries=[Entry(path=Path("/live.txt"), content="x")], request_key="req-expired-1")
        assert keyed.success is True
        tables = storage._host.tables
        expired = datetime.now(UTC) - timedelta(hours=48)
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(update(tables.replays).values(expires_at=expired))
            await conn.execute(update(tables.replay_pages).values(expires_at=expired))
            await session.commit()

        _pin_budget(monkeypatch, 2)

        async def lower_posture() -> None:
            clear("retention:after-slice")
            assert (await storage.set_posture(path=Path("/"), posture="read", authority=Authority.system())).success

        with installed("retention:after-slice", lower_posture):
            stopped = await storage.destroy(path=Path("/.vfs/trash"), authority=ANN)
        assert stopped.success is False and len(stopped.rows) == 2
        assert await _count(storage, "replays") == 1
        assert await _count(storage, "replay_pages") >= 1

        # Full system pass finishes remaining roots AND reclaims the expired replay row.
        finished = await storage.destroy(path=Path("/.vfs/trash"), authority=Authority.system())
        assert finished.success is True and len(finished.rows) == 2
        assert await _count(storage, "replays") == 0
        assert await _count(storage, "replay_pages") == 0
        await storage.close()

    async def test_rebuild_empties_expired_trash_automatically_and_reports_retention(
        self, tmp_path, monkeypatch
    ) -> None:
        # 1. Expired roots and aged orphans are emptied by rebuild() and reported on Maintenance.retention.
        auto_dir = tmp_path / "auto"
        auto_dir.mkdir()
        storage = DatabaseStorage(url=_fresh_url(auto_dir), trash_days=0)
        assert (await storage.write(entries=[Entry(path=Path("/gone.txt"), content="bye")])).success is True
        assert (await storage.write(entries=[Entry(path=Path("/keep.txt"), content="stay")])).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        orphan_id = str(ULID())
        aged = datetime.now(UTC) - timedelta(hours=25)
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(
                insert(storage._host.tables.content).values(entry_id=orphan_id, created_at=aged, content="orphan")
            )
            await session.commit()

        rebuilt = await storage.rebuild()
        assert rebuilt.success is True
        assert isinstance(rebuilt.retention, RetentionReport)
        assert rebuilt.retention.destroyed == 1
        assert rebuilt.retention.orphans_reclaimed == 1
        assert rebuilt.retention.ran_at.tzinfo == UTC
        assert (await storage.ls(path=Path("/.vfs/trash"))).rows == ()

        # 2. refresh() does not run retention and leaves retention as None.
        refreshed = await storage.refresh()
        assert refreshed.success is True and refreshed.retention is None

        # 3. Lease loss mid-retention stops between slices and reports lease-lost with retention=None.
        await _seed_expired_files(storage, 4, prefix="lease")
        _pin_budget(monkeypatch, 2)
        monkeypatch.setattr(maintenance_module, "INDEX_LEASE_HEARTBEAT_SECONDS", 0.01)
        beat_lost = asyncio.Event()
        real_heartbeat = maintenance_module.heartbeat_index_lease

        async def watch_heartbeat(session: AsyncSession, tables: Any, token: str) -> Any:
            ans = await real_heartbeat(session, tables, token)
            if not ans.success:
                beat_lost.set()
            return ans

        monkeypatch.setattr(maintenance_module, "heartbeat_index_lease", watch_heartbeat)

        async def steal_lease() -> None:
            clear("retention:after-slice")
            async with writer_engine(storage._host.engine).begin() as conn:
                await conn.execute(
                    update(storage._host.tables.index_state).values(lease_holder="RIVAL", lease_heartbeat=0)
                )
            await beat_lost.wait()
            # Yield one loop turn so _beat_index_lease sets the lost event after heartbeat_index_lease returns.
            await asyncio.sleep(0.01)

        with installed("retention:after-slice", steal_lease):
            lost_result = await storage.rebuild()
        assert lost_result.success is False
        assert lost_result.retention is None
        assert maintenance_module.lease_lost(lost_result)
        # First slice (2 roots) committed; remaining 2 stay in trash.
        assert len((await storage.ls(path=Path("/.vfs/trash"))).rows) == 2

        # 4. A failed retention slice inside rebuild returns success=False and retention=None.
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(update(storage._host.tables.index_state).values(lease_holder=None, lease_heartbeat=None))
        monkeypatch.setattr(maintenance_module, "heartbeat_index_lease", real_heartbeat)
        monkeypatch.setattr(maintenance_module, "INDEX_LEASE_HEARTBEAT_SECONDS", 60.0)
        real_run_retention = backend_module.run_retention

        async def fail_retention(*args: Any, **kwargs: Any) -> retention_module.RetentionOutcome:
            return retention_module.RetentionOutcome(
                Rows[Change](ops=("destroy",), errors=[classified(ErrorKind.unavailable, detail="slice failed")]),
                0,
            )

        monkeypatch.setattr(backend_module, "run_retention", fail_retention)
        failed_rebuild = await storage.rebuild()
        assert failed_rebuild.success is False and failed_rebuild.retention is None
        monkeypatch.setattr(backend_module, "run_retention", real_run_retention)
        await storage.close()

        # 5. Unexpired deleted files retain chunks, postings, and edges across rebuild so /.vfs/trash grep works.
        retained_dir = tmp_path / "retained"
        retained_dir.mkdir()
        retained = DatabaseStorage(url=_url(retained_dir), trash_days=90)
        assert (
            await retained.write(
                entries=[
                    Entry(path=Path("/live.txt"), content="keep needle\n"),
                    Entry(path=Path("/trashed.txt"), content="unique_trash_token\n"),
                ]
            )
        ).success is True
        assert (
            await retained.mkedge(edges=[Edge(source=Path("/live.txt"), target=Path("/trashed.txt"), edge_type="ref")])
        ).success is True
        assert (await retained.rebuild()).success is True
        assert (await retained.delete(path=Path("/trashed.txt"))).success is True
        after_delete = await retained.rebuild()
        assert after_delete.success is True
        assert isinstance(after_delete.retention, RetentionReport) and after_delete.retention.destroyed == 0
        # Derived rows (chunks and edges) stay on the deleted file until destroyed, and trash-scoped grep matches it.
        trashed_id = (await _rows(retained))["/trashed.txt"].id
        tables = retained._host.tables
        async with retained._host.session_factory() as session:
            trashed_chunks = (
                await session.execute(select(func.count()).where(tables.chunks.c.entry_id == trashed_id))
            ).scalar_one()
            ref_edges = (
                await session.execute(
                    select(func.count()).where(
                        tables.edges.c.target_id == trashed_id, tables.edges.c.edge_type == "ref"
                    )
                )
            ).scalar_one()
        assert trashed_chunks >= 1
        assert ref_edges == 1
        hits = await retained.grep(pattern="unique_trash_token", globs=("/.vfs/trash/**",))
        assert hits.success is True and [str(h.path) for h in hits.rows] == ["/.vfs/trash/trashed.txt"]
        await retained.close()

    async def test_orphan_reclaim_guards_stale_snapshot_and_gate_refusal(self, tmp_path, monkeypatch) -> None:
        """Guards StaleSnapshot on lost orphan rows mid-delete, gate refusals, and non-orphan windows."""
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/live.txt"), content="present")])).success is True
        host = storage._host
        tables = host.tables
        aged = datetime.now(UTC) - timedelta(hours=25)
        orphan_id = str(ULID.from_timestamp((datetime.now(UTC) + timedelta(seconds=10)).timestamp()))
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(insert(tables.content).values(entry_id=orphan_id, created_at=aged, content="old"))
            await session.commit()

        # 1. Gate refusal short-circuits reclaim_orphans.
        async with host.session_factory() as session:
            await begin_as_writer(session)

            async def refuse_gate(_session: AsyncSession) -> list[ResultError]:
                return [classified(ErrorKind.permission_denied, Path("/.vfs/trash"))]

            refused, mark, count = await retention_module.reclaim_orphans(
                session,
                tables,
                host.profile,
                host.membership_budget,
                "content",
                path=Path("/.vfs/trash"),
                fence=datetime.now(UTC) - timedelta(hours=24),
                after=None,
                limit=10,
                open_only=False,
                gate=refuse_gate,
            )
            assert refused.success is False and mark is None and count == 0
            await session.rollback()

        # 2. Window containing only live entries returns empty without touching them.
        live_id = (await _rows(storage))["/live.txt"].id
        assert live_id < orphan_id
        async with host.session_factory() as session:
            await begin_as_writer(session)
            res, next_mark, count = await retention_module.reclaim_orphans(
                session,
                tables,
                host.profile,
                host.membership_budget,
                "content",
                path=Path("/.vfs/trash"),
                fence=datetime.now(UTC) - timedelta(hours=24),
                after=None,
                limit=1,
                open_only=False,
            )
            assert res.success is True and res.errors == [] and next_mark is not None and count == 0
            await session.rollback()

        # 3. StaleSnapshot raised if a guarded orphan delete removes fewer rows than expected.
        class _ShortDeleteSession:
            def __init__(self, real: AsyncSession) -> None:
                self._real = real

            async def execute(self, stmt: Any, *args: Any, **kwargs: Any) -> Any:
                if getattr(stmt, "is_delete", False):
                    return type("_Cursor", (), {"rowcount": 0})()
                return await self._real.execute(stmt, *args, **kwargs)

        async with host.session_factory() as session:
            await begin_as_writer(session)
            with pytest.raises(StaleSnapshot):
                await retention_module.reclaim_orphans(
                    cast("AsyncSession", _ShortDeleteSession(session)),
                    tables,
                    host.profile,
                    host.membership_budget,
                    "content",
                    path=Path("/.vfs/trash"),
                    fence=datetime.now(UTC) - timedelta(hours=24),
                    after=None,
                    limit=10,
                    open_only=False,
                )
            await session.rollback()

        # 4. Non-system caller in orphan phase refuses on posture below open; pre-set stop() returns immediately.
        assert (await storage.set_posture(path=Path("/"), posture="read", authority=Authority.system())).success is True
        async with host.session_factory() as session:
            await begin_as_writer(session)
            closed_res, closed_mark, closed_count = await retention_module.reclaim_orphans(
                session,
                tables,
                host.profile,
                host.membership_budget,
                "content",
                path=Path("/.vfs/trash"),
                fence=datetime.now(UTC) - timedelta(hours=24),
                after=None,
                limit=10,
                open_only=True,
            )
            assert closed_res.success is False and closed_mark is None and closed_count == 0
            await session.rollback()

        async def never_commit(_fn: Any) -> Rows[Change]:
            raise AssertionError("pre-stopped pass should not open a slice")

        pre_stopped = await retention_module.run_retention(
            never_commit,
            tables,
            host.profile,
            host.membership_budget,
            authority=Authority.system(),
            mint=host.mint,
            instant=datetime.now(UTC),
            stop=lambda: True,
        )
        assert (
            pre_stopped.result.success is True and pre_stopped.result.rows == () and pre_stopped.orphans_reclaimed == 0
        )

        # 5. destroy_expired_roots gate refusal and mid-relabel low-everyone row refusal under open_only.
        assert (await storage.set_posture(path=Path("/"), posture="read_write", authority=Authority.system())).success
        assert (await storage.write(entries=[Entry(path=Path("/low.txt"), content="x")])).success is True
        assert (await storage.delete(path=Path("/low.txt"))).success is True
        async with host.session_factory() as session:
            await begin_as_writer(session)
            gated, more = await trash_module.destroy_expired_roots(
                session,
                tables,
                host.profile,
                host.membership_budget,
                path=Path("/.vfs/trash"),
                cutoff=datetime.now(UTC) + timedelta(days=1),
                authority=ANN,
                gate=refuse_gate,
                mint=host.mint,
                limit=10,
            )
            assert gated.success is False and more is False
            await session.rollback()

        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(
                update(tables.entry).where(tables.entry.c.path == "/low.txt").values(everyone_level=LEVEL_RANK["read"])
            )
            await session.commit()
        async with host.session_factory() as session:
            await begin_as_writer(session)
            low_refused, more = await trash_module.destroy_expired_roots(
                session,
                tables,
                host.profile,
                host.membership_budget,
                path=Path("/.vfs/trash"),
                cutoff=datetime.now(UTC) + timedelta(days=1),
                authority=ANN,
                gate=None,
                mint=host.mint,
                limit=10,
            )
            assert low_refused.success is False and more is False
            assert [e.kind for e in low_refused.errors] == [ErrorKind.permission_denied]
            await session.rollback()

        # 6. destroy("/.vfs/trash") propagates ensure_ready refusal without entering run_retention.
        async def fail_ready() -> ResultError:
            return classified(ErrorKind.unavailable, detail="not ready")

        with monkeypatch.context() as patched:
            patched.setattr(storage._host, "ensure_ready", fail_ready)
            unready = await storage.destroy(path=Path("/.vfs/trash"))
        assert unready.success is False and [e.kind for e in unready.errors] == [ErrorKind.unavailable]

        # 7. rebuild() stops before retention when the index lease is already lost after embedding.
        real_embedded = maintenance_module._embedded

        async def embedded_loses_lease(
            context: Any,
            tbls: Any,
            lost: asyncio.Event,
            token: str,
            res: Any,
            *args: Any,
            **kwargs: Any,
        ) -> Any:
            out = await real_embedded(context, tbls, lost, token, res, *args, **kwargs)
            lost.set()
            return out

        with monkeypatch.context() as patched:
            patched.setattr(maintenance_module, "_embedded", embedded_loses_lease)
            lost_before = await storage.rebuild()
        assert lost_before.success is False and lost_before.retention is None
        assert maintenance_module.lease_lost(lost_before)
        await storage.close()

    async def test_rebuild_retention_slice_detects_lease_theft_without_waiting_for_heartbeat(self, tmp_path) -> None:
        """Guards lease theft right before retention under the default 60s heartbeat interval."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 2)

        async def steal_before_retention() -> None:
            clear("rebuild:before-reclaim")
            async with writer_engine(storage._host.engine).begin() as conn:
                await conn.execute(
                    update(storage._host.tables.index_state).values(
                        lease_holder="RIVAL", lease_heartbeat=9_999_999_999_999
                    )
                )

        with installed("rebuild:before-reclaim", steal_before_retention):
            res = await storage.rebuild()
        assert res.success is False
        assert res.retention is None
        assert maintenance_module.lease_lost(res)
        # Neither expired root was committed because the slice rolled back on lease loss.
        assert len((await storage.ls(path=Path("/.vfs/trash"))).rows) == 2
        await storage.close()

    async def test_slice_helpers_validate_and_clamp_limit_to_membership_budget(self, tmp_path) -> None:
        """Guards limit < 1 and limit > membership_budget in destroy_expired_roots and reclaim_orphans."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        await _seed_expired_files(storage, 5)
        host = storage._host
        tables = host.tables
        aged = datetime.now(UTC) - timedelta(hours=25)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            for _ in range(5):
                await conn.execute(insert(tables.blobs).values(entry_id=str(ULID()), created_at=aged, data=b"b"))
            await session.commit()

        async with host.session_factory() as session:
            await begin_as_writer(session)
            with pytest.raises(ValueError, match="at least 1"):
                await trash_module.destroy_expired_roots(
                    session,
                    tables,
                    host.profile,
                    2,
                    path=Path("/.vfs/trash"),
                    cutoff=datetime.now(UTC) + timedelta(days=1),
                    authority=Authority.system(),
                    mint=host.mint,
                    limit=0,
                )
            with pytest.raises(ValueError, match="at least 1"):
                await retention_module.reclaim_orphans(
                    session,
                    tables,
                    host.profile,
                    2,
                    "blobs",
                    path=Path("/.vfs/trash"),
                    fence=datetime.now(UTC) - timedelta(hours=24),
                    after=None,
                    limit=0,
                    open_only=False,
                )
            roots_res, has_more = await trash_module.destroy_expired_roots(
                session,
                tables,
                host.profile,
                2,
                path=Path("/.vfs/trash"),
                cutoff=datetime.now(UTC) + timedelta(days=1),
                authority=Authority.system(),
                mint=host.mint,
                limit=5,
            )
            assert roots_res.success is True and len(roots_res.rows) == 2 and has_more is True
            orphan_res, next_mark, orphan_count = await retention_module.reclaim_orphans(
                session,
                tables,
                host.profile,
                2,
                "blobs",
                path=Path("/.vfs/trash"),
                fence=datetime.now(UTC) - timedelta(hours=24),
                after=None,
                limit=5,
                open_only=False,
            )
            assert (
                orphan_res.success is True
                and len(orphan_res.errors) == 2
                and next_mark is not None
                and orphan_count == 2
            )
            await session.rollback()
        await storage.close()

    async def test_multi_version_orphan_reclaim_raises_stale_snapshot_on_partial_skip(self, tmp_path) -> None:
        """Guards exact expected rowcount for vfs_versions so a skipped entry never silently passes."""
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        host = storage._host
        tables = host.tables
        aged = datetime.now(UTC) - timedelta(hours=25)
        e1, e2 = str(ULID()), str(ULID())
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            for ver in (1, 2):
                await conn.execute(
                    insert(tables.versions).values(
                        entry_id=e1,
                        version_number=ver,
                        payload_kind="snapshot",
                        content_hash="a" * 64,
                        lines=1,
                        size_bytes=1,
                        created_at=aged,
                        source="text",
                        content=f"v{ver}",
                    )
                )
            await conn.execute(
                insert(tables.versions).values(
                    entry_id=e2,
                    version_number=1,
                    payload_kind="snapshot",
                    content_hash="b" * 64,
                    lines=1,
                    size_bytes=1,
                    created_at=aged,
                    source="text",
                    content="only",
                )
            )
            await session.commit()

        # Simulate e2 disappearing from delete (2 rows deleted out of 3 expected, even though 2 == len(aged)).
        class _TwoDeletedSession:
            def __init__(self, real: AsyncSession) -> None:
                self._real = real

            async def execute(self, stmt: Any, *args: Any, **kwargs: Any) -> Any:
                if getattr(stmt, "is_delete", False):
                    return type("_Cursor", (), {"rowcount": 2})()
                return await self._real.execute(stmt, *args, **kwargs)

        async with host.session_factory() as session:
            await begin_as_writer(session)
            with pytest.raises(StaleSnapshot):
                await retention_module.reclaim_orphans(
                    cast("AsyncSession", _TwoDeletedSession(session)),
                    tables,
                    host.profile,
                    host.membership_budget,
                    "versions",
                    path=Path("/.vfs/trash"),
                    fence=datetime.now(UTC) - timedelta(hours=24),
                    after=None,
                    limit=10,
                    open_only=False,
                )
            await session.rollback()
        await storage.close()

    async def test_rebuild_replay_reclaim_warning_does_not_inflate_orphans_reclaimed(self, tmp_path) -> None:
        """Guards that a replay-reclaim warning in rebuild() stays on errors without inflating orphans_reclaimed."""
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        assert (await storage.write(entries=[Entry(path=Path("/live.txt"), content="ok")])).success is True
        host = storage._host
        aged = datetime.now(UTC) - timedelta(hours=25)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(insert(host.tables.content).values(entry_id=str(ULID()), created_at=aged, content="old"))
            await session.commit()

        async def fail_replay_chunk() -> None:
            clear("replay:reclaim-chunk")
            raise OSError("simulated replay chunk failure")

        with installed("replay:reclaim-chunk", fail_replay_chunk):
            res = await storage.rebuild()
        assert res.success is True
        assert isinstance(res.retention, RetentionReport)
        assert res.retention.orphans_reclaimed == 1
        assert len(res.errors) == 2
        assert all(error.severity == Severity.warning for error in res.errors)
        await storage.close()


class TestSelectiveRestore:
    """Selective member restore, ``to=``, ``parents=True``, rights, and missing-folder hints."""

    async def test_selective_file_restore_preserves_identity_history_edges_owner_and_mode(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        fs = AsyncVirtualFileSystem(storage=storage)
        system = Authority.system()
        assert (await fs.write(path="/d/script.sh", content="version_one\n", parents=True, authority=ANN)).success
        assert (await fs.chmod("/d/script.sh", executable=True, authority=ANN)).success is True
        assert (await fs.write(path="/d/script.sh", content="version_two\n", authority=ANN)).success is True
        assert (await fs.write(path="/d/other.txt", content="sibling\n", authority=ANN)).success is True
        assert (await fs.write(path="/target.txt", content="edge target\n", authority=ANN)).success is True
        assert (
            await fs.mkedge(source="/d/script.sh", target="/target.txt", edge_type="ref", authority=ANN)
        ).success is True
        orig_id = (await _rows(storage))["/d/script.sh"].id

        assert (await fs.delete("/d", authority=system)).success is True
        # Restore one file to a new path via trash path, leaving /d and /d/other.txt deleted.
        moved = await fs.restore("/trash/d/script.sh", to="/rescued/script.sh", parents=True, authority=system)
        assert moved.success is True and [str(r.path) for r in moved.rows] == ["/rescued/script.sh"]
        assert (await _rows(storage))["/rescued/script.sh"].id == orig_id
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            owner_id = (
                await session.execute(
                    select(entry.c.owner_id).where(entry.c.path == "/rescued/script.sh", entry.c.deleted_at.is_(None))
                )
            ).scalar_one()
        assert owner_id == "ann"
        # Sibling and deleted parent stay in trash.
        assert (await fs.stat("/d/other.txt", authority=system)).success is False
        assert (await fs.stat("/trash/d/other.txt", authority=system)).success is True
        # Content, version history, executable bit, owner, and edge all survived.
        st = (await fs.stat("/rescued/script.sh", authority=system)).rows[0]
        assert st.executable is True
        vers = await fs.versions("/rescued/script.sh", authority=system)
        assert vers.success is True and len(vers.rows) == 2
        v1 = await fs.read("/rescued/script.sh", version=1, authority=system)
        assert v1.success is True and v1.rows[0].content == "version_one\n"
        walk = await fs.traverse("outbound", "/rescued/script.sh", edge_types=("ref",), authority=system)
        assert walk.success is True and [str(e.target) for e in walk.edges] == ["/target.txt"]
        # Glob and grep find the moved restored file immediately (segments updated synchronously).
        assert [str(r.path) for r in (await fs.glob("/rescued/*.sh", authority=system)).rows] == ["/rescued/script.sh"]
        assert [str(r.path) for r in (await fs.grep("version_two", paths=["/rescued"], authority=system)).rows] == [
            "/rescued/script.sh"
        ]
        await fs.close()

    async def test_a_restore_to_a_new_path_moves_the_directory_names_its_rows_are_found_by(self, tmp_path) -> None:
        """Guards a row restored elsewhere and still filed under its old directories' names.

        A pattern that names a directory reads those names to find its rows, so the restored ones would be
        missing from it, and found under a directory they left.
        """
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        entry, segments = storage._host.tables.entry, storage._host.tables.segments
        for root, dest in (("/d/sub", "/e/kept"), ("/e/kept/b.txt", "/f.txt"), ("/f.txt", "/d/sub/b.txt")):
            assert (await storage.delete(path=Path(root))).success is True
            restored = await storage.restore(path=Path(root), to=Path(dest), parents=True)
            assert restored.success is True, restored.error_message
            filed: dict[str, set[str]] = {}
            async with storage._host.session_factory() as session:
                rows = await session.execute(
                    select(entry.c.path, segments.c.segment)
                    .join(segments, segments.c.entry_id == entry.c.entry_id)
                    .where(entry.c.deleted_at.is_(None))
                )
                for path, segment in rows:
                    filed.setdefault(path, set()).add(segment)
            assert filed.get(dest, set()) == path_segments(dest)
            assert {path: path_segments(path) for path in filed} == filed
        await storage.close()

    async def test_selective_file_restore_after_mkdir_and_via_parents(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (await storage.delete(path=Path("/d"))).success is True
        # Creating live /d lets /d/a.txt restore in place without parents=True while /d/sub stays deleted.
        assert (await storage.mkdir(path=Path("/d"))).success is True
        restored = await storage.restore(path=Path("/d/a.txt"))
        assert restored.success is True and [str(r.path) for r in restored.rows] == ["/d/a.txt"]
        assert (await storage.read(path=Path("/d/a.txt"))).rows[0].content == "alpha needle"
        assert (await storage.stat(path=Path("/d/sub"))).success is False
        assert (await storage.stat(path=Path("/d/sub/b.txt"))).success is False
        # Deleted /d remains in trash untouched beside the live /d.
        assert (await _sides(storage, "/d")) == (1, 1)
        await storage.close()

    async def test_selective_subdirectory_restore_excludes_earlier_deleted_files(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        files = [
            Entry(path=Path("/d/top.txt"), content="top"),
            Entry(path=Path("/d/sub/live_at_delete.txt"), content="with-dir"),
            Entry(path=Path("/d/sub/earlier.txt"), content="earlier"),
        ]
        assert (await storage.write(entries=files, parents=True)).success is True
        # Delete earlier.txt BEFORE deleting /d so it carries a distinct trash_root_id.
        assert (await storage.delete(path=Path("/d/sub/earlier.txt"))).success is True
        assert (await storage.delete(path=Path("/d"))).success is True

        # Restore only /d/sub in place with parents=True.
        in_place = await storage.restore(path=Path("/d/sub"), parents=True)
        assert in_place.success is True and [str(r.path) for r in in_place.rows] == ["/d/sub"]
        assert (await storage.read(path=Path("/d/sub/live_at_delete.txt"))).rows[0].content == "with-dir"
        assert (await storage.stat(path=Path("/d/sub/earlier.txt"))).success is False
        assert (await storage.stat(path=Path("/d/top.txt"))).success is False

        # Delete /d again (including /d/sub) and restore /d/sub to /moved_sub.
        assert (await storage.delete(path=Path("/d"))).success is True
        moved = await storage.restore(path=Path("/d/sub"), to=Path("/moved_sub"))
        assert moved.success is True and [str(r.path) for r in moved.rows] == ["/moved_sub"]
        assert (await storage.read(path=Path("/moved_sub/live_at_delete.txt"))).rows[0].content == "with-dir"
        assert (await storage.stat(path=Path("/moved_sub/earlier.txt"))).success is False
        assert [str(r.path) for r in (await storage.glob(patterns=("/moved_sub/**",))).rows] == [
            "/moved_sub/live_at_delete.txt"
        ]
        await storage.close()

    async def test_restore_root_directory_to_another_path_while_original_is_occupied(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _tree(storage)
        assert (
            await storage.set_posture(path=Path("/restricted"), posture="read", authority=Authority.system())
        ).success
        assert (await storage.delete(path=Path("/d"))).success is True
        # Occupy /d with a new live file so in-place restore would collide, then restore deleted /d to /restricted/d2.
        assert (await storage.write(entries=[Entry(path=Path("/d"), content="occupant")])).success is True
        moved = await storage.restore(
            path=Path("/.vfs/trash/d"), to=Path("/restricted/d2"), parents=True, authority=Authority.system()
        )
        assert moved.success is True and [str(r.path) for r in moved.rows] == ["/restricted/d2"]
        assert (await storage.read(path=Path("/d"))).rows[0].content == "occupant"
        assert (await storage.read(path=Path("/restricted/d2/a.txt"))).rows[0].content == "alpha needle"
        assert (await storage.read(path=Path("/restricted/d2/sub/b.txt"))).rows[0].content == "beta needle"
        # everyone_level on rewritten rows matches /restricted's posture ("read").
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as session:
            level_rows = (
                await session.execute(
                    select(entry.c.path, entry.c.everyone_level).where(
                        entry.c.path.in_(["/restricted/d2", "/restricted/d2/a.txt", "/restricted/d2/sub/b.txt"]),
                        entry.c.deleted_at.is_(None),
                    )
                )
            ).all()
            levels = {row[0]: row[1] for row in level_rows}
        assert levels == {
            "/restricted/d2": LEVEL_RANK["read"],
            "/restricted/d2/a.txt": LEVEL_RANK["read"],
            "/restricted/d2/sub/b.txt": LEVEL_RANK["read"],
        }
        # Glob and grep find the moved files immediately, and rebuild succeeds cleanly.
        assert sorted(str(r.path) for r in (await storage.glob(patterns=("/restricted/d2/**",))).rows) == [
            "/restricted/d2/a.txt",
            "/restricted/d2/sub",
            "/restricted/d2/sub/b.txt",
        ]
        assert (await storage.rebuild()).success is True
        await storage.close()

    async def test_restore_to_rejects_descendant_path_overflow_as_unaddressable(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        deep = "/d/" + "x" * 200
        assert (await storage.write(entries=[Entry(path=Path(deep), content="ok")], parents=True)).success is True
        assert (await storage.delete(path=Path("/d"))).success is True
        # Destination itself fits MAX_PATH_LENGTH, but rewriting /d/<200 x's> under it overflows.
        full, rem = divmod(MAX_PATH_LENGTH - 50, 201)
        dest = Path("".join(["/" + "s" * 200] * full) + ("/" + "t" * (rem - 1) if rem > 1 else ""))
        assert len(str(dest)) <= MAX_PATH_LENGTH and len(str(dest)) + 201 > MAX_PATH_LENGTH
        overflow = await storage.restore(path=Path("/d"), to=dest, parents=True)
        assert overflow.success is False
        assert [e.kind for e in overflow.errors] == [ErrorKind.unaddressable]
        assert (await storage.stat(path=Path("/.vfs/trash/d"))).success is True
        await storage.close()

    async def test_restore_validation_rights_owner_floor_replays_and_vids(self, tmp_path) -> None:
        root_dir, sub_dir = tmp_path / "root", tmp_path / "sub"
        root_dir.mkdir()
        sub_dir.mkdir()
        root_storage = DatabaseStorage(url=_url(root_dir))
        sub_storage = DatabaseStorage(url=_url(sub_dir))
        fs = AsyncVirtualFileSystem(storage=root_storage)
        await fs.add_mount(sub_storage, "/m")
        system = Authority.system()

        assert (await fs.write(path="/d/f.txt", content="one", parents=True, authority=system)).success is True
        assert (await fs.write(path="/live_file.txt", content="live", authority=system)).success is True
        assert (await fs.write(path="/m/sub.txt", content="sub", authority=system)).success is True
        assert (await fs.delete("/d/f.txt", authority=system)).success is True
        assert (await fs.delete("/m/sub.txt", authority=system)).success is True

        # 1. to= with paths= is invalid; sub-mount trash destination is invalid; cross-mount to= is cross_mount.
        assert (await fs.restore(paths=["/d/f.txt"], to="/x.txt", authority=system)).errors[0].kind == ErrorKind.invalid
        sub_trash = await fs.restore("/m/sub.txt", to="/trash/m/x.txt", authority=system)
        assert sub_trash.success is False and sub_trash.errors[0].kind == ErrorKind.invalid
        xdev = await fs.restore("/d/f.txt", to="/m/escaped.txt", authority=system)
        assert xdev.success is False and xdev.errors[0].kind == ErrorKind.cross_mount

        # 2. Live non-directory ancestor refuses wrong_kind even with parents=True.
        wk = await fs.restore("/d/f.txt", to="/live_file.txt/child.txt", parents=True, authority=system)
        assert wk.success is False and wk.errors[0].kind == ErrorKind.wrong_kind

        # 3. Direct storage guard rejects to="/" and to="/.vfs/trash/x".
        assert (await root_storage.restore(path=Path("/d/f.txt"), to=Path("/"))).errors[0].kind == ErrorKind.invalid
        assert (await root_storage.restore(path=Path("/d/f.txt"), to=Path("/.vfs/trash/x"))).errors[
            0
        ].kind == ErrorKind.invalid

        # 4. Occupied to= returns exists with read-gated occupant record.
        occ = await fs.restore("/d/f.txt", to="/live_file.txt", authority=system)
        assert occ.success is False and occ.errors[0].kind == ErrorKind.exists
        assert (occ.errors[0].data or {}).get("kind") == "file"

        # 5. Closed-posture directory destination refused with permission_denied for non-system caller.
        assert (await fs.write(path="/src_dir/inner/a.txt", content="x", parents=True, authority=ANN)).success is True
        assert (await fs.delete("/src_dir", authority=ANN)).success is True
        assert (await fs.set_posture("/closed/inner", "none", authority=system)).success is True
        denied_dir = await fs.restore("/src_dir", to="/closed", parents=True, authority=ANN)
        assert denied_dir.success is False and denied_dir.errors[0].kind == ErrorKind.permission_denied

        # 6. Owner-floor restore(parents=True) under live posture="none" directory stays allowed.
        assert (await fs.mkdir("/priv", authority=system)).success is True
        assert (await fs.grant("/priv", "ann", "read_write", authority=system)).success is True
        assert (await fs.write(path="/priv/mine.txt", content="mine", authority=ANN)).success is True
        assert (await fs.delete("/priv/mine.txt", authority=ANN)).success is True
        assert (await fs.revoke("/priv", "ann", authority=system)).success is True
        assert (await fs.set_posture("/priv", "none", authority=system)).success is True
        owner_ok = await fs.restore("/priv/mine.txt", parents=True, authority=ANN)
        assert owner_ok.success is True and (await fs.read("/priv/mine.txt", authority=ANN)).rows[0].content == "mine"

        # 7. Hidden ancestor leaks nothing on trash paths.
        assert (
            await fs.write(path="/secret_dir/item.txt", content="s", parents=True, authority=system)
        ).success is True
        assert (await fs.set_posture("/secret_dir", "none", authority=system)).success is True
        assert (await fs.delete("/secret_dir", authority=system)).success is True
        hidden = await fs.restore("/trash/secret_dir/item.txt", authority=ANN)
        assert hidden.success is False and hidden.errors[0].kind == ErrorKind.not_found
        assert TRASHED_KEY not in (hidden.errors[0].data or {})

        # 8. if_vid and request_key work with to= and parents=True (different to=/parents= rejects same key).
        tomb_vid = vid_in(await fs.stat("/trash/d/f.txt", authority=system))
        first = await fs.restore(
            "/trash/d/f.txt",
            to="/keyed/f.txt",
            parents=True,
            if_vid=tomb_vid,
            request_key="restore-key-1",
            authority=system,
        )
        assert first.success is True and [str(r.path) for r in first.rows] == ["/keyed/f.txt"]
        replayed = await fs.restore(
            "/trash/d/f.txt",
            to="/keyed/f.txt",
            parents=True,
            if_vid=tomb_vid,
            request_key="restore-key-1",
            authority=system,
        )
        assert replayed.success is True and [e.kind for e in replayed.errors] == [ErrorKind.replayed]
        mismatch = await fs.restore(
            "/trash/d/f.txt",
            to="/other/f.txt",
            parents=True,
            if_vid=tomb_vid,
            request_key="restore-key-1",
            authority=system,
        )
        assert mismatch.success is False and mismatch.errors[0].kind == ErrorKind.invalid

        # 9. End-to-end rendered missing-folder hints: trashed ancestor (including sub-mount) and destroyed ancestor.
        assert (await fs.write(path="/m/folder/x.txt", content="x", parents=True, authority=system)).success is True
        assert (await fs.delete("/m/folder", authority=system)).success is True
        sub_hint = await fs.restore("/m/folder/x.txt", authority=system)
        assert sub_hint.success is False
        assert "Restore /trash/m/folder first, or pass parents=True." in sub_hint.to_str()
        assert (await fs.write(path="/gone_dir/x.txt", content="x", parents=True, authority=system)).success is True
        assert (await fs.delete("/gone_dir/x.txt", authority=system)).success is True
        assert (await fs.delete("/gone_dir", authority=system)).success is True
        assert (await fs.destroy("/trash/gone_dir", authority=system)).success is True
        # Note: destroying /gone_dir also destroyed its set, while /gone_dir/x.txt had its own root — still in trash!
        destroyed_hint = await fs.restore("/gone_dir/x.txt", authority=system)
        assert destroyed_hint.success is False
        assert "Create /gone_dir first (mkdir /gone_dir), or pass parents=True." in destroyed_hint.to_str()
        await fs.close()

    async def test_restore_to_and_parents_work_on_async_faces(self, tmp_path) -> None:
        async_fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=_url(tmp_path)))
        assert (await async_fs.write(path="/a/f1.txt", content="1", parents=True)).success is True
        assert (await async_fs.write(path="/a/f2.txt", content="2", parents=True)).success is True
        assert (await async_fs.delete("/a")).success is True
        async_sess = await async_fs.session(authority=Authority.system())
        r1 = await async_sess.restore("/a/f1.txt", to="/out/f1.txt", parents=True)
        assert r1.success is True and [str(r.path) for r in r1.rows] == ["/out/f1.txt"]
        r2 = await async_fs.restore("/a/f2.txt", parents=True)
        assert r2.success is True and [str(r.path) for r in r2.rows] == ["/a/f2.txt"]
        await async_fs.close()

    def test_restore_to_and_parents_work_on_sync_faces(self, tmp_path) -> None:
        sync_fs = VirtualFileSystem(storage=DatabaseStorage(url=_url(tmp_path)))
        assert sync_fs.write(path="/b/g1.txt", content="1", parents=True).success is True
        assert sync_fs.write(path="/b/g2.txt", content="2", parents=True).success is True
        assert sync_fs.delete("/b").success is True
        r1 = sync_fs.restore("/b/g1.txt", to="/sync_out/g1.txt", parents=True)
        assert r1.success is True and [str(r.path) for r in r1.rows] == ["/sync_out/g1.txt"]
        sync_sess = sync_fs.session(authority=Authority.system())
        r2 = sync_sess.restore("/b/g2.txt", parents=True)
        assert r2.success is True and [str(r.path) for r in r2.rows] == ["/b/g2.txt"]
        sync_fs.close()

    async def test_restore_to_and_parents_storage_edge_guards(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        fs = AsyncVirtualFileSystem(storage=storage)
        system = Authority.system()
        assert (await fs.write(path="/d/a.txt", content="alpha", parents=True, authority=ANN)).success is True
        assert (await fs.delete("/d", authority=ANN)).success is True

        # Direct storage guard rejects to= with paths=.
        direct_bad = await storage.restore(paths=[Path("/d/a.txt")], to=Path("/x.txt"))
        assert direct_bad.success is False and direct_bad.errors[0].kind == ErrorKind.invalid

        # Non-system caller restoring a trashed member with missing visible deleted parent gets the trashed hint.
        member_miss = await fs.restore("/trash/d/a.txt", authority=ANN)
        assert member_miss.success is False and member_miss.errors[0].kind == ErrorKind.not_found
        assert "Restore /trash/d first, or pass parents=True." in member_miss.to_str()

        # Batch restoring a deleted directory AND its member reports exists on the member (already restored in batch).
        batch_dup = await storage.restore(paths=[Path("/d"), Path("/d/a.txt")])
        assert batch_dup.success is False and [e.kind for e in batch_dup.errors] == [ErrorKind.exists]

        # parents=True refuses when a missing ancestor to be minted sits under a closed posture (both to= and in-place).
        assert (await fs.write(path="/closed/sub/mine.txt", content="mine", parents=True, authority=ANN)).success
        assert (await fs.delete("/closed/sub", authority=ANN)).success is True
        assert (await fs.set_posture("/closed", "none", authority=system)).success is True
        denied_mint = await fs.restore("/d/a.txt", to="/closed/sub/a.txt", parents=True, authority=ANN)
        assert denied_mint.success is False and denied_mint.errors[0].kind == ErrorKind.permission_denied
        denied_inplace_mint = await fs.restore("/closed/sub/mine.txt", parents=True, authority=ANN)
        assert [(e.kind, e.path) for e in denied_inplace_mint.errors] == [(ErrorKind.permission_denied, "/closed/sub")]

        # Unverifiable moved claim (no RETURNING, no sane rowcount) classifies as unsupported instead of guessing.
        dialect = storage._host.engine.sync_engine.dialect
        monkeypatch.setattr(dialect, "supports_sane_rowcount", False)
        monkeypatch.setattr(dialect, "update_returning", False)
        unverif = await storage.restore(path=Path("/d/a.txt"), to=Path("/out.txt"))
        assert unverif.success is False and unverif.errors[0].kind == ErrorKind.unsupported
        await fs.close()

    async def test_restore_handles_oracle_anonymous_ext_and_precedence(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        fs = AsyncVirtualFileSystem(storage=storage)
        system = Authority.system()
        bob = Authority.of(Principal("bob"))
        anon = Authority.anonymous()

        # 1. No existence oracle on restore(to=...) for hidden dirs, hidden files, or road-only children.
        assert (await fs.write(path="/mine/f.txt", content="mine", parents=True, authority=ANN)).success is True
        assert (await fs.delete("/mine/f.txt", authority=ANN)).success is True
        assert (await fs.write(path="/secret/existing.txt", content="s", parents=True, authority=bob)).success is True
        assert (await fs.set_posture("/secret", "none", authority=system)).success is True
        assert (await fs.set_posture("/no_secret", "none", authority=system)).success is True
        assert (await fs.write(path="/road/visible/v.txt", content="v", parents=True, authority=bob)).success is True
        assert (await fs.write(path="/road/hidden.txt", content="h", parents=True, authority=bob)).success is True
        assert (await fs.set_posture("/road", "none", authority=system)).success is True
        assert (await fs.grant("/road/visible", "ann", "read", authority=system)).success is True

        r_no_sec = await fs.restore("/mine/f.txt", to="/no_secret/x.txt", authority=ANN)
        r_sec_miss = await fs.restore("/mine/f.txt", to="/secret/missing.txt", authority=ANN)
        r_sec_hit = await fs.restore("/mine/f.txt", to="/secret/existing.txt", authority=ANN)
        assert [(e.kind, e.path) for e in r_no_sec.errors] == [(ErrorKind.not_found, "/no_secret")]
        assert [(e.kind, e.path) for e in r_sec_miss.errors] == [(ErrorKind.not_found, "/secret")]
        assert [(e.kind, e.path) for e in r_sec_hit.errors] == [(ErrorKind.not_found, "/secret")]

        rp_no_sec = await fs.restore("/mine/f.txt", to="/no_secret/sub/x.txt", parents=True, authority=ANN)
        rp_sec = await fs.restore("/mine/f.txt", to="/secret/sub/x.txt", parents=True, authority=ANN)
        assert [(e.kind, e.path) for e in rp_no_sec.errors] == [(ErrorKind.permission_denied, "/no_secret")]
        assert [(e.kind, e.path) for e in rp_sec.errors] == [(ErrorKind.permission_denied, "/secret")]

        r_road_new = await fs.restore("/mine/f.txt", to="/road/new.txt", authority=ANN)
        r_road_hid = await fs.restore("/mine/f.txt", to="/road/hidden.txt", authority=ANN)
        assert [(e.kind, e.path) for e in r_road_new.errors] == [(ErrorKind.permission_denied, "/road/new.txt")]
        assert [(e.kind, e.path) for e in r_road_hid.errors] == [(ErrorKind.permission_denied, "/road/hidden.txt")]

        # 2. Anonymous gets unauthenticated on closed destination descendants and closed minted ancestors.
        assert (await fs.write(path="/d_anon/sub/f.txt", content="x", parents=True, authority=system)).success is True
        assert (await fs.delete("/d_anon", authority=system)).success is True
        assert (await fs.set_posture("/dest_anon/sub", "none", authority=system)).success is True
        anon_desc = await fs.restore("/d_anon", to="/dest_anon", authority=anon)
        assert [(e.kind, e.path) for e in anon_desc.errors] == [(ErrorKind.unauthenticated, "/dest_anon/sub")]

        assert (await fs.write(path="/p_closed/p_open/f.txt", content="x", parents=True, authority=system)).success
        assert (await fs.delete("/p_closed", authority=system)).success is True
        assert (await fs.set_posture("/p_closed", "none", authority=system)).success is True
        assert (await fs.set_posture("/p_closed/p_open", "read_write", authority=system)).success is True
        anon_mint = await fs.restore("/p_closed/p_open/f.txt", parents=True, authority=anon)
        assert [(e.kind, e.path) for e in anon_mint.errors] == [(ErrorKind.unauthenticated, "/p_closed")]
        anon_to_mint = await fs.restore("/d_anon/sub/f.txt", to="/p_closed/p_open/f.txt", parents=True, authority=anon)
        assert [(e.kind, e.path) for e in anon_to_mint.errors] == [(ErrorKind.unauthenticated, "/p_closed")]

        # 3. Minted parent directories store ancestor.ext so ext= filtering finds them.
        assert (await fs.write(path="/pkg.d/item.txt", content="pkg", parents=True, authority=system)).success is True
        assert (await fs.delete("/pkg.d", authority=system)).success is True
        assert (await fs.restore("/pkg.d/item.txt", parents=True, authority=system)).success is True
        assert [str(r.path) for r in (await fs.glob("/*", ext=("d",), kind="directory", authority=system)).rows] == [
            "/pkg.d"
        ]

        # 4. Source-miss precedes live destination occupancy consistently for system and named callers.
        assert (await fs.write(path="/live.txt", content="live", authority=system)).success is True
        assert (await fs.mkdir("/live_dir", authority=system)).success is True
        for caller in (system, ANN):
            miss_anc = await fs.restore("/no_dir/missing.txt", to="/live.txt", authority=caller)
            assert [(e.kind, e.path) for e in miss_anc.errors] == [(ErrorKind.not_found, "/no_dir")]
            miss_leaf = await fs.restore("/live_dir/missing.txt", to="/live.txt", authority=caller)
            assert [(e.kind, e.path) for e in miss_leaf.errors] == [(ErrorKind.not_found, "/live_dir/missing.txt")]
            miss_trash = await fs.restore("/trash/no_dir/missing.txt", to="/live.txt", authority=caller)
            assert [(e.kind, e.path) for e in miss_trash.errors] == [(ErrorKind.not_found, "/trash/no_dir/missing.txt")]

        await fs.close()


class TestStoredTrashRetention:
    """Stored ``vfs_meta.trash_days``, mismatch warning, ``set_trash_days``, and explicit orphan counts."""

    @pytest.mark.parametrize(
        "engine", ["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)], ids=["sqlite", "postgres"]
    )
    async def test_stored_trash_days_governs_all_processes_and_set_trash_days_updates_it(
        self, tmp_path, caplog: pytest.LogCaptureFixture, engine: str
    ) -> None:
        if engine == "postgres":
            ctx = server_storage("VFS_TEST_POSTGRES_URL", trash_days=90)
            first = await ctx.__aenter__()
            second = DatabaseStorage(url=first._host.engine.url, schema=first._host.tables.entry.schema, trash_days=0)
        else:
            ctx = None
            url = _fresh_url(tmp_path)
            first = DatabaseStorage(url=url, trash_days=90)
            second = DatabaseStorage(url=url, trash_days=0)

        try:
            assert (await first.write(entries=[Entry(path=Path("/a.txt"), content="hello")])).success is True
            assert (await first.delete(path=Path("/a.txt"))).success is True

            # Second process constructed with trash_days=0 warns once on first touch and obeys stored 90.
            with caplog.at_level(logging.WARNING, logger="vfs.storage.backends.database.engine"):
                rebuilt = await second.rebuild()
            assert rebuilt.success is True
            assert rebuilt.retention is not None
            assert rebuilt.retention.destroyed == 0
            warnings = [
                rec.getMessage()
                for rec in caplog.records
                if rec.name == "vfs.storage.backends.database.engine" and "trash_days" in rec.getMessage()
            ]
            assert len(warnings) == 1
            assert "90" in warnings[0] and "0" in warnings[0] and "set_trash_days" in warnings[0]

            # destroy("/.vfs/trash") on second process also obeys stored 90 and keeps the trashed file.
            swept = await second.destroy(path=Path("/.vfs/trash"))
            assert swept.success is True and swept.rows == ()
            assert (await first.stat(path=Path("/.vfs/trash/a.txt"))).success is True

            # Updating the stored period via set_trash_days(0) takes effect immediately on both processes.
            updated = await first.set_trash_days(0)
            assert updated.success is True and updated.ops == ("set_trash_days",)

            rebuilt_after = await second.rebuild()
            assert rebuilt_after.success is True
            assert rebuilt_after.retention is not None
            assert rebuilt_after.retention.destroyed == 1
            assert (await first.stat(path=Path("/.vfs/trash/a.txt"))).success is False
        finally:
            await second.close()
            if ctx is not None:
                await ctx.__aexit__(None, None, None)
            else:
                await first.close()

    async def test_set_trash_days_between_slices_takes_effect_on_next_slice(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        url = _fresh_url(tmp_path)
        storage = DatabaseStorage(url=url, trash_days=0)
        assert (
            await storage.write(
                entries=[
                    Entry(path=Path("/f1.txt"), content="one"),
                    Entry(path=Path("/f2.txt"), content="two"),
                ]
            )
        ).success is True
        assert (await storage.delete(path=Path("/f1.txt"))).success is True
        assert (await storage.delete(path=Path("/f2.txt"))).success is True

        # Limit each slice to 1 root so retention runs two roots slices; raise trash_days between them.
        monkeypatch.setattr(EngineHost, "membership_budget", property(lambda _self: 1))
        bumped = False

        async def raise_retention() -> None:
            nonlocal bumped
            if not bumped:
                bumped = True
                res = await storage.set_trash_days(90)
                assert res.success is True

        with installed("retention:after-slice", raise_retention):
            swept = await storage.destroy(path=Path("/.vfs/trash"))
        assert swept.success is True
        assert bumped is True
        # First slice destroyed 1 file under 0 days; second slice read stored 90 days and spared the second file.
        assert len(swept.rows) == 1
        remaining = await storage.ls(path=Path("/.vfs/trash"))
        assert remaining.success is True and len(remaining.rows) == 1
        await storage.close()

    async def test_trash_days_validation_and_classified_failure(self, tmp_path) -> None:
        url = _fresh_url(tmp_path)
        for bad in (-1, True, False, 1.5, "90", SQL_INT_MAX + 1):
            with pytest.raises(ValueError, match="trash_days"):
                DatabaseStorage(url=url, trash_days=cast("Any", bad))
            with pytest.raises(ValueError, match="trash_days"):
                EngineHost(url=url, trash_days=cast("Any", bad))

        storage = DatabaseStorage(url=url)
        assert (await storage.first_touch()).success is True
        for bad in (-1, True, False, 1.5, "90", SQL_INT_MAX + 1):
            with pytest.raises(ValueError, match="trash_days"):
                await storage.set_trash_days(cast("Any", bad))

        # Classified failure when ensure_ready refuses (e.g. schema version mismatch).
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(update(storage._host.tables.meta).values(schema_format_version=1))
            await session.commit()
        storage._host._rearm()
        failed = await storage.set_trash_days(30)
        assert failed.success is False
        assert failed.ops == ("set_trash_days",)
        assert failed.errors[0].kind == ErrorKind.schema_mismatch
        await storage.close()

    async def test_a_negative_trash_period_is_refused_at_every_public_door_and_by_the_stored_row(
        self, tmp_path
    ) -> None:
        constructors = [
            lambda: DatabaseStorage(url=_fresh_url(tmp_path), trash_days=-1),
            lambda: SQLiteStorage(path=tmp_path / "door.sqlite", trash_days=-1),
            lambda: InMemoryStorage(trash_days=-1),
            lambda: PostgresStorage(url="postgresql+asyncpg://vfs@localhost/vfs", trash_days=-1),
            lambda: EngineHost(url=_fresh_url(tmp_path), trash_days=-1),
        ]
        for build in constructors:
            with pytest.raises(ValueError, match="trash_days must be an int between 0"):
                build()

        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        assert (await storage.write(entries=[Entry(path=Path("/gone.txt"), content="x")])).success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        with pytest.raises(ValueError, match="trash_days must be an int between 0"):
            await storage.set_trash_days(-1)
        # A statement that goes round the storage meets the row's own check, on the mount as provisioned.
        meta = storage._host.tables.meta
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            with pytest.raises(IntegrityError, match="ck_vfs_meta_trash_days_non_negative"):
                await conn.execute(update(meta).values(trash_days=-1))
            await session.rollback()
        async with storage._host.session_factory() as session:
            assert (await session.execute(select(meta.c.trash_days))).scalar_one() == 0
        # So the trash head judges and sweeps with a period the shared cutoff rule takes.
        head = Path("/.vfs/trash")
        assert (await storage.admits(DestroyCall(path=head), authority=Authority.system())).success is True
        swept = await storage.destroy(path=head, authority=Authority.system())
        assert swept.success is True and [str(row.path) for row in swept.rows] == ["/.vfs/trash/gone.txt"]
        await storage.close()

    async def test_orphans_reclaimed_is_explicit_and_does_not_double_count_retries(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
        assert (await storage.first_touch()).success is True
        host = storage._host
        aged = datetime.now(UTC) - timedelta(hours=25)
        young = datetime.now(UTC) - timedelta(hours=1)
        async with host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(insert(host.tables.content).values(entry_id=str(ULID()), created_at=aged, content="old"))
            await conn.execute(
                insert(host.tables.versions).values(
                    entry_id=str(ULID()),
                    version_number=1,
                    payload_kind="snapshot",
                    content_hash="a" * 64,
                    lines=1,
                    size_bytes=1,
                    created_at=young,
                    source="text",
                    content="young",
                )
            )
            await session.commit()

        # Simulate a retry inside commit() on the content orphan slice, plus an extra unrelated warning.
        content_calls = 0

        async def retrying_commit(fn):
            nonlocal content_calls
            async with host.session_factory() as session:
                await begin_as_writer(session)
                result = await fn(session)
                if result.errors and content_calls == 0:
                    content_calls += 1
                    await session.rollback()
                    async with host.session_factory() as retry_session:
                        await begin_as_writer(retry_session)
                        retried = await fn(retry_session)
                        await retry_session.commit()
                        extra = classified(ErrorKind.unavailable, severity=Severity.warning, detail="unrelated")
                        return Rows[Change](ops=retried.ops, rows=retried.rows, errors=[*retried.errors, extra])
                await session.commit()
                return result

        outcome = await retention_module.run_retention(
            retrying_commit,
            host.tables,
            host.profile,
            host.membership_budget,
            authority=Authority.system(),
            mint=host.mint,
            instant=datetime.now(UTC),
        )
        assert content_calls == 1
        assert outcome.result.success is True
        assert outcome.orphans_reclaimed == 1
        # Two warnings on result.errors (1 orphan + 1 unrelated), yet orphans_reclaimed is strictly 1.
        assert len(outcome.result.errors) == 2
        await storage.close()

    @pytest.mark.parametrize(
        "engine", ["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)], ids=["sqlite", "postgres"]
    )
    async def test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear(self, tmp_path, engine: str) -> None:
        """Every call that reads or writes the stored period names the missing row, and asks for no retry."""
        async with AsyncExitStack() as stack:
            if engine == "postgres":
                storage = await stack.enter_async_context(server_storage("VFS_TEST_POSTGRES_URL", trash_days=0))
            else:
                storage = DatabaseStorage(url=_fresh_url(tmp_path), trash_days=0)
                stack.push_async_callback(storage.close)
            assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="hello")])).success is True
            assert (await storage.delete(path=Path("/a.txt"))).success is True
            tables = storage._host.tables
            async with storage._host.session_factory() as session:
                conn = await begin_as_writer(session)
                await conn.execute(delete(tables.meta))
                await session.commit()

            answers = {
                "set_trash_days": await storage.set_trash_days(15),
                "set_history_days": await storage.set_history_days(15),
                "destroy": await storage.destroy(path=Path("/.vfs/trash")),
                "rebuild": await storage.rebuild(),
            }
            for verb, answer in answers.items():
                assert answer.success is False, verb
                refusal = answer.errors[0]
                assert refusal.kind == ErrorKind.unavailable, verb
                assert refusal.retryable is False, verb
                assert refusal.message == f"Unavailable: {retention_module.META_ROW_MISSING}", verb
            assert "metadata row is missing" in retention_module.META_ROW_MISSING
            # The expired file is still in the trash: a pass that cannot read its period destroys nothing.
            async with storage._host.session_factory() as session:
                kept = await session.execute(
                    select(func.count()).select_from(tables.entry).where(tables.entry.c.name == "a.txt")
                )
                assert kept.scalar_one() == 1

    async def test_trash_days_warning_latch_missing_meta_legacy_schema_and_int_subclass(
        self, tmp_path, caplog: pytest.LogCaptureFixture
    ) -> None:
        # IntEnum / int subclasses normalize to plain int.
        class _Days(int):
            pass

        url = _fresh_url(tmp_path)
        s = DatabaseStorage(url=url, trash_days=_Days(90))
        assert type(s._host.trash_days) is int and s._host.trash_days == 90

        # set_trash_days() + close() + start must not emit a spurious mismatch warning.
        with caplog.at_level(logging.WARNING, logger="vfs.storage.backends.database.engine"):
            assert (await s.first_touch()).success is True
            assert (await s.set_trash_days(_Days(30))).success is True
            assert type(s._host.trash_days) is int and s._host.trash_days == 30
            await s.close()
            assert (await s.first_touch()).success is True
        assert [r for r in caplog.records if "trash_days" in r.getMessage()] == []

        # A mismatching storage warns at most once across close() + start cycles.
        caplog.clear()
        mismatch = DatabaseStorage(url=url, trash_days=0)
        with caplog.at_level(logging.WARNING, logger="vfs.storage.backends.database.engine"):
            assert (await mismatch.first_touch()).success is True
            await mismatch.close()
            assert (await mismatch.first_touch()).success is True
        mismatch_warnings = [r for r in caplog.records if "trash_days" in r.getMessage()]
        assert len(mismatch_warnings) == 1
        await mismatch.close()

        # set_trash_days() returns classified unavailable when vfs_meta row is absent.
        async with s._host.session_factory() as session:
            conn = await begin_as_writer(session)
            await conn.execute(delete(s._host.tables.meta))
            await session.commit()
        missing = await s.set_trash_days(15)
        assert missing.success is False
        assert missing.ops == ("set_trash_days",)
        assert missing.errors[0].kind == ErrorKind.unavailable
        await s.close()

        # Opening a legacy v35 database whose vfs_meta lacks trash_days returns schema_mismatch.
        legacy_dir = tmp_path / "legacy_v35"
        legacy_dir.mkdir()
        legacy_db = legacy_dir / "vfs.sqlite"
        conn = sqlite3.connect(legacy_db)
        try:
            conn.execute(
                "CREATE TABLE vfs_meta ("
                "id INTEGER PRIMARY KEY, schema_format_version INTEGER NOT NULL, "
                "mount_identity VARCHAR(26) NOT NULL, embedding_model VARCHAR(255), "
                "embedding_dimension INTEGER, grant_revision BIGINT NOT NULL DEFAULT 0, created_at DATETIME)"
            )
            conn.execute(
                "INSERT INTO vfs_meta (id, schema_format_version, mount_identity, grant_revision) "
                "VALUES (1, 35, '01ARZ3NDEKTSV4RRFFQ69G5FAV', 0)"
            )
            conn.commit()
        finally:
            conn.close()
        legacy_storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{legacy_db}")
        refused = await legacy_storage.first_touch()
        assert refused.success is False
        assert refused.errors[0].kind == ErrorKind.schema_mismatch
        assert refused.errors[0].data == {"found": 35, "expected": SCHEMA_FORMAT_VERSION}
        await legacy_storage.close()

    async def test_stored_path_ceiling_keeps_trash_addressable_at_root_and_submount(self, tmp_path) -> None:
        root_dir, sub_dir = tmp_path / "root", tmp_path / "sub"
        root_dir.mkdir()
        sub_dir.mkdir()
        root_storage = DatabaseStorage(url=_url(root_dir))
        sub_storage = DatabaseStorage(url=_url(sub_dir))
        fs = AsyncVirtualFileSystem(storage=root_storage)
        await fs.add_mount(sub_storage, "/m")

        def path_of_bytes(total: int, prefix: str = "") -> str:
            body_len = total - len(prefix)
            # Build <=200-byte segments that sum to exact byte length `total`.
            full, rem = divmod(body_len - 5, 201)
            segs = [prefix] if prefix else []
            segs.extend(["/" + "d" * 200] * full)
            if rem > 1:
                segs.append("/" + "e" * (rem - 1))
            out = "".join(segs)
            tail_len = total - len(out) - 1
            out += "/" + "f" * (tail_len - 2) + ".t"
            assert len(out.encode()) == total
            return out

        max_stored = MAX_PATH_LENGTH - len(TRASH_ROOT)  # 1,013 bytes
        root_1013 = path_of_bytes(max_stored)
        root_1014 = path_of_bytes(max_stored + 1)
        sub_1013 = path_of_bytes(max_stored, prefix="/m")
        sub_1014 = path_of_bytes(max_stored + 1, prefix="/m")

        # 1. Creating a 1,014-byte path is refused cleanly on root and submount (write, mkdir, move, copy, restore to).
        for bad in (root_1014, sub_1014):
            assert (await fs.write(path=bad, content="no", parents=True)).errors[0].kind == ErrorKind.invalid
            assert (await fs.mkdir(bad, parents=True)).errors[0].kind == ErrorKind.invalid
        assert (await fs.write(path="/seed.txt", content="ok")).success is True
        assert (await fs.move(src="/seed.txt", dest=root_1014)).errors[0].kind == ErrorKind.invalid
        assert (await fs.copy(src="/seed.txt", dest=root_1014)).errors[0].kind == ErrorKind.invalid
        assert (await fs.delete("/seed.txt")).success is True
        assert (await fs.restore("/trash/seed.txt", to=root_1014, parents=True)).errors[0].kind == ErrorKind.invalid
        assert (await fs.destroy("/trash/seed.txt")).success is True

        # Direct DatabaseStorage write/mkdir/move/copy also cap stored paths at 1,013 bytes.
        direct_1014 = Path(root_1014)
        assert (await root_storage.write(entries=[Entry(path=direct_1014, content="no")], parents=True)).errors[
            0
        ].kind == ErrorKind.unaddressable
        assert (await root_storage.mkdir(path=direct_1014, parents=True)).errors[0].kind == ErrorKind.unaddressable
        assert (await root_storage.write(entries=[Entry(path=Path("/mv/x.txt"), content="ok")], parents=True)).success
        deep_parent = Path("/" + "/".join(["p" * 200] * 5))
        assert (await root_storage.mkdir(path=deep_parent, parents=True)).success is True
        deep_dest = Path(f"{deep_parent}/" + "q" * 7)  # 1,013 bytes -> + /x.txt = 1,019 > 1,013
        assert len(str(deep_dest)) == max_stored
        assert (await root_storage.move(operations=[ResolvedPair(src=Path("/mv"), dest=deep_dest)])).errors[
            0
        ].kind == ErrorKind.unaddressable

        # 2. Max-length 1,013-byte paths on both root and submount delete, hint, paginate, restore, and destroy cleanly.
        for target, after_sibling, trash_root, expected_trash, expected_after, middle in (
            (root_1013, "/z_after.txt", "/trash", f"/trash{root_1013}", "/trash/z_after.txt", ("/trash/m",)),
            (sub_1013, "/m/z_after.txt", "/trash/m", f"/trash{sub_1013}", "/trash/m/z_after.txt", ()),
        ):
            assert len(expected_trash.encode()) <= MAX_PATH_LENGTH
            assert (await fs.write(path=target, content="max", parents=True)).success is True
            assert (await fs.write(path=after_sibling, content="after")).success is True
            assert (await fs.delete(target)).success is True
            assert (await fs.delete(after_sibling)).success is True

            missed = await fs.read(target)
            assert missed.success is False
            assert missed.errors[0].kind == ErrorKind.not_found
            assert (missed.errors[0].data or {}).get("vfs.trash_path") == expected_trash
            assert Path(expected_trash) == expected_trash

            # Paginate across the max-length trash entry and resume with its continuation key.
            drained: list[str] = []
            cursor: str | None = None
            while True:
                page = await fs.ls(trash_root, after=cursor, limit=1)
                assert page.success is True
                drained.extend(str(p) for p in page.paths)
                if page.next_after is None:
                    break
                cursor = str(page.next_after)
            assert tuple(drained) == (expected_trash, *middle, expected_after)

            # Targeted restore and targeted destroy both accept the max-length trash address.
            restored = await fs.restore(expected_trash)
            assert restored.success is True
            assert (await fs.delete(target)).success is True
            destroyed = await fs.destroy(expected_trash)
            assert destroyed.success is True
            assert destroyed.paths == (expected_trash,)
            assert (await fs.destroy(expected_after)).success is True

            # Also verify trash root listing succeeds cleanly.
            assert (await fs.ls(trash_root)).success is True

        # 3. Moved restore descendant in 1,014..1,024-byte band (including multibyte UTF-8) is refused as unaddressable.
        mb_child = "/r/" + "/".join(["é" * 99] * 5) + "/f.t"  # 3 + 994 + 4 = 1,001 bytes (<1,013), 506 chars
        assert len(mb_child) < max_stored and len(mb_child.encode()) == 1001
        assert (await root_storage.write(entries=[Entry(path=Path(mb_child), content="mb")], parents=True)).success
        assert (await root_storage.delete(path=Path("/r"))).success is True
        # Rewriting /r -> /rrrrrrrrrrrrrrr adds 13 bytes -> 1,014 bytes (<=1,024, >1,013).
        mb_overflow = await root_storage.restore(path=Path("/r"), to=Path("/" + "r" * 15), parents=True)
        assert mb_overflow.success is False
        assert mb_overflow.errors[0].kind == ErrorKind.unaddressable

        # Multibyte write directly to DatabaseStorage at 1,014 bytes (len < 1,013) is refused as unaddressable.
        mb_1014 = Path("/" + "/".join(["é" * 100] * 5) + "/" + "a" * 8)  # 1,014 bytes, 514 chars
        assert len(str(mb_1014)) < max_stored and len(str(mb_1014).encode()) == max_stored + 1
        assert (await root_storage.write(entries=[Entry(path=mb_1014, content="no")], parents=True)).errors[
            0
        ].kind == ErrorKind.unaddressable

        await fs.close()

    async def test_submount_directory_transfers_and_restores_honor_global_stored_ceiling(self, tmp_path) -> None:
        root_dir, sub_dir = tmp_path / "root", tmp_path / "sub"
        root_dir.mkdir()
        sub_dir.mkdir()
        root_storage = DatabaseStorage(url=_url(root_dir))
        sub_storage = DatabaseStorage(url=_url(sub_dir))
        policy_seen: list[str] = []

        @policy
        async def observe_restore(step: Step) -> Decision:
            policy_seen.append(type(step).__name__)
            return Decision.allow()

        fs = AsyncVirtualFileSystem(storage=root_storage, policies=[observe_restore])
        await fs.add_mount(sub_storage, "/submount", authority=Authority.system())  # 9 B -> local ceiling = 1,004 B

        # Global length: 9 (/submount) + 2 (/a) + 1000 (5 x 200-byte segments) = 1,011 bytes (local = 1,002 bytes).
        tail = "/" + "/".join(["x" * 199] * 5)  # 1,000 bytes
        assert len(tail) == 1000
        orig = f"/submount/a{tail}"
        assert len(orig) == 1011
        assert (await fs.write(path=orig, content="ok", parents=True, authority=Authority.system())).success is True

        # Moving /a -> /aaa adds 2 bytes -> global 1,013 (exact ceiling, local 1,004) -> succeeds!
        moved_ok = await fs.move(src="/submount/a", dest="/submount/aaa", authority=Authority.system())
        assert moved_ok.success is True
        # Moving /aaa -> /aaaa adds 1 byte -> global 1,014 (>1,013, local 1,005 <= 1,013) -> refused as unaddressable!
        moved_over = await fs.move(src="/submount/aaa", dest="/submount/aaaa", authority=Authority.system())
        assert moved_over.success is False
        assert moved_over.errors[0].kind == ErrorKind.unaddressable
        # Copying /aaa -> /bbbb also overflows global 1,014 -> refused as unaddressable!
        copied_over = await fs.copy(src="/submount/aaa", dest="/submount/bbbb", authority=Authority.system())
        assert copied_over.success is False
        assert copied_over.errors[0].kind == ErrorKind.unaddressable

        # Moved restore under /submount honors the same global ceiling (including through policy admits).
        assert (await fs.delete("/submount/aaa", authority=Authority.system())).success is True
        policy_seen.clear()
        restore_over = await fs.restore("/trash/submount/aaa", to="/submount/cccc", authority=ANN)
        assert restore_over.success is False
        assert restore_over.errors[0].kind == ErrorKind.unaddressable
        assert policy_seen == []  # refused by admits before consulting host policy

        restore_ok = await fs.restore("/trash/submount/aaa", to="/submount/ccc", authority=ANN)
        assert restore_ok.success is True
        assert policy_seen == ["RestoreStep"]

        await fs.close()

    async def test_legacy_overlong_tombstone_never_crashes_or_leaks_overlong_paths(self, tmp_path) -> None:
        root_dir, locked_dir = tmp_path / "root", tmp_path / "locked"
        root_dir.mkdir()
        locked_dir.mkdir()
        storage = DatabaseStorage(url=_url(root_dir))
        locked_storage = DatabaseStorage(url=_url(locked_dir))
        assert (await storage.set_trash_days(0)).success is True
        seen_narrowed: list[Step] = []

        @policy
        async def record_move(step: Step) -> Decision:
            seen_narrowed.append(step)
            return Decision.allow()

        fs = AsyncVirtualFileSystem(storage=storage, policies=[record_move])
        await fs.add_mount(locked_storage, "/locked", authority=Authority.system())
        parent = "/" + "/".join(["a" * 200] * 5)  # 1,005 bytes
        sibling = f"{parent}/z.txt"  # 1,011 bytes -> trash = 1,022 bytes
        assert (await fs.write(path=sibling, content="ok", parents=True, authority=Authority.system())).success is True
        assert (await fs.delete(sibling, authority=Authority.system())).success is True
        assert (await fs.write(path="/short.txt", content="src", authority=Authority.system())).success is True

        # Insert legacy >1,013-byte tombstoned file, tombstoned dir, and live file directly in SQL.
        host = storage._host
        entry = host.tables.entry
        past = datetime.now(UTC) - timedelta(seconds=5)
        legacy_deleted = f"{parent}/" + "b" * 14  # 1,020 bytes -> trash = 1,031 bytes (sorts before z.txt)
        legacy_dir = f"{parent}/" + "c" * 9  # 1,015 bytes -> trash = 1,026 bytes
        legacy_live = f"{parent}/" + "d" * 14  # 1,020 bytes
        assert len(legacy_deleted) == 1020 and len(legacy_dir) == 1015 and len(legacy_live) == 1020
        async with host.session_factory() as session:
            await begin_as_writer(session)
            parent_id = (await session.execute(select(entry.c.entry_id).where(entry.c.path == parent))).scalar_one()
            await session.execute(update(entry).where(entry.c.path == sibling).values(deleted_at=past))
            tomb_id = str(ULID())
            dir_tomb_id = str(ULID())
            await session.execute(
                insert(entry).values(
                    entry_id=tomb_id,
                    parent_id=parent_id,
                    path=legacy_deleted,
                    name=legacy_deleted.rsplit("/", 1)[-1],
                    kind="file",
                    version=1,
                    name_generation=1,
                    everyone_level=LEVEL_RANK["read_write"],
                    size_bytes=0,
                    lines=0,
                    created_at=past,
                    updated_at=past,
                    deleted_at=past,
                    trash_root_id=tomb_id,
                )
            )
            await session.execute(
                insert(entry).values(
                    entry_id=dir_tomb_id,
                    parent_id=parent_id,
                    path=legacy_dir,
                    name=legacy_dir.rsplit("/", 1)[-1],
                    kind="directory",
                    version=1,
                    name_generation=1,
                    everyone_level=LEVEL_RANK["read_write"],
                    size_bytes=0,
                    lines=0,
                    created_at=past,
                    updated_at=past,
                    deleted_at=past,
                    trash_root_id=dir_tomb_id,
                )
            )
            await session.execute(
                insert(entry).values(
                    entry_id=str(ULID()),
                    parent_id=parent_id,
                    path=legacy_live,
                    name=legacy_live.rsplit("/", 1)[-1],
                    kind="file",
                    version=1,
                    name_generation=0,
                    everyone_level=LEVEL_RANK["read_write"],
                    size_bytes=0,
                    lines=0,
                    created_at=past,
                    updated_at=past,
                )
            )
            await session.commit()

        # 1. Reading the legacy tombstoned path returns classified not_found with overflow record, never ValueError.
        missed = await fs.read(legacy_deleted)
        assert missed.success is False
        assert missed.errors[0].kind == ErrorKind.not_found
        data = missed.errors[0].data or {}
        assert data.get(TRASHED_KEY) is True
        assert "vfs.trash_path" not in data
        assert data["vfs.overflow"]["trash_path"] == TRASH_ROOT + legacy_deleted

        # Missing-parent refusal under a legacy deleted dir renders an addressable restore hint (not >1,024-byte trash).
        child_miss = await fs.read(f"{legacy_dir}/x.txt")
        assert child_miss.success is False and child_miss.errors[0].kind == ErrorKind.not_found
        rendered = child_miss.to_str()
        assert f"Restore {legacy_dir} first." in rendered and TRASH_ROOT not in rendered
        assert (await fs.restore(legacy_dir, to="/rescued_dir", authority=Authority.system())).success is True

        # 2. Direct DatabaseStorage trash reads never leak >1,024-byte Paths (warning has source=None).
        direct_ls = await storage.ls(path=Path(TRASH_ROOT))
        assert direct_ls.success is True
        assert direct_ls.paths == (f"{TRASH_ROOT}{sibling}",)
        assert any(
            e.kind is ErrorKind.unaddressable and e.severity is Severity.warning and e.source is None
            for e in direct_ls.errors
        )
        direct_paged = await storage.ls(path=Path(TRASH_ROOT), limit=1)
        assert direct_paged.success is True and direct_paged.paths == () and direct_paged.next_after is None

        # Router-level listing/paginating stamps source="/" and keeps siblings intact.
        listed = await fs.ls("/trash")
        assert listed.success is True
        assert listed.paths == (f"/trash{sibling}", "/trash/locked")
        assert all(len(p.encode()) <= MAX_PATH_LENGTH for p in listed.paths)
        assert any(
            e.kind is ErrorKind.unaddressable and e.severity is Severity.warning and e.source == Path("/")
            for e in listed.errors
        )

        paged_trash = await fs.ls("/trash", limit=1)
        assert paged_trash.success is True
        assert paged_trash.paths == ("/trash/locked",)
        assert paged_trash.next_after is None
        assert any(e.kind is ErrorKind.unaddressable and e.severity is Severity.warning for e in paged_trash.errors)

        # 3. Direct DatabaseStorage.destroy(TRASH_ROOT) purges the legacy row without leaking overlong Change.path.
        emptied = await storage.destroy(path=Path(TRASH_ROOT), authority=Authority.system())
        assert emptied.success is True
        assert emptied.paths == (f"{TRASH_ROOT}{sibling}",)
        assert all(len(p.encode()) <= MAX_PATH_LENGTH for p in emptied.paths)
        assert any(
            e.kind is ErrorKind.unaddressable and e.severity is Severity.warning and e.source is None
            for e in emptied.errors
        )

        # 4. Direct DatabaseStorage replace=True move/copy onto legacy >1,013-byte dest is refused as unaddressable.
        mv_replace = await storage.move(
            operations=[ResolvedPair(src=Path("/short.txt"), dest=Path(legacy_live))], replace=True
        )
        assert mv_replace.success is False and mv_replace.errors[0].kind == ErrorKind.unaddressable
        cp_replace = await storage.copy(
            operations=[ResolvedPair(src=Path("/short.txt"), dest=Path(legacy_live))], replace=True
        )
        assert cp_replace.success is False and cp_replace.errors[0].kind == ErrorKind.unaddressable

        # Narrowed engine key_byte_budget is enforced on transfers too.
        saved_profile = storage._host._profile
        storage._host._profile = replace(saved_profile, key_byte_budget=32)
        try:
            short_over = Path("/" + "k" * 40 + ".txt")
            assert (await storage.move(operations=[ResolvedPair(src=Path("/short.txt"), dest=short_over)])).errors[
                0
            ].kind == ErrorKind.unaddressable
        finally:
            storage._host._profile = saved_profile

        # 5. Policy-narrowed move batch with a legacy >1,013-byte source + if_vids succeeds for the admitted mount.
        assert (await fs.write(path="/locked/a.txt", content="l", authority=Authority.system())).success is True
        assert (await fs.set_posture("/locked", "read", authority=Authority.system())).success is True
        live_stat = await fs.stat(legacy_live, authority=ANN)
        assert live_stat.success is True
        live_vid = live_stat.rows[0].vid
        assert live_vid is not None
        seen_narrowed.clear()
        rescued = await fs.move(
            moves=[(legacy_live, "/rescued.txt"), ("/locked/a.txt", "/locked/b.txt")],
            if_vids={legacy_live: live_vid},
            authority=ANN,
        )
        assert rescued.paths == ("/rescued.txt",)
        assert any(e.kind is ErrorKind.permission_denied for e in rescued.errors)
        assert len(seen_narrowed) == 1

        await fs.close()


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
async def test_a_restore_of_member_directories_seeks_one_range_of_the_trash_root_path_index_each(
    env_var: str | None, tmp_path: Any
) -> None:
    """Guards the update planned on the root alone, which reads a set's every row for each directory restored."""
    async with AsyncExitStack() as stack:
        if env_var is None:
            storage = DatabaseStorage(url=_url(tmp_path))
            stack.push_async_callback(storage.close)
        else:
            storage = await stack.enter_async_context(server_storage(env_var))
        dirs = await planted_sets(storage)
        host = storage._host

        async def restore(session: AsyncSession) -> None:
            if host.profile.name == "sqlite":
                await begin_as_writer(session)
            await trash_module._restore_member_subtrees(session, host.tables.entry, host.profile, 100, dirs[:1])

        plan = "\n".join(await plan_as_sent(storage, restore))

    if env_var is None:
        ranged = "USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)"
        assert "SEARCH vfs_entries " + ranged in plan, plan
    else:
        scan = plan[plan.index("ix_vfs_entries_trash_root_path") :]
        assert "trash_root_id" in scan and "path" in scan and "Seq Scan" not in plan, plan
