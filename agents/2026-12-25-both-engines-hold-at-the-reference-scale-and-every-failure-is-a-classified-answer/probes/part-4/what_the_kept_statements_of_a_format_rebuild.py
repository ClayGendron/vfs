"""Whether the statements of ``create_all``, kept as text, make the tables a first touch makes, and what a comparison sees."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path as FsPath
from uuid import uuid4

from sqlalchemy import DDL, create_mock_engine, insert, inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import PostgresStorage, SQLiteStorage
from vfs.models.rows import LIVE_NAME_INDEX, SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.models.vector import NativeEmbeddingConfig

NATIVE = NativeEmbeddingConfig(dimension=8)
SERVER = "vfs:vfs@localhost:15416/vfs"


def create_statements(metadata, url: str) -> list[str]:
    sent: list[str] = []
    engine = create_mock_engine(url, lambda e, *_a, **_k: sent.append(str(e.compile(dialect=engine.dialect)).strip()))
    metadata.create_all(engine, checkfirst=False)
    return sent


def meta_row(tables, url: str) -> str:
    """The insert of the meta row with its values written in, so an older row needs no table object of its day."""
    row = insert(tables.meta).values(
        id=1, schema_format_version=SCHEMA_FORMAT_VERSION, mount_identity="0" * 26, grant_revision=0,
        trash_days=365, history_days=365, created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    dialect = create_mock_engine(url, lambda *_a, **_k: None).dialect
    return str(row.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


def kept_formats() -> dict[str, list[str]]:
    build_vfs_tables.cache_clear()
    plain_tables, native = build_vfs_tables(), build_vfs_tables(native_embedding=NATIVE)
    families = (("sqlite", plain_tables, "sqlite://"), ("postgresql", plain_tables, "postgresql://"),
                ("postgresql_native", native, "postgresql://"))
    return {name: [*create_statements(t.metadata, url), meta_row(t, url)] for name, t, url in families}


# --- the comparison: a name for each thing the tables hold, and its definition ---

SQLITE_COLUMNS = """
    SELECT m.name || '.' || c.name, c.type, c."notnull", c.dflt_value, c.pk, c.hidden
    FROM sqlite_master m JOIN pragma_table_xinfo(m.name) c WHERE m.type = 'table' AND m.name LIKE 'vfs%'"""
SQLITE_TABLES = "SELECT name, wr, strict FROM pragma_table_list WHERE schema = 'main' AND name LIKE 'vfs%'"
SQLITE_AUTOINCREMENT = "SELECT name, instr(upper(sql), 'AUTOINCREMENT') > 0 FROM sqlite_master WHERE type = 'table' AND name LIKE 'vfs%'"
SQLITE_INDEXES = "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL AND tbl_name LIKE 'vfs%'"

PG_COLUMNS = """
    SELECT c.relname || '.' || a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
           pg_get_expr(d.adbin, d.adrelid), o.collname, a.attstorage, a.attidentity, a.attgenerated
    FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid LEFT JOIN pg_attrdef d ON (d.adrelid, d.adnum) = (c.oid, a.attnum)
    LEFT JOIN pg_collation o ON o.oid = a.attcollation
    WHERE c.relnamespace = to_regnamespace(:s) AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped"""
PG_TABLES = "SELECT relname, reloptions::text, relpersistence FROM pg_class WHERE relnamespace = to_regnamespace(:s) AND relkind = 'r'"
PG_CONSTRAINTS = """SELECT conrelid::regclass::text || ' ' || conname, pg_get_constraintdef(oid) FROM pg_constraint
    WHERE connamespace = to_regnamespace(:s) AND contype <> 'n'"""
PG_INDEXES = "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = :s"
PG_RANGES = "SELECT t.typname, format_type(r.rngsubtype, NULL), o.collname FROM pg_range r JOIN pg_type t ON t.oid = r.rngtypid LEFT JOIN pg_collation o ON o.oid = r.rngcollation WHERE t.typnamespace = to_regnamespace(:s)"


def plain(value: object, schema: str | None) -> str:
    said = " ".join(str(value).replace('"', "").split())
    return said.replace(f"{schema}.", "") if schema else said


def stored_shape(conn, schema: str | None = None) -> dict[str, str]:
    queries = (
        {"table": PG_TABLES, "column": PG_COLUMNS, "constraint": PG_CONSTRAINTS, "index": PG_INDEXES, "range": PG_RANGES}
        if schema
        else {"table": SQLITE_TABLES, "autoincrement": SQLITE_AUTOINCREMENT, "column": SQLITE_COLUMNS, "index": SQLITE_INDEXES}
    )
    shape = {
        plain(f"{sort} {row[0]}", schema): " | ".join(plain(value, schema) for value in row[1:])
        for sort, query in queries.items()
        for row in conn.execute(text(query), {"s": schema} if schema else {})
    }
    if not schema:
        seen = inspect(conn)
        for table in seen.get_table_names():
            for sort, found in (("check", seen.get_check_constraints(table)), ("unique", seen.get_unique_constraints(table))):
                for one in found:
                    what = one.get("sqltext") or ", ".join(one["column_names"])
                    shape[f"{sort} {table} {one['name'] or plain(what, None)}"] = plain(what, None)
    return shape


def shape_difference(old: dict[str, str], new: dict[str, str]) -> list[str]:
    return sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))


# --- the two engines ---


async def compare(name: str, engine, kept: list[str], schema: str | None, new_store, new_schema: str | None) -> None:
    assert (await new_store.first_touch()).success
    async with new_store._host.engine.connect() as conn:
        new = await conn.run_sync(stored_shape, new_schema)
    print(f"\n## {name}\n")
    async with engine.begin() as conn:
        if schema:
            await conn.exec_driver_sql(f"SET LOCAL search_path TO {schema}, public")
        for statement in kept:
            await conn.exec_driver_sql(statement)

    async def differs() -> list[str]:
        async with engine.connect() as conn:
            return shape_difference(await conn.run_sync(stored_shape, schema), new)

    async def run(*statements: str) -> None:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(DDL(statement, context={"schema": f"{schema}." if schema else ""}))

    sorts: dict[str, int] = {}
    for key in new:
        sorts[key.split()[0]] = sorts.get(key.split()[0], 0) + 1
    print(f"- a new store holds, by sort: {sorts}")
    async with engine.connect() as conn:
        rows = (await conn.exec_driver_sql(f"SELECT schema_format_version FROM {schema + '.' if schema else ''}vfs_meta")).scalars().all()
    print(f"- the kept meta row holds this build's number: {rows == [SCHEMA_FORMAT_VERSION]}")
    print(f"- {len(kept)} kept statements ran one at a time; what differs from a new store: {await differs()}")
    await run(f"DROP INDEX %(schema)s{LIVE_NAME_INDEX}")
    print(f"- with one index dropped, and so after a step of no statements: {await differs()}")
    made = next(s for s in kept if f"INDEX {LIVE_NAME_INDEX} " in s).replace("%", "%%")
    await run(re.sub(r"ON (?=vfs)", "ON %(schema)s", made) if schema else made)
    print(f"- after a step that makes it again: {await differs()}")
    await run("ALTER TABLE %(schema)svfs_lock ADD COLUMN note VARCHAR(40)")
    print(f"- with a column no new store has: {await differs()}")
    await run("ALTER TABLE %(schema)svfs_lock DROP COLUMN note")
    print(f"- with it dropped again: {await differs()}")


async def main() -> None:
    kept = kept_formats()
    print("# What the kept statements of a format make again\n\nPostgres is 16.16, under asyncpg.\n")
    print(f"- a file of the three lists is {len(json.dumps(kept, indent=1))} bytes of JSON")
    print(f"- statements that hold a semicolon inside, so that a file cut at semicolons would break: {[sum(';' in s for s in v) for v in kept.values()]}")
    print(f"- statements that hold a percent sign: {[sum('%' in s for s in v) for v in kept.values()]}")
    with tempfile.TemporaryDirectory() as folder:
        engine = create_async_engine(f"sqlite+aiosqlite:///{folder}/old.db")
        new = SQLiteStorage(path=str(FsPath(folder) / "new.db"))
        await compare("SQLite", engine, kept["sqlite"], None, new, None)
        await engine.dispose()
        await new.close()
    for name, family, options in (
        ("Postgres", "postgresql", {}),
        ("Postgres, a native vector column", "postgresql_native", {"native_embedding": NATIVE}),
    ):
        old, fresh = f"vfs_p_{uuid4().hex[:8]}", f"vfs_p_{uuid4().hex[:8]}"
        engine = create_async_engine(f"postgresql+asyncpg://{SERVER}")
        new = PostgresStorage(url=f"postgresql+asyncpg://{SERVER}", schema=fresh, **options)
        try:
            async with engine.begin() as conn:
                await conn.execute(text(f"CREATE SCHEMA {old}"))
            await compare(name, engine, kept[family], old, new, fresh)
        finally:
            await new.close()
            async with engine.begin() as conn:
                for schema in (old, fresh):
                    await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
