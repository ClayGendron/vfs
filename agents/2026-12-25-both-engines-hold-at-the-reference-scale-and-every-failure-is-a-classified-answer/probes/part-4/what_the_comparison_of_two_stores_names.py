"""Which sorts of difference the comparison of a kept format names, on each engine, before and after four reads are added."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as FsPath
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from what_the_kept_statements_of_a_format_rebuild import SERVER, kept_formats, plain, shape_difference, stored_shape

from vfs import PostgresStorage, SQLiteStorage

OWN = "substr(m.name, 1, 7) <> 'sqlite_'"
ADDED_SQLITE = {
    "table": f"SELECT m.name, m.wr, m.strict FROM pragma_table_list m WHERE m.schema = 'main' AND {OWN}",
    "column": f"""SELECT m.name || '.' || c.name, c.type, c."notnull", c.dflt_value, c.pk, c.hidden
        FROM sqlite_master m JOIN pragma_table_xinfo(m.name) c WHERE m.type = 'table' AND {OWN}""",
    "collate": f"SELECT m.name, instr(upper(m.sql), 'COLLATE') > 0 FROM sqlite_master m WHERE m.type = 'table' AND {OWN}",
    "foreign": f"""SELECT m.name || ' ' || f.id || ' ' || f.seq, f."table", f."from", f."to", f.on_update, f.on_delete
        FROM sqlite_master m JOIN pragma_foreign_key_list(m.name) f WHERE m.type = 'table' AND {OWN}""",
    "trigger": "SELECT name, sql FROM sqlite_master WHERE type = 'trigger'",
}
ADDED_POSTGRES = {
    "trigger": """SELECT c.relname || ' ' || t.tgname, pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        WHERE c.relnamespace = to_regnamespace(:s) AND NOT t.tgisinternal""",
}


def fuller_shape(conn, schema: str | None = None) -> dict[str, str]:
    shape = stored_shape(conn, schema)
    for sort, query in (ADDED_POSTGRES if schema else ADDED_SQLITE).items():
        for row in conn.execute(text(query), {"s": schema} if schema else {}):
            shape[plain(f"{sort} {row[0]}", schema)] = " | ".join(plain(v, schema) for v in row[1:])
    return shape


def in_table(table: str, old: str, new: str):
    """The kept statements with one piece of one table's statement written another way, as a step that makes it again might."""

    def change(kept: list[str]) -> list[str]:
        at = next(i for i, s in enumerate(kept) if s.startswith(f"CREATE TABLE {table} "))
        assert old in kept[at], kept[at]
        return [*kept[:at], kept[at].replace(old, new, 1), *kept[at + 1 :]]

    return change


def last(table: str, clause: str):
    def change(kept: list[str]) -> list[str]:
        at = next(i for i, s in enumerate(kept) if s.startswith(f"CREATE TABLE {table} "))
        head, sep, tail = kept[at].rpartition(")")
        return [*kept[:at], f"{head}, {clause}{sep}{tail}", *kept[at + 1 :]]

    return change


def then(*statements: str):
    return lambda kept: [*kept, *statements]


SQLITE_DAMAGE = {
    "nothing": then(),
    "a column's collation": in_table("vfs_lock", "id INTEGER", "id INTEGER COLLATE NOCASE"),
    "a foreign key": last("vfs_lock", "FOREIGN KEY(id) REFERENCES vfs_meta (id)"),
    "a check": last("vfs_lock", "CHECK (id < 9)"),
    "a trigger": then("CREATE TRIGGER t AFTER INSERT ON vfs_lock BEGIN SELECT 1; END"),
    "a table left behind": then("CREATE TABLE old_entries (id INTEGER)"),
}
POSTGRES_DAMAGE = {
    "nothing": then(),
    "a column's collation": then('ALTER TABLE vfs_meta ALTER COLUMN mount_identity TYPE VARCHAR(26) COLLATE "POSIX"'),
    "a foreign key": last("vfs_lock", "FOREIGN KEY(id) REFERENCES vfs_meta (id)"),
    "a check": last("vfs_lock", "CHECK (id < 9)"),
    "a trigger": then("CREATE TRIGGER t BEFORE UPDATE ON vfs_lock FOR EACH ROW EXECUTE FUNCTION suppress_redundant_updates_trigger()"),
    "a table left behind": then("CREATE TABLE old_entries (id INTEGER)"),
}


async def shapes_of(engine, schema: str | None) -> tuple[dict[str, str], dict[str, str]]:
    async with engine.connect() as conn:
        return await conn.run_sync(stored_shape, schema), await conn.run_sync(fuller_shape, schema)


def say(name: str, old, new) -> None:
    print(f"| {name} | {shape_difference(old[0], new[0])} | {shape_difference(old[1], new[1])} |")


HEAD = "\n| What differs from a new store | The comparison of the kept-format probe | With the added reads |\n|---|---|---|"


async def main() -> None:
    kept = kept_formats()
    print("# Which sorts of difference the comparison of two stores names\n\nPostgres is 16.16, under asyncpg.")
    for word in ("COLLATE", "REFERENCES", "TRIGGER"):
        print(f"\n- kept statements that hold {word}: { {name: sum(word in s.upper() for s in v) for name, v in kept.items()} }")
    with tempfile.TemporaryDirectory() as folder:
        store = SQLiteStorage(path=str(FsPath(folder) / "new.db"))
        assert (await store.first_touch()).success
        new = await shapes_of(store._host.engine, None)
        await store.close()
        print(f"\n## SQLite\n{HEAD}")
        for number, (name, damage) in enumerate(SQLITE_DAMAGE.items()):
            engine = create_async_engine(f"sqlite+aiosqlite:///{folder}/{number}.db")
            async with engine.begin() as conn:
                for statement in damage(kept["sqlite"]):
                    await conn.exec_driver_sql(statement)
            say(name, await shapes_of(engine, None), new)
            await engine.dispose()
    fresh = f"vfs_p_{uuid4().hex[:8]}"
    made = [fresh]
    engine = create_async_engine(f"postgresql+asyncpg://{SERVER}")
    store = PostgresStorage(url=f"postgresql+asyncpg://{SERVER}", schema=fresh)
    try:
        assert (await store.first_touch()).success
        new = await shapes_of(engine, fresh)
        print(f"\n## Postgres\n{HEAD}")
        for name, damage in POSTGRES_DAMAGE.items():
            old = f"vfs_p_{uuid4().hex[:8]}"
            made.append(old)
            async with engine.begin() as conn:
                await conn.execute(text(f"CREATE SCHEMA {old}"))
                await conn.exec_driver_sql(f"SET LOCAL search_path TO {old}, public")
                for statement in damage(kept["postgresql"]):
                    await conn.exec_driver_sql(statement)
            say(name, await shapes_of(engine, old), new)
    finally:
        await store.close()
        for schema in made:
            async with engine.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
