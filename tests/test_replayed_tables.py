"""Tables made from kept text are the tables SQLAlchemy makes, and a changed family is never made from its old text."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import (
    DDL,
    CheckConstraint,
    Column,
    DefaultClause,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    event,
    text,
)
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support import replayed_tables
from tests.support.server_schemas import server_schema
from vfs.models.kernel_rows import build_kernel_tables
from vfs.models.rows import NativeEmbeddingConfig, build_vfs_tables

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncEngine

ON_SQLITE = pytest.param(None, id="sqlite")
ON_POSTGRES = [
    pytest.param("VFS_TEST_POSTGRES_URL", marks=pytest.mark.postgres, id="postgres"),
    pytest.param("VFS_TEST_POSTGRES_PSYCOPG_URL", marks=pytest.mark.postgres_psycopg, id="psycopg"),
]
NATIVE = NativeEmbeddingConfig(dimension=8, model_name="m", operator_class="vector_cosine_ops")
FAMILIES: dict[str, Callable[[str | None], MetaData]] = {
    "mount": lambda schema: build_vfs_tables(schema=schema).metadata,
    "mount-with-vectors": lambda schema: build_vfs_tables(schema=schema, native_embedding=NATIVE).metadata,
    "kernel": lambda schema: build_kernel_tables(schema).metadata,
}
# Everything a server's catalog says of a schema's tables, one row a fact.
CATALOG = """
SELECT 'column', c.relname || '.' || a.attname, a.attnum::text,
       concat_ws(' ', format_type(a.atttypid, a.atttypmod), a.attnotnull, a.attidentity, a.attgenerated, a.attstorage,
                 a.attcompression, l.collname, pg_get_expr(d.adbin, d.adrelid))
  FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
  LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
  LEFT JOIN pg_collation l ON l.oid = a.attcollation
 WHERE c.relnamespace = '{schema}'::regnamespace AND a.attnum > 0
UNION ALL
SELECT 'relation', relname, relkind::text, concat_ws(' ', relpersistence, reloptions)
  FROM pg_class WHERE relnamespace = '{schema}'::regnamespace
UNION ALL
SELECT 'constraint', conname, conrelid::regclass::text, pg_get_constraintdef(oid)
  FROM pg_constraint WHERE connamespace = '{schema}'::regnamespace
UNION ALL
SELECT 'index', indexname, tablename, indexdef FROM pg_indexes WHERE schemaname = '{schema}'
UNION ALL
SELECT 'type', typname, typtype::text, typcategory::text FROM pg_type WHERE typnamespace = '{schema}'::regnamespace
 ORDER BY 1, 2, 3, 4
"""


@pytest.fixture(autouse=True)
def replays(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How many statements each replay of this test sent, one number a replay."""
    counted: list[int] = []
    send = replayed_tables._send

    def spy(bind: Any, statements: list[str]) -> None:
        counted.append(len(statements))
        send(bind, statements)

    monkeypatch.setattr(replayed_tables, "_send", spy)
    return counted


# ---------------------------------------------------------------------------
# The same tables
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("family", FAMILIES)
async def test_replayed_tables_are_the_tables_sqlalchemy_makes_on_sqlite(
    tmp_path: pathlib.Path, family: str, replays: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a statement left out of the kept text, or one changed on its way to the driver."""
    metadata = FAMILIES[family](None)
    await _made_in_a_file(tmp_path / "kept.db", metadata)
    replays.clear()
    replayed = await _made_in_a_file(tmp_path / "replayed.db", metadata)
    assert len(replays) == 1
    with monkeypatch.context() as patch:
        patch.setattr(MetaData, "create_all", replayed_tables.SQLALCHEMYS_OWN)
        own = await _made_in_a_file(tmp_path / "own.db", metadata)
    assert len(replays) == 1
    assert replayed == own and len(own) > len(metadata.tables)


@pytest.mark.parametrize("env_var", ON_POSTGRES)
@pytest.mark.parametrize("family", FAMILIES)
async def test_replayed_tables_are_the_tables_sqlalchemy_makes_on_postgres(
    env_var: str, family: str, replays: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the same, and the storage, type and vector index that a table's own DDL events make."""
    if not os.environ.get(env_var):
        pytest.skip(f"{env_var} is not set")
    with server_schema(env_var) as (url, schema):
        metadata = FAMILIES[family](schema)
        engine = create_async_engine(url)
        try:
            await _made_on_a_server(engine, metadata, schema)
            replays.clear()
            replayed = await _made_on_a_server(engine, metadata, schema)
            assert len(replays) == 1
            with monkeypatch.context() as patch:
                patch.setattr(MetaData, "create_all", replayed_tables.SQLALCHEMYS_OWN)
                own = await _made_on_a_server(engine, metadata, schema)
            assert len(replays) == 1
        finally:
            await engine.dispose()
    assert replayed == own and len(own) > len(metadata.tables)


# ---------------------------------------------------------------------------
# Never the old text
# ---------------------------------------------------------------------------


def _another_column(metadata: MetaData, table: Table) -> None:
    table.append_column(Column("added", Integer))


def _another_table(metadata: MetaData, table: Table) -> None:
    Table("added", metadata, Column("id", Integer, primary_key=True))


def _another_index(metadata: MetaData, table: Table) -> None:
    Index("ix_added", table.c.name)


def _another_constraint(metadata: MetaData, table: Table) -> None:
    table.append_constraint(CheckConstraint("id > 0", name="ck_added"))


def _a_column_that_takes_no_null(metadata: MetaData, table: Table) -> None:
    table.c.name.nullable = False


def _a_column_of_another_type(metadata: MetaData, table: Table) -> None:
    table.c.name.type = String(99)


def _another_server_default(metadata: MetaData, table: Table) -> None:
    table.c.name.server_default = DefaultClause("z")


def _an_index_made_unique(metadata: MetaData, table: Table) -> None:
    next(iter(table.indexes)).unique = True


def _an_index_given_a_condition(metadata: MetaData, table: Table) -> None:
    next(iter(table.indexes)).dialect_options["sqlite"]["where"] = table.c.id > 0


def _another_text_of_a_check(metadata: MetaData, table: Table) -> None:
    (check,) = (held for held in table.constraints if isinstance(held, CheckConstraint))
    vars(check.sqltext)["text"] = "id > 5"


def _another_value_in_a_server_default(metadata: MetaData, table: Table) -> None:
    default = table.c.note.server_default
    assert isinstance(default, DefaultClause)
    default.arg = "z"


def _another_scale(metadata: MetaData, table: Table) -> None:
    vars(table.c.price.type)["scale"] = 4


def _another_collation(metadata: MetaData, table: Table) -> None:
    vars(table.c.name.type)["collation"] = "NOCASE"


def _a_statement_after_the_table(metadata: MetaData, table: Table) -> None:
    event.listen(table, "after_create", DDL("CREATE INDEX ix_listened ON %(table)s (name)"))


@pytest.mark.parametrize(
    "change",
    [
        _another_column,
        _another_table,
        _another_index,
        _another_constraint,
        _a_column_that_takes_no_null,
        _a_column_of_another_type,
        _another_server_default,
        _an_index_made_unique,
        _an_index_given_a_condition,
        _another_text_of_a_check,
        _another_value_in_a_server_default,
        _another_scale,
        _another_collation,
        _a_statement_after_the_table,
    ],
    ids=lambda change: change.__name__.strip("_"),
)
async def test_a_changed_family_is_never_made_from_its_old_text(
    tmp_path: pathlib.Path, change: Callable[[MetaData, Table], None], replays: list[int]
) -> None:
    """Guards a key that a change of the tables does not show in: the store then lacks what the code reads."""
    metadata = MetaData()
    table = Table(
        "t",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("name", String(9), index=True),
        Column("note", String(9), server_default="a"),
        Column("price", Numeric(9, 2)),
        CheckConstraint("id > -1", name="ck_t"),
    )
    before = await _made_in_a_file(tmp_path / "first.db", metadata)
    assert await _made_in_a_file(tmp_path / "second.db", metadata) == before
    assert len(replays) == 1
    change(metadata, table)
    changed = await _made_in_a_file(tmp_path / "third.db", metadata)
    assert changed != before
    assert len(replays) == 1
    # The new text is kept in its turn.
    assert await _made_in_a_file(tmp_path / "fourth.db", metadata) == changed
    assert len(replays) == 2


async def test_two_families_with_one_table_name_keep_two_texts(tmp_path: pathlib.Path) -> None:
    """Guards a text kept by the tables' names: the second family would get the first one's columns."""
    made: list[list[tuple[Any, ...]]] = []
    for n, column in enumerate(("one", "two")):
        metadata = MetaData()
        Table("t", metadata, Column(column, Integer, primary_key=True))
        made += [await _made_in_a_file(tmp_path / f"{n}{turn}.db", metadata) for turn in range(2)]
    assert made[0] == made[1] and made[2] == made[3]
    assert "one" in str(made[1]) and "two" in str(made[3]) and "one" not in str(made[3])


# ---------------------------------------------------------------------------
# Where SQLAlchemy makes the tables itself
# ---------------------------------------------------------------------------


async def test_an_engine_a_test_listens_to_shows_every_statement(tmp_path: pathlib.Path, replays: list[int]) -> None:
    """Guards a recorder that misses the tables' statements, so that a test of them passes on an empty list."""
    metadata = build_kernel_tables().metadata
    await _made_in_a_file(tmp_path / "kept.db", metadata)
    replays.clear()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/heard.db")
    heard: list[str] = []
    event.listen(engine.sync_engine, "before_cursor_execute", lambda *said: heard.append(said[2]))
    try:
        async with engine.begin() as connection:
            await connection.run_sync(metadata.create_all)
    finally:
        await engine.dispose()
    assert replays == []
    assert sum("CREATE TABLE" in sql for sql in heard) == len(metadata.tables)


async def test_a_family_of_which_one_table_stands_is_not_replayed(tmp_path: pathlib.Path, replays: list[int]) -> None:
    """Guards the kept text sent over a half-made store, where it fails on the table that stands."""
    metadata = MetaData()
    first = Table("first", metadata, Column("id", Integer, primary_key=True))
    Table("second", metadata, Column("id", Integer, primary_key=True))
    whole = await _made_in_a_file(tmp_path / "kept.db", metadata)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/half.db")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(metadata.create_all, tables=[first])
    finally:
        await engine.dispose()
    assert await _made_in_a_file(tmp_path / "half.db", metadata) == whole
    assert replays == []


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _made_in_a_file(file: pathlib.Path, metadata: MetaData) -> list[tuple[Any, ...]]:
    """What SQLite's own schema table holds once *metadata* is made in *file*."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{file}")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(metadata.create_all)
        async with engine.connect() as connection:
            listed = await connection.execute(text("SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY 1, 2"))
            return [tuple(row) for row in listed]
    finally:
        await engine.dispose()


async def _made_on_a_server(engine: AsyncEngine, metadata: MetaData, schema: str) -> list[tuple[Any, ...]]:
    """What the server's catalog holds of *schema* once *metadata* is made there; the tables are then dropped."""
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    async with engine.begin() as connection:
        listed = [tuple(row) for row in await connection.execute(text(CATALOG.format(schema=schema)))]
        await connection.run_sync(metadata.drop_all)
    return listed
