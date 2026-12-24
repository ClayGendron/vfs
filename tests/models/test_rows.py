"""Tests for the hand-written Core row definitions and their model lockstep."""

from __future__ import annotations

from datetime import UTC, datetime
from types import UnionType
from typing import Union, cast, get_args, get_origin
from uuid import UUID

import pytest
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Double,
    Engine,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    create_mock_engine,
    insert,
    inspect,
    select,
    type_coerce,
)
from sqlalchemy.dialects import mysql, postgresql, sqlite
from sqlalchemy.dialects.mysql import mariadb
from sqlalchemy.engine.default import DefaultDialect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import ColumnDefault, CreateIndex, CreateTable, DefaultClause
from sqlalchemy.sql import ClauseElement
from ulid import ULID

import vfs.authority
from vfs.models import Chunk, Edge, Entry, Version
from vfs.models.lexical import MAX_TERM_BYTES
from vfs.models.links import MAX_LINK_CONTEXT_LENGTH
from vfs.models.rows import (
    CHUNK_ROW_ONLY_COLUMNS,
    EDGE_ROW_ONLY_COLUMNS,
    ENCODING_DELTA_VARINT,
    ENTRY_BODY_HOMES,
    ENTRY_CONTENT_FIELDS,
    ENTRY_ROW_ONLY_COLUMNS,
    ENTRY_UNSTATED_FIELDS,
    LIVE_NAME_INDEX,
    MAX_PRINCIPAL_ID_LENGTH,
    MODEL_COLUMN_RENAMES,
    MODEL_FIELD_ONLY,
    MODEL_OWNER_FIELDS,
    PATH_RANGE_TYPE,
    SCHEMA_FORMAT_VERSION,
    TABLE_FAMILY_CACHE,
    ULID_LENGTH,
    VERSION_ROW_ONLY_COLUMNS,
    BytewiseString,
    ULIDBytes,
    ULIDKey,
    VFSTables,
    build_vfs_tables,
    entry_key_of,
)
from vfs.models.vector import NativeEmbeddingConfig, VectorType
from vfs.paths import MAX_PATH_LENGTH, MAX_SEGMENT_LENGTH, Path

TABLE_ATTRS = (
    "entry",
    "content",
    "fresh",
    "versions",
    "version_subjects",
    "chunks",
    "edges",
    "meta",
    "index_state",
    "lock",
    "gram_epochs",
    "posting_list",
    "segments",
    "lex_docs",
    "lex_postings",
    "lex_df",
    "lex_stats",
    "rights_history",
    "rights_history_subjects",
    "trash_history",
    "trash_history_subjects",
    "trash_history_entries",
)

# Postgres truncates identifiers past 63 bytes; the tightest cap among the engines.
POSTGRES_IDENTIFIER_CAP = 63

# The metadata family: each model, its table attribute, and the table's
# columns with no model field (the id backbone and owner references).
METADATA_MODELS = (
    (Version, "versions", VERSION_ROW_ONLY_COLUMNS),
    (Chunk, "chunks", CHUNK_ROW_ONLY_COLUMNS),
    (Edge, "edges", EDGE_ROW_ONLY_COLUMNS),
)


@pytest.fixture
def tables() -> VFSTables:
    return build_vfs_tables()


# ---------------------------------------------------------------------------
# Model ⇄ row drift — each model pinned to its own table
# ---------------------------------------------------------------------------


def _allows_none(annotation: object) -> bool:
    """Whether the annotation admits ``None`` (i.e. is ``X | None``)."""
    if get_origin(annotation) in {Union, UnionType}:
        return type(None) in get_args(annotation)
    return False


class TestEntryRowDrift:
    def test_entries_columns_are_the_resident_fields_plus_row_only(self, tables: VFSTables) -> None:
        resident = set(Entry.model_fields) - ENTRY_CONTENT_FIELDS
        assert set(tables.entry.c.keys()) == resident | ENTRY_ROW_ONLY_COLUMNS

    def test_body_tables_home_the_bodies(self, tables: VFSTables) -> None:
        assert set(ENTRY_BODY_HOMES) == ENTRY_CONTENT_FIELDS
        for field, home in ENTRY_BODY_HOMES.items():
            assert field in Entry.model_fields
            assert field in getattr(tables, home).c
            assert field not in tables.entry.c

    def test_row_only_columns_never_exist_on_entry(self) -> None:
        assert not ENTRY_ROW_ONLY_COLUMNS & set(Entry.model_fields)

    def test_the_tool_mark_is_a_row_only_column_false_by_default(self, tables: VFSTables) -> None:
        # The server's default alone: a client default would add a bind a chunked insert does not count.
        tool = tables.entry.c.tool
        assert "tool" in ENTRY_ROW_ONLY_COLUMNS
        assert tool.nullable is False
        assert tool.default is None
        assert tool.server_default is not None

    def test_nullability_matches_entry_optionality_for_resident_fields(self, tables: VFSTables) -> None:
        for name, field in Entry.model_fields.items():
            if name in ENTRY_CONTENT_FIELDS:
                continue
            column = tables.entry.c[name]
            # An unstated field admits None on the Entry, where None states nothing, while its column holds a value.
            expected = False if name in ENTRY_UNSTATED_FIELDS else _allows_none(field.annotation)
            assert column.nullable == expected, (
                f"nullability drift on {name!r}: column nullable={column.nullable}, Entry annotation {field.annotation}"
            )

    def test_every_unstated_field_is_a_column_that_is_never_null(self, tables: VFSTables) -> None:
        assert {"executable"} == ENTRY_UNSTATED_FIELDS
        for name in ENTRY_UNSTATED_FIELDS:
            assert _allows_none(Entry.model_fields[name].annotation)
            assert tables.entry.c[name].nullable is False


def test_the_executable_column_is_a_boolean_that_is_never_null_and_defaults_false(tables: VFSTables) -> None:
    column = tables.entry.c.executable
    assert isinstance(column.type, Boolean)
    assert column.nullable is False
    assert isinstance(column.default, ColumnDefault)
    assert column.default.arg is False
    assert isinstance(column.server_default, DefaultClause)
    stored = column.server_default.arg
    assert isinstance(stored, ClauseElement)
    assert str(stored.compile(dialect=sqlite.dialect())) == "0"
    assert str(stored.compile(dialect=postgresql.dialect())) == "false"
    assert not any("executable" in {c.name for c in index.columns} for index in tables.entry.indexes)


class TestMetadataModelRowDrift:
    @pytest.mark.parametrize(("model", "table_attr", "row_only"), METADATA_MODELS)
    def test_model_fields_are_the_table_columns(self, tables: VFSTables, model, table_attr, row_only) -> None:
        owner = MODEL_OWNER_FIELDS[model.__name__]
        field_only = MODEL_FIELD_ONLY[model.__name__]
        renames = MODEL_COLUMN_RENAMES[model.__name__]
        mirrored = {renames.get(field, field) for field in set(model.model_fields) - owner - field_only}
        assert set(getattr(tables, table_attr).c.keys()) == mirrored | row_only

    @pytest.mark.parametrize(("model", "table_attr", "row_only"), METADATA_MODELS)
    def test_owner_references_are_path_fields(self, tables: VFSTables, model, table_attr, row_only) -> None:
        # The models reference their owner by Path; persistence resolves the
        # Path to the entry identity the row-only columns carry.
        for name in MODEL_OWNER_FIELDS[model.__name__]:
            assert model.model_fields[name].annotation is Path
        assert not MODEL_OWNER_FIELDS[model.__name__] & set(getattr(tables, table_attr).c.keys())

    @pytest.mark.parametrize(("model", "table_attr", "row_only"), METADATA_MODELS)
    def test_row_only_columns_never_exist_on_the_model(self, tables: VFSTables, model, table_attr, row_only) -> None:
        assert not row_only & set(model.model_fields)

    @pytest.mark.parametrize(("model", "table_attr", "row_only"), METADATA_MODELS)
    def test_nullability_matches_model_optionality(self, tables: VFSTables, model, table_attr, row_only) -> None:
        table = getattr(tables, table_attr)
        renames = MODEL_COLUMN_RENAMES[model.__name__]
        for name, field in model.model_fields.items():
            if name in MODEL_OWNER_FIELDS[model.__name__] | MODEL_FIELD_ONLY[model.__name__]:
                continue
            column = table.c[renames.get(name, name)]
            assert column.nullable == _allows_none(field.annotation), (
                f"nullability drift on {model.__name__}.{name!r}: column nullable={column.nullable}"
            )


# ---------------------------------------------------------------------------
# Table construction
# ---------------------------------------------------------------------------


class TestBuildVFSTables:
    def test_one_metadata_owns_the_whole_family(self, tables: VFSTables) -> None:
        assert set(tables.metadata.tables) == {
            "vfs_entries",
            "vfs_content",
            "vfs_blobs",
            "vfs_fresh",
            "vfs_versions",
            "vfs_version_subjects",
            "vfs_chunks",
            "vfs_edges",
            "vfs_meta",
            "vfs_index_state",
            "vfs_lock",
            "vfs_gram_epochs",
            "vfs_grams_posting_list",
            "vfs_segments",
            "vfs_lex_docs",
            "vfs_lex_postings",
            "vfs_lex_df",
            "vfs_lex_stats",
            "vfs_signals",
            "vfs_signal_epochs",
            "vfs_grants",
            "vfs_memberships",
            "vfs_principal_closure",
            "vfs_rights_history",
            "vfs_rights_history_subjects",
            "vfs_trash_history",
            "vfs_trash_history_subjects",
            "vfs_trash_history_entries",
            "vfs_relabels",
            "vfs_principal_revisions",
            "vfs_embed_refusals",
            "vfs_replays",
            "vfs_replay_pages",
            "vfs_session_changes",
        }
        for attr in TABLE_ATTRS:
            assert getattr(tables, attr).metadata is tables.metadata
        # The pointer and the lease live on a row of their own, apart from the admin lock's.
        assert not {"current_gram_epoch", "re" + "index_holder", "re" + "index_heartbeat"} & set(tables.meta.c.keys())
        assert set(tables.index_state.c.keys()) == {
            "id",
            "current_gram_epoch",
            "index_generation",
            "lease_holder",
            "lease_heartbeat",
        }
        assert tables.index_state.c.index_generation.nullable is False
        assert {"base_epoch", "published_at"} <= set(tables.gram_epochs.c.keys())
        assert tables.entry.c.indexed_epoch.nullable is True
        keys = {str(index.name): [column.name for column in index.columns] for index in tables.entry.indexes}
        assert keys["ix_vfs_entries_index_pending"] == ["encoded", "chunked", "indexable", "deleted_at", "id"]
        assert keys["ix_vfs_entries_render_status"] == ["render_status", "deleted_at", "id"]
        assert keys["ix_vfs_entries_owner_id"] == ["owner_id", "path"]

    def test_the_schema_format_is_45(self) -> None:
        # Adds the table that holds what a write derives for the readers that come before the index.
        assert SCHEMA_FORMAT_VERSION == 45

    def test_a_fresh_row_is_keyed_by_its_entry_and_names_its_text(self, tables: VFSTables) -> None:
        fresh = tables.fresh
        assert [column.name for column in fresh.columns] == [
            "entry_id",
            "body_hash",
            "render_generation",
            "sig_tag",
            "bits",
            "words_tag",
            "words_ext",
            "chunk_lengths",
            "words",
        ]
        assert [column.name for column in fresh.primary_key.columns] == ["entry_id"]
        assert type(fresh.c.entry_id.type) is type(tables.content.c.entry_id.type) is ULIDKey
        nullable = {column.name for column in fresh.columns if column.nullable}
        assert nullable == {"render_generation", "words_tag", "words_ext", "chunk_lengths", "words"}
        assert not fresh.indexes and not fresh.foreign_keys

    def test_postgres_alone_keeps_a_signature_on_its_rows_page(self) -> None:
        """Guards: a scan of the pending files reading a page apart for every sixth signature."""

        def emitted(url: str) -> list[str]:
            statements: list[str] = []

            def record(sql: object, *args: object, **kwargs: object) -> None:
                statements.append(str(sql.compile(dialect=engine.dialect)))  # ty: ignore[missing-attribute]

            engine = create_mock_engine(url, record)
            build_vfs_tables(schema="tenant").metadata.create_all(engine, checkfirst=False)
            return [sql for sql in statements if "vfs_fresh" in sql and "STORAGE" in sql]

        assert emitted("sqlite://") == []
        assert emitted("postgresql://") == ["ALTER TABLE tenant.vfs_fresh ALTER COLUMN bits SET STORAGE MAIN"]

    def test_the_grants_key_carries_the_level_on_postgres_alone(self, tables: VFSTables) -> None:
        """Guards: a statement reading a caller's grants at a level visiting the table for each row's level."""
        [key] = [index for index in tables.grants.indexes if index.name == "uq_vfs_grants_key"]
        assert key.unique and [column.name for column in key.columns] == ["principal_id", "path_prefix"]
        on_postgres = str(CreateIndex(key).compile(dialect=postgresql.dialect()))
        assert on_postgres.endswith("ON vfs_grants (principal_id, path_prefix) INCLUDE (level)"), on_postgres
        on_sqlite = str(CreateIndex(key).compile(dialect=sqlite.dialect()))
        assert on_sqlite == "CREATE UNIQUE INDEX uq_vfs_grants_key ON vfs_grants (principal_id, path_prefix)"

    @pytest.mark.parametrize(
        ("schema", "named"), [(None, PATH_RANGE_TYPE), ("Mount One", f'"Mount One".{PATH_RANGE_TYPE}')]
    )
    def test_postgres_alone_makes_the_path_range_type_with_the_grants(self, schema: str | None, named: str) -> None:
        """Guards: a statement holding a caller's grants as ranges of paths with no type that orders by bytes."""

        def emitted(url: str) -> list[str]:
            statements: list[str] = []

            def record(sql: object, *args: object, **kwargs: object) -> None:
                statements.append(str(sql.compile(dialect=engine.dialect)))  # ty: ignore[missing-attribute]

            engine = create_mock_engine(url, record)
            build_vfs_tables(schema=schema).metadata.create_all(engine, checkfirst=False)
            return statements

        made = {url: emitted(url) for url in ("sqlite://", "postgresql://")}
        assert [sql for sql in made["sqlite://"] if PATH_RANGE_TYPE in sql] == []
        [created] = [sql for sql in made["postgresql://"] if PATH_RANGE_TYPE in sql]
        assert f'CREATE TYPE {named} AS RANGE (subtype = text, collation = "C")' in created
        # First touch may meet the type a rolled-back or repeated provision left: making it again is no failure.
        assert created.startswith("DO $$") and "WHEN duplicate_object THEN NULL" in created
        grants = [n for n, sql in enumerate(made["postgresql://"]) if "CREATE TABLE" in sql and "vfs_grants" in sql]
        assert grants and grants[0] < made["postgresql://"].index(created)

    def test_the_family_holds_the_session_changes_table_its_key_and_its_one_index(self, tables: VFSTables) -> None:
        changes = tables.session_changes
        assert changes.name == "vfs_session_changes"
        kinds = {column.name: type(column.type).__name__ for column in changes.columns}
        assert kinds == {
            "id": "BigInteger",
            "life": "BytewiseString",
            "turn_number": "BigInteger",
            "call_id": "ULIDKey",
            "what": "String",
            "kind": "String",
            "entry_id": "ULIDKey",
            "path": "BytewiseString",
            "path_before": "BytewiseString",
            "version_before": "BigInteger",
            "version_after": "BigInteger",
            "mime_before": "String",
            "executable_before": "Boolean",
            "target_id": "ULIDKey",
            "edge_type": "String",
            "weight_before": "Float",
            "distance_before": "Float",
            "provenance_before": "String",
            "context_before": "String",
            "undoes": "BigInteger",
        }
        required = {column.name for column in changes.columns if not column.nullable}
        assert required == {"id", "life", "turn_number", "what", "kind", "entry_id", "path"}
        assert [column.name for column in changes.primary_key.columns] == ["id"]
        life, what = changes.c.life.type, changes.c.what.type
        assert isinstance(life, BytewiseString) and isinstance(what, String)
        assert (life.length, what.length) == (26, 16)
        assert changes.dialect_options["sqlite"]["autoincrement"] is True
        indexes = {str(index.name): [column.name for column in index.columns] for index in changes.indexes}
        assert indexes == {"ix_vfs_session_changes_life": ["life", "turn_number", "id"]}
        assert not changes.foreign_keys and not {"owner_id", "session_id", "session_key"} & set(kinds)

    def test_versions_table_has_indexed_call_id_before_body_columns(self, tables: VFSTables) -> None:
        versions = tables.versions
        assert "call_id" in versions.c
        assert versions.c.call_id.nullable is True
        assert isinstance(versions.c.call_id.type, ULIDKey)
        assert list(versions.c.keys())[-3:] == ["content", "version_diff", "data"]
        assert {str(i.name): [c.name for c in i.columns] for i in versions.indexes} == {
            "ix_vfs_versions_call": ["call_id"]
        }

    def test_the_trash_history_tables_key_their_changes_and_index_all_five_lookups(self, tables: VFSTables) -> None:
        """Breaks if a trash-history column drifts in order, type, nullability, key, or lookup index."""
        history = tables.trash_history
        subjects = tables.trash_history_subjects
        entries = tables.trash_history_entries

        assert [c.name for c in history.columns] == [
            "change_id",
            "changed_at",
            "verb",
            "actor",
            "actor_kind",
            "provenance",
            "source_identity",
            "call_id",
        ]
        assert [c.name for c in history.primary_key.columns] == ["change_id"]
        assert {c.name for c in history.columns if c.nullable} == {"source_identity", "call_id"}
        assert isinstance(history.c.change_id.type, ULIDKey)
        assert isinstance(history.c.call_id.type, ULIDKey)
        assert isinstance(history.c.changed_at.type, DateTime) and history.c.changed_at.type.timezone is True
        assert [cast("String", history.c[n].type).length for n in ("verb", "actor_kind", "provenance")] == [16] * 3
        assert {str(i.name): [c.name for c in i.columns] for i in history.indexes} == {
            "ix_vfs_trash_history_actor": ["actor", "change_id"],
            "ix_vfs_trash_history_call": ["call_id"],
        }

        assert [c.name for c in subjects.columns] == ["change_id", "principal_id"]
        assert [c.name for c in subjects.primary_key.columns] == ["change_id", "principal_id"]
        assert not [c.name for c in subjects.columns if c.nullable]
        assert isinstance(subjects.c.change_id.type, ULIDKey)
        assert {str(i.name): [c.name for c in i.columns] for i in subjects.indexes} == {
            "ix_vfs_trash_history_subjects_principal": ["principal_id", "change_id"]
        }

        assert [c.name for c in entries.columns] == ["change_id", "entry_id", "kind", "path", "to_path"]
        assert [c.name for c in entries.primary_key.columns] == ["change_id", "entry_id"]
        assert {c.name for c in entries.columns if c.nullable} == {"to_path"}
        assert isinstance(entries.c.change_id.type, ULIDKey) and isinstance(entries.c.entry_id.type, ULIDKey)
        assert cast("String", entries.c.kind.type).length == 32
        assert isinstance(entries.c.path.type, BytewiseString) and entries.c.path.type.length == MAX_PATH_LENGTH
        assert isinstance(entries.c.to_path.type, BytewiseString) and entries.c.to_path.type.length == MAX_PATH_LENGTH
        assert {str(i.name): [c.name for c in i.columns] for i in entries.indexes} == {
            "ix_vfs_trash_history_entries_entry": ["entry_id", "change_id"],
            "ix_vfs_trash_history_entries_path": ["path", "change_id"],
        }

        for table in (history, subjects, entries):
            assert not table.foreign_keys
            for dialect in (postgresql.dialect(), sqlite.dialect()):
                assert table.name in str(CreateTable(table).compile(dialect=dialect))
                for index in table.indexes:
                    assert str(index.name) in str(CreateIndex(index).compile(dialect=dialect))

    def test_the_rights_history_tables_key_their_changes_and_index_their_subjects(self, tables: VFSTables) -> None:
        """Breaks if a history column drifts in order, type, nullability, key, or subject index."""
        history, subjects = tables.rights_history, tables.rights_history_subjects
        assert [c.name for c in history.columns] == [
            "revision",
            "ordinal",
            "changed_at",
            "verb",
            "path_prefix",
            "principal_id",
            "group_id",
            "level",
            "previous_level",
            "previous_revision",
            "actor",
            "actor_kind",
            "provenance",
            "source_identity",
            "call_id",
        ]
        assert [c.name for c in history.primary_key.columns] == ["revision", "ordinal"]
        assert not history.indexes
        assert not history.foreign_keys
        nullable = {c.name for c in history.columns if c.nullable}
        assert nullable == {
            "path_prefix",
            "group_id",
            "level",
            "previous_level",
            "previous_revision",
            "source_identity",
            "call_id",
        }
        assert isinstance(history.c.call_id.type, ULIDKey)
        assert isinstance(history.c.revision.type, BigInteger)
        assert isinstance(history.c.ordinal.type, Integer)
        assert isinstance(history.c.changed_at.type, DateTime) and history.c.changed_at.type.timezone is True
        assert isinstance(history.c.path_prefix.type, BytewiseString)
        assert history.c.path_prefix.type.length == MAX_PATH_LENGTH
        assert isinstance(history.c.previous_revision.type, BigInteger)
        assert [
            cast("String", history.c[n].type).length
            for n in ("verb", "level", "previous_level", "actor_kind", "provenance")
        ] == [16] * 5
        assert [c.name for c in subjects.columns] == ["revision", "ordinal", "principal_id"]
        assert [c.name for c in subjects.primary_key.columns] == ["revision", "ordinal", "principal_id"]
        assert isinstance(subjects.c.revision.type, BigInteger) and isinstance(subjects.c.ordinal.type, Integer)
        assert all(
            c.autoincrement is False for c in (*history.primary_key.columns, subjects.c.revision, subjects.c.ordinal)
        )
        assert not [c.name for c in subjects.columns if c.nullable]
        assert not subjects.foreign_keys
        indexes = {str(index.name): [c.name for c in index.columns] for index in subjects.indexes}
        assert indexes == {"ix_vfs_rights_history_subjects_principal": ["principal_id"]}
        for table in (history, subjects):
            for dialect in (postgresql.dialect(), sqlite.dialect()):
                assert table.name in str(CreateTable(table).compile(dialect=dialect))
                for index in table.indexes:
                    assert "principal_id" in str(CreateIndex(index).compile(dialect=dialect))

    def test_the_replay_tables_key_their_answers_and_index_their_expiry(self, tables: VFSTables) -> None:
        """Breaks if a head can name two answers, a page lacks its key, or a reclaim must scan for expiry."""
        heads, pages = tables.replays, tables.replay_pages
        assert [c.name for c in heads.primary_key.columns] == ["request_id"]
        assert [c.name for c in pages.primary_key.columns] == ["answer_id", "page"]
        assert set(heads.c.keys()) == {"request_id", "answer_id", "op", "fingerprint", "created_at", "expires_at"}
        assert set(pages.c.keys()) == {"answer_id", "page", "expires_at", "payload"}
        assert not [c.name for table in (heads, pages) for c in table.columns if c.nullable]
        widths = [cast("String", heads.c[name].type).length for name in ("request_id", "fingerprint", "op")]
        assert widths == [64, 64, 16]
        unique = {
            str(constraint.name): [c.name for c in constraint.columns]
            for constraint in heads.constraints
            if isinstance(constraint, UniqueConstraint)
        }
        assert unique == {"uq_vfs_replays_answer": ["answer_id"]}
        for table in (heads, pages):
            indexes = {str(index.name): [c.name for c in index.columns] for index in table.indexes}
            assert indexes == {f"ix_{table.name}_expires_at": ["expires_at"]}
            assert not table.foreign_keys
            for dialect in (postgresql.dialect(), sqlite.dialect()):
                assert table.name in str(CreateTable(table).compile(dialect=dialect))
                for index in table.indexes:
                    assert "expires_at" in str(CreateIndex(index).compile(dialect=dialect))

    def test_mounts_in_different_schemas_never_share_schema_objects(self, tables: VFSTables) -> None:
        other = build_vfs_tables(schema="tenant")
        assert other.metadata is not tables.metadata
        assert other.entry is not tables.entry

    def test_schema_applies_to_every_table(self) -> None:
        scoped = build_vfs_tables(schema="tenant")
        assert {getattr(scoped, attr).schema for attr in TABLE_ATTRS} == {"tenant"}

    def test_identity_backbone(self, tables: VFSTables) -> None:
        assert tables.entry.c.id.primary_key
        assert tables.entry.kwargs["sqlite_autoincrement"] is True
        assert tables.entry.c.entry_id.unique
        assert isinstance(tables.entry.c.entry_id.type, ULIDKey)
        assert isinstance(tables.entry.c.parent_id.type, ULIDKey)
        assert tables.entry.c.parent_id.nullable  # null for the root row

    def test_the_name_keys_carry_the_generation(self, tables: VFSTables) -> None:
        """Guards: a name key that drops the generation, or ``path`` made unique alone again, either of which
        lets a deleted row hold its name."""
        named = {"path", "name"}
        constraints = [
            [column.name for column in constraint.columns]
            for constraint in tables.entry.constraints
            if isinstance(constraint, UniqueConstraint) and named & {column.name for column in constraint.columns}
        ]
        indexes = [
            [column.name for column in index.columns]
            for index in tables.entry.indexes
            if index.unique and named & {column.name for column in index.columns}
        ]
        assert sorted(constraints) == [["parent_id", "name_generation", "name"], ["path", "name_generation"]]
        assert indexes == []
        assert not tables.entry.c.path.unique
        generation = tables.entry.c.name_generation
        assert isinstance(generation.type, BigInteger) and generation.nullable is False
        assert isinstance(generation.server_default, DefaultClause) and generation.server_default.arg == "0"

    def test_the_deleted_side_has_two_path_indexes(self, tables: VFSTables) -> None:
        """Guards: the newest deleted row at a path read by a sort, or a deleted side's index holding live rows."""
        by_name = {str(index.name): index for index in tables.entry.indexes}
        sides = {
            "ix_vfs_entries_trashed_path": ["path", "deleted_at", "name_generation"],
            "ix_vfs_entries_trashed_owner_path": ["path", "owner_id", "deleted_at", "name_generation"],
        }
        for name, columns in sides.items():
            index = by_name[name]
            assert [c.name for c in index.columns] == columns and not index.unique, name
            for dialect in ("sqlite", "postgresql"):
                assert str(index.dialect_options[dialect]["where"]) == "deleted_at IS NOT NULL", (name, dialect)

    def test_the_name_keys_compile_whole_on_an_untuned_dialect(self, tables: VFSTables) -> None:
        """Guards: a name key spelled as a partial index, which a dialect no profile tunes builds whole."""
        ddl = str(CreateTable(tables.entry).compile(dialect=mysql.dialect())).splitlines()
        keys = [line for line in ddl if "uq_vfs_entries_path_generation" in line or "parent_generation" in line]
        assert len(keys) == 2
        assert sum(line.count("WHERE") for line in keys) == 0

    def test_path_and_name_pin_bytewise_order_per_dialect(self, tables: VFSTables) -> None:
        for column in (tables.entry.c.path, tables.entry.c.name):
            kind = column.type
            assert isinstance(kind, BytewiseString)
            postgres = kind.load_dialect_impl(postgresql.dialect())
            assert isinstance(postgres, String) and postgres.collation == "C"

    def test_sqlite_and_any_other_engine_take_the_unpinned_string(self, tables: VFSTables) -> None:
        # SQLite's BINARY collation is bytewise already; any other engine gets plain String,
        # an accepted degradation pinned so it stays deliberate.
        kind = tables.entry.c.path.type
        assert isinstance(kind, BytewiseString)
        fallback = kind.load_dialect_impl(sqlite.dialect())
        assert isinstance(fallback, String) and fallback.collation is None
        assert kind.compile(dialect=sqlite.dialect()) == f"VARCHAR({MAX_PATH_LENGTH})"

    def test_a_bytewise_string_reads_text_and_bytes_as_text(self) -> None:
        kind = BytewiseString(MAX_PATH_LENGTH)
        assert kind.process_result_value("/é.txt", sqlite.dialect()) == "/é.txt"
        assert kind.process_result_value("/é.txt".encode(), sqlite.dialect()) == "/é.txt"
        assert kind.result_processor(sqlite.dialect(), None) is None
        assert kind.result_processor(postgresql.dialect(), None) is None
        processor = kind.result_processor(DefaultDialect(), None)
        assert callable(processor) and processor(b"/\xc3\xa9.txt") == "/é.txt"

    def test_bodies_live_outside_entries_and_sit_last(self, tables: VFSTables) -> None:
        assert "content" not in tables.entry.c
        assert "version_diff" not in tables.entry.c
        assert list(tables.content.c.keys())[-1] == "content"
        assert list(tables.blobs.c.keys())[-1] == "data"
        assert list(tables.versions.c.keys())[-3:] == ["content", "version_diff", "data"]
        assert list(tables.chunks.c.keys())[-1] == "content"

    def test_dependent_tables_key_on_entry_identity_never_path(self, tables: VFSTables) -> None:
        for table in (tables.content, tables.versions, tables.chunks):
            assert isinstance(table.c.entry_id.type, ULIDKey)
            assert not any("path" in column.name for column in table.c)
        for name in ("source_id", "target_id"):
            assert isinstance(tables.edges.c[name].type, ULIDKey)
        assert not any("path" in column.name for column in tables.edges.c)

    def test_edges_are_narrow_id_triples_indexed_both_directions(self, tables: VFSTables) -> None:
        expected = {"id", "source_id", "target_id", "edge_type", "weight", "distance", "provenance", "context"}
        assert expected == set(tables.edges.c.keys())
        assert tables.edges.c.provenance.nullable is False
        assert tables.edges.c.context.nullable is True
        assert cast("String", tables.edges.c.context.type).length == MAX_LINK_CONTEXT_LENGTH
        assert tables.edges.c.provenance.default is None
        by_name = {str(index.name): index for index in tables.edges.indexes}
        assert [c.name for c in by_name["ix_vfs_edges_fwd"].columns] == ["source_id", "edge_type"]
        assert [c.name for c in by_name["ix_vfs_edges_rev"].columns] == ["target_id", "edge_type"]

    def test_single_parent_index_is_filtered_and_gated_by_dialect(self, tables: VFSTables) -> None:
        # Emitted only where the engine has partial/filtered indexes; a plain
        # unique index on target_id alone would be wrong everywhere else.
        by_name = {str(index.name): index for index in tables.edges.indexes}
        fs_parent = by_name["uq_vfs_edges_fs_parent"]
        assert fs_parent.unique
        assert [c.name for c in fs_parent.columns] == ["target_id"]
        for dialect_name in ("sqlite", "postgresql"):
            assert str(fs_parent.dialect_options[dialect_name]["where"]) == "edge_type = 'fs'"

    @pytest.mark.parametrize(
        ("url", "emitted"),
        [("sqlite://", True), ("postgresql://", True), ("mssql://", False), ("mariadb://", False)],
    )
    def test_single_parent_index_emission_per_dialect(self, url: str, emitted: bool) -> None:
        tables = build_vfs_tables()
        statements: list[str] = []

        def record(sql: object, *args: object, **kwargs: object) -> None:
            statements.append(str(sql.compile(dialect=engine.dialect)))  # ty: ignore[missing-attribute]

        engine = create_mock_engine(url, record)
        tables.metadata.create_all(engine, checkfirst=False)
        index_ddl = [s for s in statements if "CREATE UNIQUE INDEX uq_vfs_edges_fs_parent" in s]
        assert bool(index_ddl) is emitted

    def test_posting_rows_are_epoch_scoped_with_varint_default(self, tables: VFSTables) -> None:
        assert [c.name for c in tables.posting_list.primary_key.columns] == ["epoch", "gram_key"]
        default = tables.posting_list.c.encoding.default
        assert isinstance(default, ColumnDefault)
        assert default.arg == ENCODING_DELTA_VARINT
        expected = {"epoch", "format_version", "options_hash", "created_at", "base_epoch", "published_at"}
        assert expected == set(tables.gram_epochs.c.keys())

    def test_lexical_tables_are_epoch_scoped_and_keyed_for_term_runs(self, tables: VFSTables) -> None:
        # One term's blocks are a contiguous run under (epoch, term, block_no);
        # terms are folded text, bytewise — an accent-unifying collation
        # would collide the key — and capped at the tokenizer's byte ceiling.
        assert [c.name for c in tables.lex_docs.primary_key.columns] == ["epoch", "chunk_id"]
        assert [c.name for c in tables.lex_postings.primary_key.columns] == ["epoch", "term", "block_no"]
        assert [c.name for c in tables.lex_df.primary_key.columns] == ["epoch", "term"]
        assert [c.name for c in tables.lex_stats.primary_key.columns] == ["epoch"]
        for table in (tables.lex_postings, tables.lex_df):
            assert isinstance(table.c.term.type, BytewiseString)
            assert table.c.term.type.length == MAX_TERM_BYTES
        assert isinstance(tables.lex_docs.c.entry_id.type, ULIDKey)
        by_name = {str(index.name): index for index in tables.lex_docs.indexes}
        assert [c.name for c in by_name["ix_vfs_lex_docs_entry"].columns] == ["epoch", "entry_id"]
        for column in (
            tables.lex_df.c.idf,
            tables.lex_df.c.max_weight,
            tables.lex_stats.c.avg_dl,
            tables.lex_stats.c.k1,
            tables.lex_stats.c.b,
        ):
            assert isinstance(column.type, Double)
        blobs = (
            tables.lex_postings.c.doc_ids,
            tables.lex_postings.c.tfs,
            tables.lex_postings.c.dls,
            tables.lex_df.c.blocks,
        )
        for column in blobs:
            assert isinstance(column.type, LargeBinary)
        for table in (tables.lex_docs, tables.lex_postings, tables.lex_df, tables.lex_stats):
            assert table.kwargs["sqlite_with_rowid"] is False
        assert "WITHOUT ROWID" in str(CreateTable(tables.lex_postings).compile(dialect=sqlite.dialect()))
        assert tables.epoch_scoped() == (
            tables.posting_list,
            tables.lex_docs,
            tables.lex_postings,
            tables.lex_df,
            tables.lex_stats,
            tables.gram_epochs,
        )

    def test_segment_postings_key_on_segment_then_entry(self, tables: VFSTables) -> None:
        # Verbatim bytewise segment text first (the term lookup), entry
        # identity second; the secondary index serves delete-by-entry.
        assert [c.name for c in tables.segments.primary_key.columns] == ["segment", "entry_id"]
        assert isinstance(tables.segments.c.segment.type, BytewiseString)
        assert tables.segments.c.segment.type.length == MAX_SEGMENT_LENGTH
        assert isinstance(tables.segments.c.entry_id.type, ULIDKey)
        by_name = {str(index.name): index for index in tables.segments.indexes}
        assert [c.name for c in by_name["ix_vfs_segments_entry"].columns] == ["entry_id"]

    def test_ext_kind_composite_index(self, tables: VFSTables) -> None:
        by_name = {str(index.name): index for index in tables.entry.indexes}
        assert [c.name for c in by_name["ix_vfs_entries_ext_kind"].columns] == ["ext", "kind"]

    def test_everyone_level_is_indexed_with_path_only(self, tables: VFSTables) -> None:
        # The everyone leg seeks (everyone_level, path); its leading column
        # serves the unscoped read, so no single-column index is built.
        by_name = {str(index.name): index for index in tables.entry.indexes}
        assert [c.name for c in by_name["ix_vfs_entries_everyone_path"].columns] == ["everyone_level", "path"]
        assert not any([c.name for c in index.columns] == ["everyone_level"] for index in tables.entry.indexes)
        assert tables.entry.c.everyone_level.nullable is False and tables.entry.c.everyone_level.default is None

    def test_the_tombstone_is_two_nullable_columns_each_leading_a_partial_index(self, tables: VFSTables) -> None:
        # NULL on every live row, and each index holds the deleted rows alone by its predicate: the view and
        # the retention pass seek deleted_at, restore and the purge a root's set and its rows beneath a path.
        deleted_at, root = tables.entry.c.deleted_at, tables.entry.c.trash_root_id
        assert deleted_at.nullable is True and root.nullable is True and isinstance(root.type, ULIDKey)
        by_name = {str(index.name): index for index in tables.entry.indexes}
        assert [c.name for c in by_name["ix_vfs_entries_deleted_at"].columns] == ["deleted_at"]
        rooted = by_name["ix_vfs_entries_trash_root_path"]
        assert [c.name for c in rooted.columns] == ["trash_root_id", "path"]
        assert str(rooted.dialect_options["sqlite"]["where"]) == "trash_root_id IS NOT NULL"
        assert str(rooted.dialect_options["postgresql"]["where"]) == "trash_root_id IS NOT NULL"
        assert "ix_vfs_entries_trash_root" not in by_name
        assert not any("origin" in name or "restore" in name for name in by_name)

    def test_the_listing_indexes_hold_one_side_of_the_tombstone_each(self, tables: VFSTables) -> None:
        # A live listing page seeks the live rows alone; the tombstone index never offers it a seek.
        by_name = {str(index.name): index for index in tables.entry.indexes}
        sides = {
            "ix_vfs_entries_live_children": (["parent_id", "name"], "deleted_at IS NULL"),
            "ix_vfs_entries_live_path": (["path"], "deleted_at IS NULL"),
            LIVE_NAME_INDEX: (["name", "path"], "deleted_at IS NULL"),
            "ix_vfs_entries_deleted_at": (["deleted_at"], "deleted_at IS NOT NULL"),
        }
        for name, (columns, predicate) in sides.items():
            index = by_name[name]
            assert [c.name for c in index.columns] == columns
            for dialect in ("sqlite", "postgresql"):
                assert str(index.dialect_options[dialect]["where"]) == predicate, (name, dialect)

    def test_the_live_name_index_holds_names_under_the_pattern_operators(self, tables: VFSTables) -> None:
        """Guards: the default operators, under which the index serves ORDER BY name on Postgres and a page of a
        listing ties onto it; and an operator class written for SQLite, which has none."""
        [index] = [index for index in tables.entry.indexes if index.name == LIVE_NAME_INDEX]
        keys = {postgresql: "(name varchar_pattern_ops, path)", sqlite: "(name, path)"}
        for engine, key in keys.items():
            made = str(CreateIndex(index).compile(dialect=engine.dialect()))
            assert made == f"CREATE INDEX {LIVE_NAME_INDEX} ON vfs_entries {key} WHERE deleted_at IS NULL"

    def test_the_stamps_and_the_marks_carry_a_revision(self, tables: VFSTables) -> None:
        # One stamp per principal ever named by an admin write, keyed by
        # the id alone; a relabel mark carries the revision it was planted under.
        stamps = tables.principal_revisions
        assert [c.name for c in stamps.primary_key.columns] == ["principal_id"]
        assert (
            isinstance(stamps.c.principal_id.type, String)
            and stamps.c.principal_id.type.length == MAX_PRINCIPAL_ID_LENGTH
        )
        assert stamps.c.revision.nullable is False and isinstance(stamps.c.revision.type, BigInteger)
        marks = tables.relabels
        assert marks.c.revision.nullable is False and isinstance(marks.c.revision.type, BigInteger)
        assert marks.c.cursor.nullable is True

    def test_encoded_kind_composite_index(self, tables: VFSTables) -> None:
        by_name = {str(index.name): index for index in tables.entry.indexes}
        assert [c.name for c in by_name["ix_vfs_entries_encoded_kind"].columns] == ["encoded", "kind"]
        assert "ix_vfs_entries_encoded" not in by_name

    def test_default_embedding_is_portable(self, tables: VFSTables) -> None:
        vector_type = tables.chunks.c.embedding.type
        assert isinstance(vector_type, VectorType)
        assert vector_type.native is False
        assert vector_type.dimension is None

    def test_native_embedding_shapes_the_chunk_column(self) -> None:
        native = build_vfs_tables(
            native_embedding=NativeEmbeddingConfig(dimension=8, model_name="m"),
        )
        vector_type = native.chunks.c.embedding.type
        assert isinstance(vector_type, VectorType)
        assert vector_type.native is True
        assert vector_type.dimension == 8
        assert vector_type.model_name == "m"
        assert vector_type.postgres_operator_class == "vector_cosine_ops"

    def test_the_native_column_is_indexed_by_hnsw_on_postgres(self) -> None:
        native = build_vfs_tables(native_embedding=NativeEmbeddingConfig(dimension=8))
        sent: list[str] = []

        def record(sql: object, *args: object, **kwargs: object) -> None:
            sent.append(str(sql.compile(dialect=engine.dialect)))  # ty: ignore[missing-attribute]

        engine = create_mock_engine("postgresql://", record)
        native.metadata.create_all(engine, checkfirst=False)
        [index] = [ddl for ddl in sent if "ix_vfs_chunks_embedding" in ddl]
        assert "USING hnsw (embedding vector_cosine_ops)" in index


# ---------------------------------------------------------------------------
# DDL and round-trip — the schema must accept real domain data
# ---------------------------------------------------------------------------


def _entries_row(entry: Entry, *, entry_id: str, parent_id: str | None) -> dict[str, object]:
    """The entries-table row for *entry*: resident fields plus the storage-stamped columns.

    ``version`` is minted storage-side (never authored on an Entry), so the
    helper stamps a fresh row's 1 the way the write path would.
    """
    resident = entry.model_dump(exclude=set(ENTRY_CONTENT_FIELDS) | set(Entry.model_computed_fields))
    # A field the entry leaves unstated is left to the column's default, as the write path stores it.
    resident = {k: v for k, v in resident.items() if not (k in ENTRY_UNSTATED_FIELDS and v is None)}
    stamped = {"entry_id": entry_id, "parent_id": parent_id, "version": 1, "everyone_level": 2}
    return {**resident, **stamped}


class TestULIDKey:
    """The one identity-conversion home: storage form and round-trip per arm."""

    def test_storage_form_is_binary_16_per_dialect_never_text(self) -> None:
        key = ULIDKey()
        forms = {
            name: key.compile(dialect=dialect)
            for name, dialect in (
                ("postgresql", postgresql.dialect()),
                ("sqlite", sqlite.dialect()),
                # A dialect served by the floor whose supports_native_uuid flag
                # lies about sort order: the allow-list must hold it to bytes.
                ("mariadb", mariadb.MariaDBDialect()),
            )
        }
        assert forms == {"postgresql": "UUID", "sqlite": "BINARY(16)", "mariadb": "BINARY(16)"}

    def test_bytes_arm_round_trips_and_sorts_like_the_string(self) -> None:
        key = ULIDKey()
        dialect = sqlite.dialect()
        ulids = sorted(str(ULID()) for _ in range(64))
        bound = [key.process_bind_param(u, dialect) for u in ulids]
        assert all(isinstance(b, bytes) and len(b) == 16 for b in bound)
        # Stored byte order equals 26-char string order — the property
        # that keeps binary identity indexes time-local.
        assert sorted(bound) == bound
        assert [key.process_result_value(b, dialect) for b in bound] == ulids
        for invalid in (ulids[0].lower(), "0" * 25 + "\xa0", "0" + "\uff10" * 25, "0" + "\u0660" * 25):
            with pytest.raises(ValueError, match="Encoded ULID"):
                key.process_bind_param(invalid, dialect)
        assert key.process_bind_param(None, dialect) is None
        assert key.process_result_value(None, dialect) is None

    @pytest.mark.parametrize("width", [0, 15, 17, 32])
    def test_the_bytes_arm_refuses_a_value_that_is_not_sixteen_bytes(self, width: int) -> None:
        """Guards: a stored id of the wrong width decoded as some other id rather than refused."""
        with pytest.raises(ValueError, match="16 bytes"):
            ULIDKey().process_result_value(b"\x01" * width, sqlite.dialect())

    def test_uuid_arm_round_trips_and_sorts_like_the_string(self) -> None:
        key = ULIDKey()
        dialect = postgresql.dialect()
        ulids = sorted(str(ULID()) for _ in range(64))
        bound = [key.process_bind_param(u, dialect) for u in ulids]
        assert all(isinstance(b, UUID) for b in bound)
        assert sorted(bound) == bound
        assert [key.process_result_value(b, dialect) for b in bound] == ulids
        assert key.process_bind_param(None, dialect) is None
        assert key.process_result_value(None, dialect) is None


class TestULIDBytes:
    """The identity column read as its 16 stored bytes, and text turned into those bytes."""

    def test_the_id_reads_as_bytes_and_as_text_alike(self) -> None:
        """Mutation guarded: a bytes arm or an ``entry_key_of`` that reorders or drops a byte."""
        metadata = MetaData()
        ids = Table("ids", metadata, Column("entry_id", ULIDKey(), nullable=False))
        engine = create_engine("sqlite://")
        metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(insert(ids), [{"entry_id": str(ULID())} for _ in range(1_000)])
            stmt = select(ids.c.entry_id, type_coerce(ids.c.entry_id, ULIDBytes()).label("entry_key"))
            rows = conn.execute(stmt).all()
        engine.dispose()
        assert len(rows) == 1_000
        assert sum(entry_key_of(row.entry_id) != row.entry_key for row in rows) == 0
        assert all(isinstance(row.entry_key, bytes) and len(row.entry_key) == 16 for row in rows)

    def test_the_uuid_arm_hands_on_its_bytes(self) -> None:
        key = ULIDBytes()
        ulid = ULID()
        assert key.process_result_value(ulid.to_uuid(), postgresql.dialect()) == ulid.bytes
        assert key.process_result_value(ulid.bytes, sqlite.dialect()) == ulid.bytes
        assert key.process_result_value(None, sqlite.dialect()) is None
        assert key.compile(dialect=postgresql.dialect()) == "UUID"
        assert key.compile(dialect=sqlite.dialect()) == "BINARY(16)"


class TestFixedNames:
    @staticmethod
    def _identifiers(tables: VFSTables) -> list[str]:
        names = [table.name for table in tables.metadata.tables.values()]
        for table in tables.metadata.tables.values():
            names += [c.name for c in table.constraints if isinstance(c.name, str)]
            names += [i.name for i in table.indexes if isinstance(i.name, str)]
        return names

    def test_every_identifier_carries_the_fixed_prefix(self, tables: VFSTables) -> None:
        names = self._identifiers(tables)
        assert tables.entry.name == "vfs_entries"
        assert all(name.startswith(("vfs_", "ix_vfs_", "uq_vfs_", "ck_vfs_")) for name in names)

    def test_every_identifier_fits_the_postgres_cap(self, tables: VFSTables) -> None:
        assert max(len(name) for name in self._identifiers(tables)) <= POSTGRES_IDENTIFIER_CAP

    def test_a_schema_moves_the_family_and_keeps_its_names(self, tables: VFSTables) -> None:
        scoped = build_vfs_tables(schema="tenant")
        assert sorted(self._identifiers(scoped)) == sorted(self._identifiers(tables))
        assert scoped.entry.fullname == "tenant.vfs_entries"

    def test_the_family_ddl_compiles_on_postgres(self, tables: VFSTables) -> None:
        dialect = postgresql.dialect()
        for table in tables.metadata.tables.values():
            CreateTable(table).compile(dialect=dialect)
            for index in table.indexes:
                CreateIndex(index).compile(dialect=dialect)


class TestDDL:
    def test_one_create_all_provisions_the_whole_family(self, tables: VFSTables, engine: Engine) -> None:
        tables.metadata.create_all(engine)
        assert set(inspect(engine).get_table_names()) == set(tables.metadata.tables)

    def test_every_instant_keeps_sub_second_precision_and_its_zone_on_every_engine(self, tables: VFSTables) -> None:
        columns = [column for table in tables.metadata.tables.values() for column in table.columns]
        instants = [column for column in columns if isinstance(column.type, DateTime)]
        assert {column.name for column in instants} >= {"created_at", "updated_at", "deleted_at", "granted_at"}
        compiled = {
            (dialect.name, column.type.compile(dialect=dialect))
            for column in instants
            for dialect in (postgresql.dialect(), sqlite.dialect())
        }
        assert compiled == {("postgresql", "TIMESTAMP WITH TIME ZONE"), ("sqlite", "DATETIME")}

    def test_id_keys_declare_identity_in_ddl(self, tables: VFSTables) -> None:
        # Postgres moved off BIGSERIAL: the id keys render IDENTITY.
        for table in (tables.entry, tables.chunks, tables.edges):
            ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
            assert "GENERATED BY DEFAULT AS IDENTITY" in ddl
        assert "BIGSERIAL" not in str(CreateTable(tables.entry).compile(dialect=postgresql.dialect()))

    def test_whole_family_ddl_compiles_on_every_dialect(self, tables: VFSTables) -> None:
        # No column type may fail DDL compile on either engine.
        for module in (postgresql, sqlite):
            dialect = module.dialect()
            for table in tables.metadata.tables.values():
                CreateTable(table).compile(dialect=dialect)
                for index in table.indexes:
                    CreateIndex(index).compile(dialect=dialect)

    def test_native_embedding_ddl_compiles_off_postgres(self, engine: Engine) -> None:
        native = build_vfs_tables(native_embedding=NativeEmbeddingConfig(dimension=8))
        native.metadata.create_all(engine)  # VectorType falls back to the packed binary column

    def test_entry_splits_into_entries_plus_content_and_reads_back(self, tables: VFSTables, engine: Engine) -> None:
        tables.metadata.create_all(engine)
        entry = Entry(path=Path("/docs/a.md"), content="hello")
        ulid = "0" * ULID_LENGTH
        with engine.begin() as conn:
            pk = conn.execute(
                insert(tables.entry), [_entries_row(entry, entry_id=ulid, parent_id=None)]
            ).inserted_primary_key
            conn.execute(
                insert(tables.content),
                [{"entry_id": ulid, "created_at": datetime.now(UTC), "content": entry.content}],
            )
            row = conn.execute(select(tables.entry)).mappings().one()
            body = conn.execute(select(tables.content.c.content).where(tables.content.c.entry_id == ulid)).scalar_one()
        assert pk is not None
        assert row["path"] == "/docs/a.md"
        assert row["entry_id"] == ulid
        assert row["version"] == 1
        assert "content" not in row
        assert body == "hello"

    def test_a_live_row_is_generation_zero_and_a_deleted_row_is_not(self, tables: VFSTables, engine: Engine) -> None:
        """Guards: a deleted row left at generation 0, which would hold its name, or a live row off it."""
        tables.metadata.create_all(engine)
        live = _entries_row(Entry(path=Path("/live.md"), content="x"), entry_id="0" * ULID_LENGTH, parent_id=None)
        deleted = _entries_row(Entry(path=Path("/gone.md"), content="y"), entry_id="1" * ULID_LENGTH, parent_id=None)
        for row in ({**live, "name_generation": 5}, {**deleted, "deleted_at": datetime.now(UTC), "name_generation": 0}):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(insert(tables.entry), [row])

    def test_meta_table_enforces_the_single_row(self, tables: VFSTables, engine: Engine) -> None:
        tables.metadata.create_all(engine)
        row = {
            "id": 1,
            "schema_format_version": SCHEMA_FORMAT_VERSION,
            "mount_identity": "0" * ULID_LENGTH,
        }
        with engine.begin() as conn:
            conn.execute(insert(tables.meta), [row])
            assert conn.execute(select(tables.meta.c.trash_days)).scalar_one() == 90
            assert conn.execute(select(tables.meta.c.history_days)).scalar_one() == 365
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(insert(tables.meta), [{**row, "id": 2}])

    def test_meta_table_rejects_negative_trash_days(self, tables: VFSTables, engine: Engine) -> None:
        tables.metadata.create_all(engine)
        row = {
            "id": 1,
            "schema_format_version": SCHEMA_FORMAT_VERSION,
            "mount_identity": "0" * ULID_LENGTH,
            "trash_days": -1,
        }
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(insert(tables.meta), [row])

    def test_meta_table_rejects_negative_history_days(self, tables: VFSTables, engine: Engine) -> None:
        tables.metadata.create_all(engine)
        row = {
            "id": 1,
            "schema_format_version": SCHEMA_FORMAT_VERSION,
            "mount_identity": "0" * ULID_LENGTH,
            "history_days": -1,
        }
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(insert(tables.meta), [row])

    def test_duplicate_names_under_one_parent_are_refused(self, tables: VFSTables, engine: Engine) -> None:
        tables.metadata.create_all(engine)
        first = Entry(path=Path("/docs/a.md"), content="x")
        shared_parent = "2" * ULID_LENGTH
        with engine.begin() as conn:
            conn.execute(
                insert(tables.entry), [_entries_row(first, entry_id="0" * ULID_LENGTH, parent_id=shared_parent)]
            )
        clone = Entry(path=Path("/docs2/a.md"), content="y")  # distinct path, same (parent_id, name)
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(
                insert(tables.entry), [_entries_row(clone, entry_id="1" * ULID_LENGTH, parent_id=shared_parent)]
            )


class TestFamilySharing:
    def test_mounts_of_one_shape_share_one_family(self) -> None:
        # The family is immutable after construction and carries no engine
        # binding, so a second mount of the same shape gets the same objects.
        assert build_vfs_tables() is build_vfs_tables()
        assert build_vfs_tables(schema="tenant") is build_vfs_tables(schema="tenant")
        assert build_vfs_tables(schema="tenant") is not build_vfs_tables()
        native = NativeEmbeddingConfig(dimension=8)
        assert build_vfs_tables(native_embedding=native) is build_vfs_tables(native_embedding=native)
        assert build_vfs_tables(native_embedding=native) is not build_vfs_tables()

    def test_the_family_cache_is_bounded(self) -> None:
        # A host placing thousands of tenants in their own schemas must not
        # hold every family forever; cold shapes rebuild.
        assert build_vfs_tables.cache_info().maxsize == TABLE_FAMILY_CACHE


def test_every_identity_column_takes_the_one_principal_id_length(tables: VFSTables) -> None:
    """A column that spells its own width, or a second declaration of the length, fails here."""
    assert MAX_PRINCIPAL_ID_LENGTH is vfs.authority.MAX_PRINCIPAL_ID_LENGTH
    columns = (
        tables.entry.c.owner_id,
        tables.versions.c.actor,
        tables.versions.c.source_identity,
        tables.version_subjects.c.principal_id,
        tables.grants.c.principal_id,
        tables.memberships.c.principal_id,
        tables.memberships.c.group_id,
        tables.rights_history.c.principal_id,
        tables.rights_history.c.group_id,
        tables.rights_history.c.actor,
        tables.rights_history.c.source_identity,
        tables.rights_history_subjects.c.principal_id,
        tables.trash_history.c.actor,
        tables.trash_history.c.source_identity,
        tables.trash_history_subjects.c.principal_id,
    )
    widths = [getattr(column.type, "length", None) for column in columns]
    assert widths == [vfs.authority.MAX_PRINCIPAL_ID_LENGTH] * len(columns)
