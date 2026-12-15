"""The kernel's tables: their names keep apart from a mount's, and the family is built with no engine."""

from __future__ import annotations

from typing import cast

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text

import vfs.authority
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION, KERNEL_TABLE_PREFIXES, build_kernel_tables
from vfs.models.rows import MAX_PATH_LENGTH, MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey, build_vfs_tables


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
        "vfs_call_losses",
        "vfs_call_writers",
        "vfs_call_subjects",
        "vfs_calls",
        "vfs_kernel_meta",
    )
    assert build_kernel_tables(schema="tenant_a") is tables
    assert KERNEL_FORMAT_VERSION == 3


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
