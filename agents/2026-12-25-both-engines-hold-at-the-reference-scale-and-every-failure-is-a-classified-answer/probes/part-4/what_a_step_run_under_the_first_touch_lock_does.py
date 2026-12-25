"""A prototype of ``migrate``: one transaction for each step, under first touch's serialization point, on each driver."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as FsPath
from uuid import uuid4

from sqlalchemy import DDL, event, inspect, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import PostgresStorage, SQLiteStorage
from vfs.authority import Authority
from vfs.models import Entry
from vfs.models.rows import LIVE_NAME_INDEX, SCHEMA_FORMAT_VERSION
from vfs.paths import Path
from vfs.storage.backends.database.dialects import topology_execution_options

SYSTEM = Authority.system()
SERVER = "localhost:15416/vfs"
BACK = SCHEMA_FORMAT_VERSION - 2

ADD = ("ALTER TABLE %(schema)svfs_lock ADD COLUMN note VARCHAR(40) DEFAULT '100%% :of %%s {x}'",)
STEPS = {
    "sqlite": {BACK: ADD, BACK + 1: (f"CREATE INDEX %(schema)s{LIVE_NAME_INDEX} ON vfs_entries (name, path)",)},
    "postgresql": {BACK: ADD, BACK + 1: (f"CREATE INDEX {LIVE_NAME_INDEX} ON %(schema)svfs_entries (name, path)",)},
}


async def migrate(storage, steps, *, hold=None) -> int:
    host = storage._host
    meta = host.tables.meta
    quoted = host.engine.dialect.identifier_preparer.format_schema(meta.schema) + "." if meta.schema else ""
    ran = 0

    async def step() -> bool:
        async with host.session_factory() as session:
            conn = await session.connection(execution_options=topology_execution_options(host.profile))
            await host._serialization_point(conn)
            found = (await conn.execute(select(meta.c.schema_format_version))).scalar_one()
            if found == SCHEMA_FORMAT_VERSION:
                return False
            for statement in steps[found]:
                await conn.execute(DDL(statement, context={"schema": quoted}))
            if hold is not None:
                await hold()
            await conn.execute(update(meta).values(schema_format_version=found + 1))
            await session.commit()
            return True

    while await host.with_retry(step):
        ran += 1
    return ran


async def state(storage) -> str:
    host = storage._host
    schema = host.tables.meta.schema

    def look(conn):
        seen = inspect(conn)
        columns = {c["name"] for c in seen.get_columns("vfs_lock", schema=schema)}
        indexes = {i["name"] for i in seen.get_indexes("vfs_entries", schema=schema)}
        return "note" in columns, LIVE_NAME_INDEX in indexes

    async with host.engine.connect() as conn:
        number = (await conn.execute(select(host.tables.meta.c.schema_format_version))).scalar_one()
        column, index = await conn.run_sync(look)
        note = (await conn.exec_driver_sql(f"SELECT note FROM {'' if not schema else schema + '.'}vfs_lock")).scalar() if column else None
    return f"number {number - BACK:+d} from the start, column {column}, index {index}, note {note!r}"


async def one(name: str, make) -> None:
    print(f"\n## {name}\n")
    seeded = make()
    assert (await seeded.first_touch()).success
    host = seeded._host
    schema = host.tables.meta.schema
    async with host.session_factory() as session:
        conn = await session.connection(execution_options=topology_execution_options(host.profile))
        await conn.exec_driver_sql(f"DROP INDEX {schema + '.' if schema else ''}{LIVE_NAME_INDEX}")
        await conn.execute(update(host.tables.meta).values(schema_format_version=BACK))
        await session.commit()
    wrote = await seeded.write(entries=[Entry(path=Path("/a.txt"), content="a")])
    print(f"- a storage that was already serving writes on after the number moved beneath it: {wrote.success}")
    await seeded.close()

    steps = STEPS[make()._host.engine.dialect.name]
    broken = make()
    bad = {**steps, BACK: (*ADD, "CREATE TABLE %(schema)svfs_lock (id INTEGER)")}
    try:
        await migrate(broken, bad)
    except DBAPIError as exc:
        print(f"- a step whose second statement fails, {str(exc.orig)[-40:]!r}; after it: {await state(broken)}")
    await broken.close()

    held, go = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        held.set()
        await go.wait()

    if name != "SQLite, a file":
        first, reader, toucher = make(), make(), make()
        running = asyncio.create_task(migrate(first, steps, hold=hold))
        await asyncio.wait({running, asyncio.create_task(held.wait())}, return_when=asyncio.FIRST_COMPLETED)
        async with reader._host.engine.connect() as conn:
            await conn.exec_driver_sql("SET lock_timeout = '300ms'")
            for table in ("vfs_lock", "vfs_entries"):
                try:
                    await conn.execute(text(f"SELECT count(*) FROM {schema}.{table}"))
                    print(f"- while the step that adds a column to vfs_lock is held, a read of {table}: returned")
                except DBAPIError:
                    print(f"- while the step that adds a column to vfs_lock is held, a read of {table}: waited")
                await conn.rollback()
                await conn.exec_driver_sql("SET lock_timeout = '300ms'")
        touching = asyncio.create_task(toucher.first_touch())
        done, _ = await asyncio.wait({touching}, timeout=1)
        print(f"- a first touch beside the held step: {'returned' if done else 'waited'}")
        go.set()
        print(f"- steps run once let go: {await running}")
        answer = await touching
        print(f"- the first touch that waited: success={answer.success} {[e.data for e in answer.errors]}")
        for storage in (first, reader, toucher):
            await storage.close()
    else:
        first, second = make(), make()
        print(f"- two at once ran: {sorted(await asyncio.gather(migrate(first, steps), migrate(second, steps)))} steps")
        await first.close()
        await second.close()

    after = make()
    print(f"- after: {await state(after)}")
    sent: list[str] = []
    event.listen(after._host.engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2].lstrip()))
    print(f"- run again: {await migrate(after, steps)} steps, {sum(s.startswith(('CREATE', 'ALTER')) for s in sent)} DDL")
    read = await after.read(path=Path("/a.txt"))
    print(f"- first touch then adopts and serves: {read.success}, content {read.one().content!r}")
    await after.close()


async def two_at_once_on_postgres(url: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(url)
    try:
        seeded = PostgresStorage(url=url, schema=schema)
        assert (await seeded.first_touch()).success
        async with owner.begin() as conn:
            await conn.execute(text(f"DROP INDEX {schema}.{LIVE_NAME_INDEX}"))
            await conn.execute(text(f"UPDATE {schema}.vfs_meta SET schema_format_version = {BACK}"))
        await seeded.close()
        pair = [PostgresStorage(url=url, schema=schema) for _ in range(2)]
        ran = await asyncio.gather(*(migrate(s, STEPS["postgresql"]) for s in pair))
        print(f"- two at once ran {sum(ran)} steps between them; after: {await state(pair[0])}")
        for storage in pair:
            await storage.close()

        role = f"vfs_r_{uuid4().hex[:8]}"
        async with owner.begin() as conn:
            for statement in (
                f"CREATE ROLE {role} LOGIN PASSWORD 'p'",
                f"GRANT USAGE, CREATE ON SCHEMA {schema} TO {role}",
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role}",
                f"UPDATE {schema}.vfs_meta SET schema_format_version = {BACK}",
            ):
                await conn.execute(text(statement))
        serving = PostgresStorage(url=url.replace("vfs:vfs@", f"{role}:p@"), schema=schema)
        try:
            await migrate(serving, STEPS["postgresql"])
        except DBAPIError as exc:
            print(f"- a role that serves and owns no table: SQLSTATE {getattr(exc.orig, 'sqlstate', None)}: {str(exc.orig)[-60:]}")
        await serving.close()
        async with owner.begin() as conn:
            await conn.execute(text(f"DROP OWNED BY {role}"))
            await conn.execute(text(f"DROP ROLE {role}"))
    finally:
        async with owner.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await owner.dispose()


async def main() -> None:
    print("# What a step run under first touch's lock does\n\nThe prototype is in the probe. Postgres is 16.16.")
    with tempfile.TemporaryDirectory() as folder:
        await one("SQLite, a file", lambda: SQLiteStorage(path=str(FsPath(folder) / "a.db")))
    for driver in ("asyncpg", "psycopg"):
        url = f"postgresql+{driver}://vfs:vfs@{SERVER}"
        schema = f"vfs_p_{uuid4().hex[:8]}"
        owner = create_async_engine(url)
        try:
            await one(f"Postgres, {driver}", lambda u=url, s=schema: PostgresStorage(url=u, schema=s))
        finally:
            async with owner.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await owner.dispose()
        await two_at_once_on_postgres(url)


asyncio.run(main())
