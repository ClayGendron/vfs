"""Bulk inserts — one owner, the dialect's mode, the parameter guard.

Every insert of many rows that learns nothing back goes through
``bulk_insert``: the rows that land are the same under each mode, driver
calls page as Core would page one statement, and a raw driver error comes
back in the classes callers catch.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from math import ceil
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table, event, insert, select
from sqlalchemy.dialects import postgresql as postgresql_dialect
from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
from sqlalchemy.dialects.postgresql.psycopg import PGDialectAsync_psycopg
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from tests.support.database_helpers import _url, begin_as_writer
from tests.support.statements import is_statistics_statement
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.models.rows import build_vfs_tables
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage, bulk
from vfs.storage.backends.database.bulk import bulk_insert, bulk_insert_mode, bulk_insert_tuples
from vfs.storage.backends.database.dialects import (
    GENERIC,
    POSTGRESQL,
    SQLITE,
    BulkInsertMode,
    DialectProfile,
    is_retryable,
    rows_per_statement,
)

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable, Sequence

    from sqlalchemy.engine import Dialect


# ---------------------------------------------------------------------------
# Bulk inserts — one owner, the dialect's mode, the parameter guard
# ---------------------------------------------------------------------------


_ULID_A = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
_ULID_B = "01ARZ3NDEKTSV4RRFFQ69G5FAW"
_BLOCK_KEYS = ("epoch", "term", "block_no", "doc_count", "doc_ids", "tfs", "dls")


def _block_rows(count: int) -> list[dict[str, object]]:
    return [
        {
            "epoch": 1,
            "term": f"t{i:06d}",
            "block_no": 0,
            "doc_count": 1,
            "doc_ids": b"\x01\x02",
            "tfs": b"\x01",
            "dls": b"\x03",
        }
        for i in range(count)
    ]


def _entry_row(entry_id: str, path: str) -> dict[str, object]:
    stamp = datetime(2026, 8, 26, 12, 0, 0, 123456, tzinfo=UTC)
    return {
        "entry_id": entry_id,
        "parent_id": None,
        "path": path,
        "name": path[1:],
        "kind": "file",
        "version": 1,
        "content_hash": "h",
        "mime_type": "text/plain",
        "chunked": True,
        "everyone_level": 2,
        "created_at": stamp,
        "updated_at": stamp,
        "deleted_at": None,
    }


class TestBulkInsert:
    """Every bulk insert that learns nothing back goes through one owner.

    ``"core"`` is SQLAlchemy's executemany; ``"driver"`` is the driver's
    own executemany on the session's connection, rendered once per
    dialect with Core's bind processors applied per row — so the rows
    that land are the same either way, and the parameter guard pages
    driver calls exactly as Core would have paged one statement.
    """

    @staticmethod
    def _pin_mode(monkeypatch: pytest.MonkeyPatch, mode: BulkInsertMode) -> None:
        pinned = replace(SQLITE, bulk_insert=mode)
        monkeypatch.setattr(bulk, "profile_for", lambda _name: pinned)

    @staticmethod
    def _as_asyncpg(monkeypatch: pytest.MonkeyPatch, storage: DatabaseStorage) -> None:
        # The copy branch is asyncpg's: a stub raw connection stands in for it on SQLite.
        monkeypatch.setattr(storage._host.engine.dialect, "driver", "asyncpg")

    @staticmethod
    def _spy_driver(monkeypatch: pytest.MonkeyPatch) -> list[int]:
        calls: list[int] = []
        original = AsyncConnection.exec_driver_sql

        async def spy(
            self: AsyncConnection,
            statement: str,
            parameters: Sequence[Sequence[Any]] | None = None,
            execution_options: dict[str, object] | None = None,
        ) -> Any:
            if not is_statistics_statement(statement):  # the warming write's pass may land in the window
                calls.append(len(parameters or ()))
            return await original(self, statement, parameters, execution_options)

        monkeypatch.setattr(AsyncConnection, "exec_driver_sql", spy)
        return calls

    @staticmethod
    def _spy_statements(monkeypatch: pytest.MonkeyPatch) -> list[str]:
        statements: list[str] = []
        original = AsyncConnection.exec_driver_sql

        async def spy(
            self: AsyncConnection,
            statement: str,
            parameters: Sequence[Any] | None = None,
            execution_options: dict[str, object] | None = None,
        ) -> Any:
            if not is_statistics_statement(statement):
                statements.append(statement)
            return await original(self, statement, parameters, execution_options)

        monkeypatch.setattr(AsyncConnection, "exec_driver_sql", spy)
        return statements

    async def _landed(self, storage: DatabaseStorage, table: str) -> list[tuple[object, ...]]:
        tables = storage._host.tables
        target = tables.lex_postings if table == "lex_postings" else tables.entry
        async with storage._host.session_factory() as session:
            rows = (await session.execute(select(target).order_by(*target.primary_key.columns))).all()
        return [tuple(row) for row in rows]

    @pytest.mark.parametrize("mode", ["core", "driver"])
    async def test_rows_land_identically_under_either_mode(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, mode: BulkInsertMode
    ) -> None:
        # A ULID TypeDecorator, a Boolean, DateTimes and omitted scalar
        # defaults: the driver path must send what Core's processors send.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        tables = storage._host.tables
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await session.execute(insert(tables.entry), [_entry_row(_ULID_A, "/a")])
        self._pin_mode(monkeypatch, mode)
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await bulk_insert(session, tables.entry, [_entry_row(_ULID_B, "/b")])
        core_row, bulk_row = [row for row in await self._landed(storage, "entry") if row[4] in ("/a", "/b")]
        columns = [c.key for c in tables.entry.columns]
        differing = {k for k, x, y in zip(columns, core_row, bulk_row, strict=True) if x != y}
        assert differing == {"id", "entry_id", "path", "name"}
        await storage.close()

    async def test_core_mode_never_touches_the_driver(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "core")
        calls = self._spy_driver(monkeypatch)
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(5))
        assert calls == []
        assert len(await self._landed(storage, "lex_postings")) == 5
        await storage.close()

    async def test_driver_mode_pages_by_the_parameter_budget(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Declared-value referee: no monkeypatched budget — sqlite's own
        # 32,700 over seven columns is 4,671 rows, so 5,000 rows are two calls.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        calls = self._spy_driver(monkeypatch)
        budget = storage._host.parameter_budget
        page = rows_per_statement(budget, [dict.fromkeys(_BLOCK_KEYS)])
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(page + 329))
            await session.commit()
        assert calls == [page, 329]
        assert len(await self._landed(storage, "lex_postings")) == page + 329
        await storage.close()

    async def test_driver_mode_under_a_squeezed_budget_still_progresses(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Spy referee: a budget narrower than one row pages one row per call.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        calls = self._spy_driver(monkeypatch)
        dialect = storage._host.engine.dialect
        monkeypatch.setattr(dialect, "insertmanyvalues_max_parameters", 3)
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(3))
            await session.commit()
        assert calls == [1, 1, 1]
        await storage.close()

    async def test_copy_mode_streams_records_on_the_raw_connection(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # No asyncpg here: a stub raw connection records what COPY would
        # receive — rows in column order, paged by the parameter budget.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "copy")
        self._as_asyncpg(monkeypatch, storage)
        copies: list[tuple[str, list[str], int, str | None]] = []

        class _Driver:
            async def copy_records_to_table(
                self, name: str, *, records: list[tuple[object, ...]], columns: list[str], schema_name: str | None
            ) -> None:
                copies.append((name, columns, len(records), schema_name))

        class _Raw:
            driver_connection = _Driver()

        async def raw(_self: AsyncConnection) -> _Raw:
            return _Raw()

        monkeypatch.setattr(AsyncConnection, "get_raw_connection", raw)
        statements = self._spy_statements(monkeypatch)
        dialect = storage._host.engine.dialect
        monkeypatch.setattr(dialect, "insertmanyvalues_max_parameters", 14)
        async with storage._host.session_factory() as session, session.begin():
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(3))
        # The adapter opens its transaction on a statement, so one precedes the raw COPY.
        assert statements == ["SELECT 1"]
        assert copies == [
            ("vfs_lex_postings", list(_BLOCK_KEYS), 2, None),
            ("vfs_lex_postings", list(_BLOCK_KEYS), 1, None),
        ]
        await storage.close()

    async def test_copy_mode_skips_prologue_when_already_in_transaction(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An open asyncpg transaction skips the redundant SELECT 1 prologue before COPY."""
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "copy")
        self._as_asyncpg(monkeypatch, storage)
        copies: list[int] = []

        class _Driver:
            def is_in_transaction(self) -> bool:
                return True

            async def copy_records_to_table(
                self, name: str, *, records: list[tuple[object, ...]], columns: list[str], schema_name: str | None
            ) -> None:
                del name, columns, schema_name
                copies.append(len(records))

        class _Raw:
            driver_connection = _Driver()

        async def raw(_self: AsyncConnection) -> _Raw:
            return _Raw()

        monkeypatch.setattr(AsyncConnection, "get_raw_connection", raw)
        statements = self._spy_statements(monkeypatch)
        async with storage._host.session_factory() as session, session.begin():
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(2))
        assert statements == []
        assert copies == [2]
        await storage.close()

    async def test_a_copy_profile_on_another_driver_inserts_through_core(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The driver stays aiosqlite, which has no COPY: the rows go through Core.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "copy")
        raw_calls: list[object] = []
        original_raw = AsyncConnection.get_raw_connection

        async def raw(self: AsyncConnection) -> Any:
            raw_calls.append(self)
            return await original_raw(self)

        monkeypatch.setattr(AsyncConnection, "get_raw_connection", raw)
        statements = self._spy_statements(monkeypatch)
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(3))
        assert raw_calls == []
        assert "SELECT 1" not in statements
        assert len(await self._landed(storage, "lex_postings")) == 3
        await storage.close()

    async def test_driver_mode_hands_a_named_dialect_dicts(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # sqlite3 also speaks the named paramstyle, so the live dialect
        # can stand in for a named-paramstyle driver: dicts, not tuples, reach it.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        dialect = storage._host.engine.dialect
        monkeypatch.setattr(dialect, "positional", False)
        monkeypatch.setattr(dialect, "paramstyle", "named")
        handed: list[object] = []
        original = AsyncConnection.exec_driver_sql

        async def spy(
            self: AsyncConnection,
            statement: str,
            parameters: Sequence[Any] | None = None,
            execution_options: dict[str, object] | None = None,
        ) -> Any:
            handed.extend(parameters or ())
            return await original(self, statement, parameters, execution_options)

        monkeypatch.setattr(AsyncConnection, "exec_driver_sql", spy)
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(2))
        assert all(isinstance(row, dict) and set(row) == set(_BLOCK_KEYS) for row in handed)
        assert len(await self._landed(storage, "lex_postings")) == 2
        await storage.close()

    @pytest.mark.parametrize(
        ("sqlstate", "expected", "retryable"),
        [("23505", IntegrityError, False), ("40001", DBAPIError, True), (None, DBAPIError, False)],
    )
    async def test_copy_mode_restores_the_classes_callers_catch(
        self,
        tmp_path: pathlib.Path,
        monkeypatch: pytest.MonkeyPatch,
        sqlstate: str | None,
        expected: type[DBAPIError],
        retryable: bool,
    ) -> None:
        # A raw driver call bypasses SQLAlchemy's wrapping: an integrity
        # class lands as IntegrityError (the savepoint re-drive's key), the
        # rest as DBAPIError carrying the origin the retry ladder classifies.
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "copy")
        self._as_asyncpg(monkeypatch, storage)

        class _DriverError(Exception):
            def __init__(self) -> None:
                super().__init__("copy failed")
                self.sqlstate = sqlstate

        class _Driver:
            async def copy_records_to_table(self, name: str, **_kwargs: object) -> None:
                raise _DriverError

        class _Raw:
            driver_connection = _Driver()

        async def raw(_self: AsyncConnection) -> _Raw:
            return _Raw()

        monkeypatch.setattr(AsyncConnection, "get_raw_connection", raw)
        async with storage._host.session_factory() as session, session.begin():
            with pytest.raises(expected) as caught:
                await bulk_insert(session, storage._host.tables.lex_postings, _block_rows(1))
        assert type(caught.value) is expected
        assert isinstance(caught.value.orig, _DriverError)
        assert is_retryable(POSTGRESQL, caught.value) is retryable
        await storage.close()

    async def test_empty_rows_is_a_noop(self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        calls = self._spy_driver(monkeypatch)
        async with storage._host.session_factory() as session, session.begin():
            await bulk_insert(session, storage._host.tables.lex_postings, [])
        assert calls == []
        await storage.close()

    async def test_mixed_key_sets_are_refused(self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        rows = _block_rows(2)
        del rows[1]["dls"]
        async with storage._host.session_factory() as session, session.begin():
            with pytest.raises(TypeError, match="one key set"):
                await bulk_insert(session, storage._host.tables.lex_postings, rows)
        await storage.close()

    async def test_callable_defaults_are_refused(self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        table = Table(
            "t_callable",
            MetaData(),
            Column("k", Integer, primary_key=True),
            Column("stamp", Integer, default=lambda: 1),
        )
        async with storage._host.session_factory() as session, session.begin():
            with pytest.raises(TypeError, match="scalar Python-side default"):
                await bulk_insert(session, table, [{"k": 1}])
        await storage.close()

    def test_no_bulk_table_declares_a_callable_default(self) -> None:
        tables = build_vfs_tables()
        callables = [
            f"{table.name}.{column.key}"
            for table in tables.metadata.tables.values()
            for column in table.columns
            if column.default is not None and not column.default.is_scalar
        ]
        assert callables == []

    @pytest.mark.parametrize(
        ("make", "expected_sql", "positional"),
        [
            (lambda: sqlite_dialect.dialect(paramstyle="qmark"), "VALUES (?, ?, ?)", ("epoch", "term", "block_no")),
            (
                lambda: postgresql_dialect.dialect(paramstyle="numeric_dollar"),
                "VALUES ($1, $2, $3)",
                ("epoch", "term", "block_no"),
            ),
            (
                lambda: postgresql_dialect.dialect(paramstyle="format"),
                "VALUES (%s, %s, %s)",
                ("epoch", "term", "block_no"),
            ),
            (lambda: sqlite_dialect.dialect(paramstyle="named"), "VALUES (:epoch, :term, :block_no)", None),
        ],
    )
    def test_rendering_follows_the_dialects_paramstyle(
        self, make: Callable[[], Dialect], expected_sql: str, positional: tuple[str, ...] | None
    ) -> None:
        table = Table(
            "t_render",
            MetaData(),
            Column("epoch", Integer, primary_key=True),
            Column("term", String(8)),
            Column("block_no", Integer),
        )
        statement = bulk._bulk_statement(make(), table, ("epoch", "term", "block_no"))
        assert statement.sql.endswith(expected_sql)
        assert statement.positional == positional

    @pytest.mark.parametrize(
        "make",
        [sqlite_dialect.dialect, postgresql_dialect.dialect],
        ids=["sqlite", "postgresql"],
    )
    def test_the_bulk_statement_never_returns_the_identity_key(self, make: Callable[[], Dialect]) -> None:
        # A one-row insert into an identity-keyed table can pick up the dialect's
        # implicit RETURNING; under a parameter array that is one pending result per row.
        entry = build_vfs_tables().entry
        keys = tuple(column.key for column in entry.columns if column.key != "id")
        statement = bulk._bulk_statement(make(), entry, keys)
        assert "OUTPUT" not in statement.sql
        assert "RETURNING" not in statement.sql

    def test_profiles_pin_the_measured_mode(self) -> None:
        # Read from the before/after benchmark on each engine; GENERIC never
        # assumes an unknown driver's executemany is a batch.
        assert GENERIC.bulk_insert == "core"
        assert {p.name: p.bulk_insert for p in (SQLITE, POSTGRESQL)} == {"sqlite": "driver", "postgresql": "copy"}


class TestBulkInsertMode:
    """The taken mode: the profile's preferred mode, with ``"copy"`` only on asyncpg."""

    @staticmethod
    def _named(dialect: Dialect, driver: str) -> Dialect:
        dialect.driver = driver
        return dialect

    def test_copy_is_taken_only_on_the_asyncpg_driver(self) -> None:
        assert bulk_insert_mode(POSTGRESQL, PGDialect_asyncpg()) == "copy"
        assert bulk_insert_mode(POSTGRESQL, PGDialectAsync_psycopg()) == "core"
        assert bulk_insert_mode(POSTGRESQL, self._named(PGDialect_asyncpg(), "other")) == "core"

    @pytest.mark.parametrize("driver", ["asyncpg", "psycopg"])
    @pytest.mark.parametrize(
        "profile",
        [SQLITE, GENERIC, replace(POSTGRESQL, bulk_insert="driver"), replace(POSTGRESQL, bulk_insert="core")],
        ids=["sqlite", "generic", "postgres-driver", "postgres-core"],
    )
    def test_a_profile_that_prefers_another_mode_keeps_it_on_any_driver(
        self, profile: DialectProfile, driver: str
    ) -> None:
        dialect = self._named(PGDialect_asyncpg(), driver)
        assert bulk_insert_mode(profile, dialect) == profile.bulk_insert


class TestBulkStatementCache:
    async def test_statements_are_cached_per_shape_and_retain_no_table(self, tmp_path) -> None:
        # Two mounts of one shape compile each bulk statement once between
        # them, and the key holds strings only, so a closed mount's metadata
        # is never pinned by this module.
        sizes: list[int] = []
        for name in ("first", "second"):
            home = tmp_path / name
            home.mkdir()
            storage = DatabaseStorage(url=_url(home))
            try:
                written = await storage.write(entries=[Entry(path=Path("/a.txt"), content="a")])
                assert written.success is True
            finally:
                await storage.close()
            sizes.append(len(bulk._BULK_STATEMENTS))
        assert sizes[0] == sizes[1]
        for key in bulk._BULK_STATEMENTS:
            assert all(isinstance(part, str | tuple | type(None)) for part in key), key


class TestBulkInsertTuples:
    """Tuple-stream bulk inserts share bulk_insert's mode dispatch, processors, and paging."""

    @staticmethod
    def _pin_mode(monkeypatch: pytest.MonkeyPatch, mode: BulkInsertMode) -> None:
        pinned = replace(SQLITE, bulk_insert=mode)
        monkeypatch.setattr(bulk, "profile_for", lambda _name: pinned)

    async def test_empty_rows_is_a_noop(self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        calls = TestBulkInsert._spy_driver(monkeypatch)
        async with storage._host.session_factory() as session, session.begin():
            await bulk_insert_tuples(session, storage._host.tables.lex_df, ("epoch", "term"), [])
        assert calls == []
        await storage.close()

    @pytest.mark.parametrize("mode", ["core", "driver"])
    async def test_core_and_driver_land_floats_and_processed_ulids(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, mode: BulkInsertMode
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, mode)
        df_cols = ("epoch", "term", "df", "idf", "max_weight", "blocks")
        df_rows = [(1, "alpha", 2, 1.25, 2.5, b"\x01\x02"), (1, "beta", 1, 1.75, 3.0, b"\x03")]
        doc_cols = ("epoch", "chunk_id", "entry_id", "dl", "lex_ordinal")
        doc_rows = [(1, 10, _ULID_A, 12, 1), (1, 11, _ULID_B, 24, 2)]
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await bulk_insert_tuples(session, storage._host.tables.lex_df, df_cols, df_rows)
            await bulk_insert_tuples(session, storage._host.tables.lex_docs, doc_cols, doc_rows)
        async with storage._host.engine.connect() as conn:
            landed_df = [
                tuple(r) for r in (await conn.execute(select(storage._host.tables.lex_df).order_by("term"))).all()
            ]
            landed_docs = [
                tuple(r) for r in (await conn.execute(select(storage._host.tables.lex_docs).order_by("chunk_id"))).all()
            ]
        assert landed_df == df_rows
        assert landed_docs == doc_rows
        await storage.close()

    async def test_driver_mode_named_dialect_packs_dicts(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "driver")
        dialect = storage._host.engine.dialect
        monkeypatch.setattr(dialect, "positional", False)
        monkeypatch.setattr(dialect, "paramstyle", "named")
        handed: list[object] = []
        original = AsyncConnection.exec_driver_sql

        async def spy(
            self: AsyncConnection,
            statement: str,
            parameters: Sequence[Any] | None = None,
            execution_options: dict[str, object] | None = None,
        ) -> Any:
            handed.extend(parameters or ())
            return await original(self, statement, parameters, execution_options)

        monkeypatch.setattr(AsyncConnection, "exec_driver_sql", spy)
        cols = ("epoch", "chunk_id", "entry_id", "dl")
        rows = [(1, 10, _ULID_A, 7), (1, 11, _ULID_B, 9)]
        async with storage._host.session_factory() as session, session.begin():
            await begin_as_writer(session)
            await bulk_insert_tuples(session, storage._host.tables.lex_docs, cols, rows)
        assert all(isinstance(row, dict) and set(row) == set(cols) for row in handed)
        await storage.close()

    async def test_copy_mode_streams_direct_and_processed_tuples(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        self._pin_mode(monkeypatch, "copy")
        TestBulkInsert._as_asyncpg(monkeypatch, storage)
        copies: list[tuple[str, list[str], int]] = []

        class _Driver:
            def is_in_transaction(self) -> bool:
                return True

            async def copy_records_to_table(
                self, name: str, *, records: list[tuple[object, ...]], columns: list[str], schema_name: str | None
            ) -> None:
                del schema_name
                copies.append((name, columns, len(records)))

        class _Raw:
            driver_connection = _Driver()

        async def raw(_self: AsyncConnection) -> _Raw:
            return _Raw()

        monkeypatch.setattr(AsyncConnection, "get_raw_connection", raw)
        monkeypatch.setattr(bulk, "_COPY_TUPLES_PAGE", 2)
        monkeypatch.setattr(storage._host.engine.dialect, "insertmanyvalues_max_parameters", 14)
        postings = [(1, f"t{i}", 0, 1, b"\x01", b"\x01", b"\x01") for i in range(3)]
        docs = [(1, 10, _ULID_A, 5), (1, 11, _ULID_B, 6)]
        async with storage._host.session_factory() as session, session.begin():
            await bulk_insert_tuples(session, storage._host.tables.lex_postings, _BLOCK_KEYS, postings)
            await bulk_insert_tuples(
                session, storage._host.tables.lex_docs, ("epoch", "chunk_id", "entry_id", "dl"), docs
            )
        assert copies == [
            ("vfs_lex_postings", list(_BLOCK_KEYS), 2),
            ("vfs_lex_postings", list(_BLOCK_KEYS), 1),
            ("vfs_lex_docs", ["epoch", "chunk_id", "entry_id", "dl"], 2),
        ]
        await storage.close()

    async def test_fast_getter_refuses_missing_or_extra_keys(self, tmp_path: pathlib.Path) -> None:
        storage = DatabaseStorage(url=_url(tmp_path))
        await storage.mkdir(path=Path("/warm"))
        good = _block_rows(1)[0]
        missing = {k: v for k, v in good.items() if k != "dls"}
        extra = {**good, "unexpected": 1}
        async with storage._host.session_factory() as session, session.begin():
            with pytest.raises(TypeError, match="one key set"):
                await bulk_insert(session, storage._host.tables.lex_postings, [good, missing])
            with pytest.raises(TypeError, match="one key set"):
                await bulk_insert(session, storage._host.tables.lex_postings, [good, extra])
        await storage.close()


@pytest.mark.slow
async def test_a_ten_thousand_file_delete_adds_a_counted_number_of_statements(tmp_path: pathlib.Path) -> None:
    """Deleting 10,000 individual files writes 1 change insert, 1 subject insert, and paged file-row inserts."""
    storage = DatabaseStorage(url=_url(tmp_path))
    alice = Authority.of(Principal("alice@example.com"))
    count = 10_000
    paths = [Path(f"/bulk/f{i:05d}.txt") for i in range(count)]
    written = await storage.write(entries=[Entry(path=p, content="x") for p in paths], parents=True, authority=alice)
    assert written.success is True, written.errors
    await storage._host.settle_statistics()

    statements: list[str] = []

    def capture(_conn: Any, _cursor: Any, sql: str, *_rest: Any) -> None:
        if not is_statistics_statement(sql):
            statements.append(sql)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", capture)
    try:
        deleted = await storage.delete(paths=paths, authority=alice)
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", capture)
    assert deleted.success is True and len(deleted.rows) == count

    history_inserts = [s for s in statements if "INSERT INTO vfs_trash_history " in s]
    subject_inserts = [s for s in statements if "INSERT INTO vfs_trash_history_subjects " in s]
    entry_inserts = [s for s in statements if "INSERT INTO vfs_trash_history_entries " in s]
    expected_entry_pages = ceil(count / (storage._host.parameter_budget // 5))
    assert len(history_inserts) == 1
    assert len(subject_inserts) == 1
    assert len(entry_inserts) == expected_entry_pages == 2

    tables = storage._host.tables
    async with storage._host.engine.connect() as conn:
        assert len((await conn.execute(select(tables.trash_history))).all()) == 1
        assert len((await conn.execute(select(tables.trash_history_subjects))).all()) == 1
        assert len((await conn.execute(select(tables.trash_history_entries))).all()) == count
    await storage.close()
