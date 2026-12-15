"""The kernel's tables: their names keep apart from a mount's, and the family is built with no engine."""

from __future__ import annotations

from typing import cast

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

import vfs.authority
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION, KERNEL_TABLE_PREFIXES, build_kernel_tables
from vfs.models.rows import MAX_PATH_LENGTH, MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey, build_vfs_tables
from vfs.vid import VID_LENGTH


def test_every_kernel_table_begins_with_a_kernel_prefix() -> None:
    """Guards a kernel table named as a mount's could be, which the remedy of a store of another format would drop."""
    names = [table.name for table in build_kernel_tables().metadata.sorted_tables]
    assert names
    assert [name for name in names if not name.startswith(KERNEL_TABLE_PREFIXES)] == []


def test_no_mount_table_begins_with_a_kernel_prefix() -> None:
    """Guards a mount table whose name a kernel table could take, in the one file or schema they share."""
    names = [table.name for table in build_vfs_tables().metadata.sorted_tables]
    assert [name for name in names if name.startswith(KERNEL_TABLE_PREFIXES)] == []


def test_the_family_takes_its_schema_and_names_its_tables_to_drop() -> None:
    """Guards a family that ignores its schema, or names its tables in an order a drop would refuse."""
    tables = build_kernel_tables(schema="tenant_a")
    assert (
        tables.meta.schema,
        tables.calls.schema,
        tables.call_subjects.schema,
        tables.call_writers.schema,
        tables.call_losses.schema,
    ) == ("tenant_a",) * 5
    assert tables.names_to_drop() == (
        "vfs_session_stamps",
        "vfs_sessions",
        "vfs_audience_members",
        "vfs_audiences",
        "vfs_call_losses",
        "vfs_call_writers",
        "vfs_call_subjects",
        "vfs_calls",
        "vfs_kernel_meta",
    )
    assert build_kernel_tables(schema="tenant_a") is tables
    assert KERNEL_FORMAT_VERSION == 5


def test_the_call_tables_keep_all_columns_types_and_five_indexes() -> None:
    """Guards column order, types, nullability, principal widths, and the indexes of the four call-log tables."""
    tables = build_kernel_tables()
    calls, subjects = tables.calls, tables.call_subjects
    writers, losses = tables.call_writers, tables.call_losses

    assert [c.name for c in calls.columns] == [
        "call_id",
        "parent_call_id",
        "started_at",
        "elapsed_ns",
        "verb",
        "status",
        "error_kind",
        "exit_code",
        "rows",
        "rows_changed",
        "actor",
        "actor_kind",
        "provenance",
        "owner_key",
        "source_identity",
        "mount",
        "mounts",
        "path",
        "target",
        "path_count",
        "paths",
        "session_id",
        "turn_id",
        "job_id",
        "request_key",
        "client",
        "arguments",
        "line",
        "stdout",
        "stderr",
        "error_message",
        "stdout_chars",
        "stderr_chars",
        "clipped",
        "version",
        "vid",
    ]
    assert len(calls.columns) == 36
    assert [c.name for c in calls.primary_key.columns] == ["call_id"]
    assert {c.name for c in calls.columns if not c.nullable} == {
        "call_id",
        "started_at",
        "verb",
        "status",
        "actor",
        "actor_kind",
        "provenance",
        "mounts",
        "path_count",
        "clipped",
    }
    assert isinstance(calls.c.call_id.type, ULIDKey)
    assert isinstance(calls.c.parent_call_id.type, ULIDKey)
    assert isinstance(calls.c.started_at.type, DateTime) and calls.c.started_at.type.timezone is True
    assert isinstance(calls.c.elapsed_ns.type, BigInteger)
    assert isinstance(calls.c.clipped.type, Boolean)
    assert isinstance(calls.c.paths.type, Text)
    assert isinstance(calls.c.actor.type, BytewiseString) and calls.c.actor.type.length == MAX_PRINCIPAL_ID_LENGTH
    assert cast("String", calls.c.source_identity.type).length == vfs.authority.MAX_PRINCIPAL_ID_LENGTH
    for path_col in ("mount", "path", "target"):
        col_type = calls.c[path_col].type
        assert isinstance(col_type, BytewiseString) and col_type.length == MAX_PATH_LENGTH
    assert {str(i.name): [c.name for c in i.columns] for i in calls.indexes} == {
        "ix_vfs_calls_started_at": ["started_at"],
        "ix_vfs_calls_actor": ["actor", "started_at"],
    }

    assert [c.name for c in subjects.columns] == ["call_id", "principal_id", "started_at"]
    assert [c.name for c in subjects.primary_key.columns] == ["call_id", "principal_id"]
    assert not [c.name for c in subjects.columns if c.nullable]
    assert isinstance(subjects.c.call_id.type, ULIDKey)
    assert isinstance(subjects.c.principal_id.type, BytewiseString)
    assert subjects.c.principal_id.type.length == MAX_PRINCIPAL_ID_LENGTH
    assert isinstance(subjects.c.started_at.type, DateTime) and subjects.c.started_at.type.timezone is True
    assert {str(i.name): [c.name for c in i.columns] for i in subjects.indexes} == {
        "ix_vfs_call_subjects_principal": ["principal_id", "started_at"],
    }
    assert isinstance(calls.c.rows.type, Integer)

    assert [c.name for c in writers.columns] == [
        "writer",
        "host",
        "pid",
        "started_at",
        "written_at",
        "complete_through",
        "ended_at",
        "rows_put",
        "rows_written",
        "rows_dropped",
    ]
    assert [c.name for c in writers.primary_key.columns] == ["writer"]
    assert {c.name for c in writers.columns if c.nullable} == {"host", "pid", "ended_at"}
    assert isinstance(writers.c.writer.type, ULIDKey)
    assert isinstance(writers.c.host.type, String) and writers.c.host.type.length == 255
    assert isinstance(writers.c.pid.type, Integer)
    for ts_col in ("started_at", "written_at", "complete_through", "ended_at"):
        col_type = writers.c[ts_col].type
        assert isinstance(col_type, DateTime) and col_type.timezone is True
    for count_col in ("rows_put", "rows_written", "rows_dropped"):
        assert isinstance(writers.c[count_col].type, BigInteger)
    assert not writers.indexes
    assert not writers.foreign_keys

    assert [c.name for c in losses.columns] == [
        "writer",
        "episode",
        "reason",
        "rows",
        "first_started_at",
        "last_started_at",
        "recorded_at",
    ]
    assert [c.name for c in losses.primary_key.columns] == ["writer", "episode"]
    assert not [c.name for c in losses.columns if c.nullable]
    assert isinstance(losses.c.writer.type, ULIDKey)
    assert isinstance(losses.c.episode.type, Integer)
    assert isinstance(losses.c.reason.type, String) and losses.c.reason.type.length == 16
    assert isinstance(losses.c.rows.type, Integer)
    for ts_col in ("first_started_at", "last_started_at", "recorded_at"):
        col_type = losses.c[ts_col].type
        assert isinstance(col_type, DateTime) and col_type.timezone is True
    assert not losses.indexes
    assert not losses.foreign_keys


def test_the_family_holds_the_audience_and_session_tables_and_their_indexes() -> None:
    """Guards the columns, the keys, the one unique constraint and the seven indexes of a stored session."""
    tables = build_kernel_tables()
    audiences, members, sessions = tables.audiences, tables.audience_members, tables.sessions

    assert [(c.name, c.nullable) for c in audiences.columns] == [
        ("audience_key", False),
        ("member_digest", False),
        ("created_at", False),
        ("check_at", True),
    ]
    assert [(c.name, c.nullable) for c in members.columns] == [("audience_key", False), ("principal_id", False)]
    assert [(c.name, c.nullable) for c in sessions.columns] == [
        ("session_key", False),
        ("owner_id", False),
        ("audience_key", True),
        ("id", True),
        ("actor", False),
        ("created_at", False),
        ("last_used_at", False),
        ("removed_at", True),
        ("life", False),
    ]
    assert [c.name for c in audiences.primary_key] == ["audience_key"]
    assert [c.name for c in members.primary_key] == ["audience_key", "principal_id"]
    assert [c.name for c in sessions.primary_key] == ["session_key"]
    assert isinstance(sessions.c.session_key.type, BigInteger)
    assert cast("String", audiences.c.member_digest.type).length == 64
    assert cast("String", sessions.c.life.type).length == 26
    assert cast("String", sessions.c.owner_id.type).length == MAX_PRINCIPAL_ID_LENGTH
    assert cast("String", members.c.principal_id.type).length == MAX_PRINCIPAL_ID_LENGTH

    unique = [c for c in sessions.constraints if isinstance(c, UniqueConstraint)]
    assert [constraint.name for constraint in unique] == ["uq_vfs_sessions_owner_id"]
    assert [[column.name for column in constraint.columns] for constraint in unique] == [["owner_id", "id"]]
    indexes = {
        index.name: [column.name for column in index.columns]
        for table in (audiences, members, sessions)
        for index in table.indexes
    }
    assert indexes == {
        "ix_vfs_audiences_digest": ["member_digest", "audience_key"],
        "ix_vfs_audiences_check_at": ["check_at"],
        "ix_vfs_audience_members_principal": ["principal_id", "audience_key"],
        "ix_vfs_sessions_owner": ["owner_id", "session_key"],
        "ix_vfs_sessions_audience": ["audience_key", "id"],
        "ix_vfs_sessions_last_used_at": ["last_used_at", "session_key"],
        "ix_vfs_sessions_removed_at": ["removed_at", "session_key"],
    }
    assert "life" not in {name for columns in indexes.values() for name in columns}


def test_the_family_holds_the_stamps_table_keyed_by_session_path_and_turn() -> None:
    """Guards the six columns of a stamp, its key of three with no other index, and its rowid-less form on SQLite."""
    stamps = build_kernel_tables().stamps

    assert stamps.name == "vfs_session_stamps"
    assert [(c.name, c.nullable) for c in stamps.columns] == [
        ("session_key", False),
        ("path", False),
        ("turn_number", False),
        ("vid", True),
        ("request_key", True),
        ("held", True),
    ]
    assert [c.name for c in stamps.primary_key] == ["session_key", "path", "turn_number"]
    assert not stamps.indexes
    assert not stamps.foreign_keys
    assert not [c for c in stamps.constraints if isinstance(c, UniqueConstraint)]
    assert isinstance(stamps.c.session_key.type, BigInteger)
    assert isinstance(stamps.c.turn_number.type, BigInteger)
    assert isinstance(stamps.c.path.type, BytewiseString) and stamps.c.path.type.length == MAX_PATH_LENGTH
    assert cast("String", stamps.c.vid.type).length == VID_LENGTH
    assert cast("String", stamps.c.held.type).length == VID_LENGTH
    assert cast("String", stamps.c.request_key.type).length == 64
    on_sqlite = str(CreateTable(stamps).compile(dialect=sqlite.dialect()))
    on_postgres = str(CreateTable(stamps).compile(dialect=postgresql.dialect()))
    assert "WITHOUT ROWID" in on_sqlite
    assert "session_key INTEGER NOT NULL" in on_sqlite and "turn_number INTEGER NOT NULL" in on_sqlite
    assert "session_key BIGINT NOT NULL" in on_postgres and 'path VARCHAR(1024) COLLATE "C" NOT NULL' in on_postgres
    assert "SERIAL" not in on_postgres and "IDENTITY" not in on_postgres and "AUTOINCREMENT" not in on_sqlite
