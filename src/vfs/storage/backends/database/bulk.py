"""Bulk inserts — the one owner of every insert of many rows that learns nothing back.

A caller hands :func:`bulk_insert` a session, a table and rows that share one
key set; nothing comes back, no ``RETURNING`` and no rowcount. How the rows
reach the engine is the profile's ``bulk_insert`` mode, a per-driver fact
SQLAlchemy takes no position on:

- ``"core"``: SQLAlchemy's executemany, paged as multirow statements. The
  generic floor takes it, never assuming an unknown driver's executemany is
  a batch.
- ``"driver"``: the DBAPI's own executemany on the session's connection
  (SQLite), the statement compiled once per dialect, table and key set, with
  Core's bind processors and Python-side scalar defaults applied here.
- ``"copy"``: asyncpg's binary ``COPY`` of records on that connection and
  transaction (Postgres). Another driver under a profile that prefers it
  takes ``"core"``, as :func:`bulk_insert_mode` decides.

The last two page by the live parameter budget, as Core would page one
statement, so no call outgrows an engine at any batch size.

    await bulk_insert(session, tables.content, rows)
"""

from __future__ import annotations

import operator
from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from sqlalchemy import Float, LargeBinary, Table, bindparam, insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.schema import ColumnDefault

from vfs.storage.backends.database.dialects import _sqlstate_of, chunked, profile_for, rows_per_statement

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from sqlalchemy.engine import Dialect
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import BulkInsertMode, DialectProfile


# ---------------------------------------------------------------------------
# Bulk inserts
# ---------------------------------------------------------------------------


_ColumnPlan = tuple[str, "Callable[[Any], Any] | None", bool, object]


class _BulkStatement(NamedTuple):
    """One dialect's rendering of a table insert over a fixed key set."""

    sql: str
    names: tuple[str, ...]
    positional: tuple[str, ...] | None
    copy_plan: tuple[_ColumnPlan, ...]
    positional_plan: tuple[_ColumnPlan, ...] | None
    copy_direct: bool
    positional_direct: bool
    copy_getter: Callable[[Mapping[str, object]], tuple[Any, ...]] | None
    positional_getter: Callable[[Mapping[str, object]], tuple[Any, ...]] | None


# A statement the adapter must see before a raw COPY (see bulk_insert).
_COPY_PROLOGUE: Final = "SELECT 1"

# The one driver whose connection has the copy branch's copy_records_to_table.
_COPY_DRIVER: Final = "asyncpg"

# Binary COPY carries no bind parameters; larger slices cut protocol round trips on tuple streams.
_COPY_TUPLES_PAGE: Final = 20_000

# Drivers whose DBAPI/COPY interfaces bind Python bytes/memoryview natively without DBAPIBinary wrapping.
_NATIVE_BYTES_DRIVERS: Final = frozenset({"aiosqlite", "pysqlite", "asyncpg"})

# ISO 9075 class 23: integrity constraint violation — the class the
# savepoint re-drives key on when a raw driver call raises it.
_SQLSTATE_INTEGRITY_CLASS: Final = "23"

# Compiled once per (dialect facts, table shape, key set, row mode): the key holds
# strings/tuples/None only, so no mount's metadata is ever retained by this cache.
_BulkKey = tuple[str, str, str, str | None, str, tuple[tuple[str, str], ...], tuple[str, ...], str]
_BULK_STATEMENTS: dict[_BulkKey, _BulkStatement] = {}


def bulk_insert_mode(profile: DialectProfile, dialect: Dialect) -> BulkInsertMode:
    """The mode a bulk insert takes on *dialect*: the profile's preferred mode, on the driver that serves it.

    ``"copy"`` is written against asyncpg's ``copy_records_to_table``, so it
    is taken only where the live dialect's driver is asyncpg; any other
    driver under a profile that prefers it takes ``"core"``, which every
    DBAPI serves. ``"driver"`` and ``"core"`` are kept on every driver.
    """
    if profile.bulk_insert == "copy" and dialect.driver != _COPY_DRIVER:
        return "core"
    return profile.bulk_insert


async def bulk_insert(session: AsyncSession, table: Table, rows: Sequence[Mapping[str, object]]) -> None:
    """Insert *rows* into *table* by the mode :func:`bulk_insert_mode` takes.

    The one owner of every bulk insert that learns nothing back — no
    ``RETURNING``, no rowcount verification. ``"core"`` issues
    SQLAlchemy's executemany (its insertmanyvalues pages); on a driver
    SQLAlchemy does not page an insert without ``RETURNING`` for, such as
    psycopg 3, that is one single-row statement run by the driver's own
    executemany, constant in the batch size but one row execution a row,
    and a ``"driver"`` mode measured on that driver is the direction. ``"copy"``
    streams the rows as a binary ``COPY`` on this session's connection
    and transaction (asyncpg); ``"driver"`` hands the driver its own
    executemany there, with the statement compiled once per dialect,
    table and key set, Core's own bind processors applied per column,
    and Python-side scalar defaults filled for omitted columns — so the
    driver receives exactly the values Core would have sent, minus
    Core's per-row processing. Driver calls are paged by
    :func:`rows_per_statement` under the live parameter budget, so a
    driver that renders executemany as one multirow statement never
    builds one Core would not have. Every row carries the first row's
    keys; a callable Python-side default is refused (no bulk table
    declares one). Empty *rows* is a no-op.
    """
    if not rows:
        return
    dialect = session.get_bind().dialect
    mode = bulk_insert_mode(profile_for(dialect.name), dialect)
    if mode == "core":
        await session.execute(insert(table), list(rows))
        return
    keys = frozenset(rows[0])
    statement = _bulk_statement(dialect, table, tuple(rows[0]), raw_tuples=False)
    page = rows_per_statement(dialect.insertmanyvalues_max_parameters, [dict.fromkeys(statement.names)])
    if mode == "copy":
        records = (
            _bulk_tuples_fast(rows, statement.copy_getter, keys)
            if statement.copy_getter is not None
            else [_bulk_tuple(statement.copy_plan, row, keys) for row in rows]
        )
        await _exec_copy(session, table, statement, records, page)
        return
    params: Sequence[tuple[Any, ...]] | Sequence[dict[str, Any]]
    if statement.positional_plan is None:
        params = [_bulk_dict(statement.copy_plan, row, keys) for row in rows]
    elif statement.positional_getter is not None:
        params = _bulk_tuples_fast(rows, statement.positional_getter, keys)
    else:
        params = [_bulk_tuple(statement.positional_plan, row, keys) for row in rows]
    await _exec_driver(session, statement.sql, params, page)


async def bulk_insert_tuples(
    session: AsyncSession,
    table: Table,
    columns: tuple[str, ...],
    rows: Sequence[tuple[object, ...]],
) -> None:
    """Insert pre-packed *rows* aligned to *columns* into *table*, skipping intermediate dicts.

    Shares :func:`bulk_insert`'s dialect dispatch, paging, transaction prologue,
    and error wrapping. Where the dialect needs no bind processor or omitted
    default on *columns*, *rows* streams straight to COPY or driver executemany.
    """
    if not rows:
        return
    dialect = session.get_bind().dialect
    mode = bulk_insert_mode(profile_for(dialect.name), dialect)
    if mode == "core":
        await session.execute(insert(table), [dict(zip(columns, row, strict=True)) for row in rows])
        return
    statement = _bulk_statement(dialect, table, columns, raw_tuples=True)
    page = rows_per_statement(dialect.insertmanyvalues_max_parameters, [dict.fromkeys(statement.names)])
    col_index = {name: idx for idx, name in enumerate(columns)}
    if mode == "copy":
        records = rows if statement.copy_direct else _bulk_seq_tuples(statement.copy_plan, rows, col_index)
        await _exec_copy(session, table, statement, records, max(page, _COPY_TUPLES_PAGE))
        return
    params: Sequence[tuple[Any, ...]] | Sequence[dict[str, Any]]
    if statement.positional_plan is None:
        params = _bulk_seq_dicts(statement.copy_plan, rows, col_index)
    elif statement.positional_direct:
        params = rows
    else:
        params = _bulk_seq_tuples(statement.positional_plan, rows, col_index)
    await _exec_driver(session, statement.sql, params, page)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _exec_copy(
    session: AsyncSession,
    table: Table,
    statement: _BulkStatement,
    records: Sequence[tuple[Any, ...]],
    page: int,
) -> None:
    connection = await session.connection()
    driver = (await connection.get_raw_connection()).driver_connection
    assert driver is not None
    # The adapter opens the driver transaction lazily on its first
    # statement; a raw COPY before that would run in autocommit.
    in_txn = getattr(driver, "is_in_transaction", None)
    if in_txn is None or not in_txn():
        await connection.exec_driver_sql(_COPY_PROLOGUE)
    columns = list(statement.names)
    for chunk in chunked(records, page):
        try:
            await driver.copy_records_to_table(
                table.name, records=list(chunk), columns=columns, schema_name=table.schema
            )
        except Exception as exc:
            raise _wrap_driver_error(table, exc) from exc


async def _exec_driver(
    session: AsyncSession,
    sql: str,
    params: Sequence[tuple[Any, ...]] | Sequence[dict[str, Any]],
    page: int,
) -> None:
    connection = await session.connection()
    for chunk in chunked(params, page):
        await connection.exec_driver_sql(sql, list(chunk))


def _column_bind_processor(dialect: Dialect, col_type: Any, *, raw_tuples: bool) -> Callable[[Any], Any] | None:
    if isinstance(col_type, LargeBinary) and dialect.driver in _NATIVE_BYTES_DRIVERS:
        return None
    if raw_tuples and isinstance(col_type, Float) and not col_type.asdecimal and dialect.name == "sqlite":
        return None
    return col_type.dialect_impl(dialect).bind_processor(dialect)


def _direct_plan(plan: tuple[_ColumnPlan, ...], keys: tuple[str, ...]) -> bool:
    return (
        len(plan) == len(keys)
        and all(not is_default and processor is None for _, processor, is_default, _ in plan)
        and tuple(name for name, _, _, _ in plan) == keys
    )


def _plan_getter(plan: tuple[_ColumnPlan, ...]) -> Callable[[Mapping[str, object]], tuple[Any, ...]] | None:
    if len(plan) < 2 or any(is_default or processor is not None for _, processor, is_default, _ in plan):
        return None
    return cast("Callable[[Mapping[str, object]], tuple[Any, ...]]", operator.itemgetter(*(p[0] for p in plan)))


def _bulk_statement(
    dialect: Dialect, table: Table, keys: tuple[str, ...], *, raw_tuples: bool = False
) -> _BulkStatement:
    shape = tuple((column.key, repr(column.type)) for column in table.columns)
    mode_tag = "tuples" if raw_tuples else "dicts"
    cache_key = (dialect.name, dialect.driver, dialect.paramstyle, table.schema, table.name, shape, keys, mode_tag)
    cached = _BULK_STATEMENTS.get(cache_key)
    if cached is not None:
        return cached
    defaults: dict[str, object] = {}
    for column in table.columns:
        default = column.default
        if column.key in keys or default is None:
            continue
        if not isinstance(default, ColumnDefault) or not default.is_scalar:
            raise TypeError(f"{table.name}.{column.key}: only a scalar Python-side default can ride a bulk insert")
        defaults[column.key] = default.arg
    names = keys + tuple(defaults)
    # Inline: a bare one-row insert would pick up the dialect's implicit
    # OUTPUT/RETURNING of the identity key, a pending result per array row.
    compiled = insert(table).inline().values({name: bindparam(name) for name in names}).compile(dialect=dialect)
    plan_by_name: dict[str, _ColumnPlan] = {}
    for name in names:
        processor = _column_bind_processor(dialect, table.c[name].type, raw_tuples=raw_tuples)
        if name in defaults:
            val = defaults[name]
            plan_by_name[name] = (name, None, True, val if processor is None else processor(val))
        else:
            plan_by_name[name] = (name, processor, False, None)
    copy_plan = tuple(plan_by_name[name] for name in names)
    positional = tuple(compiled.positiontup or ()) if dialect.positional else None
    positional_plan = None if positional is None else tuple(plan_by_name[name] for name in positional)
    statement = _BulkStatement(
        str(compiled),
        names,
        positional,
        copy_plan,
        positional_plan,
        _direct_plan(copy_plan, keys),
        positional_plan is not None and _direct_plan(positional_plan, keys),
        _plan_getter(copy_plan),
        None if positional_plan is None else _plan_getter(positional_plan),
    )
    _BULK_STATEMENTS[cache_key] = statement
    return statement


def _wrap_driver_error(table: Table, exc: BaseException) -> DBAPIError:
    """A raw driver call bypasses SQLAlchemy's wrapping; restore the classes callers catch."""
    statement = f"bulk insert {table.name}"
    if (_sqlstate_of(exc) or "").startswith(_SQLSTATE_INTEGRITY_CLASS):
        return IntegrityError(statement, None, cast("Exception", exc))
    return DBAPIError(statement, None, cast("Exception", exc))


def _bulk_tuples_fast(
    rows: Sequence[Mapping[str, object]],
    getter: Callable[[Mapping[str, object]], tuple[Any, ...]],
    keys: frozenset[str],
) -> list[tuple[Any, ...]]:
    expected = len(keys)
    try:
        out = [getter(row) for row in rows]
    except KeyError as exc:
        raise TypeError(f"bulk insert rows must share one key set: missing {exc}") from exc
    if any(len(row) != expected for row in rows):
        bad = next(row for row in rows if len(row) != expected)
        raise TypeError(f"bulk insert rows must share one key set: {sorted(bad)} != {sorted(keys)}")
    return out


def _bulk_tuple(plan: tuple[_ColumnPlan, ...], row: Mapping[str, object], keys: frozenset[str]) -> tuple[Any, ...]:
    if row.keys() != keys:
        raise TypeError(f"bulk insert rows must share one key set: {sorted(row)} != {sorted(keys)}")
    return tuple(
        default if is_default else (row[name] if processor is None else processor(row[name]))
        for name, processor, is_default, default in plan
    )


def _bulk_dict(plan: tuple[_ColumnPlan, ...], row: Mapping[str, object], keys: frozenset[str]) -> dict[str, Any]:
    if row.keys() != keys:
        raise TypeError(f"bulk insert rows must share one key set: {sorted(row)} != {sorted(keys)}")
    return {
        name: (default if is_default else (row[name] if processor is None else processor(row[name])))
        for name, processor, is_default, default in plan
    }


def _bulk_seq_tuples(
    plan: tuple[_ColumnPlan, ...], rows: Sequence[tuple[object, ...]], col_index: dict[str, int]
) -> list[tuple[Any, ...]]:
    steps = [
        (-1 if is_default else col_index[name], processor, is_default, default)
        for name, processor, is_default, default in plan
    ]
    return [
        tuple(
            default if is_default else (row[idx] if processor is None else processor(row[idx]))
            for idx, processor, is_default, default in steps
        )
        for row in rows
    ]


def _bulk_seq_dicts(
    plan: tuple[_ColumnPlan, ...], rows: Sequence[tuple[object, ...]], col_index: dict[str, int]
) -> list[dict[str, Any]]:
    steps = [
        (name, -1 if is_default else col_index[name], processor, is_default, default)
        for name, processor, is_default, default in plan
    ]
    return [
        {
            name: (default if is_default else (row[idx] if processor is None else processor(row[idx])))
            for name, idx, processor, is_default, default in steps
        }
        for row in rows
    ]
