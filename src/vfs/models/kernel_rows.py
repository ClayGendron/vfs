"""The tables the kernel keeps its own records in, beside a mount's tables and never among them.

A record is a row the kernel keeps about calls: a session, a turn, a job,
what a session saw. It has no path and no verb reaches it. The kernel's
store makes these tables in the place its root storage names, which is
the root's own database: on SQLite the mount's file, on Postgres the
mount's schema. So every name here begins with one of
:data:`KERNEL_TABLE_PREFIXES`, which no table of a mount uses but
:data:`MOUNT_SESSION_TABLE`, a name no kernel table takes.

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
from typing import Any, Final, NamedTuple

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)

from vfs.models.rows import MAX_PATH_LENGTH, MAX_PRINCIPAL_ID_LENGTH, BytewiseString, ULIDKey
from vfs.vid import VID_LENGTH

KERNEL_FORMAT_VERSION: Final = 8
"""The shape of the kernel's tables that this build keeps; a store made by another is refused."""

KERNEL_TABLE_PREFIXES: Final = ("vfs_kernel_", "vfs_session", "vfs_job", "vfs_call", "vfs_audience")
"""How every kernel table's name begins; no table of a mount's begins so but :data:`MOUNT_SESSION_TABLE`."""

MOUNT_SESSION_TABLE: Final = "vfs_session_changes"
"""The one record of a session a mount keeps, written in a change's own transaction; never a kernel table's name."""

# Families cached by schema: a host with many tenants in their own schemas rebuilds the cold ones.
_FAMILY_CACHE: Final = 64

# A row names a whole parent or none, and a turn it was cut before only with a parent.
_LINEAGE_WHOLE: Final = (
    "(parent_id IS NULL) = (parent_owner_id IS NULL) AND (parent_id IS NULL) = (fork_number IS NULL)"
    " AND (fork_before IS NULL OR parent_id IS NOT NULL)"
)

MAX_ERROR_KIND_LENGTH: Final = 64
"""Maximum character width of ``vfs_calls.error_kind``."""

MAX_LABEL_LENGTH: Final = 255
"""Maximum character width of short identifier labels kept on a call or writer row."""

SET_DIGEST_LENGTH: Final = 64
"""The characters of a set digest: a SHA-256 in hexadecimal."""

SESSION_LIFE_LENGTH: Final = 26
"""The characters of a session's life."""

REQUEST_ID_LENGTH: Final = 64
"""The characters of a keyed call's request id: a SHA-256 in hexadecimal."""


class KernelTables(NamedTuple):
    """The kernel's schema objects, all bound to the same ``metadata``."""

    metadata: MetaData
    meta: Table
    calls: Table
    call_claims: Table
    call_subjects: Table
    call_writers: Table
    call_losses: Table
    audiences: Table
    audience_members: Table
    sessions: Table
    stamps: Table
    session_turns: Table

    def names_to_drop(self) -> tuple[str, ...]:
        """Every table's name in drop order, with child tables first and ``vfs_kernel_meta`` last."""
        return (
            self.stamps.name,
            self.session_turns.name,
            self.sessions.name,
            self.audience_members.name,
            self.audiences.name,
            self.call_losses.name,
            self.call_writers.name,
            self.call_subjects.name,
            self.call_claims.name,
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
        Column("session_owner_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=True),
        Column("session_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("turn_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("turn_number", BigInteger, nullable=True),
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
        # A call through no session adds no entry; the turn's id is what a host holds, so it is the key.
        Index(
            "ix_vfs_calls_session",
            "session_owner_id",
            "session_id",
            "turn_id",
            **_where("session_id IS NOT NULL"),
        ),
        schema=schema,
    )
    call_claims = Table(
        "vfs_call_claims",
        metadata,
        Column("call_id", ULIDKey(), primary_key=True),
        Column("claimed_at", DateTime(timezone=True), nullable=False),
        Column("server", BytewiseString(64), nullable=False),
        Column("tool", BytewiseString(255), nullable=False),
        Column("actor", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("actor_kind", String(16), nullable=False),
        Column("session_owner_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=True),
        Column("session_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("answered_at", DateTime(timezone=True), nullable=True),
        Column("exit_code", Integer, nullable=True),
        Column("error_kind", String(MAX_ERROR_KIND_LENGTH), nullable=True),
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
    audiences = Table(
        "vfs_audiences",
        metadata,
        Column("audience_key", _key_type(), Identity(), primary_key=True),
        Column("member_digest", BytewiseString(SET_DIGEST_LENGTH), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("check_at", DateTime(timezone=True), nullable=True),
        Index("ix_vfs_audiences_digest", "member_digest", "audience_key"),
        Index("ix_vfs_audiences_check_at", "check_at", **_where("check_at IS NOT NULL")),
        schema=schema,
        sqlite_autoincrement=True,
    )
    audience_members = Table(
        "vfs_audience_members",
        metadata,
        Column("audience_key", _key_type(), primary_key=True, autoincrement=False),
        Column("principal_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), primary_key=True),
        Index("ix_vfs_audience_members_principal", "principal_id", "audience_key"),
        schema=schema,
    )
    sessions = Table(
        "vfs_sessions",
        metadata,
        Column("session_key", _key_type(), Identity(), primary_key=True),
        Column("owner_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("audience_key", _key_type(), nullable=True),
        Column("id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("actor", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("last_used_at", DateTime(timezone=True), nullable=False),
        Column("removed_at", DateTime(timezone=True), nullable=True),
        Column("life", String(SESSION_LIFE_LENGTH), nullable=False),
        Column("turn_counter", BigInteger, nullable=False, server_default="0"),
        Column("parent_owner_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=True),
        Column("parent_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("fork_before", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("fork_number", BigInteger, nullable=True),
        UniqueConstraint("owner_id", "id", name="uq_vfs_sessions_owner_id"),
        CheckConstraint(_LINEAGE_WHOLE, name="ck_vfs_sessions_lineage"),
        Index("ix_vfs_sessions_owner", "owner_id", "session_key"),
        Index("ix_vfs_sessions_audience", "audience_key", "id", **_where("audience_key IS NOT NULL")),
        Index("ix_vfs_sessions_last_used_at", "last_used_at", "session_key", **_where("removed_at IS NULL")),
        Index("ix_vfs_sessions_removed_at", "removed_at", "session_key", **_where("removed_at IS NOT NULL")),
        schema=schema,
        sqlite_autoincrement=True,
    )
    # A stamp is its key and three values: SQLite keeps it in the key's own B-tree, with no second copy.
    stamps = Table(
        "vfs_session_stamps",
        metadata,
        Column("session_key", _key_type(), primary_key=True, autoincrement=False),
        Column("path", BytewiseString(MAX_PATH_LENGTH), primary_key=True),
        Column("turn_number", _key_type(), primary_key=True, autoincrement=False),
        Column("vid", String(VID_LENGTH), nullable=True),
        Column("request_key", String(REQUEST_ID_LENGTH), nullable=True),
        Column("held", String(VID_LENGTH), nullable=True),
        schema=schema,
        sqlite_with_rowid=False,
    )
    # A turn's rows keep together under their session and in the order of their numbers.
    session_turns = Table(
        "vfs_session_turns",
        metadata,
        Column("session_key", _key_type(), primary_key=True, autoincrement=False),
        Column("number", BigInteger, primary_key=True, autoincrement=False),
        Column("turn_id", BytewiseString(MAX_LABEL_LENGTH), nullable=True),
        Column("shell_state", Text, nullable=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("session_key", "turn_id", name="uq_vfs_session_turns_id"),
        Index("ix_vfs_session_turns_state", "session_key", "number", **_where("shell_state IS NOT NULL")),
        schema=schema,
    )
    return KernelTables(
        metadata=metadata,
        meta=meta,
        calls=calls,
        call_claims=call_claims,
        call_subjects=call_subjects,
        call_writers=call_writers,
        call_losses=call_losses,
        audiences=audiences,
        audience_members=audience_members,
        sessions=sessions,
        stamps=stamps,
        session_turns=session_turns,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _key_type() -> BigInteger:
    """A key the engine hands out: 64 bits, and SQLite's own row id, which only an ``INTEGER`` column is."""
    return BigInteger().with_variant(Integer, "sqlite")


def _where(predicate: str) -> dict[str, Any]:
    """The predicate of a partial index, on each engine that takes one; any other engine builds it whole."""
    clause = text(predicate)
    return {"sqlite_where": clause, "postgresql_where": clause}
