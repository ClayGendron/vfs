"""The tables the kernel keeps its own records in, beside a mount's tables and never among them.

A record is a row the kernel keeps about calls: a session, a turn, a job,
what a session saw. It has no path and no verb reaches it. The kernel's
store makes these tables in the place its root storage names, which is
the root's own database: on SQLite the mount's file, on Postgres the
mount's schema. So every name here begins with one of
:data:`KERNEL_TABLE_PREFIXES`, which no table of a mount uses.

:func:`build_kernel_tables` builds the family on one ``MetaData``, as
``build_vfs_tables`` does for a mount, so one ``create_all`` makes them
all. A landing that adds or changes a table here adds one to
:data:`KERNEL_FORMAT_VERSION`: the store writes it when it makes the
tables and refuses a store of any other format.

    tables = build_kernel_tables(schema="tenant_a")
    tables.metadata.create_all(connection)
"""

from __future__ import annotations

import functools
from typing import Final, NamedTuple

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

from vfs.models.rows import MAX_PATH_LENGTH, MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey

KERNEL_FORMAT_VERSION: Final = 3
"""The shape of the kernel's tables that this build keeps; a store made by another is refused."""

KERNEL_TABLE_PREFIXES: Final = ("vfs_kernel_", "vfs_session", "vfs_job", "vfs_call")
"""How every kernel table's name begins; no table of a mount's begins so."""

# Families cached by schema: a host with many tenants in their own schemas rebuilds the cold ones.
_FAMILY_CACHE: Final = 64

MAX_ERROR_KIND_LENGTH: Final = 64
"""Maximum character width of ``vfs_calls.error_kind``."""

MAX_LABEL_LENGTH: Final = 255
"""Maximum character width of short identifier labels kept on a call or writer row."""


class KernelTables(NamedTuple):
    """The kernel's schema objects, all bound to the same ``metadata``."""

    metadata: MetaData
    meta: Table
    calls: Table
    call_subjects: Table
    call_writers: Table
    call_losses: Table

    def names_to_drop(self) -> tuple[str, ...]:
        """Every table's name in drop order, with child tables first and ``vfs_kernel_meta`` last."""
        return (
            self.call_losses.name,
            self.call_writers.name,
            self.call_subjects.name,
            self.calls.name,
            self.meta.name,
        )


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=_FAMILY_CACHE)
def build_kernel_tables(schema: str | None = None) -> KernelTables:
    """Build the kernel's table family in memory, in *schema*; no DDL is issued.

    The family is immutable after construction and carries no engine
    binding, so every store in one schema shares it.
    """
    metadata = MetaData()
    meta = Table(
        "vfs_kernel_meta",
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=False),
        Column("format_version", Integer, nullable=False),
        Column("created_at", DateTime(timezone=True)),
        CheckConstraint("id = 1", name="ck_vfs_kernel_meta_single_row"),
        schema=schema,
    )
    calls = Table(
        "vfs_calls",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("parent_call_id", ULIDKey(), nullable=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("elapsed_ns", BigInteger, nullable=True),
        Column("verb", String(32), nullable=False),
        Column("status", String(16), nullable=False),
        Column("error_kind", String(MAX_ERROR_KIND_LENGTH), nullable=True),
        Column("exit_code", Integer, nullable=True),
        Column("rows", Integer, nullable=True),
        Column("rows_changed", Integer, nullable=True),
        Column("actor", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("actor_kind", String(16), nullable=False),
        Column("provenance", String(16), nullable=False),
        Column("owner_key", BytewiseString(64), nullable=True),
        Column("source_identity", String(MAX_PRINCIPAL_ID_LENGTH), nullable=True),
        Column("mount", BytewiseString(MAX_PATH_LENGTH), nullable=True),
        Column("mounts", Integer, nullable=False),
        Column("path", BytewiseString(MAX_PATH_LENGTH), nullable=True),
        Column("target", BytewiseString(MAX_PATH_LENGTH), nullable=True),
        Column("path_count", Integer, nullable=False),
        Column("paths", Text, nullable=True),
        Column("session_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("turn_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("job_id", BytewiseString(32), nullable=True),
        Column("request_key", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("client", String(MAX_LABEL_LENGTH), nullable=True),
        Column("arguments", Text, nullable=True),
        Column("line", Text, nullable=True),
        Column("stdout", Text, nullable=True),
        Column("stderr", Text, nullable=True),
        Column("error_message", Text, nullable=True),
        Column("stdout_chars", Integer, nullable=True),
        Column("stderr_chars", Integer, nullable=True),
        Column("clipped", Boolean, nullable=False),
        Column("version", Integer, nullable=True),
        Column("vid", BytewiseString(20), nullable=True),
        Index("ix_vfs_calls_started_at", "started_at"),
        Index("ix_vfs_calls_actor", "actor", "started_at"),
        schema=schema,
    )
    call_subjects = Table(
        "vfs_call_subjects",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("principal_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), primary_key=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Index("ix_vfs_call_subjects_principal", "principal_id", "started_at"),
        schema=schema,
    )
    call_writers = Table(
        "vfs_call_writers",
        metadata,
        Column("writer", ULIDKey(), primary_key=True),
        Column("host", String(MAX_LABEL_LENGTH), nullable=True),
        Column("pid", Integer, nullable=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("written_at", DateTime(timezone=True), nullable=False),
        Column("complete_through", DateTime(timezone=True), nullable=False),
        Column("ended_at", DateTime(timezone=True), nullable=True),
        Column("rows_put", BigInteger, nullable=False),
        Column("rows_written", BigInteger, nullable=False),
        Column("rows_dropped", BigInteger, nullable=False),
        schema=schema,
    )
    call_losses = Table(
        "vfs_call_losses",
        metadata,
        Column("writer", ULIDKey(), primary_key=True),
        Column("episode", Integer, primary_key=True, autoincrement=False),
        Column("reason", String(16), nullable=False),
        Column("rows", Integer, nullable=False),
        Column("first_started_at", DateTime(timezone=True), nullable=False),
        Column("last_started_at", DateTime(timezone=True), nullable=False),
        Column("recorded_at", DateTime(timezone=True), nullable=False),
        schema=schema,
    )
    return KernelTables(
        metadata=metadata,
        meta=meta,
        calls=calls,
        call_subjects=call_subjects,
        call_writers=call_writers,
        call_losses=call_losses,
    )
