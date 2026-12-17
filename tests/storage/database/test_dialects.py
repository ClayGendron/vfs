"""Dialect policy and membership chunking.

The generic floor, retryable classification, and the budgets that keep
every statement bounded — no membership predicate, bulk insert, or glob
pattern fan may grow with batch size, on any engine.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import Column, MetaData, String, Table, event, select
from sqlalchemy.dialects import postgresql as postgresql_dialect
from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from tests.support.database_helpers import _SqliteError, _url, purge
from tests.support.floor_dialect import FLOOR_NAME, FLOOR_URL
from vfs.models import Edge, Entry
from vfs.models.rows import build_vfs_tables
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, dialects
from vfs.storage.backends.database.commits import CommitInDoubt
from vfs.storage.backends.database.dialects import (
    GENERIC,
    POSTGRESQL,
    PROFILES,
    SQLITE,
    DialectProfile,
    DurabilityColumn,
    DurabilityProbe,
    ShareLock,
    StaleSnapshot,
    arm_budget,
    is_disconnect,
    is_permanent_defect,
    is_retryable,
    is_unique_violation,
    is_value_too_large,
    lock_rows,
    membership_budget,
    op_execution_options,
    profile_for,
    rows_per_statement,
    upsert_constructor,
    write_execution_options,
)
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.database.labels import hold_postures, open_relabel, watch_postures
from vfs.storage.backends.database.session_changes import page_statement
from vfs.storage.backends.database.trash import subtree_members_statement
from vfs.storage.replace import EditOperation
from vfs.storage.session_changes import ChangeCursor

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.engine import Dialect


# ---------------------------------------------------------------------------
# Dialect policy — generic floor and retryable classification
# ---------------------------------------------------------------------------


class _PgError(Exception):
    def __init__(self, state: str) -> None:
        super().__init__("serialization")
        self.sqlstate = state


class TestDialectPolicy:
    def test_each_tuned_profile_reads_its_engines_commit_setting_and_the_floor_reads_none(self) -> None:
        synchronous = DurabilityColumn(full=frozenset({"2", "3"}), relaxed=frozenset({"0", "1"}))
        assert SQLITE.durability_probe == DurabilityProbe("PRAGMA {schema}.synchronous", (synchronous,))
        commit = DurabilityColumn(frozenset({"on", "remote_apply", "remote_write", "local"}), frozenset({"off"}))
        fsync = DurabilityColumn(full=frozenset({"on"}), relaxed=frozenset({"off"}))
        both = "SELECT current_setting('synchronous_commit'), current_setting('fsync')"
        assert POSTGRESQL.durability_probe == DurabilityProbe(both, (commit, fsync))
        assert GENERIC.durability_probe is None
        for profile in PROFILES.values():
            probe = profile.durability_probe
            assert probe is not None
            assert all(not column.full & column.relaxed for column in probe.columns)

    def test_unknown_dialect_serves_on_the_generic_floor(self) -> None:
        profile = profile_for("duckdb")
        assert profile.name == "duckdb"
        assert profile.key_byte_budget == GENERIC.key_byte_budget
        assert profile.arbitration == "catch_retry"

    def test_the_folded_residual_is_declared_on_the_tuned_profiles_and_not_on_the_floor(self) -> None:
        assert (SQLITE.folded_residual, POSTGRESQL.folded_residual, GENERIC.folded_residual) == (True, True, False)

    def test_the_tuned_profiles_are_sqlite_and_postgres_alone(self) -> None:
        assert set(PROFILES) == {"sqlite", "postgresql"}

    @pytest.mark.parametrize("name", ["mysql", "mariadb", "mssql", "oracle"])
    def test_a_dropped_engine_is_served_by_the_floor_under_its_own_name(self, name: str) -> None:
        assert profile_for(name) == replace(GENERIC, name=name)

    def test_the_floor_keeps_the_sqlstate_arm_and_reads_no_driver_number(self) -> None:
        """Guards the floor's SQLSTATE arm: ``args[0]`` classifies, and a bare class 23 is no unique violation."""
        assert is_retryable(GENERIC, Exception("40001", "deadlock victim")) is True
        assert is_unique_violation(Exception("23000", "Violation of UNIQUE KEY constraint (2627)")) is False
        assert is_unique_violation(Exception(1062, "Duplicate entry")) is False

    def test_sqlite_busy_is_retryable_but_busy_snapshot_is_not(self) -> None:
        assert is_retryable(SQLITE, _SqliteError(5)) is True
        assert is_retryable(SQLITE, _SqliteError(517)) is False

    def test_only_sqlite_declares_a_statistics_listing(self) -> None:
        """Guards: a statistics listing on a server engine, which maintains its own statistics."""
        assert SQLITE.statistics_listing is not None
        assert "PRAGMA" in SQLITE.statistics_listing and "optimize" in SQLITE.statistics_listing
        assert [p.statistics_listing for p in (POSTGRESQL, GENERIC)] == [None] * 2

    def test_only_sqlite_declares_a_rarity_hint(self) -> None:
        """Guards: a planner hint sent to an engine that has no such function, or SQLite losing the overlay seek."""
        assert SQLITE.rarity_hint == "unlikely"
        assert [p.rarity_hint for p in (POSTGRESQL, GENERIC)] == [None] * 2

    def test_the_entry_probe_is_declared_on_sqlite_only(self) -> None:
        """Guards: SQLite's chunk pages joining the entry table, a Bloom filter rebuilt on every page, or an
        engine whose planner serves the join, Postgres JIT-compiling the probe, sent the probe unmeasured."""
        assert SQLITE.probe_entry_filter is True
        assert [p.probe_entry_filter for p in (POSTGRESQL, GENERIC)] == [False] * 2

    def test_the_stored_length_is_the_function_that_reads_no_body(self) -> None:
        """Guards: Postgres sizing a stored rendering with ``length``, which detoasts it, where ``octet_length``
        reads none."""
        assert POSTGRESQL.stored_length == "octet_length"
        assert [p.stored_length for p in (SQLITE, GENERIC)] == ["length"] * 2

    def test_only_postgres_declares_that_it_makes_a_schema(self) -> None:
        """Guards: a schema statement sent to SQLite, whose schema is an attached database, or to the floor."""
        assert POSTGRESQL.creates_schema is True
        assert [p.creates_schema for p in (SQLITE, GENERIC, profile_for("oracle"))] == [False] * 3

    def test_postgres_seeks_by_lateral_and_every_other_profile_by_scalar_join(self) -> None:
        """Guards: the lateral join sent to an engine that cannot spell it, or Postgres losing the driven seek."""
        seeks = [profile.target_seek for profile in (SQLITE, POSTGRESQL, GENERIC)]
        assert seeks == ["scalar_join", "lateral", "scalar_join"]
        assert profile_for("mysql").target_seek == "scalar_join"

    def test_each_tuned_profile_declares_its_body_slice_and_the_floor_none(self) -> None:
        """Guards: an unknown dialect sent a slice spelling, or a tuned engine left to cut a body in Python."""
        assert (SQLITE.body_slice, POSTGRESQL.body_slice) == ("blob_cast", "convert_to")
        assert GENERIC.body_slice is None and profile_for("duckdb").body_slice is None

    def test_a_blob_cast_slice_rests_on_the_content_bytes_fact(self) -> None:
        """Guards: a reinterpreting cast declared where the content column is not stored as UTF-8 bytes."""
        for profile in PROFILES.values():
            assert profile.body_slice != "blob_cast" or profile.content_bytes, profile.name

    def test_serialization_sqlstates_are_retryable(self) -> None:
        assert is_retryable(POSTGRESQL, _PgError("40001")) is True
        assert is_retryable(POSTGRESQL, _PgError("40P01")) is True

    def test_unique_violation_is_never_retryable(self) -> None:
        assert is_retryable(POSTGRESQL, _PgError("23505")) is False

    def test_pyodbc_style_sqlstate_in_args_classifies(self) -> None:
        exc = Exception("40001", "deadlock victim")
        assert is_retryable(GENERIC, exc) is True

    def test_an_exception_with_no_sqlstate_is_not_retryable(self) -> None:
        assert is_retryable(GENERIC, Exception()) is False

    def test_syntax_class_sqlstates_are_permanent_defects(self) -> None:
        assert is_permanent_defect(DBAPIError("SELECT", None, Exception("42000", "bad syntax"))) is True
        assert is_permanent_defect(DBAPIError("SELECT", None, _PgError("42601"))) is True

    def test_programming_error_is_a_permanent_defect_without_a_sqlstate(self) -> None:
        assert is_permanent_defect(ProgrammingError("SELECT", None, Exception(1064, "syntax"))) is True

    def test_dynamic_sql_class_sqlstates_are_permanent_defects(self) -> None:
        # 07002 (COUNT field incorrect) is a bind-shape defect: a
        # statement no retry can clear, never an operating condition.
        assert is_permanent_defect(DBAPIError("SELECT", None, Exception("07002", "count field incorrect"))) is True

    def test_sqlite_generic_error_stays_an_operating_condition(self) -> None:
        # SQLITE_ERROR (1) covers missing-schema conditions and
        # statement defects alike — indistinguishable by code, so it
        # never classifies permanent.
        assert is_permanent_defect(DBAPIError("SELECT", None, _SqliteError(1))) is False

    def test_operational_faults_are_not_permanent_defects(self) -> None:
        assert is_permanent_defect(DBAPIError("SELECT 1", None, _SqliteError(5))) is False
        assert is_permanent_defect(DBAPIError("SELECT", None, _PgError("40001"))) is False

    def test_the_range_join_keyword_and_hints_are_the_measured_ones(self) -> None:
        # Each planner misreads the everyone-level term its own way; the profile carries the keyword it needs.
        assert SQLITE.range_join == "CROSS JOIN"
        assert POSTGRESQL.range_join == "JOIN" and POSTGRESQL.range_settings == (
            "SELECT set_config('jit', 'off', true), set_config('plan_cache_mode', 'force_custom_plan', true)",
        )
        # Nothing a partial read needs outlives its transaction on a connection a pooler hands on.
        assert POSTGRESQL.session_settings == ()
        assert GENERIC.range_source is None and GENERIC.range_join == "JOIN"
        assert all(p.range_settings == () for p in (SQLITE, GENERIC))
        assert SQLITE.range_fence == "MATERIALIZED" and POSTGRESQL.range_fence == "MATERIALIZED"
        assert GENERIC.range_fence is None

    def test_the_relabel_row_cap_is_the_measured_fifty_thousand_on_every_profile(self) -> None:
        # The chunk size one relabel transaction writes: SQLAlchemy models
        # no such cap, and 50,000 was safe on every engine measured.
        for profile in (SQLITE, POSTGRESQL, GENERIC):
            assert profile.relabel_rows == 50_000, profile.name

    def test_every_tuned_profile_declares_a_distance_function(self) -> None:
        for profile in PROFILES.values():
            assert profile.vector_distance in ("exact", "ann"), profile.name
        assert GENERIC.vector_distance == "none" and SQLITE.vector_distance == "exact"

    def test_the_tuned_engines_order_their_keys_bytewise_and_the_floor_does_not(self) -> None:
        assert [(p.name, p.bytewise_keys) for p in (SQLITE, POSTGRESQL, GENERIC)] == [
            ("sqlite", True),
            ("postgresql", True),
            ("generic", False),
        ]

    def test_postgres_alone_declares_the_oldest_server_it_serves(self) -> None:
        assert [(p.name, p.oldest_server) for p in (SQLITE, POSTGRESQL, GENERIC)] == [
            ("sqlite", None),
            ("postgresql", (15,)),
            ("generic", None),
        ]

    def test_every_lawful_path_fits_every_declared_key_budget(self) -> None:
        # The contract is byte-denominated, so the worst-case index key is
        # MAX_PATH_LENGTH bytes — the budget↔DDL gap closes by construction.
        for profile in (*PROFILES.values(), GENERIC):
            assert profile.key_byte_budget >= MAX_PATH_LENGTH

    def test_content_bytes_is_sqlite_only_until_audited(self) -> None:
        # The cast must return the column's UTF-8 bytes as a cheap
        # reinterpretation — proven only on sqlite; servers await audit.
        assert SQLITE.content_bytes is True
        for profile in (POSTGRESQL, GENERIC):
            assert profile.content_bytes is False

    def test_values_join_is_declared_only_where_proven(self) -> None:
        # SQLite rejects the column-aliased VALUES join despite declaring
        # update_returning — the bit is earned per engine, floor stays off.
        assert POSTGRESQL.values_join
        assert not SQLITE.values_join and not GENERIC.values_join

    def test_parameter_budget_is_read_from_sqlalchemy(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        host = storage._host
        assert host.parameter_budget == host.engine.dialect.insertmanyvalues_max_parameters
        assert host.parameter_budget >= 999

    def test_op_execution_options_stamp_the_declared_isolation_pin(self) -> None:
        assert op_execution_options(POSTGRESQL, writer=False) == {"isolation_level": "REPEATABLE READ"}
        assert op_execution_options(POSTGRESQL, writer=True) == {
            "vfs_writer": True,
            "isolation_level": "REPEATABLE READ",
        }
        # No pin declared: readers keep the empty-options lazy checkout.
        assert op_execution_options(SQLITE, writer=False) == {}
        assert op_execution_options(SQLITE, writer=True) == {"vfs_writer": True}
        assert op_execution_options(GENERIC, writer=False) == {}

    async def test_ops_apply_a_declared_op_isolation_pin(self, tmp_path, monkeypatch) -> None:
        # SERIALIZABLE is a level the SQLite dialect accepts, so the
        # stamped connection exercises the same wiring a Postgres pin takes.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])
        host = storage._host
        monkeypatch.setattr(host, "_profile", replace(host.profile, op_isolation="SERIALIZABLE"))
        stamped: list[dict[str, object]] = []
        original = AsyncSession.connection

        async def spy(self: AsyncSession, **kwargs: object) -> AsyncConnection:
            stamped.append(dict(cast("dict[str, object]", kwargs.get("execution_options") or {})))
            return await original(self, **kwargs)  # ty: ignore[invalid-argument-type]

        monkeypatch.setattr(AsyncSession, "connection", spy)
        read = await storage.read(path=Path("/f.txt"))
        assert read.rows[0].content == "x"
        write = await storage.write(entries=[Entry(path=Path("/g.txt"), content="y")])
        assert write.success is True
        assert {"isolation_level": "SERIALIZABLE"} in stamped  # the read op
        assert {"vfs_writer": True, "isolation_level": "SERIALIZABLE"} in stamped  # the write op
        await storage.close()

    def test_file_writes_take_read_committed_on_postgres_and_reads_keep_repeatable_read(self) -> None:
        assert write_execution_options(POSTGRESQL) == {"vfs_writer": True, "isolation_level": "READ COMMITTED"}
        assert op_execution_options(POSTGRESQL, writer=False)["isolation_level"] == "REPEATABLE READ"
        assert op_execution_options(POSTGRESQL, writer=True)["isolation_level"] == "REPEATABLE READ"
        # Where no write level is declared, a file write takes what every other writer takes.
        assert write_execution_options(SQLITE) == op_execution_options(SQLITE, writer=True)
        assert write_execution_options(GENERIC) == op_execution_options(GENERIC, writer=True)
        assert POSTGRESQL.guard_miss == "redrive"
        assert SQLITE.guard_miss == "reprobe"

    async def test_only_the_file_write_verbs_take_the_declared_write_isolation(self, tmp_path, monkeypatch) -> None:
        """Guards: a grant, a membership change or a read stamped with the file writes' level, or a file verb missed.

        Two levels the SQLite dialect accepts stand in for Postgres's pair,
        so the wiring is proven on the leg CI runs.
        """
        storage = DatabaseStorage(url=_url(tmp_path))
        assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="x")])).success is True
        host = storage._host
        pinned = replace(host.profile, op_isolation="SERIALIZABLE", write_isolation="READ UNCOMMITTED")
        monkeypatch.setattr(host, "_profile", pinned)
        stamped: list[object] = []
        original = AsyncSession.connection

        async def spy(self: AsyncSession, **kwargs: object) -> AsyncConnection:
            options = cast("dict[str, object]", kwargs.get("execution_options") or {})
            if "isolation_level" in options:
                stamped.append(options["isolation_level"])
            return await original(self, **kwargs)  # ty: ignore[invalid-argument-type]

        monkeypatch.setattr(AsyncSession, "connection", spy)
        edge = [Edge(source=Path("/f.txt"), target=Path("/g.txt"), edge_type="imports")]
        calls = {
            "write": lambda: storage.write(entries=[Entry(path=Path("/g.txt"), content="yx")]),
            "append": lambda: storage.write(entries=[Entry(path=Path("/g.txt"), content="w")], append=True),
            "edit": lambda: storage.edit(path=Path("/g.txt"), edits=[EditOperation("y", "z")]),
            "edit_batch": lambda: storage.edit(paths=[Path("/f.txt"), Path("/g.txt")], edits=[EditOperation("x", "q")]),
            "mkdir": lambda: storage.mkdir(path=Path("/d")),
            "mkedge": lambda: storage.mkedge(edges=edge),
            "rmedge": lambda: storage.rmedge(edges=edge),
            "add_member": lambda: storage.add_member(group="group:team", member="bob"),
            "remove_member": lambda: storage.remove_member(group="group:team", member="bob"),
            "grant": lambda: storage.grant(path=Path("/d"), principal="bob", level="read"),
            "read": lambda: storage.read(path=Path("/f.txt")),
        }
        levels: dict[str, tuple[object, ...]] = {}
        for verb, call in calls.items():
            stamped.clear()
            assert (await call()).success is True, verb
            levels[verb] = tuple(stamped)
        assert levels == {
            **dict.fromkeys(("write", "edit_batch", "mkdir", "mkedge", "rmedge"), ("READ UNCOMMITTED",)),
            **dict.fromkeys(("add_member", "remove_member", "grant", "read"), ("SERIALIZABLE",)),
            "append": (),
            "edit": (),
        }
        await storage.close()

    async def test_classify_failure_survives_a_raising_is_disconnect(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host

        def broken(*args: object) -> bool:
            raise RuntimeError("driver probe blew up")

        monkeypatch.setattr(host._dialect, "is_disconnect", broken)
        error = host.classify_failure(DBAPIError("SELECT 1", None, _SqliteError(5)), context="stat")
        assert error.kind == ErrorKind.unavailable
        assert error.retryable is True
        await storage.close()

    async def test_a_disconnect_classifies_backend_unavailable(self, tmp_path, monkeypatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        host = storage._host
        monkeypatch.setattr(host._dialect, "is_disconnect", lambda *args: True)
        error = host.classify_failure(DBAPIError("SELECT 1", None, _SqliteError(5)), context="stat")
        assert error.kind == ErrorKind.backend_unavailable
        assert error.retryable is True
        await storage.close()

    def test_an_invalidated_connection_is_a_disconnect_without_asking_the_dialect(self, monkeypatch) -> None:
        """Guards a test that asks the dialect first: with no connection, asyncpg misses a loss in flight."""
        dialect = sqlite_dialect.dialect()
        asked: list[object] = []
        monkeypatch.setattr(dialect, "is_disconnect", lambda *args: asked.append(args) or False)
        lost = DBAPIError("COMMIT", None, Exception("lost"), connection_invalidated=True)
        assert is_disconnect(dialect, lost) is True
        assert asked == []

    @pytest.mark.parametrize("verdict", [True, False])
    def test_the_dialects_verdict_decides_when_the_flag_is_unset(self, monkeypatch, verdict: bool) -> None:
        """Guards a flag-only test, which misses a loss the driver reports only by its own error class."""
        dialect = sqlite_dialect.dialect()
        monkeypatch.setattr(dialect, "is_disconnect", lambda *args: verdict)
        assert is_disconnect(dialect, DBAPIError("SELECT 1", None, Exception("closed"))) is verdict
        assert is_disconnect(dialect, OSError("reset")) is False

    @pytest.mark.parametrize(
        ("failure", "kind", "retryable", "message"),
        [
            pytest.param(
                DBAPIError("SELECT 1", None, Exception("gone"), connection_invalidated=True),
                ErrorKind.backend_unavailable,
                True,
                "Backend unavailable: write failed: gone",
                id="an-invalidated-connection",
            ),
            pytest.param(
                StaleSnapshot("x"),
                ErrorKind.conflict,
                True,
                "write kept losing to concurrent changes: x",
                id="a-stale-snapshot",
            ),
            pytest.param(
                CommitInDoubt("lost"),
                ErrorKind.in_doubt,
                False,
                "Outcome unknown: write failed at its commit: lost",
                id="a-commit-in-doubt",
            ),
        ],
    )
    async def test_the_classifier_answers_each_escaped_failure(
        self, tmp_path, failure: Exception, kind: ErrorKind, retryable: bool, message: str
    ) -> None:
        """Guards one classifier for every failure that leaves the retry: the runners keep no answer of their own."""
        storage = DatabaseStorage(url=_url(tmp_path))
        error = storage._host.classify_failure(failure, context="write")
        assert (error.kind, error.retryable) == (kind, retryable)
        assert error.message.endswith(message)
        await storage.close()

    async def test_a_statement_defect_classifies_internal_and_not_retryable(self, tmp_path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.first_touch()
        exc = ProgrammingError("SELECT EXISTS (SELECT 1)", None, Exception("42000", "Incorrect syntax"))
        error = storage._host.classify_failure(exc, context="rebuild")
        assert error.kind == ErrorKind.internal
        assert error.retryable is False
        await storage.close()


def _sqlite_integrity_errors() -> list[sqlite3.IntegrityError]:
    """Real SQLite failures, in order: a unique key repeated, a primary key repeated, a NOT NULL refused."""
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, k INTEGER NOT NULL UNIQUE)")
    connection.execute("INSERT INTO t VALUES (1, 1)")
    raised: list[sqlite3.IntegrityError] = []
    for row in ((2, 1), (1, 2), (3, None)):
        try:
            connection.execute("INSERT INTO t VALUES (?, ?)", row)
        except sqlite3.IntegrityError as exc:
            raised.append(exc)
    connection.close()
    return raised


def test_a_unique_violation_is_told_from_every_other_integrity_failure() -> None:
    """Guards: a dialect's unique-violation code dropped from the classifier, or a non-unique code added,
    so a rival chunk pass's collision is mistaken for a defect or a defect redrives as a collision."""
    unique, primary, not_null = _sqlite_integrity_errors()
    pairs = [
        (unique, not_null),
        (primary, not_null),
        (_PgError("23505"), _PgError("23502")),
    ]
    for violation, other in pairs:
        assert dialects.is_unique_violation(IntegrityError("INSERT", None, violation)) is True, violation
        assert dialects.is_unique_violation(IntegrityError("INSERT", None, other)) is False, other


# ---------------------------------------------------------------------------
# Row locks — the guard read's spelling per dialect
# ---------------------------------------------------------------------------


def _lock_sql(dialect: Dialect) -> str:
    table = Table("entry", MetaData(), Column("entry_id", String), Column("path", String))
    stmt = select(table.c.entry_id).where(table.c.path.in_(["/a"]))
    return " ".join(str(lock_rows(stmt).compile(dialect=dialect)).split())


class TestLockRows:
    def test_for_update_renders_where_the_compiler_has_it(self) -> None:
        assert _lock_sql(postgresql_dialect.dialect()).endswith("FOR UPDATE")

    def test_sqlite_renders_no_clause_the_writer_transaction_is_the_lock(self) -> None:
        sql = _lock_sql(sqlite_dialect.dialect())
        assert "FOR UPDATE" not in sql
        assert "WITH (" not in sql


class _Recorder:
    """A session that compiles each statement for one dialect and answers every read with a stamp of zero."""

    rowcount = 1

    def __init__(self, dialect: Dialect) -> None:
        self.dialect = dialect
        self.info: dict[str, object] = {}
        self.seen: list[str] = []

    def get_bind(self) -> _Recorder:
        return self

    async def execute(self, statement: Any) -> _Recorder:
        self.seen.append(" ".join(str(statement.compile(dialect=self.dialect)).split()))
        return self

    def scalar_one_or_none(self) -> int:
        return 0


# Each profile, the dialect that renders it, and what its hold must issue after the plain watch.
_HOLDS: list[tuple[DialectProfile, Dialect, tuple[str, ...]]] = [
    (SQLITE, sqlite_dialect.dialect(), ("WHERE vfs_principal_revisions.principal_id = ?",)),
    (POSTGRESQL, postgresql_dialect.dialect(), ("FOR SHARE",)),
    (GENERIC, postgresql_dialect.dialect(), ("FOR UPDATE",)),
]


def test_sqlite_alone_declares_that_its_attempts_run_out_of_reach() -> None:
    """Guards the declaration: on any other engine an attempt runs in its caller's task, the generic floor's too."""
    declared = {name for name, profile in PROFILES.items() if profile.attempts_out_of_reach}
    assert declared == {"sqlite"}
    assert (GENERIC.attempts_out_of_reach, profile_for("duckdb").attempts_out_of_reach) == (False, False)


def test_each_profile_declares_how_a_mint_shares_the_stamp_lock() -> None:
    """The shared form is one profile fact: a row lock by default, and what each other engine needs spelled."""
    assert SQLITE.share_lock == ShareLock()
    assert POSTGRESQL.share_lock == ShareLock(door=True)
    assert GENERIC.share_lock == profile_for("duckdb").share_lock == ShareLock(form="exclusive")


@pytest.mark.parametrize(("profile", "dialect", "hold"), _HOLDS, ids=[row[0].name for row in _HOLDS])
async def test_the_hold_renders_each_profiles_shared_form(
    profile: DialectProfile, dialect: Dialect, hold: tuple[str, ...]
) -> None:
    """The watch is a plain read on every engine; the hold is that read under the profile's shared lock.

    Guards each arm of the hold's spelling: a hold that read plainly
    would prove nothing a rival's commit could not undo before the mint's own.
    """
    recorder = _Recorder(dialect)
    session, tables = cast("AsyncSession", recorder), build_vfs_tables()
    await watch_postures(session, tables)
    await hold_postures(session, tables, profile)
    watch, *held = recorder.seen
    assert not any(word in watch for word in ("FOR SHARE", "FOR UPDATE", "LOCK ", "WITH ("))
    assert len(held) == len(hold)
    for statement, fragment in zip(held, hold, strict=True):
        assert fragment in statement, statement
    locking = ("FOR SHARE", "FOR UPDATE", "LOCK IN SHARE MODE", "WITH (")
    if profile is SQLITE:
        assert not any(word in held[-1] for word in locking), held[-1]


@pytest.mark.parametrize(("profile", "dialect", "hold"), _HOLDS, ids=[row[0].name for row in _HOLDS])
async def test_only_the_postgres_posture_write_locks_the_stamps_table_first(
    profile: DialectProfile, dialect: Dialect, hold: tuple[str, ...]
) -> None:
    """On Postgres a later mint's shared read passes a waiting posture write unless the table is locked first."""
    recorder = _Recorder(dialect)
    await open_relabel(cast("AsyncSession", recorder), build_vfs_tables(), profile, "/p", 7)
    doors = [statement for statement in recorder.seen if statement.startswith("LOCK TABLE")]
    if profile is POSTGRESQL:
        assert recorder.seen[0] == "LOCK TABLE vfs_principal_revisions IN EXCLUSIVE MODE"
        assert len(doors) == 1
    else:
        assert doors == []
    assert "UPDATE vfs_principal_revisions" in recorder.seen[len(doors)]


# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Membership chunking — bounded statements at batch scale
# ---------------------------------------------------------------------------


# The declared contract is 10k rows in one call; the default run pins the
# same paging at a size that still pages, and the slow tier pins the contract.
BATCH_SIZES = [pytest.param(2_500, id="2500"), pytest.param(10_000, id="10k", marks=pytest.mark.slow)]


def _count_inserts(storage: DatabaseStorage, table: str) -> Callable[[], int]:
    """A counter of INSERT statements issued against *table* on *storage*'s engine."""
    seen = 0

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        nonlocal seen
        if statement.lstrip().upper().startswith(f"INSERT INTO {table.upper()}"):
            seen += 1

    return lambda: seen


class TestMembershipChunking:
    """No statement grows unboundedly with batch size — the ETL contract.

    Every membership predicate (``path IN``, ``id IN``, glob's anchor
    fan) chunks by ``membership_budget`` and merges, so a batch's SQL
    stays within every engine's limits (the floor's 1,000-element IN
    list, SQLAlchemy's 32,700 bind params) regardless of N.
    """

    def test_membership_budget_honors_both_caps(self) -> None:
        # The generic floor's 1,000-element IN-list cap binds first.
        assert membership_budget(GENERIC, 32_700) == 1_000
        # A parameter-capped engine binds through the tighter budget.
        assert membership_budget(replace(GENERIC, in_list_budget=65_535), 2_099) == 2_099 - 32
        # Both tuned engines bind through SQLAlchemy's parameter budget.
        assert membership_budget(SQLITE, 32_700) == membership_budget(POSTGRESQL, 32_700) == 32_668
        # Degenerate budgets never chunk below one element.
        assert membership_budget(GENERIC, 8) == 1

    def test_arm_budget_honors_bind_depth_and_ceiling_caps(self) -> None:
        # The measured ceiling binds first on generous budgets: the
        # OR-fan win saturates by ~200 arms and 200 clears every cap.
        assert arm_budget(SQLITE, 100_000, 6) == 200
        assert arm_budget(GENERIC, 100_000, 6) == 166  # 1,000-element IN floor // 6
        # Bind-capped: a squeezed parameter budget wins over the ceiling.
        assert arm_budget(SQLITE, 48, 6) == 2
        # Depth-capped: a depth budget under the reserve still progresses.
        assert arm_budget(replace(SQLITE, expression_depth_budget=70), 100_000, 6) == 6
        # Degenerate budgets never chunk below one arm.
        assert arm_budget(GENERIC, 0, 6) == 1

    def test_rows_per_statement_divides_by_the_widest_row(self) -> None:
        narrow = {"entry_id": "e1", "path": "/a"}
        wide = narrow | {"kind": "file", "version": 1}
        assert rows_per_statement(100, [narrow, wide]) == 100 // len(wide)
        # A budget narrower than one row still makes progress row-wise.
        assert rows_per_statement(2, [wide]) == 1

    async def test_tiny_budget_batch_survives_every_verb(self, tmp_path, monkeypatch) -> None:
        # Budget 48 → membership 16: far below the batch size, so every
        # membership site must chunk-and-merge to serve correctly.
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: 48))
        storage = DatabaseStorage(url=_url(tmp_path))
        paths = [Path(f"/etl/part{i:02}/f{i:03}.txt") for i in range(60)]
        written = await storage.write(
            entries=[Entry(path=p, content=f"row {i}") for i, p in enumerate(paths)], parents=True
        )
        assert written.success is True, written.errors
        stats = await storage.stat(paths=list(written.paths))
        assert {str(o.path) for o in stats.rows} >= {str(p) for p in paths}
        edited = await storage.edit(
            edits=[EditOperation(old="row", new="line")],
            paths=[p for p in written.paths if p in paths],
        )
        assert edited.success is True, edited.errors
        reread = await storage.read(path=paths[0])
        assert reread.rows[0].content == "line 0"
        # Misses beyond the budget still classify per-target, and glob's
        # pattern fan chunks: 60 composed arms across many statements.
        misses = await storage.stat(paths=[Path(f"/ghost/g{i}.txt") for i in range(40)])
        assert len(misses.errors) == 40
        assert {e.kind for e in misses.errors} == {ErrorKind.not_found}
        scoped = await storage.glob(patterns=tuple(f"{p.parent_dir}/**/*.txt" for p in paths))
        assert len(scoped.rows) == 60
        # Batch ls spans chunk boundaries: 60 anchors at 16 per statement,
        # each parent's single child arriving whole through the merge.
        listing = await storage.ls(paths=[p.parent_dir for p in paths])
        assert listing.success is True
        assert sorted(str(o.path) for o in listing.rows) == sorted(str(p) for p in paths)
        await storage.close()

    async def test_wide_pattern_fan_survives_the_expression_depth_cap(self, tmp_path) -> None:
        # 1,100 composed pattern arms — past the point where SQLite's
        # default SQLITE_MAX_EXPR_DEPTH kills an unchunked OR fan — so
        # the arms must chunk; dead arms match nothing and the healthy
        # arm's rows still serve.
        storage = DatabaseStorage(url=_url(tmp_path))
        written = await storage.write(entries=[Entry(path=Path("/d/a.txt"), content="x")], parents=True)
        assert written.success is True
        composed = ("/d/**/*", *(f"/ghost{i:04}/**/*" for i in range(1_099)))
        result = await storage.glob(patterns=composed)
        assert result.success is True
        assert [str(o.path) for o in result.rows] == ["/d/a.txt"]
        await storage.close()

    async def test_nested_root_patterns_dedupe_across_chunks(self, tmp_path, monkeypatch) -> None:
        # Budget 48 → tiny arm chunks: /top's composed pattern lands in
        # the first chunk and every nested pattern re-matches its rows in
        # later chunks, so each row must appear exactly once post-merge.
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: 48))
        storage = DatabaseStorage(url=_url(tmp_path))
        files = [Path(f"/top/d{i:02}/f.txt") for i in range(20)]
        written = await storage.write(entries=[Entry(path=p, content="x") for p in files], parents=True)
        assert written.success is True, written.errors
        composed = ("/top/**/*", *(f"{p.parent_dir}/**/*" for p in files))
        result = await storage.glob(patterns=composed)
        expected = sorted([*(str(p.parent_dir) for p in files), *(str(p) for p in files)])
        assert [str(o.path) for o in result.rows] == expected
        await storage.close()

    async def test_tiny_budget_topology_verbs_cross_chunk_boundaries(self, tmp_path, monkeypatch) -> None:
        # Budget 48 → membership 16: the snapshot fetch, copy's entry and
        # content passes, the final re-read, and the purge all chunk, so
        # every merge must reassemble correctly across boundaries.
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda self: 48))
        storage = DatabaseStorage(url=_url(tmp_path))
        files = [Path(f"/src/f{i:02}.txt") for i in range(40)]
        written = await storage.write(
            entries=[Entry(path=p, content=f"c{i}") for i, p in enumerate(files)], parents=True
        )
        assert written.success is True, written.errors
        copied = await storage.copy(operations=[ResolvedPair(src=Path("/src"), dest=Path("/dst"))])
        assert copied.success is True, copied.errors
        for i in (0, 17, 39):
            assert (await storage.read(path=Path(f"/dst/f{i:02}.txt"))).rows[0].content == f"c{i}"
        pairs = [ResolvedPair(src=Path(f"/dst/f{i:02}.txt"), dest=Path(f"/dst/m{i:02}.txt")) for i in range(20)]
        moved = await storage.move(operations=pairs)
        assert moved.success is True, moved.errors
        assert all(o.status == "created" for o in moved.rows)
        deleted = await storage.delete(paths=files)
        assert deleted.success is True, deleted.errors
        assert len(deleted.rows) == 40
        assert (await storage.ls(path=Path("/src"))).rows == ()
        purged = await purge(storage, "/dst")
        assert purged.success is True, purged.errors
        assert (await storage.stat(path=Path("/dst"))).success is False
        assert (await storage.stat(path=Path("/.vfs/trash/dst"))).success is False
        await storage.close()

    @pytest.mark.parametrize("batch", BATCH_SIZES)
    async def test_a_large_entry_batch_round_trips(self, tmp_path, batch: int) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        inserts = _count_inserts(storage, "vfs_entries")
        entries = [
            Entry(path=Path(f"/lake/d{i // 500:02}/r{i:05}.json"), content=f'{{"row": {i}}}') for i in range(batch)
        ]
        written = await storage.write(entries=entries, parents=True)
        assert written.success is True, written.errors[:3]
        created = [o for o in written.rows if str(o.path).endswith(".json")]
        assert len(created) == batch
        assert all(o.status == "created" for o in created)
        assert inserts() >= 2  # the batch paged the bulk insert; one page would prove nothing
        stats = await storage.stat(paths=[o.path for o in created])
        assert stats.success is True, stats.errors[:3]
        assert len(stats.rows) == batch
        await storage.close()

    @pytest.mark.parametrize("batch", BATCH_SIZES)
    async def test_a_large_edge_batch_round_trips(self, tmp_path, batch: int) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        inserts = _count_inserts(storage, "vfs_edges")
        entries = [Entry(path=Path("/hub.py"), content="hub")] + [
            Entry(path=Path(f"/spokes/s{i:05}.py"), content=f"s{i}") for i in range(batch)
        ]
        assert (await storage.write(entries=entries, parents=True)).success is True
        edges = [
            Edge(source=Path("/hub.py"), target=Path(f"/spokes/s{i:05}.py"), edge_type="imports") for i in range(batch)
        ]
        created = await storage.mkedge(edges=edges)
        assert created.success is True, created.errors[:3]
        assert len(created.rows) == batch
        assert inserts() >= 2  # the batch paged the bulk insert
        assert all(o.status == "created" for o in created.rows)
        touched = await storage.mkedge(edges=edges)
        assert touched.success is True, touched.errors[:3]
        assert all(o.status == "updated" for o in touched.rows)
        removed = await storage.rmedge(edges=edges)
        assert removed.success is True, removed.errors[:3]
        assert all(o.status == "deleted" for o in removed.rows)
        await storage.close()


def test_a_claim_waits_one_second_on_postgres() -> None:
    """Breaks if the claim's bound leaves Postgres, or reaches SQLite, whose wait is the writer lock's."""
    assert POSTGRESQL.claim_lock_wait_ms == 1_000
    assert SQLITE.claim_lock_wait_ms is None
    assert GENERIC.claim_lock_wait_ms is None


async def test_a_point_is_one_advisory_statement_on_the_engine_that_has_one(tmp_path) -> None:
    """Guards the two shared spellings of a life's point: the try answers what the engine says, the wait sends one."""

    class _Asked:
        def __init__(self, answer: bool) -> None:
            self.answer = answer

        def scalar_one(self) -> bool:
            return self.answer

    class _Connection:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def execute(self, statement: Any) -> _Asked:
            self.sent.append(str(statement.compile(dialect=postgresql_dialect.dialect())))
            return _Asked(len(self.sent) > 1)

    storage = DatabaseStorage(url=_url(tmp_path))
    host, connection = storage._host, _Connection()
    try:
        host._profile = POSTGRESQL
        answers = [await host.try_shared_point(cast("AsyncConnection", connection), 7) for _ in range(2)]
        await host.shared_point(cast("AsyncConnection", connection), 7)
    finally:
        host._profile = SQLITE
        await storage.close()
    assert answers == [False, True]
    assert [sql.split("(")[0] for sql in connection.sent] == [
        "SELECT pg_try_advisory_xact_lock_shared",
        "SELECT pg_try_advisory_xact_lock_shared",
        "SELECT pg_advisory_xact_lock_shared",
    ]


def test_a_restored_directorys_members_are_read_as_each_profile_seeks() -> None:
    """Guards the three spellings of the members' read: a join of ranges, a lateral of ranges, a join of patterns."""
    entry = build_vfs_tables().entry
    dirs = cast("Any", [{"trash_root_id": "r", "path": "/big/d1"}])
    joined = " ".join(str(subtree_members_statement(entry, SQLITE, dirs)).split())
    lateral = " ".join(str(subtree_members_statement(entry, POSTGRESQL, dirs)).split())
    floor = " ".join(str(subtree_members_statement(entry, GENERIC, dirs)).split())
    ranged = "vfs_entries.path > restored.low AND vfs_entries.path < restored.high"
    assert ranged in joined and "LATERAL" not in joined and " LIKE " not in joined
    assert ranged in lateral and "LATERAL" in lateral and "OFFSET" in lateral
    assert "vfs_entries.path LIKE restored.pattern" in floor and "restored.low" not in floor


async def test_the_generic_floor_spells_the_keyset_out_and_takes_no_point() -> None:
    """The floor declares no row value and no point, so a page's keyset is two arms and a point is no statement."""
    after = ChangeCursor(turn_number=3, id=9)
    table = build_vfs_tables().session_changes
    spelled = " ".join(str(page_statement(table, GENERIC, life="a", from_turn=0, after=after, limit=5)).split())
    valued = " ".join(str(page_statement(table, SQLITE, life="a", from_turn=0, after=after, limit=5)).split())
    assert "(vfs_session_changes.turn_number, vfs_session_changes.id) <" in valued
    assert "(vfs_session_changes.turn_number, vfs_session_changes.id) <" not in spelled
    assert "vfs_session_changes.turn_number < :turn_number" in spelled and " OR " in spelled

    storage = DatabaseStorage(url=FLOOR_URL)
    host = storage._host
    sent: list[str] = []
    event.listen(host.engine.sync_engine, "before_cursor_execute", lambda *args: sent.append(args[2]))
    try:
        async with host.engine.connect() as connection:
            assert await host.try_shared_point(connection, 7) is True
            await host.shared_point(connection, 7)
            await host.serialization_point(connection, 7)
        assert host.profile.name == FLOOR_NAME and sent == []
    finally:
        await storage.close()


class TestUpsertConstructor:
    """The one home of the dialect's ``ON CONFLICT`` insert, which the write path and the kernel's store share."""

    def test_upsert_constructor_is_dialect_bound(self) -> None:
        assert upsert_constructor(SQLITE) is sqlite_insert
        assert upsert_constructor(POSTGRESQL) is pg_insert


class TestValueTooLarge:
    """The engines' own single-value caps, recognised by code and type, never text."""

    def test_sqlite_reports_a_value_past_its_length_limit_as_a_data_error(self) -> None:
        assert is_value_too_large(sqlite3.DataError("string or blob too big")) is True
        assert is_value_too_large(_SqliteError(5)) is False

    def test_the_sqlstate_program_limit_class_counts(self) -> None:
        assert is_value_too_large(_PgError("54000")) is True
        assert is_value_too_large(_PgError("54001")) is True
        assert is_value_too_large(_PgError("23505")) is False

    def test_a_wrapped_driver_error_is_unwrapped_first(self) -> None:
        wrapped = DBAPIError("INSERT", None, sqlite3.DataError("too big"))
        assert is_value_too_large(wrapped) is True
        assert is_value_too_large(RuntimeError("nope")) is False
