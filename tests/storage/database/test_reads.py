"""The read family over seeded rows — verbs, scopes, failures, collation.

Reads land before mutations, so every case here seeds through Core and
then exercises the read verbs: content and metadata shapes, projection
masks, the namespace liveness scopes, failure classification and retry,
unicode ordering under binary collation, and the stubs standing in for
verbs that have not landed.
"""

from __future__ import annotations

import math
import random
import re
import sqlite3
import threading
from contextlib import asynccontextmanager, closing
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event, insert, select, text, update
from sqlalchemy.exc import DBAPIError
from ulid import ULID

from tests.support.database_helpers import _SqliteError, _url, begin_as_writer, writer_engine
from tests.support.loop_ticks import LoopTicker
from tests.support.oracles import glob as glob_oracle
from tests.support.plan_store import PATH_INDEXES, reads_a_root
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import is_statistics_statement
from vfs import AsyncVirtualFileSystem
from vfs import deadline as deadline_module
from vfs.authority import Authority, Principal
from vfs.deadline import row_ceiling
from vfs.models import Edge, Entry, EntryRow, content_digest
from vfs.models.entry import CONTENT_KINDS
from vfs.models.rows import LIVE_NAME_INDEX, SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.paths import Path, extract_extension
from vfs.pattern_matching import ScopeChannel
from vfs.pattern_matching import glob as glob_module
from vfs.results import ErrorKind, Graph, Severity
from vfs.results.projection import ROW_FIELDS
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import reads as reads_module
from vfs.storage.backends.database.dialects import GENERIC, SQLITE, StaleSnapshot, arm_budget, membership_budget
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.fresh import SIGNED_PAGE_BINDS
from vfs.storage.backends.database.likes import folded_like, glob_like
from vfs.storage.backends.database.pathterms import compile_channel
from vfs.storage.backends.database.point_reads import render_notes
from vfs.storage.backends.database.reads import (
    ARM_FIXED_BINDS,
    CHANNEL_ARM_BINDS,
    ENTRY_OBSERVATION_FIELDS,
    NO_SCOPE_FACTS,
    ROOT_ARM_BINDS,
    TRASH_NEWEST_BINDS,
    admit_scope,
    channel_facts,
    effective_columns,
    ext_membership,
    scope_facts,
    side_scope,
)
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import LEVEL_RANK
from vfs.vid import VidMint

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence

    from vfs.results import Rows

SYSTEM = Authority.system()

# ---------------------------------------------------------------------------
# Read family + glob — seeded directly through Core (writes land later)
# ---------------------------------------------------------------------------


async def _seed(storage: DatabaseStorage, rows: list[tuple[str, str, str | None]]) -> None:
    """Plant rows the way the write slices later will: entries + content.

    Reads land before mutations, so tests seed through Core directly —
    ancestors are minted as directories, files get a content row, and
    every row gets a distinct version.
    """
    assert (await storage.first_touch()).success is True
    tables = storage._host.tables
    now = datetime.now(UTC)
    async with storage._host.session_factory() as session:
        conn = await begin_as_writer(session)
        root_key = (await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/"))).scalar_one()
        ids: dict[str, str] = {"/": root_key}
        version = 0

        async def ensure(path: str, kind: str, content: str | None) -> None:
            nonlocal version
            if path in ids:
                return
            parent = path.rsplit("/", 1)[0] or "/"
            if parent not in ids:
                await ensure(parent, "directory", None)
            version += 1
            entry_key = str(ULID())
            await conn.execute(
                insert(tables.entry).values(
                    entry_id=entry_key,
                    parent_id=ids[parent],
                    path=path,
                    name=path.rsplit("/", 1)[1],
                    kind=kind,
                    ext=Path(path).ext,
                    version=version,
                    size_bytes=len(content.encode()) if content is not None else 0,
                    content_hash=content_digest(content) if content is not None else None,
                    lines=content.count("\n") + 1 if content else 0,
                    everyone_level=LEVEL_RANK["read_write"],
                    created_at=now,
                    updated_at=now,
                )
            )
            ids[path] = entry_key
            if content is not None:
                await conn.execute(insert(tables.content).values(entry_id=entry_key, created_at=now, content=content))

        for path, kind, content in rows:
            await ensure(path, kind, content)
        await session.commit()


class TestReadFamily:
    """Verb behavior over seeded rows — the slice's own verification.

    The conformance suite exercises these paths in full once the write
    slice lands (its fixtures are built through the mutation verbs);
    until then these tests are what proves the read family.
    """

    @pytest.fixture
    async def storage(self, tmp_path):
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(
            storage,
            [
                ("/top.txt", "file", "hello world"),
                ("/docs/Zed.txt", "file", "zulu"),
                ("/docs/a.txt", "file", "alpha"),
                ("/docs/b.md", "file", "bravo"),
                ("/docs/sub/c.txt", "file", "charlie"),
            ],
        )
        yield storage
        await storage.close()

    async def test_read_returns_content(self, storage: DatabaseStorage) -> None:
        result = await storage.read(path=Path("/docs/a.txt"))
        assert result.success is True
        row = result.rows[0]
        assert row.content == "alpha"
        assert row.kind == "file"
        assert row.version is not None
        assert "content" in row.populated

    async def test_read_on_a_directory_is_wrong_kind(self, storage: DatabaseStorage) -> None:
        result = await storage.read(path=Path("/docs"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.wrong_kind
        assert result.errors[0].message == "Wrong kind: directory"
        assert result.errors[0].data == {"kind": "directory"}

    async def test_read_batch_keeps_good_rows_and_classifies_misses(self, storage: DatabaseStorage) -> None:
        targets = [Path("/docs/a.txt"), Path("/missing.txt")]
        result = await storage.read(paths=targets)
        assert result.success is False
        assert [o.path for o in result.rows] == ["/docs/a.txt"]
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/missing.txt"
        assert result.errors[0].data is None  # the locus already names the row; no second entry

    async def test_stat_shapes_and_mask(self, storage: DatabaseStorage) -> None:
        file_row = (await storage.stat(path=Path("/docs/a.txt"))).rows[0]
        assert file_row.kind == "file"
        assert file_row.size_bytes == len(b"alpha")
        assert file_row.content is None
        assert {"path", "kind", "version"} <= file_row.populated

        dir_row = (await storage.stat(path=Path("/docs"))).rows[0]
        assert dir_row.kind == "directory"
        assert dir_row.size_bytes is None  # the NOT NULL 0 never reads as a size
        assert "size_bytes" in dir_row.populated  # fetched-and-null stays masked

    async def test_missing_ancestor_classifies_not_found_at_that_component(self, storage: DatabaseStorage) -> None:
        for verb in (storage.read, storage.stat, storage.ls, storage.tree):
            result = await verb(path=Path("/ghost/deep/x.txt"))
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.not_found
            assert result.errors[0].path == "/ghost"

    async def test_file_ancestor_classifies_wrong_kind_at_that_component(self, storage: DatabaseStorage) -> None:
        for verb in (storage.read, storage.stat, storage.ls, storage.tree):
            result = await verb(path=Path("/top.txt/deep/x.txt"))
            assert result.success is False
            assert result.errors[0].kind == ErrorKind.wrong_kind
            assert result.errors[0].path == "/top.txt"

    async def test_sibling_misses_under_one_dead_ancestor_stay_distinct(self, storage: DatabaseStorage) -> None:
        targets = [Path("/dead/x"), Path("/dead/y")]
        result = await storage.stat(paths=targets)
        assert len(result.errors) == 2
        assert {e.path for e in result.errors} == {"/dead"}
        assert {(e.data or {}).get("vfs.target") for e in result.errors} == {"/dead/x", "/dead/y"}

    async def test_ls_orders_children_by_byte_value(self, storage: DatabaseStorage) -> None:
        result = await storage.ls(path=Path("/docs"))
        assert [o.path for o in result.rows] == [
            "/docs/Zed.txt",  # Z (0x5A) sorts before a (0x61) under binary collation
            "/docs/a.txt",
            "/docs/b.md",
            "/docs/sub",
        ]

    async def test_ls_defaults_to_the_root(self, storage: DatabaseStorage) -> None:
        result = await storage.ls()
        assert [o.path for o in result.rows] == ["/docs", "/top.txt"]

    async def test_ls_file_target_lists_itself(self, storage: DatabaseStorage) -> None:
        result = await storage.ls(path=Path("/top.txt"))
        assert [o.path for o in result.rows] == ["/top.txt"]

    async def test_tree_orders_by_path_and_budgets_depth(self, storage: DatabaseStorage) -> None:
        full = await storage.tree(path=Path("/docs"))
        assert [o.path for o in full.rows] == [
            "/docs/Zed.txt",
            "/docs/a.txt",
            "/docs/b.md",
            "/docs/sub",
            "/docs/sub/c.txt",
        ]
        shallow = await storage.tree(path=Path("/docs"), max_depth=1)
        assert [o.path for o in shallow.rows] == [
            "/docs/Zed.txt",
            "/docs/a.txt",
            "/docs/b.md",
            "/docs/sub",
        ]

    async def test_tree_from_the_root_excludes_the_root_row(self, storage: DatabaseStorage) -> None:
        result = await storage.tree(path=Path("/"), max_depth=1)
        assert [o.path for o in result.rows] == ["/docs", "/top.txt"]

    async def test_tree_on_a_file_returns_just_that_row(self, storage: DatabaseStorage) -> None:
        result = await storage.tree(path=Path("/top.txt"))
        assert [o.path for o in result.rows] == ["/top.txt"]

    async def test_tree_rejects_a_sub_one_max_depth_without_touching_the_database(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        result = await storage.tree(path=Path("/"), max_depth=0)
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.invalid
        assert storage.mount_identity is None  # refused before first touch
        await storage.close()

    async def test_projection_narrows_the_select_and_stamps_the_mask(self, storage: DatabaseStorage) -> None:
        result = await storage.stat(path=Path("/docs/a.txt"), columns=frozenset({"size_bytes", "mime_type"}))
        row = result.rows[0]
        assert row.populated == {"path", "kind", "version", "vid", "size_bytes", "mime_type"}
        assert row.mime_type is None  # fetched, and null
        assert row.content_hash is None
        assert "content_hash" not in row.populated  # not fetched

    async def test_read_projection_controls_the_content_fetch(self, storage: DatabaseStorage) -> None:
        without = (await storage.read(path=Path("/docs/a.txt"), columns=frozenset({"path"}))).rows[0]
        assert without.content is None
        assert "content" not in without.populated
        with_content = (await storage.read(path=Path("/docs/a.txt"), columns=frozenset({"content"}))).rows[0]
        assert with_content.content == "alpha"
        assert "content" in with_content.populated

    async def test_glob_projection_stamps_exactly_the_requested_mask(self, storage: DatabaseStorage) -> None:
        # Exact equality, not subset: the name/ext ride serves the row
        # gate and must never leak into a narrow columns= observation.
        result = await storage.glob(patterns=("*.txt",), columns=frozenset({"path"}))
        assert result.rows
        assert all(o.populated == {"path", "kind", "version", "vid"} for o in result.rows)

    async def test_projection_of_an_unbacked_field_serves_identity_only(self, storage: DatabaseStorage) -> None:
        # A requested field with no entries-table column is dropped from
        # the mask, never a raw column lookup that would raise past _execute.
        result = await storage.stat(path=Path("/docs/a.txt"), columns=frozenset({"score", "content"}))
        assert result.success is True
        assert result.rows[0].populated == {"path", "kind", "version", "vid"}

    def test_entry_observation_fields_track_the_column_vocabulary(self) -> None:
        # Drift pin: the servable set is exactly the entry row's fields
        # the entries table backs — a new mirrored column must land here.
        cols = {c.name for c in build_vfs_tables().entry.columns}
        assert set(EntryRow.model_fields) & cols == ENTRY_OBSERVATION_FIELDS
        # A grep hit's lines share a name with the table's line count and are no column of it.
        assert (ROW_FIELDS - set(EntryRow.model_fields)) & cols == {"lines"}

    async def test_glob_matches_names_and_full_paths(self, storage: DatabaseStorage) -> None:
        by_name = await storage.glob(patterns=("*.txt",))
        assert [o.path for o in by_name.rows] == [
            "/docs/Zed.txt",
            "/docs/a.txt",
            "/docs/sub/c.txt",
            "/top.txt",
        ]
        by_path = await storage.glob(patterns=("/docs/*.txt",))
        assert [o.path for o in by_path.rows] == ["/docs/Zed.txt", "/docs/a.txt"]
        recursive = await storage.glob(patterns=("/docs/**/*.txt",))
        assert [o.path for o in recursive.rows] == ["/docs/Zed.txt", "/docs/a.txt", "/docs/sub/c.txt"]

    async def test_glob_scope_ext_and_max_count(self, storage: DatabaseStorage) -> None:
        scoped = await storage.glob(patterns=("/docs/**/*",))
        assert all(str(o.path).startswith("/docs") for o in scoped.rows)
        by_ext = await storage.glob(patterns=("*",), ext=("md",))
        assert [o.path for o in by_ext.rows] == ["/docs/b.md"]
        capped = await storage.glob(patterns=("*.txt",), max_count=2)
        assert len(capped.rows) == 2

    async def test_glob_character_class_falls_back_to_fnmatch(self, storage: DatabaseStorage) -> None:
        result = await storage.glob(patterns=("[ab]*.txt",))
        assert [o.path for o in result.rows] == ["/docs/a.txt"]

    async def test_glob_escapes_like_metacharacters(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/da_a.txt", "file", "x"), ("/daxa.txt", "file", "x")])
        result = await storage.glob(patterns=("da_a.txt",))
        assert [o.path for o in result.rows] == ["/da_a.txt"]
        await storage.close()

    async def test_read_family_emits_selects_only_and_ls_keys_on_parent_id(self, tmp_path) -> None:
        # The module docstring's statement-shape promises, pinned the way
        # the write family pins its counts: SELECTs only, and ls children
        # come from parent_id equality — never a path prefix scan.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/docs/a.txt", "file", "alpha")])
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        assert (await storage.read(path=Path("/docs/a.txt"))).success is True
        assert (await storage.stat(path=Path("/docs/a.txt"))).success is True
        assert (await storage.ls(path=Path("/docs"))).success is True
        assert (await storage.tree(path=Path("/"))).success is True
        assert (await storage.glob(patterns=("*.txt",))).success is True
        queries = [s for s in statements if not s.startswith(("BEGIN", "COMMIT", "ROLLBACK", "PRAGMA"))]
        assert queries and all(s.lstrip().startswith("SELECT") for s in queries), queries
        children = [s for s in queries if "parent_id IN" in s]
        assert children, queries
        await storage.close()

    async def test_prefix_escaping_bounds_tree_and_scoped_glob(self, tmp_path) -> None:
        # The escaped LIKE prefix is the sole subtree filter for both
        # verbs: a metacharacter in a directory name must not widen it.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/da_a/x.txt", "file", "in"), ("/daxa/y.txt", "file", "out")])
        subtree = await storage.tree(path=Path("/da_a"))
        assert [str(o.path) for o in subtree.rows] == ["/da_a/x.txt"]
        scoped = await storage.glob(patterns=("/da_a/**/*",))
        assert [str(o.path) for o in scoped.rows] == ["/da_a/x.txt"]
        await storage.close()


class TestGlobLikeTranslator:
    """Unit rows on the LIKE prefilter translation — superset by construction.

    The translation must never under-match the glob authority: a whole
    ``**`` component fuses with its trailing separator into one ``%`` so
    the zero-depth match survives; anything inexpressible returns None
    and falls back to the escaped literal-prefix LIKE.
    """

    def test_whole_double_star_component_fuses_with_its_separator(self) -> None:
        # The motivating row: /docs/%%/%.txt would demand a literal slash
        # and silently drop the zero-depth match /docs/a.txt.
        assert glob_like("/docs/**/*.txt") == "/docs/%%.txt"

    def test_double_star_at_the_edges(self) -> None:
        assert glob_like("/docs/**") == "/docs/%"
        assert glob_like("**/*.txt") == "%%.txt"
        assert glob_like("**") == "%"

    def test_single_star_and_question_stay_deliberately_loose(self) -> None:
        assert glob_like("/docs/*.txt") == "/docs/%.txt"
        assert glob_like("/d?cs/a.txt") == "/d_cs/a.txt"

    def test_mid_component_double_star_is_inexpressible(self) -> None:
        assert glob_like("/docs/a**b.txt") is None
        assert glob_like("/docs/***/x.txt") is None
        assert glob_like("a**b") is None

    def test_character_class_is_inexpressible(self) -> None:
        assert glob_like("/docs/[ab].txt") is None

    def test_like_metacharacters_escape_including_backslash(self) -> None:
        assert glob_like("/da_a/x%y.txt") == "/da\\_a/x\\%y.txt"
        assert glob_like("/a\\b/*.txt") == "/a\\\\b/%.txt"

    def test_no_emitted_like_contains_a_dangling_escape(self) -> None:
        # Postgres errors data-dependently on a dangling-escape LIKE, so
        # the invariant is structural: every escape char starts a pair.
        patterns = ["/a\\", "\\", "/docs/*\\", "/x%\\", "**/x\\", "/_%\\\\"]
        for pattern in patterns:
            like = glob_like(pattern)
            assert like is not None
            i = 0
            while i < len(like):
                if like[i] == "\\":
                    assert i + 1 < len(like), f"dangling escape in {like!r}"
                    i += 2
                else:
                    i += 1


class TestExtPushdown:
    """The ext filters reach SQL as AND-ed narrowing; the verify stays on."""

    @staticmethod
    def _recorded(storage: DatabaseStorage) -> list[str]:
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        return statements

    async def test_ext_parameter_pushes_down_as_membership(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a.py", "file", "x"), ("/b.txt", "file", "x")])
        statements = self._recorded(storage)
        result = await storage.glob(patterns=("*",), ext=("py",))
        assert [str(o.path) for o in result.rows] == ["/a.py"]
        assert any("ext IN" in s for s in statements), statements
        await storage.close()

    async def test_pattern_derived_ext_narrows_with_the_dotfile_arm(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a.txt", "file", "x"), ("/b.py", "file", "x")])
        statements = self._recorded(storage)
        result = await storage.glob(patterns=("**/*.txt",))
        assert [str(o.path) for o in result.rows] == ["/a.txt"]
        derived = [s for s in statements if "ext = " in s]
        assert derived and all("name = " in s for s in derived), statements
        await storage.close()

    async def test_oversized_ext_tuple_skips_the_pushdown(self, tmp_path) -> None:
        # A filter never becomes a fan-out: past the membership budget the
        # Python gate alone narrows, and the result is identical.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a.py", "file", "x")])
        oversized = (*(f"e{i}" for i in range(storage._host.membership_budget + 1)), "py")
        statements = self._recorded(storage)
        result = await storage.glob(patterns=("*",), ext=oversized)
        assert [str(o.path) for o in result.rows] == ["/a.py"]
        assert not any("ext IN" in s for s in statements), statements
        await storage.close()

    async def test_ext_binds_shrink_the_pattern_fan_chunk(self, tmp_path, monkeypatch) -> None:
        # The ext membership rides inside every arm, so its binds buy
        # arms out of each chunk — the sum stays inside the engine's
        # parameter budget instead of exceeding it.
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: 48))
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/d0/a.py", "file", "x")])
        composed = tuple(f"/d{i}/**/*" for i in range(20))
        statements = self._recorded(storage)
        await storage.glob(patterns=composed, ext=("py", "e1", "e2", "e3", "e4", "e5"))
        fanned = [s for s in statements if "ext IN" in s]
        # Budget 48 → membership 16: 6 ext binds beside 6 fixed arm
        # binds leave one arm per chunk — 20 chunks for 20 patterns.
        assert len(fanned) == 20, len(fanned)

    async def test_stored_ext_agrees_with_the_path_law_on_every_row(self, tmp_path) -> None:
        # One law, whole table: after writes, minted parents, renames on
        # both transfer verbs, and a trash hop, every stored ext equals
        # extract_extension of the row's own path.
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.first_touch()).success is True
        await storage.write(entries=[Entry(path=Path("/a/b.txt"), content="x")], parents=True)
        await storage.mkdir(path=Path("/v1.py"))
        await storage.write(entries=[Entry(path=Path("/v1.py/c.md"), content="x")])
        assert (await storage.copy(operations=[ResolvedPair(src=Path("/a/b.txt"), dest=Path("/a/d.png"))])).success
        assert (await storage.move(operations=[ResolvedPair(src=Path("/a/d.png"), dest=Path("/a/e"))])).success
        assert (await storage.delete(path=Path("/v1.py/c.md"))).success is True
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            rows = (await session.execute(select(tables.entry.c.path, tables.entry.c.ext))).all()
        assert len(rows) == 6
        for path, ext in rows:
            assert ext == extract_extension(Path(path)), (path, ext)
        await storage.close()

    async def test_dot_only_ext_element_never_drops_extensionless_rows(self, tmp_path) -> None:
        # ext=(".",) normalizes to the empty extension, which matches
        # extensionless rows in the Python gate; SQL IN ('') would drop
        # them (stored ext is NULL), so the pushdown must stand down.
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/README", "file", "x"), ("/a.py", "file", "x")])
        result = await storage.glob(patterns=("*",), ext=(".",))
        assert [str(o.path) for o in result.rows] == ["/README"]
        await storage.close()

    def test_the_rideability_pair_travels_together(self) -> None:
        # One owner for the ride condition: predicate and bind count come
        # from the same call, so budget arithmetic cannot drift from SQL.
        entry = build_vfs_tables().entry
        ride = ext_membership(entry, frozenset({"py", "txt"}), 16)
        assert ride.binds == 2 and ride.predicate is not None
        for stand_down in (frozenset(), frozenset({""}), frozenset({"py", ""})):
            assert ext_membership(entry, stand_down, 16) == (None, 0)
        oversized = frozenset(f"e{i}" for i in range(17))
        assert ext_membership(entry, oversized, 16) == (None, 0)


class TestPatternFan:
    """The batched executor: pure-OR arms, dead-arm drops, one session."""

    async def test_every_pattern_arm_statement_fits_the_budget(self, tmp_path, monkeypatch) -> None:
        """Guards: an arm's fixed binds charged below what the arm sends (its meta exclusion's
        subtree pair among them), so a chunk of arms overruns the parameter budget."""
        budget = 1_000  # tight enough that the chunk stays under the arm ceiling
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: budget))
        storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
        await _seed(storage, [("/part00042/a.parquet", "file", "x"), ("/part00042/b/SKILL.md", "file", "x")])
        statements = _recorded(storage)
        patterns = tuple(f"/part{i:05}/**/*.parquet" for i in range(2_000))
        result = await storage.glob(patterns=patterns, kind="file")
        assert [str(o.path) for o in result.rows] == ["/part00042/a.parquet"]
        host = storage._host
        ride = ext_membership(host.tables.entry, frozenset(), host.membership_budget)
        chunk = arm_budget(host.profile, budget, ARM_FIXED_BINDS + ride.binds)
        fan = [(s, p) for s, p in statements if s.startswith("SELECT") and "vfs_entries.path LIKE" in s]
        assert len(fan) == math.ceil(len(patterns) / chunk)
        assert max(len(parameters) for _statement, parameters in fan) == chunk * (8 + ride.binds)
        # A whole literal leaf rides a ninth bind, its name's equality, beside the path's LIKE.
        statements.clear()
        named = tuple(f"/part{i:05}/**/SKILL.md" for i in range(2_000))
        result = await storage.glob(patterns=named, kind="file")
        assert [str(o.path) for o in result.rows] == ["/part00042/b/SKILL.md"]
        fan = [(s, p) for s, p in statements if s.startswith("SELECT") and "vfs_entries.path LIKE" in s]
        assert len(fan) == math.ceil(len(named) / chunk)
        assert max(len(parameters) for _statement, parameters in fan) == chunk * (9 + ride.binds)
        await storage.close()

    async def test_a_contradicted_arm_is_dead_before_sql(self, tmp_path) -> None:
        # A derived ext contradicting the caller's set is provably empty:
        # the arm never reaches SQL, and the live arm still serves.
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _seed(storage, [("/a/x.py", "file", "x"), ("/b/y.txt", "file", "x")])
            statements: list[str] = []

            @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
            def record(conn, cursor, statement, parameters, context, executemany) -> None:
                statements.append(statement)

            result = await storage.glob(patterns=("/a/**/*.py", "/b/**/*.txt"), ext=("py",))
            assert [str(o.path) for o in result.rows] == ["/a/x.py"]
            [fan] = [s for s in statements if "LIKE" in s]
            assert ".txt" not in fan
        finally:
            await storage.close()

    async def test_a_literal_path_arm_is_an_equality_and_stays_case_exact(self, tmp_path) -> None:
        """Guards: a literal path pattern kept as a LIKE, which SQLite cannot key on its bytewise
        path index and so walks every live row; or the equality widened past the exact bytes."""
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            seeded: list[tuple[str, str, str | None]] = [("/bin", "directory", None), ("/docs/a.md", "file", "x")]
            seeded.append(("/docs/b.md", "file", "x"))
            await _seed(storage, seeded)
            recorded = _recorded(storage)
            result = await storage.glob(patterns=("/bin", "/BIN", "/docs/a.md", "/docs/*.md"))
            assert [str(o.path) for o in result.rows] == ["/bin", "/docs/a.md", "/docs/b.md"]
            [(fan, params)] = [(s, p) for s, p in recorded if s.startswith("SELECT") and "vfs_entries.path" in s]
            assert fan.count("vfs_entries.path = ?") == 3 and fan.count("vfs_entries.path LIKE ?") == 1, fan
            assert {"/bin", "/BIN", "/docs/a.md"} <= set(params)
        finally:
            await storage.close()

    async def test_a_whole_literal_leaf_is_compared_by_equality(self, tmp_path) -> None:
        """Guards: a name arm kept as a LIKE, which no engine seeks an index by, so a glob for one
        name reads every file row; or the equality laid on a leaf that is no whole literal."""
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            seeded: list[tuple[str, str, str | None]] = [("/a/SKILL.md", "file", "x"), ("/a/skill.md", "file", "x")]
            seeded += [("/b/c/SKILL.md", "file", "x"), ("/b/SKILL.txt", "file", "x")]
            await _seed(storage, seeded)
            recorded = _recorded(storage)

            async def fan(pattern: str, case_mode: Any = "sensitive") -> tuple[list[str], str, list[Any]]:
                recorded.clear()
                result = await storage.glob(patterns=(pattern,), kind="file", case_mode=case_mode)
                [(statement, params)] = [(s, p) for s, p in recorded if s.startswith("SELECT") and "vfs_entries" in s]
                return [str(o.path) for o in result.rows], statement, list(params)

            rows, statement, params = await fan("SKILL.md")
            assert rows == ["/a/SKILL.md", "/b/c/SKILL.md"]
            assert "vfs_entries.name LIKE" not in statement and "SKILL.md" in params, statement
            assert "vfs_entries.name = ?" in statement, (statement, params)
            rows, statement, params = await fan("/b/**/SKILL.md")
            assert rows == ["/b/c/SKILL.md"]
            assert "vfs_entries.path LIKE" in statement and "SKILL.md" in params, statement
            assert "vfs_entries.name = ?" in statement, (statement, params)
            for pattern, case_mode in (("SKILL.*", "sensitive"), ("*.md", "sensitive"), ("skill.md", "insensitive")):
                rows, statement, params = await fan(pattern, case_mode)
                assert not {"SKILL.md", "skill.md"} & set(params), (pattern, params)
            assert rows == ["/a/SKILL.md", "/a/skill.md", "/b/c/SKILL.md"]
        finally:
            await storage.close()

    async def test_a_literal_name_with_like_characters_answers_as_before(self, tmp_path) -> None:
        """Guards: the equality bound with the LIKE's escapes, or a LIKE metacharacter read as one."""
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _seed(storage, [("/d/a_b.md", "file", "x"), ("/d/axb.md", "file", "x"), ("/d/a%b.md", "file", "x")])
            assert [str(o.path) for o in (await storage.glob(patterns=("a_b.md",))).rows] == ["/d/a_b.md"]
            assert [str(o.path) for o in (await storage.glob(patterns=("a%b.md",))).rows] == ["/d/a%b.md"]
            assert [str(o.path) for o in (await storage.glob(patterns=("/d/**/a_b.md",))).rows] == ["/d/a_b.md"]
        finally:
            await storage.close()

    async def test_non_ascii_whole_name_glob_seeks_live_name_index_in_path_order(self, tmp_path) -> None:
        """Guards: whole-name globs that fall off the live-name index or sort, for multi-byte filenames too."""
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            entries = [Entry(path=Path(f"/r{i % 20:02d}/f{i:04d}.md"), content="x") for i in range(400)]
            entries += [
                Entry(path=Path("/a/café.md"), content="x"),
                Entry(path=Path("/b/c/café.md"), content="x"),
                Entry(path=Path("/a/cafe.md"), content="x"),
                Entry(path=Path("/a/🚀.md"), content="x"),
                Entry(path=Path("/b/c/🚀.md"), content="x"),
                Entry(path=Path("/a/🚀.txt"), content="x"),
            ]
            assert (await storage.write(entries=entries, parents=True)).success is True
            await storage._host.settle_statistics()
            recorded = _recorded(storage)
            for name, expected in (
                ("café.md", ["/a/café.md", "/b/c/café.md"]),
                ("🚀.md", ["/a/🚀.md", "/b/c/🚀.md"]),
            ):
                for pattern in (name, f"**/{name}"):
                    recorded.clear()
                    result = await storage.glob(patterns=(pattern,), kind="file", limit=5)
                    assert [str(o.path) for o in result.rows] == expected, pattern
                    [(statement, params)] = [
                        (s, p) for s, p in recorded if s.startswith("SELECT") and "vfs_entries" in s
                    ]
                    assert "vfs_entries.name = ?" in statement and name in params, (pattern, params)
                    async with storage._host.session_factory() as session:
                        plan = (await session.execute(text("EXPLAIN QUERY PLAN " + _literal(statement, params)))).all()
                    details = [str(row[-1]) for row in plan]
                    assert any(LIVE_NAME_INDEX in detail for detail in details), (pattern, details)
                    assert not any("TEMP B-TREE" in detail for detail in details), (pattern, details)
        finally:
            await storage.close()

    async def test_multi_index_or_plan_survives_the_ext_facts(self, tmp_path) -> None:
        """Guards: one conjunct beside the fan demoting the whole WHERE to a scan,
        the measured ~350x cliff; every ext fact rides inside its arm, and on the
        statistics the store's own writes leave, every branch seeks the path index."""
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [
            Entry(path=Path(f"/d{root:03}/f{index:02}.{ext}"), content="x")
            for root in range(115)
            for index, ext in enumerate(("py", "txt", "md", "rs", "ts") * 5)
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        await storage._host.settle_statistics()
        recorded = _recorded(storage)
        result = await storage.glob(patterns=("/d000/**/*.py", "/d001/**/*.txt"), ext=("py", "txt"))
        assert len(result.rows) == 10
        [(fan, params)] = [(s, p) for s, p in recorded if "LIKE" in s and s.startswith("SELECT")]
        async with storage._host.session_factory() as session:
            plan = (await session.execute(text("EXPLAIN QUERY PLAN " + _literal(fan, params)))).all()
        details = [row[-1] for row in plan]
        assert any("MULTI-INDEX OR" in detail for detail in details), details
        assert not any("SCAN" in detail for detail in details), details
        branches = [detail for detail in details if detail.startswith("SEARCH")]
        assert branches and all(_on_a_path_index(detail) for detail in branches), details
        await storage.close()

    @pytest.mark.parametrize(
        "patterns, fan",
        [pytest.param(2_000, 10, id="2000"), pytest.param(10_000, 50, id="10k", marks=pytest.mark.slow)],
    )
    async def test_contract_scale_pattern_batch_chunks_within_budget(self, tmp_path, patterns: int, fan: int) -> None:
        # The scale row: thousands of patterns in one call chunk at the
        # measured 200-arm width — one fan statement per chunk, every one
        # inside the engine's bind and depth caps, one session throughout.
        storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
        await _seed(storage, [("/part00000/a.parquet", "file", "x")])
        checkouts = 0
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "checkout")
        def checked_out(dbapi_conn, connection_record, connection_proxy) -> None:
            nonlocal checkouts
            checkouts += 1

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        result = await storage.glob(patterns=tuple(f"/part{i:05}/**/*.parquet" for i in range(patterns)))
        assert [str(o.path) for o in result.rows] == ["/part00000/a.parquet"]
        assert len([s for s in statements if "LIKE" in s and s.startswith("SELECT")]) == fan
        assert checkouts == 1
        await storage.close()

    async def test_chunked_fan_serves_in_one_session(self, tmp_path, monkeypatch) -> None:
        # Many chunks, one snapshot: the whole batched call — root
        # probes, fan chunks, miss classification — checks out exactly
        # one connection, so no chunk can observe a different world.
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: 48))
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/d00/a.py", "file", "x")])
        checkouts = 0
        statements: list[str] = []

        @event.listens_for(storage._host.engine.sync_engine, "checkout")
        def checked_out(dbapi_conn, connection_record, connection_proxy) -> None:
            nonlocal checkouts
            checkouts += 1

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:
            statements.append(statement)

        composed = tuple(f"/d{i:02}/**/*" for i in range(12))
        result = await storage.glob(patterns=composed)
        assert result.success is True  # dead patterns match nothing, loudness is the router's probe
        assert [str(o.path) for o in result.rows] == ["/d00/a.py"]
        fan = [s for s in statements if "LIKE" in s and s.startswith("SELECT")]
        assert len(fan) > 1, fan  # the arms chunked across statements
        assert checkouts == 1
        await storage.close()


class TestNamespaceScopes:
    """The liveness filter: meta hidden by default, served when anchored; deleted rows served by the view alone."""

    @pytest.fixture
    async def storage(self, tmp_path):
        storage = DatabaseStorage(url=_url(tmp_path))
        rows: list[tuple[str, str, str | None]] = [
            ("/real.txt", "file", "needle in the open"),
            ("/.vfs/docs/a.txt", "file", "meta doc text"),
        ]
        await _seed(storage, rows)
        assert (await storage.write(entries=[Entry(path=Path("/gone.txt"), content="needle in the trash")])).success
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        yield storage
        await storage.close()

    async def test_enumeration_hides_the_meta_subtree_and_the_deleted(self, storage: DatabaseStorage) -> None:
        assert [o.path for o in (await storage.ls(path=Path("/"))).rows] == ["/real.txt"]
        assert [o.path for o in (await storage.tree(path=Path("/"))).rows] == ["/real.txt"]
        assert [o.path for o in (await storage.glob(patterns=("*",))).rows] == ["/real.txt"]

    async def test_direct_meta_address_bypasses_the_meta_exclusion(self, storage: DatabaseStorage) -> None:
        doc = Path("/.vfs/docs/a.txt")
        stat = await storage.stat(path=doc)
        assert stat.success is True
        assert stat.rows[0].kind == "file"
        read = await storage.read(path=doc)
        assert read.rows[0].content == "meta doc text"
        listing = await storage.ls(path=doc.parent_dir)
        assert [o.path for o in listing.rows] == [str(doc)]

    async def test_batch_ls_keeps_liveness_scopes_apart(self, storage: DatabaseStorage) -> None:
        # One batch, every liveness class: the meta target serves its
        # children (the trash view among them), the non-meta parent's
        # listing stays meta-free, and the view lists the deleted roots.
        batch = [Path("/"), Path("/.vfs"), Path("/.vfs/trash")]
        listing = await storage.ls(paths=batch)
        assert listing.success is True
        listed = ["/real.txt", "/.vfs/docs", "/.vfs/trash", "/.vfs/trash/gone.txt"]
        assert [str(o.path) for o in listing.rows] == listed

    async def test_glob_meta_bypass_is_per_pattern_not_query_wide(self, storage: DatabaseStorage) -> None:
        # A broad arm plus a meta-prefixed arm: only the meta-prefixed
        # arm serves meta rows — sibling meta trees stay hidden.
        result = await storage.glob(patterns=("/**/*", "/.vfs/docs/**/*"))
        assert [str(o.path) for o in result.rows] == ["/.vfs/docs/a.txt", "/real.txt"]

    async def test_the_trash_view_sits_beside_other_meta_children(self, storage: DatabaseStorage) -> None:
        # The view is a synthesized directory: ls of /.vfs lists it, and
        # tree of /.vfs walks the stored meta rows alone.
        listing = await storage.ls(path=Path("/.vfs"))
        assert [str(o.path) for o in listing.rows] == ["/.vfs/docs", "/.vfs/trash"]
        subtree = await storage.tree(path=Path("/.vfs"))
        assert [str(o.path) for o in subtree.rows] == ["/.vfs/docs", "/.vfs/docs/a.txt"]
        head = await storage.stat(path=Path("/.vfs/trash"))
        assert head.success is True and head.rows[0].kind == "directory"

    async def test_a_deleted_row_serves_through_every_read_verb_under_the_view(self, storage: DatabaseStorage) -> None:
        viewed = Path("/.vfs/trash/gone.txt")
        read = await storage.read(path=viewed)
        assert read.rows[0].content == "needle in the trash"
        assert str(read.rows[0].path) == "/.vfs/trash/gone.txt"
        assert (await storage.stat(path=viewed)).rows[0].kind == "file"
        listing = await storage.ls(path=Path("/.vfs/trash"))
        assert [str(o.path) for o in listing.rows] == ["/.vfs/trash/gone.txt"]
        assert all(o.deleted_at is not None for o in listing.rows)
        scoped = await storage.glob(patterns=("/.vfs/trash/**/*",))
        assert [str(o.path) for o in scoped.rows] == ["/.vfs/trash/gone.txt"]
        found = await storage.grep(pattern="needle", globs=("/.vfs/trash/**",))
        assert [str(o.path) for o in found.rows] == ["/.vfs/trash/gone.txt"]

    async def test_descent_through_a_deleted_file_names_it_with_the_hint(self, storage: DatabaseStorage) -> None:
        # A child under a deleted FILE classifies not_found naming the
        # file — a deleted ancestor is absent, and the hint says why.
        result = await storage.read(path=Path("/gone.txt/child"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found
        assert result.errors[0].path == "/gone.txt"
        assert (result.errors[0].data or {}).get("vfs.trashed") is True

    async def test_misses_under_the_view_climb_the_ladder_in_view_coordinates(self, storage: DatabaseStorage) -> None:
        # The view names no ghosts and no live rows. A miss climbs the
        # descent ladder as a live miss does, over the tombstoned rows,
        # and names the first missing component beneath the synthesized
        # head — never the head itself, which is no stored row.
        ghost = await storage.stat(path=Path("/.vfs/trash/nope/x"))
        assert ghost.errors[0].kind == ErrorKind.not_found
        assert ghost.errors[0].path == "/.vfs/trash/nope"
        assert (ghost.errors[0].data or {}).get("vfs.target") == "/.vfs/trash/nope/x"
        live = await storage.read(path=Path("/.vfs/trash/real.txt"))
        assert live.errors[0].kind == ErrorKind.not_found
        assert live.errors[0].path == "/.vfs/trash/real.txt" and live.errors[0].data is None
        under_file = await storage.stat(path=Path("/.vfs/trash/gone.txt/child"))
        assert under_file.errors[0].kind == ErrorKind.wrong_kind
        assert under_file.errors[0].path == "/.vfs/trash/gone.txt"


class TestReadFailureHandling:
    """Driver failures classify; retryable outcomes restart the method."""

    async def test_read_failure_classifies_unavailable(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.exec_driver_sql("DROP TABLE vfs_entries")
        result = await storage.stat(path=Path("/"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unavailable
        assert result.errors[0].retryable is True
        await storage.close()

    async def test_with_retry_restarts_on_a_retryable_error(self, tmp_path) -> None:
        host = EngineHost(url=_url(tmp_path), retry_base_delay=0.001)
        calls = 0

        async def flaky() -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise DBAPIError("SELECT 1", None, _SqliteError(5))
            return "served"

        assert await host.with_retry(flaky) == "served"
        assert calls == 2
        await host.close()

    async def test_with_retry_gives_up_after_the_attempt_budget(self, tmp_path) -> None:
        # Exhaustion has one channel: a retryable engine outcome leaves as
        # StaleSnapshot with the native error as its cause, never raw.
        host = EngineHost(url=_url(tmp_path), retry_attempts=2, retry_base_delay=0.001)

        async def always_busy() -> None:
            raise DBAPIError("SELECT 1", None, _SqliteError(5))

        with pytest.raises(StaleSnapshot) as caught:
            await host.with_retry(always_busy)
        assert isinstance(caught.value.__cause__, DBAPIError)
        assert "outlived 2 attempts" in caught.value.context

        async def never_retryable() -> None:
            raise DBAPIError("SELECT 1", None, _SqliteError(1))

        with pytest.raises(DBAPIError):
            await host.with_retry(never_retryable)
        await host.close()

    async def test_write_failure_classifies_unavailable(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.exec_driver_sql("DROP TABLE vfs_entries")
        result = await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unavailable
        assert result.errors[0].retryable is True
        await storage.close()

    async def test_unreachable_database_refuses_stub_verbs_classified(self, tmp_path) -> None:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/absent/vfs.sqlite")
        result = await storage.grep(pattern="x")  # a stub verb still gates on first touch
        assert result.ops == ("grep",)
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.unavailable
        assert "First touch failed" in result.errors[0].message
        await storage.close()


class TestUnlandedVerbStubs:
    """The backend has no classified stubs; the derived surface is whole.

    The capability pin is a drift alarm in both directions ("exec" is the
    unlanded family, off the set by derivation).
    """

    async def test_the_derived_capability_set_is_whole(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert storage.capabilities() == {
            "read",
            "stat",
            "versions",
            "ls",
            "tree",
            "glob",
            "grep",
            "search",
            "traverse",
            "write",
            "edit",
            "mkdir",
            "mkedge",
            "rmedge",
            "delete",
            "restore",
            "destroy",
            "move",
            "copy",
            "chmod",
            "accept_body",
            "grant",
            "revoke",
            "grants",
            "set_posture",
            "add_member",
            "remove_member",
        }
        await storage.close()

    async def test_verbs_surface_the_first_touch_refusal(self, tmp_path) -> None:
        seeded = DatabaseStorage(url=_url(tmp_path))
        await seeded.first_touch()
        meta = seeded._host.tables.meta
        async with writer_engine(seeded._host.engine).begin() as conn:
            await conn.execute(update(meta).values(schema_format_version=SCHEMA_FORMAT_VERSION + 1))
        await seeded.close()
        stale = DatabaseStorage(url=_url(tmp_path))
        edge = Edge(source=Path("/a"), target=Path("/b"), edge_type="imports")
        for call in (
            stale.stat(path=Path("/")),
            stale.write(entries=[Entry(path=Path("/a"), content="x")]),
            stale.mkedge(edges=[edge]),
            stale.rmedge(edges=[edge]),
            stale.rebuild(),
        ):
            result = await call
            assert result.errors[0].kind == ErrorKind.schema_mismatch
        await stale.close()

    async def test_reads_with_no_targets_return_an_empty_success(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        result = await storage.read()
        assert result.success is True
        assert result.rows == ()
        await storage.close()


class TestUnicodeAndCollation:
    """Binary collation over non-ASCII names — ordering and case sensitivity."""

    @pytest.fixture
    async def storage(self, tmp_path):
        storage = DatabaseStorage(url=_url(tmp_path))
        # Case pair as siblings plus ASCII/Greek/CJK/emoji names — distinct
        # rows must coexist and order by UTF-8 byte value.
        self.names = ["A.txt", "a.txt", "Z.txt", "é.txt", "Ω.txt", "中.txt", "😀.txt"]
        await _seed(storage, [(f"/dir/{name}", "file", "x") for name in self.names])
        yield storage
        await storage.close()

    async def test_ls_orders_unicode_names_like_python_codepoint_sort(self, storage: DatabaseStorage) -> None:
        # UTF-8 byte order equals codepoint order, so the binary-collated
        # column must reproduce Python's str sort exactly.
        result = await storage.ls(path=Path("/dir"))
        assert [o.path.name for o in result.rows] == sorted(self.names)

    async def test_case_pair_siblings_are_distinct_rows(self, storage: DatabaseStorage) -> None:
        upper = await storage.stat(path=Path("/dir/A.txt"))
        lower = await storage.stat(path=Path("/dir/a.txt"))
        assert upper.success is True and lower.success is True
        assert upper.rows[0].version != lower.rows[0].version

    async def test_glob_stays_case_sensitive_through_the_pool(self, storage: DatabaseStorage) -> None:
        # The LIKE prefilter must not case-fold: case_sensitive_like=ON is
        # stamped per checkout, and fnmatchcase is the authority.
        result = await storage.glob(patterns=("A*",))
        assert [o.path.name for o in result.rows] == ["A.txt"]

    async def test_point_read_misses_on_case_difference(self, storage: DatabaseStorage) -> None:
        result = await storage.stat(path=Path("/dir/a.TXT"))
        assert result.success is False
        assert result.errors[0].kind == ErrorKind.not_found


# ---------------------------------------------------------------------------
# Bytes bodies — the data projection and the render notes
# ---------------------------------------------------------------------------


class TestBytesReads:
    def test_the_bytes_column_is_never_fetched_unless_projected(self) -> None:
        assert "data" not in effective_columns(None, content=True)
        assert "content" in effective_columns(None, content=True)
        assert effective_columns(frozenset({"data"}), content=True) == {"path", "kind", "version", "vid", "data"}
        assert effective_columns(frozenset({"data", "content"}), content=False) == {"path", "kind", "version", "vid"}

    def test_render_notes_leave_text_rows_and_rendered_bytes_rows_alone(self) -> None:
        text = EntryRow(path=Path("/a.md"), content="x", source="text")
        rendered = EntryRow(path=Path("/r.pdf"), content="# r", source="bytes", render_status="ok")
        rows, notes = render_notes([text, rendered])
        assert rows == [text, rendered] and notes == []

    def test_render_notes_name_the_pending_the_cut_and_the_failed(self) -> None:
        pending = EntryRow(path=Path("/p.pdf"), source="bytes", render_status="pending")
        cut = EntryRow(path=Path("/c.xlsx"), content="|a|", source="bytes", render_status="truncated")
        failed = EntryRow(path=Path("/f.pdf"), source="bytes", render_status="encrypted")
        rows, notes = render_notes([pending, cut, failed])
        assert rows == [pending, cut, failed]
        assert [(n.kind, n.severity, n.retryable, str(n.path)) for n in notes] == [
            (ErrorKind.unavailable, Severity.warning, True, "/p.pdf"),
            (ErrorKind.truncated, Severity.info, False, "/c.xlsx"),
            (ErrorKind.unsupported, Severity.warning, False, "/f.pdf"),
        ]
        assert "run rebuild" in notes[0].message and "(encrypted)" in notes[2].message
        assert [n.data for n in notes] == [{"render_status": s} for s in ("pending", "truncated", "encrypted")]

    def test_render_notes_serve_an_empty_rendering_as_the_empty_string(self) -> None:
        empty = EntryRow(path=Path("/scan.pdf"), source="bytes", render_status="empty")
        rows, notes = render_notes([empty])
        assert rows[0].content == "" and notes == []

    async def test_reading_a_pending_binary_warns_and_the_projection_fetches_its_bytes(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        body = b"%PDF-1.4\x00"
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=body)])).success is True
        default = await storage.read(path=Path("/r.pdf"))
        assert default.success is True
        [row] = default.rows
        assert row.content is None and row.data is None
        assert (row.source, row.render_status) == ("bytes", "pending")
        assert "data" not in row.populated and "content" in row.populated
        assert [(e.kind, e.severity) for e in default.errors] == [(ErrorKind.unavailable, Severity.warning)]
        projected = await storage.read(path=Path("/r.pdf"), columns=frozenset({"data", "content_hash"}))
        [row] = projected.rows
        assert row.data == body and row.content is None and projected.errors == []
        assert row.populated == {"path", "kind", "version", "vid", "data", "content_hash"}
        await storage.close()

    async def test_a_default_read_of_a_binary_renders_the_whole_placeholder(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/r.pdf"), data=b"%PDF-1.4\x00")])).success is True
        placeholder, warning = str(await storage.read(path=Path("/r.pdf"))).split("\n\n")
        assert placeholder == "[binary /r.pdf application/pdf 9B v1]" and warning.startswith("WARNING /r.pdf:")
        projected = await storage.read(path=Path("/r.pdf"), columns=frozenset({"data"}))
        assert str(projected) == "[binary /r.pdf ? ?B v1]"
        assert "data" not in projected.to_payload()["rows"][0]
        await storage.close()


# ---------------------------------------------------------------------------
# Glob's wall: the candidates judged off the loop, under a deadline
# ---------------------------------------------------------------------------


class _JudgedSet:
    """A native set wrapped to record each hop's thread, hop the ticker, or leave rows unjudged."""

    def __init__(self, inner: Any, spy: _SetSpy) -> None:
        self._inner = inner
        self._spy = spy

    def judge(self, rows: Sequence[tuple[str, str]], *, budget: float | None) -> tuple[list[int | None], bool]:
        self._spy.threads.append(threading.current_thread().name)
        if self._spy.ticker is not None:
            self._spy.ticker.hop()
        verdicts, completed = self._inner.judge(rows, budget=budget)
        if self._spy.unjudged is not None:
            verdicts[self._spy.unjudged] = None
            completed = False
        return verdicts, completed


class _SetSpy:
    """Stands in for the pattern layer's ``glob_set``: counts builds, wraps each set."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, *, ticker: LoopTicker | None = None, unjudged: int | None = None
    ):
        self._real = glob_module.glob_set
        self.builds = 0
        self.threads: list[str] = []
        self.ticker = ticker
        self.unjudged = unjudged
        monkeypatch.setattr(glob_module, "glob_set", self)

    def __call__(self, programs: Any, groups: Any, *, budget: float | None, fold: bool = False) -> Any:
        self.builds += 1
        built = self._real(programs, groups, budget=budget, fold=fold)
        return None if built is None else _JudgedSet(built, self)


class TestGlobWall:
    async def test_storage_glob_leaves_the_loop(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: storage glob judging its candidates inline on the loop."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a.txt", "file", "x"), ("/b.txt", "file", "x")])
        ticker = LoopTicker().start()
        spy = _SetSpy(monkeypatch, ticker=ticker)
        result = await storage.glob(patterns=("*.txt",))
        ticker.stop()
        assert [str(o.path) for o in result.rows] == ["/a.txt", "/b.txt"]
        assert (ticker.hops, spy.builds) == (1, 1)
        await storage.close()

    async def test_an_expired_glob_wall_truncates_with_a_warning(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=1e-9)
        await _seed(storage, [("/a.txt", "file", "x"), ("/b.txt", "file", "x"), ("/c.txt", "file", "x")])
        result = await storage.glob(patterns=("*.txt",))
        assert result.rows == ()
        [error] = result.errors
        assert (error.kind, error.severity) == (ErrorKind.truncated, Severity.warning)
        assert error.message == (
            "Truncated: at the wall-time budget; "
            "narrow the pattern or its exclusions, add ext filters, or scope with paths"
        )
        await storage.close()

    @pytest.mark.parametrize("seconds", [0, -1])
    def test_a_non_positive_glob_wall_refuses_at_construction(self, tmp_path, seconds: float) -> None:
        with pytest.raises(ValueError, match="glob_wall_seconds"):
            DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=seconds)
        with pytest.raises(ValueError, match="glob_wall_seconds"):
            InMemoryStorage(glob_wall_seconds=seconds)

    async def test_glob_judges_each_side_once_on_the_process_pool(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: one hop per candidate instead of one per tombstone side, or the
        judging run off the process pool."""
        storage = DatabaseStorage(url=_url(tmp_path))
        written = await storage.write(entries=[Entry(path=Path(p), content="x") for p in ("/live.txt", "/gone.txt")])
        assert written.success is True
        assert (await storage.delete(path=Path("/gone.txt"))).success is True
        spy = _SetSpy(monkeypatch)
        live = await storage.glob(patterns=("*.txt",))
        assert [str(o.path) for o in live.rows] == ["/live.txt"]
        assert len(spy.threads) == 1
        both = await storage.glob(patterns=("/.vfs/trash/*.txt", "*.txt"))
        assert [str(o.path) for o in both.rows] == ["/.vfs/trash/gone.txt", "/live.txt"]
        assert len(spy.threads) == 3
        assert all(name.startswith("vfs-offload") for name in spy.threads), spy.threads
        await storage.close()

    async def test_max_count_applies_to_the_rows_judged_in_time(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: max_count cut before the law, or the warning dropped once
        max_count is met, though the unjudged row may sort first."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a.txt", "file", "x"), ("/b.txt", "file", "x"), ("/c.txt", "file", "x")])
        _SetSpy(monkeypatch, unjudged=0)
        result = await storage.glob(patterns=("*.txt",), max_count=1)
        assert len(result.rows) == 1
        [error] = result.errors
        assert (error.kind, error.severity) == (ErrorKind.truncated, Severity.warning)
        await storage.close()


# ---------------------------------------------------------------------------
# The scope channel — roots beside the arms, one root clause per root
# ---------------------------------------------------------------------------


def _counted(monkeypatch: pytest.MonkeyPatch, name: str) -> list[tuple[Any, ...]]:
    """Every call to the reads module's *name*, its arguments recorded."""
    calls: list[tuple[Any, ...]] = []
    real = getattr(reads_module, name)

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(reads_module, name, counted)
    return calls


def _paths(result: Rows[EntryRow]) -> list[str]:
    """The paths of the rows *result* serves, in the order it serves them."""
    return [str(row.path) for row in result.rows]


def _recorded(storage: DatabaseStorage) -> list[tuple[str, Any]]:
    """Every statement *storage* issues from here on, with its parameters."""
    statements: list[tuple[str, Any]] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        statements.append((statement, parameters))

    return statements


def _scope_statements(statements: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """The recorded root-clause fan statements: each strict-descendant key range of a scope root."""
    return [(s, p) for s, p in statements if s.startswith("SELECT") and reads_a_root(s)]


def _literal(statement: str, parameters: Sequence[Any]) -> str:
    """*statement* with its positional binds spelled inline, for ``EXPLAIN QUERY PLAN``."""
    literal = statement
    for value in parameters:
        literal = literal.replace("?", "'" + str(value).replace("'", "''") + "'", 1)
    return literal


class TestScopeChannel:
    """Storage glob with a scope: root clauses linear in the roots, the arms judged once off the loop."""

    @pytest.mark.slow
    async def test_ten_thousand_roots_and_64_arms_build_10064_sql_arms(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards: a root clause per root and arm, or the arms composed back into
        pattern arms under each root."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/d00007/x.e05", "file", "x"), ("/d00007/x.zz", "file", "x")])
        roots = tuple(Path(f"/d{i:05}") for i in range(10_000))
        arms = tuple(f"*.e{i:02}" for i in range(64))
        root_arms = _counted(monkeypatch, "scope_root_arm")
        facts = _counted(monkeypatch, "channel_facts")
        pattern_arms = _counted(monkeypatch, "pattern_arm")
        # A count pin never reads the runner's clock: a loaded machine must not end this glob at its wall.
        monkeypatch.setattr(deadline_module, "monotonic", lambda: 0.0)
        result = await storage.glob(patterns=(), scope=ScopeChannel(roots=roots, arms=arms))
        assert [str(o.path) for o in result.rows] == ["/d00007/x.e05"]
        assert len(root_arms) == 10_000
        assert [len(call[2].arms) for call in facts] == [64]
        assert pattern_arms == []
        await storage.close()

    @pytest.mark.parametrize(
        ("roots", "arms", "pattern_arms", "root_arms"),
        [(10, 20, 200, 0), (10, 21, 0, 10), (1, 0, 0, 1)],
        ids=["10-20", "10-21", "1-0"],
    )
    async def test_the_prefilter_plan_switches_on_the_product(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, roots: int, arms: int, pattern_arms: int, root_arms: int
    ) -> None:
        """Guards: the limit read off by one (``<=`` made ``<``), a side past it
        still composing, or a scope with no arm prefiltered by nothing at all."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/d00/x.e00", "file", "x"), ("/d00/x.zz", "file", "x"), ("/e/x.e00", "file", "x")])
        scope = ScopeChannel(
            roots=tuple(Path(f"/d{i:02}") for i in range(roots)), arms=tuple(f"*.e{i:02}" for i in range(arms))
        )
        built_patterns = _counted(monkeypatch, "pattern_arm")
        built_roots = _counted(monkeypatch, "scope_root_arm")
        result = await storage.glob(patterns=(), scope=scope)
        assert [str(o.path) for o in result.rows] == (["/d00/x.e00"] if arms else [])
        assert (len(built_patterns), len(built_roots)) == (pattern_arms, root_arms)
        await storage.close()

    async def test_the_scope_fan_keeps_the_multi_index_or(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the arms' facts conjunct turned into the access path, demoting
        the root OR to a scan, on the statistics the store's writes leave and on
        none at all (SQLite before 3.46, or a store whose ``sqlite_stat1`` was emptied)."""
        # 20 roots by 2 arms would take the composed prefilter; the pin is the fan's statement.
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [
            Entry(path=Path(f"/d{i:03}/{side}/f{j}.{ext}"), content="x")
            for i in range(60)
            for side in "ab"
            for j, ext in enumerate(("py", "md"))
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        await storage._host.settle_statistics()
        assert storage._host.profile.scope_facts_beside_fan is True
        scope = ScopeChannel(roots=tuple(Path(f"/d{i:03}") for i in range(0, 60, 3)), arms=("*.py", "b/*.md"))
        statements = _recorded(storage)
        for analyzed in (True, False):
            if not analyzed:
                async with storage._host.session_factory() as session:
                    conn = await begin_as_writer(session)
                    await conn.exec_driver_sql("DELETE FROM sqlite_stat1")
                    await session.commit()
            statements.clear()
            result = await storage.glob(patterns=(), scope=scope)
            assert len(result.rows) == 60
            [(statement, parameters)] = _scope_statements(statements)
            assert ") AND (" in statement
            async with storage._host.session_factory() as session:
                plan = (await session.execute(text("EXPLAIN QUERY PLAN " + _literal(statement, parameters)))).all()
            details = [row[-1] for row in plan]
            assert any("MULTI-INDEX OR" in detail for detail in details), details
            assert not any(detail.startswith("SCAN") for detail in details), details
            if analyzed:
                branches = [detail for detail in details if detail.startswith("SEARCH")]
                assert len(branches) == 20, details
                assert all(_on_a_path_index(detail) for detail in branches), details
        await storage.close()

    @pytest.mark.slow
    async def test_every_scope_statement_fits_the_budget(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Guards: the root clause's binds charged per statement instead of per
        root, or the facts' binds left out of the budget."""
        budget = 2_099  # a tight parameter budget, so the scope's statements must chunk
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: budget))
        storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
        await _seed(storage, [("/d00042/mb.py", "file", "x")])
        ext = ("py", "md", "txt", "rs", "ts", "go", "c", "h", "js", "rb")
        arms = tuple(f"m{stem}*.{suffix}" for stem in "abcd" for suffix in ("py", "md"))
        profile = storage._host.profile
        entry = storage._host.tables.entry
        _facts, fact_binds = channel_facts(entry, profile, compile_channel(arms))
        ride = ext_membership(entry, frozenset(ext), membership_budget(profile, budget))
        chunk = arm_budget(profile, budget - fact_binds, ROOT_ARM_BINDS + ride.binds)
        assert fact_binds == 24 and chunk < arm_budget(profile, budget, ROOT_ARM_BINDS + ride.binds) < 200
        statements = _recorded(storage)
        roots = tuple(Path(f"/d{i:05}") for i in range(10_000))
        result = await storage.glob(patterns=(), ext=ext, kind="file", scope=ScopeChannel(roots=roots, arms=arms))
        assert [str(o.path) for o in result.rows] == ["/d00042/mb.py"]
        fan = _scope_statements(statements)
        assert len(fan) == math.ceil(10_000 / chunk)
        assert all(len(parameters) <= budget for _statement, parameters in fan)
        assert (
            max(len(parameters) for _statement, parameters in fan) == chunk * (ROOT_ARM_BINDS + ride.binds) + fact_binds
        )
        await storage.close()

    @pytest.mark.parametrize(
        ("root", "detail"),
        [
            ("/", "addresses the whole entry"),
            ("/.vfs/trash", "addresses the whole entry"),
            ("/.vfs", "holds the trash view's head"),
        ],
    )
    async def test_a_whole_side_scope_root_is_refused(self, tmp_path, root: str, detail: str) -> None:
        """Guards: a root composition must read whole admitted on the scope, where
        a live ancestor of the trash head would lose the view its joined text enters."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a/x.py", "file", "x")])
        statements = _recorded(storage)
        result = await storage.glob(patterns=(), scope=ScopeChannel(roots=(Path("/a"), Path(root)), arms=("*.py",)))
        [error] = result.errors
        assert error.kind is ErrorKind.invalid
        assert error.message.endswith(f"scope root {root!r} {detail}; send its patterns on the entry-wide channel")
        assert statements == []
        await storage.close()

    @pytest.mark.parametrize("plan", ["composed", "fan"])
    async def test_a_tombstoned_root_stored_at_the_meta_root_is_admitted(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, plan: str
    ) -> None:
        """Guards: the refusal of a root above the trash head forgetting the word
        live, so the tombstoned root stored at ``/.vfs``, which lies beneath the
        head and holds no view, is refused where its rows are due."""
        if plan == "fan":
            monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [Entry(path=Path("/.vfs/state/s.txt"), content="x"), Entry(path=Path("/live/k.txt"), content="x")]
        assert (await storage.write(entries=entries, parents=True)).success is True
        assert (await storage.delete(path=Path("/.vfs/state/s.txt"))).success is True
        scope = ScopeChannel(roots=(Path("/.vfs/trash/.vfs"),), arms=("**",))
        result = await storage.glob(patterns=(), scope=scope)
        assert (_paths(result), result.errors) == (["/.vfs/trash/.vfs/state/s.txt"], [])
        await storage.close()

    @pytest.mark.parametrize("limit", [0, 200, 10**9], ids=["fan", "declared", "composed"])
    async def test_an_unmarked_pattern_never_admits_a_meta_row_under_either_plan(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, limit: int
    ) -> None:
        """Guards: glob's law leaving the meta rule to its SQL arms alone, so a row
        beneath ``/.vfs`` that a meta root's clause or a meta-headed arm fetched is
        admitted by a wildcard-headed pattern, and the answer turns on the prefilter.
        A pattern or a root that names the meta subtree still serves it."""
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", limit)
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/.vfs/state/s.txt", "file", "x"), ("/.vfx/k.txt", "file", "x")])
        wildcard = "/.vf?/**"
        meta_root = Path("/.vfs/state")
        scoped = await storage.glob(patterns=(wildcard,), scope=ScopeChannel(roots=(meta_root,), arms=(".vf?/**",)))
        assert _paths(scoped) == ["/.vfx/k.txt"]
        classed = await storage.glob(patterns=(wildcard, "/.vfs/state/**/[q]*"))
        assert _paths(classed) == ["/.vfx/k.txt"]
        rooted = await storage.glob(patterns=(wildcard,), scope=ScopeChannel(roots=(meta_root,), arms=("**",)))
        assert _paths(rooted) == ["/.vfs/state/s.txt", "/.vfx/k.txt"]
        named = await storage.glob(patterns=(wildcard, "/.vfs/state/**"))
        assert _paths(named) == ["/.vfs/state/s.txt", "/.vfx/k.txt"]
        await storage.close()

    @pytest.mark.parametrize("limit", [0, 200, 10**9], ids=["fan", "declared", "composed"])
    async def test_an_unmarked_pattern_never_admits_a_tombstoned_meta_row_under_either_plan(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch, limit: int
    ) -> None:
        """Guards: the meta rule held on the live side of the tombstone alone
        (``marked_only`` made false for a tombstoned row), so through the trash
        view a row stored beneath ``/.vfs`` that a meta root fetched is admitted
        by a pattern that names no meta subtree. The root still serves it."""
        monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", limit)
        storage = DatabaseStorage(url=_url(tmp_path))
        gone = [Path("/.vfs/gone/g.txt"), Path("/dead/d.txt")]
        entries = [Entry(path=path, content="x") for path in gone]
        assert (await storage.write(entries=entries, parents=True)).success is True
        for path in gone:
            assert (await storage.delete(path=path)).success is True
        unmarked = "/.vfs/trash/**/*.txt"
        meta_root = Path("/.vfs/trash/.vfs/gone")
        missed = await storage.glob(patterns=(unmarked,), scope=ScopeChannel(roots=(meta_root,), arms=("[z]*",)))
        assert (_paths(missed), missed.errors) == (["/.vfs/trash/dead/d.txt"], [])
        rooted = await storage.glob(patterns=(unmarked,), scope=ScopeChannel(roots=(meta_root,), arms=("**",)))
        assert (_paths(rooted), rooted.errors) == (["/.vfs/trash/.vfs/gone/g.txt", "/.vfs/trash/dead/d.txt"], [])
        await storage.close()

    async def test_a_defective_arm_refuses_before_any_statement(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await _seed(storage, [("/a/x.py", "file", "x")])
        statements = _recorded(storage)
        result = await storage.glob(patterns=(), scope=ScopeChannel(roots=(Path("/a"),), arms=("a**b",)))
        [error] = result.errors
        assert error.kind is ErrorKind.invalid
        assert "glob pattern 'a**b'" in error.message
        assert statements == []
        await storage.close()

    def test_the_facts_ride_only_under_their_rules(self) -> None:
        """Guards: the conjunct riding on an undeclared profile, under an arm
        with no fact, past the channel fan, or past half the membership budget."""
        entry = build_vfs_tables().entry
        budget = 1_000
        members = membership_budget(SQLITE, budget)
        assert scope_facts(entry, SQLITE, budget, members, ("*.py", "b/*.md")).binds == 4
        undeclared = replace(SQLITE, scope_facts_beside_fan=False)
        assert scope_facts(entry, undeclared, budget, members, ("*.py",)) == NO_SCOPE_FACTS
        assert scope_facts(entry, SQLITE, budget, members, ()) == NO_SCOPE_FACTS
        assert scope_facts(entry, SQLITE, budget, members, ("*.py", "src/**")) == NO_SCOPE_FACTS
        wide = tuple(f"*.e{i:03}" for i in range(201))
        assert scope_facts(entry, SQLITE, budget, members, wide) == NO_SCOPE_FACTS
        within_fan = tuple(f"*.e{i:03}" for i in range(100))
        assert len(within_fan) <= arm_budget(SQLITE, 400, CHANNEL_ARM_BINDS)
        assert scope_facts(entry, SQLITE, 400, membership_budget(SQLITE, 400), within_fan) == NO_SCOPE_FACTS
        assert scope_facts(entry, SQLITE, 400, membership_budget(SQLITE, 400), within_fan[:80]).binds == 160

    def test_the_scope_admits_its_roots_per_side(self) -> None:
        roots = (Path("/a"), Path("/.vfs/trash/t"), Path("/a"), Path("/.vfs/trash/t/b"))
        admitted = admit_scope(ScopeChannel(roots=roots, arms=("{x,y}.py",)), "pattern")
        assert admitted is not None
        assert (admitted.live, admitted.trashed) == (("/a",), ("/t", "/t/b"))
        assert admitted.channel.arms == ("x.py", "y.py")
        assert admit_scope(None, "pattern") is None
        assert side_scope(None, trashed=False) is None
        assert side_scope(admit_scope(ScopeChannel(roots=(Path("/a"),), arms=("*",)), "pattern"), trashed=True) is None


def _on_a_path_index(detail: str) -> bool:
    """Whether a plan step seeks the path index or the partial one over the live rows."""
    return any(f"INDEX {name} " in detail for name in PATH_INDEXES)


class TestVidCost:
    """The vid costs a read no statement, and one mint for each row it returns whole."""

    async def test_a_read_issues_the_statements_it_issued_before_the_vid(self, tmp_path) -> None:
        """Mutation guarded: a mint that reads the entry id, or the mount identity, with a statement of its own."""
        storage = DatabaseStorage(url=_url(tmp_path))
        fs = AsyncVirtualFileSystem(storage=storage)
        files = {f"/d/f{i}.txt": f"alpha {i}" for i in range(5)} | {"/d/sub/g.txt": "alpha beneath"}
        entries = [Entry(path=Path(path), content=body) for path, body in files.items()]
        assert (await storage.write(entries=entries, parents=True)).success is True
        edge = Edge(source=Path("/d/f0.txt"), target=Path("/d/f1.txt"), edge_type="cites")
        assert (await storage.mkedge(edges=[edge])).success is True
        system = Authority.system()
        calls = {
            "stat": lambda: fs.stat(path="/d/f0.txt", authority=system),
            "read": lambda: fs.read(path="/d/f0.txt", authority=system),
            "ls": lambda: fs.ls(path="/d", authority=system),
            "tree": lambda: fs.tree(path="/d", authority=system),
            "glob": lambda: fs.glob(pattern="/d/*.txt", authority=system),
            "grep": lambda: fs.grep(pattern="alpha", authority=system),
            "search": lambda: fs.search(query="alpha", authority=system),
            "traverse": lambda: fs.traverse(method="outbound", path="/d/f0.txt", authority=system),
        }
        # A kernel's first call also asks once whether the root storage holds a row at a root view's name.
        statements = _statements_of(storage)
        assert (await calls["stat"]()).success is True
        first_stat = len(_own(statements))
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", statements.recorder)
        # The start writes the tools' entries, so the rebuild indexes them as it indexes the files.
        await fs._tools_ready()
        if fs._tools_start is not None:
            await fs._tools_start[1]
        assert (await fs.stat(path="/bin", authority=system)).success is True
        assert (await storage.rebuild()).success is True
        await storage._host.settle_statistics()
        counts: dict[str, int] = {}
        for verb, call in calls.items():
            statements = _statements_of(storage)
            result = await call()
            assert result.success is True, (verb, result.errors)
            rows = result.nodes if isinstance(result, Graph) else result.rows
            assert any(row.vid is not None for row in rows), verb
            counts[verb] = len(_own(statements))
            event.remove(storage._host.engine.sync_engine, "before_cursor_execute", statements.recorder)
        # A root keeps session folders, so its grep reads the files beneath /tmp, which no index holds, in one more.
        expected = {"stat": 1, "read": 1, "ls": 2, "tree": 2, "glob": 1, "grep": 8, "search": 8, "traverse": 3}
        assert counts == expected
        assert first_stat == expected["stat"] + 1
        await fs.close()

    @pytest.mark.slow
    async def test_a_listing_mints_once_for_each_row(self, tmp_path, monkeypatch) -> None:
        """Mutation guarded: a mint per row per statement, or a mint of a bare row that then drops it."""
        storage = DatabaseStorage(url=_url(tmp_path))
        entries = [Entry(path=Path(f"/d/f{i:05}.txt"), content="x") for i in range(10_000)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        minted: list[int] = []
        real = VidMint.mint

        def counted(self: VidMint, entry_key: bytes, version: int) -> str:
            minted.append(version)
            return real(self, entry_key, version)

        monkeypatch.setattr(VidMint, "mint", counted)
        whole = await storage.glob(patterns=("/d/*.txt",))
        assert len(whole.rows) == 10_000
        assert len(minted) == 10_000
        minted.clear()
        system = Authority.system()
        assert (await storage.set_posture(path=Path("/"), posture="list", authority=system)).success is True
        bare = await storage.glob(patterns=("/d/*.txt",), authority=Authority.anonymous())
        assert len(bare.rows) == 10_000
        assert sum(row.vid is not None for row in bare.rows) == 0
        assert len(minted) == 0
        await storage.close()


class _Recorder(list[str]):
    """The statements a storage sends, with the listener that records them, so a test can remove it."""

    recorder: Any


def _statements_of(storage: DatabaseStorage) -> _Recorder:
    """Every statement *storage* sends from now on, the statistics pass's left out."""
    statements = _Recorder()

    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if not is_statistics_statement(statement):
            statements.append(statement)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
    statements.recorder = record
    return statements


def _own(statements: list[str]) -> list[str]:
    """*statements* without the ones that open, close or configure a transaction."""
    control = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
    return [statement for statement in statements if not statement.startswith(control)]


class TestFoldedLikeTranslator:
    """The folded residual: a LIKE over the engine's ASCII lowering, true of every row the fold admits."""

    def test_the_translation_table(self) -> None:
        assert folded_like("/Docs/**/Read*.md") == "/doc%/%read%.md"
        assert folded_like("/2024/11/**/*.md") == "/2024/11/%.md"
        assert folded_like("*.JS") == "%.j%"
        assert folded_like("/a_b/[xy]z") == "/a\\_b/%"
        assert folded_like("caf\u00e9") == "caf%"
        assert folded_like("/ss/**") == "/%/%"
        for vacuous in ("*", "**", "/**", "k*", "/S*"):
            assert folded_like(vacuous) is None, vacuous

    def test_no_row_the_oracle_admits_fails_the_translation(self) -> None:
        """Guards: a letter kept literal whose orbit leaves ASCII, a `?` read as one byte, or `**/` read as a depth."""
        rng = random.Random(20261204)
        alphabet = (
            "a",
            "B",
            "k",
            "K",
            "\u212a",
            "s",
            "\u017f",
            "\u00e9",
            "\u00c9",
            "\u03c3",
            "\u03a3",
            "1",
            "_",
            "%",
            ".",
        )
        tails = ("*", "?", "**", "[ab]")

        def word(size: int) -> str:
            return "".join(rng.choice(alphabet) for _ in range(size))

        connection = sqlite3.connect(":memory:")
        connection.execute("PRAGMA case_sensitive_like = ON")
        admitted = 0
        for _ in range(8_000):
            pattern = "/" + "/".join(rng.choice((word(2), rng.choice(tails), word(1) + "*")) for _ in range(2))
            if "**" in pattern.strip("/").replace("/**", "").replace("**/", ""):
                continue
            like = folded_like(pattern)
            if like is None:
                continue
            expected = re.compile(glob_oracle._translate(pattern, recursive=True), re.IGNORECASE)
            for _ in range(8):
                path = "/" + "/".join(word(rng.randint(1, 3)) for _ in range(rng.randint(1, 3)))
                if expected.match(path) is None:
                    continue
                admitted += 1
                kept = connection.execute("SELECT lower(?) LIKE ? ESCAPE '\\'", (path, like)).fetchone()[0]
                assert kept == 1, (pattern, path, like)
        connection.close()
        assert admitted >= 1_000


class TestFoldedFan:
    """A folded glob's statements: no case-bearing fact, the existing budgets, the residual as a filter."""

    async def test_a_folded_arm_carries_no_case_bearing_fact(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _seed(storage, [("/Docs/README.MD", "file", "x"), ("/docs/readme.md", "file", "x")])
            recorded = _recorded(storage)
            result = await storage.glob(patterns=("/docs/readme.md",), case_mode="insensitive")
            assert [str(o.path) for o in result.rows] == ["/Docs/README.MD", "/docs/readme.md"]
            [fan] = [s for s, _ in recorded if s.startswith("SELECT") and "lower(" in s]
            assert "vfs_entries.name LIKE" not in fan and "vfs_entries.path LIKE" not in fan
            assert "vfs_entries.ext =" not in fan and "vfs_entries.name =" not in fan
        finally:
            await storage.close()

    async def test_smart_case_reads_the_patterns_and_the_arms_never_the_roots(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _seed(storage, [("/Repo/b.md", "file", "x"), ("/Repo/c.MD", "file", "x")])
            answers = {}
            for arm in ("*.MD", "*.md"):
                scope = ScopeChannel(roots=(Path("/Repo"),), arms=(arm,))
                result = await storage.glob(patterns=(), scope=scope, case_mode="smart")
                answers[arm] = sorted(str(o.path) for o in result.rows)
            assert answers == {"*.MD": ["/Repo/c.MD"], "*.md": ["/Repo/b.md", "/Repo/c.MD"]}
        finally:
            await storage.close()

    async def test_a_folded_arm_reads_its_caseless_directory(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _seed(storage, [("/2024/11/Report.MD", "file", "x"), ("/2024/12/report.md", "file", "x")])
            recorded = _recorded(storage)
            result = await storage.glob(patterns=("/2024/11/report.md",), case_mode="insensitive")
            assert [str(o.path) for o in result.rows] == ["/2024/11/Report.MD"]
            [(_fan, params)] = [(s, p) for s, p in recorded if s.startswith("SELECT") and "lower(" in s]
            assert {"/2024/11/", "/2024/110"} <= set(params)
        finally:
            await storage.close()

    @pytest.mark.parametrize("patterns, fan", [pytest.param(1, 1, id="brace"), pytest.param(2_000, 10, id="2000")])
    async def test_a_folded_call_issues_as_many_fan_statements_as_its_sensitive_twin(
        self, tmp_path, patterns: int, fan: int
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
        try:
            await _seed(storage, [("/Part00000/A.parquet", "file", "x")])
            if patterns == 1:
                sent = ("/part{0,1,2,3,4,5,6,7}{0,1,2,3,4,5,6,7}/**/*.parquet",)
            else:
                sent = tuple(f"/part{i:05}/**/*.parquet" for i in range(patterns))
            counts = []
            for mode in ("sensitive", "insensitive"):
                recorded = _recorded(storage)
                await storage.glob(patterns=sent, case_mode=mode)
                counts.append(
                    len([s for s, _ in recorded if s.startswith("SELECT") and "vfs_entries" in s and "OR" in s])
                )
            assert counts == [fan, fan]
        finally:
            await storage.close()

    async def test_a_folded_scope_builds_root_clauses_and_no_composed_arm(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        try:
            await _seed(storage, [(f"/r{i}/src/A.PY", "file", "x") for i in range(3)] + [("/R0/src/b.py", "file", "x")])
            recorded = _recorded(storage)
            scope = ScopeChannel(roots=(Path("/r0"), Path("/r1"), Path("/r2")), arms=("src/*.py", "*.py"))
            result = await storage.glob(patterns=(), scope=scope, case_mode="insensitive")
            assert sorted(str(o.path) for o in result.rows) == [f"/r{i}/src/A.PY" for i in range(3)]
            selects = [(s, p) for s, p in recorded if s.startswith("SELECT") and reads_a_root(s)]
            sent = [value for _, params in selects for value in params if isinstance(value, str)]
            bounds = sorted(value for value in sent if value[:2] == "/r")
            assert bounds == ["/r0/", "/r00", "/r1/", "/r10", "/r2/", "/r20"]
        finally:
            await storage.close()

    async def test_the_judge_receives_only_the_rows_the_residual_keeps(self, tmp_path, monkeypatch) -> None:
        handed = await self._judged_rows(DatabaseStorage(url=_url(tmp_path)), monkeypatch)
        assert handed == 3

    def test_the_floor_arm_carries_no_residual(self) -> None:
        """Guards: a residual on a profile that declares no ASCII lowering, or the caseless directory lost with it."""
        entry = build_vfs_tables().entry
        glob = glob_module.compile_filter("/2024/Readme*")
        tuned = reads_module.pattern_arm(entry, glob, frozenset(), SQLITE, 100, fold=True)
        floor = reads_module.pattern_arm(entry, glob, frozenset(), GENERIC, 100, fold=True)
        assert tuned is not None and floor is not None
        compiled = [str(arm.compile(compile_kwargs={"literal_binds": True})) for arm in (tuned, floor)]
        assert ["lower(" in text for text in compiled] == [True, False]
        assert "'/2024/'" in compiled[0] and "'/20240'" in compiled[0]
        assert "'/2024/%'" in compiled[1]

    @staticmethod
    async def _judged_rows(storage: DatabaseStorage, monkeypatch) -> int:
        """Rows handed to the judge by a folded unscoped ``readme*`` over 1,000 files, 3 of which it matches."""
        handed: list[int] = []
        judge = reads_module.judge_rows

        async def counted(executor, gates, rows, *, deadline):
            handed.append(len(rows))
            return await judge(executor, gates, rows, deadline=deadline)

        monkeypatch.setattr(reads_module, "judge_rows", counted)
        try:
            names = ["README.md", "readme.txt", "ReadMe"] + [f"note{i:03}.md" for i in range(997)]
            await _seed(storage, [(f"/{name}", "file", "x") for name in names])
            result = await storage.glob(patterns=("readme*",), case_mode="insensitive")
            assert sorted(str(o.path) for o in result.rows) == ["/README.md", "/ReadMe", "/readme.txt"]
            return sum(handed)
        finally:
            await storage.close()


async def test_glob_with_max_count_streams_with_sql_limit(tmp_path) -> None:
    """A ``glob`` with ``max_count`` issues bounded SQL ``LIMIT`` statements instead of materializing every match."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        await _seed(storage, [(f"/f{i:02d}.txt", "file", "x") for i in range(20)])
        recorded = _recorded(storage)
        result = await storage.glob(patterns=("/*.txt",), max_count=2)
        assert result.success is True
        assert [str(r.path) for r in result.rows] == ["/f00.txt", "/f01.txt"]
        entry_selects = [sql for sql, _ in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
        assert entry_selects and all("LIMIT" in sql.upper() for sql in entry_selects)
    finally:
        await storage.close()


async def test_glob_wall_cut_never_leaks_hidden_live_or_trashed_path_in_next_after(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: a wall-time cut in ``keyset.filled`` handing back an unshown DB scan position in ``next_after``."""
    system = Authority.system()
    bob = Authority.of(Principal("bob"))
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entries = [
            Entry(path=Path("/a/pub.txt"), content="ok"),
            *(Entry(path=Path(f"/tenant_b/secret{i}.txt"), content="s") for i in range(6)),
            *(Entry(path=Path(f"/tenant_b/gone{i}.txt"), content="g") for i in range(6)),
            Entry(path=Path("/z/after.txt"), content="z"),
        ]
        assert (await storage.write(entries=entries, parents=True, authority=system)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success is True
        assert (await storage.grant(path=Path("/a"), principal="bob", level="read", authority=system)).success is True
        assert (await storage.grant(path=Path("/z"), principal="bob", level="read", authority=system)).success is True
        doomed = [Path(f"/tenant_b/gone{i}.txt") for i in range(6)]
        assert (await storage.delete(paths=doomed, authority=system)).success is True

        # Under range pushdown, hidden non-road directories still pass SQL for road checks and are rejected in Python.
        extra_dirs = [Entry(path=Path(f"/tenant_b/dir{i}/hidden.txt"), content="d") for i in range(6)]
        assert (await storage.write(entries=extra_dirs, parents=True, authority=system)).success is True

        real_judge = reads_module.judge_rows
        calls = [0]

        async def cut_on_second_round(executor: Any, gates: Any, rows: Any, *, deadline: Any) -> Any:
            calls[0] += 1
            if calls[0] >= 2:
                return [None] * len(rows), False
            return await real_judge(executor, gates, rows, deadline=deadline)

        monkeypatch.setattr(reads_module, "judge_rows", cut_on_second_round)

        # Case 0: SQLite range pushdown with hidden non-road directories — must not leak /tenant_b/dir*.
        calls[0] = 0
        dir_probe = await storage.glob(
            patterns=("**",), kind="directory", after=Path("/tenant_b/"), limit=1, authority=bob
        )
        assert dir_probe.success is True
        assert dir_probe.rows == ()
        assert dir_probe.next_after is None
        assert [e.kind for e in dir_probe.warnings] == [ErrorKind.truncated]

        # Generic floor (no range source): hidden live and trashed files both reach Round 2 before the cut.
        no_range = replace(SQLITE, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: no_range))

        # Case 1: zero visible rows past after=/tenant_b/ — must not leak /tenant_b/secret*.txt.
        calls[0] = 0
        live_probe = await storage.glob(patterns=("**",), after=Path("/tenant_b/"), limit=1, authority=bob)
        assert live_probe.success is True
        assert live_probe.rows == ()
        assert live_probe.next_after is None
        assert [e.kind for e in live_probe.warnings] == [ErrorKind.truncated]

        # Case 2: hidden trashed rows — must not leak /.vfs/trash/tenant_b/gone*.txt.
        calls[0] = 0
        trash_probe = await storage.glob(
            patterns=("/.vfs/trash/**",), after=Path("/.vfs/trash/tenant_b/"), limit=1, authority=bob
        )
        assert trash_probe.success is True
        assert trash_probe.rows == ()
        assert trash_probe.next_after is None
        assert [e.kind for e in trash_probe.warnings] == [ErrorKind.truncated]

        # Case 3: one visible row followed by hidden rows in Round 1, wall cut on Round 2 — key stays at /a/pub.txt.
        calls[0] = 0
        mixed = await storage.glob(patterns=("**/*.txt",), limit=2, authority=bob)
        assert mixed.success is True
        assert [str(r.path) for r in mixed.rows] == ["/a/pub.txt"]
        assert mixed.next_after == Path("/a/pub.txt")
        assert [e.kind for e in mixed.warnings] == [ErrorKind.truncated]

        # Resuming from mixed.next_after without a cut reaches /z/after.txt losslessly.
        monkeypatch.setattr(reads_module, "judge_rows", real_judge)
        resumed = await storage.glob(patterns=("**/*.txt",), after=mixed.next_after, limit=2, authority=bob)
        assert resumed.success is True
        assert [str(r.path) for r in resumed.rows] == ["/z/after.txt"]
        assert resumed.next_after is None
        assert resumed.warnings == []
    finally:
        await storage.close()


async def test_unpaged_streaming_glob_reserves_seek_binds_within_parameter_budget(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: unpaged streaming ``glob_rows`` omitting ``PAGE_KEY_BINDS`` so Batch 2+ overruns ``parameter_budget``."""
    budget = 1_000
    monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: budget))
    monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
    storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
    try:
        entries = [Entry(path=Path(f"/d{i:02d}/f{j}.e0"), content="x") for i in range(50) for j in range(2)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        roots = tuple(Path(f"/d{i:02d}") for i in range(50))
        exts = tuple(f"e{i}" for i in range(13))

        # Both scope-root fan and pattern-arm fan under max_count and ambient row_ceiling must stay within budget.
        for use_scope, use_ceiling in ((True, False), (True, True), (False, False), (False, True)):
            recorded = _recorded(storage)
            patterns = () if use_scope else tuple(f"/d{i:02d}/*.e0" for i in range(50))
            scope = ScopeChannel(roots=roots, arms=("*",)) if use_scope else None
            if use_ceiling:
                with row_ceiling(1):
                    result = await storage.glob(patterns=patterns, scope=scope, ext=exts, globs_not=("*",), kind="file")
            else:
                result = await storage.glob(
                    patterns=patterns, scope=scope, ext=exts, globs_not=("*",), kind="file", max_count=1
                )
            assert result.success is True, result.errors
            selects = [(sql, params) for sql, params in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
            assert any("LIMIT" in sql.upper() and "vfs_entries.path >" in sql for sql, _ in selects), (
                use_scope,
                use_ceiling,
            )
            assert max(len(params) for _, params in selects) <= budget, (
                use_scope,
                use_ceiling,
                max(len(params) for _, params in selects),
                budget,
            )
    finally:
        await storage.close()


async def test_trashed_folded_and_scope_facts_stay_within_parameter_budget(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards: trashed newest-row subquery binds, folded caseless arms, and scope facts + large ext overrunning cap."""
    budget = 1_000
    monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: budget))
    monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
    storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
    try:
        entries = [Entry(path=Path(f"/{i:02d}/f{j}.e0"), content="needle") for i in range(50) for j in range(2)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        trash_entries = [Entry(path=Path(f"/t{i:02d}/f{j}.e0"), content="needle") for i in range(50) for j in range(2)]
        assert (await storage.write(entries=trash_entries, parents=True)).success is True
        assert (await storage.delete(paths=[e.path for e in trash_entries])).success is True

        exts = tuple(f"e{i}" for i in range(13))
        trash_roots = tuple(Path(f"/.vfs/trash/t{i:02d}") for i in range(50))
        trash_patterns = tuple(f"/.vfs/trash/t{i:02d}/*.e0" for i in range(50))
        folded_patterns = tuple(f"/{i:02d}/*.e0" for i in range(50))

        # Trashed pattern-arm fan, trashed scope-root fan, and folded caseless pattern fan all stay within budget.
        for label, patterns, scope, case_mode in (
            ("trashed-arms", trash_patterns, None, "sensitive"),
            ("trashed-scope", (), ScopeChannel(roots=trash_roots, arms=("*",)), "sensitive"),
            ("folded-arms", folded_patterns, None, "insensitive"),
        ):
            recorded = _recorded(storage)
            result = await storage.glob(
                patterns=patterns,
                scope=scope,
                ext=exts,
                globs_not=("*",),
                kind="file",
                max_count=1,
                case_mode=case_mode,
            )
            assert result.success is True, (label, result.errors)
            selects = [(sql, params) for sql, params in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
            assert selects, label
            assert max(len(params) for _, params in selects) <= budget, (
                label,
                max(len(params) for _, params in selects),
                budget,
            )

        # Trashed scan-tier grep also accounts for newest-row subquery binds per pattern arm and scope root.
        recorded = _recorded(storage)
        grepped = await storage.grep(pattern="needle", globs=trash_patterns, ext=exts, allow_scan=True)
        assert grepped.success is True, grepped.errors
        assert len(grepped.rows) == 100
        grep_selects = [(sql, params) for sql, params in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
        assert grep_selects and max(len(params) for _, params in grep_selects) <= budget

        # Scope facts + large ext together exceed one statement's budget: facts must drop so the query stays <= budget.
        tight = 200
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: tight))
        large_exts = tuple(f"e{i}" for i in range(120))
        fact_arms = tuple(f"*.e{i}" for i in range(40))
        recorded = _recorded(storage)
        scoped = await storage.glob(
            patterns=(),
            scope=ScopeChannel(roots=(Path("/00"), Path("/01")), arms=fact_arms),
            ext=large_exts,
            kind="file",
        )
        assert scoped.success is True, scoped.errors
        assert len(scoped.rows) == 4
        fact_selects = [(sql, params) for sql, params in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
        assert fact_selects and max(len(params) for _, params in fact_selects) <= tight
    finally:
        await storage.close()


async def test_trashed_scan_arms_are_charged_the_newest_row_binds(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards: the scan tier chunking trashed pattern arms without charging each arm its newest-row subquery binds."""
    budget = 200
    monkeypatch.setattr(reads_module, "COMPOSED_PREFILTER_LIMIT", 0)
    storage = DatabaseStorage(url=_url(tmp_path), glob_wall_seconds=math.inf)
    try:
        entries = [Entry(path=Path(f"/t{i:03d}/f.e0"), content="needle") for i in range(60)]
        assert (await storage.write(entries=entries, parents=True)).success is True
        assert (await storage.delete(paths=[e.path for e in entries])).success is True
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: budget))
        patterns = tuple(f"/.vfs/trash/t{i:03d}/*.e0" for i in range(60))

        recorded = _recorded(storage)
        grepped = await storage.grep(pattern="needle", globs=patterns, allow_scan=True)
        assert grepped.success is True, grepped.errors
        assert len(grepped.rows) == 60

        # Each arm carries one LIKE bind ending in its pattern's tail; the chunk is set by the arm charge alone here.
        # The signature's test wraps the arms, and its own binds are reserved first.
        room = budget - SIGNED_PAGE_BINDS
        charged = arm_budget(SQLITE, room, ARM_FIXED_BINDS + len(CONTENT_KINDS) + TRASH_NEWEST_BINDS)
        scans = [params for sql, params in recorded if sql.startswith(("SELECT", "WITH page")) and "vfs_entries" in sql]
        arms = [sum(1 for p in params if isinstance(p, str) and p.endswith("/%.e0")) for params in scans]
        assert max(arms) == charged, (arms, charged)
        assert max(len(params) for params in scans) <= budget
    finally:
        await storage.close()


async def test_glob_direct_child_parent_and_no_visibility_pushdown(tmp_path) -> None:
    """Direct-child globs seek parent_id, and a partial view's candidates pass the view in app code."""
    system = Authority.system()
    bob = Authority.of(Principal("bob"))
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entries = [
            Entry(path=Path("/users/alice/a.txt"), content="a"),
            Entry(path=Path("/users/bob/b.txt"), content="b"),
            Entry(path=Path("/users/carol/c.txt"), content="c"),
            Entry(path=Path("/users/root.txt"), content="r"),
        ]
        assert (await storage.write(entries=entries, parents=True, authority=system)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success is True
        assert (await storage.grant(path=Path("/users/bob"), principal="bob", level="read", authority=system)).success

        # Direct-child glob "/users/*" seeks parent_id via live parent lookup and never matches nested files.
        recorded = _recorded(storage)
        direct = await storage.glob(patterns=("/users/*",), authority=system)
        assert direct.success is True
        assert sorted(str(r.path) for r in direct.rows) == [
            "/users/alice",
            "/users/bob",
            "/users/carol",
            "/users/root.txt",
        ]
        selects = [sql for sql, _ in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
        assert any("parent_id =" in sql for sql in selects)

        # A partial view judges each candidate in app code: no visibility predicate rides the statements.
        recorded = _recorded(storage)
        partial = await storage.glob(patterns=("/users/**",), kind="file", authority=bob)
        assert partial.success is True
        assert [str(r.path) for r in partial.rows] == ["/users/bob/b.txt"]
        selects = [sql for sql, _ in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
        assert selects and all("json_each" not in sql for sql in selects)
    finally:
        await storage.close()


async def test_glob_character_class_tail_matching_separator_skips_parent_id_shortcut(tmp_path) -> None:
    """Guards: _direct_child_parent restricting class-bearing tails ([!x], [.-0], [z-a!]) that can match '/'."""
    storage = DatabaseStorage(url=_url(tmp_path))
    try:
        entries = [
            Entry(path=Path("/users/a/b"), content="lantern dot"),
            Entry(path=Path("/users/a/b.txt"), content="lantern txt"),
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        # The patterns that open with a wildcard are the ones only the class check keeps off the parent's children.
        for pattern, expected in (
            ("/users/a[!x]b", "/users/a/b"),
            ("/users/a[.-0]b", "/users/a/b"),
            ("/users/a[z-a!]b", "/users/a/b"),
            ("/users/?[!x]b", "/users/a/b"),
            ("/users/*[!x]b.txt", "/users/a/b.txt"),
        ):
            recorded = _recorded(storage)
            found = await storage.glob(patterns=(pattern,))
            assert found.success is True, pattern
            assert [str(r.path) for r in found.rows] == [expected], pattern
            selects = [sql for sql, _ in recorded if sql.startswith("SELECT") and "vfs_entries" in sql]
            assert selects and all("parent_id =" not in sql for sql in selects), pattern

        pattern = "/users/*[!x]b.txt"
        grepped = await storage.grep(pattern="lantern", globs=(pattern,))
        assert grepped.success is True
        assert [str(r.path) for r in grepped.rows] == ["/users/a/b.txt"]
        searched = await storage.search(query="lantern", globs=(pattern,))
        assert searched.success is True
        assert [str(r.path) for r in searched.rows] == ["/users/a/b.txt"]
    finally:
        await storage.close()


async def test_a_glob_with_a_literal_prefix_reads_the_matches_not_the_directory(tmp_path: Any) -> None:
    """Guards: a literal-prefix glob read through the parent's children, every child of a wide directory walked.

    The same five matches sit in a directory of 200 children and one of 2,000: the virtual-machine steps of the
    glob's statement must not grow with the directory.
    """
    url = _url(tmp_path)
    storage = DatabaseStorage(url=url)
    entries = [Entry(path=Path(f"/w{size}/f{n:05d}.txt"), content="x") for size in (200, 2_000) for n in range(size)]
    entries += [Entry(path=Path(f"/w{size}/target_{k}.txt"), content="x") for size in (200, 2_000) for k in range(5)]
    assert (await storage.write(entries=entries, parents=True)).success is True
    captured: list[tuple[str, Any]] = []

    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if "LIKE" in statement:
            captured.append((statement, parameters))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
    steps = []
    try:
        for size in (200, 2_000):
            captured.clear()
            result = await storage.glob(patterns=(f"/w{size}/target_*",))
            assert len(result.rows) == 5, result.errors
            [(statement, parameters)] = captured
            steps.append(_sqlite_steps(url, statement, parameters))
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
        await storage.close()
    assert steps[1] <= 2 * steps[0], steps


def _sqlite_steps(url: str, sql: str, parameters: Any) -> int:
    """Virtual-machine steps *sql* takes on the file *url* names, under the session's own LIKE setting."""
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    with closing(sqlite3.connect(url.split("///", 1)[1])) as connection:
        connection.execute("PRAGMA case_sensitive_like = ON")
        connection.set_progress_handler(tick, 1)
        connection.execute(sql, parameters).fetchall()
    return ticks[0]


@pytest.mark.parametrize("env_var", [None, *ENGINE_LEGS])
async def test_a_partial_callers_glob_sends_the_same_statements_whatever_the_grants_held_elsewhere(
    env_var: str | None,
) -> None:
    """Guards: the caller's grant list bound into every glob statement, bytes that grow with grants never read.

    Two callers read the same directory through the same grant; one also holds 200 grants elsewhere. Each
    candidate passes the view in app code, so the glob's statements bind the same values for both.
    """
    async with _engine_leg(env_var) as storage:
        files = [Entry(path=Path(f"/d/f{n:02d}.txt"), content="x") for n in range(10)]
        files += [Entry(path=Path(f"/o/g{n:03d}.txt"), content="x") for n in range(200)]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        for who, extra in (("few", 0), ("many", 200)):
            for path in ["/d", *(f"/o/g{n:03d}.txt" for n in range(extra))]:
                granted = await storage.grant(path=Path(path), principal=who, level="read", authority=SYSTEM)
                assert granted.success is True, granted.errors
        sent: dict[str, list[Any]] = {"few": [], "many": []}
        bound: list[list[Any]] = []

        def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
            if bound and ("LIKE" in statement or "parent_id" in statement):
                bound[-1].append(parameters)

        for who in ("few", "many"):
            authority = Authority.of(Principal(who))
            assert len((await storage.glob(patterns=("/d/*.txt",), authority=authority)).rows) == 10
            bound.append(sent[who])
            event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
            try:
                assert len((await storage.glob(patterns=("/d/*.txt",), authority=authority)).rows) == 10
            finally:
                event.remove(storage._host.engine.sync_engine, "before_cursor_execute", record)
                bound.clear()
        assert sent["few"] and len(repr(sent["many"])) == len(repr(sent["few"]))


@asynccontextmanager
async def _engine_leg(env_var: str | None) -> AsyncGenerator[DatabaseStorage]:
    """A fresh storage on SQLite in memory, or on the server *env_var* names."""
    if env_var is not None:
        async with server_storage(env_var) as storage:
            yield storage
        return
    storage = InMemoryStorage()
    try:
        yield storage
    finally:
        await storage.close()
