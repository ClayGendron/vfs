"""What the tree at 0b0dbfda answers on Postgres for the sources of this plan. Prints states and counts, never seconds.

    timeout 400 uv run python part_1_what_postgres_answers_today.py

It makes schemas, roles and one database of its own, each with a random suffix, and drops them.
"""

from __future__ import annotations

import asyncio
import random
from collections import Counter
from uuid import uuid4

from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.storage.backends.database import seams
from vfs.storage.backends.postgres import PostgresStorage

ASYNCPG = make_url("postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")
PSYCOPG = make_url("postgresql+psycopg://vfs:vfs@localhost:15416/vfs")


async def as_owner(*statements: str, url=ASYNCPG) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        for statement in statements:
            await conn.execute(text(statement))
    await engine.dispose()


def shown(answer) -> str:
    if isinstance(answer, BaseException):
        return f"RAISED {type(answer).__module__}.{type(answer).__name__}"
    codes = [(e.data or {}).get("vfs.engine_error") for e in answer.errors]
    return f"answered {[(str(e.kind), e.retryable) for e in answer.errors]} {codes}"


async def settled(call):
    try:
        return await call
    except Exception as exc:
        return exc


async def connects() -> None:
    print("## a connect the server refuses, at first touch and later")
    role = f"vfs_r_{uuid4().hex[:8]}"
    schema = f"vfs_p_{uuid4().hex[:8]}"
    await as_owner(f"CREATE ROLE {role} LOGIN PASSWORD 'p' CONNECTION LIMIT 0", f"CREATE SCHEMA {schema}")
    try:
        for driver in (ASYNCPG, PSYCOPG):
            cases = {
                "wrong password": driver.set(password="wrong"),
                "missing database": driver.set(database="vfs_absent"),
                "connection limit": driver.set(username=role, password="p"),
                "no such host port": driver.set(port=1),
            }
            for name, url in cases.items():
                fs = AsyncVirtualFileSystem(storage=PostgresStorage(url=url, schema=schema))
                print(driver.drivername, name, shown(await settled(fs.write(path="/a.txt", content="a"))))
                await settled(fs.close())
        await as_owner(f"ALTER ROLE {role} CONNECTION LIMIT -1", f"ALTER SCHEMA {schema} OWNER TO {role}")
        for driver in (ASYNCPG, PSYCOPG):
            await as_owner(f"ALTER ROLE {role} LOGIN")
            fs = AsyncVirtualFileSystem(storage=PostgresStorage(url=driver.set(username=role, password="p"), schema=schema))
            print(driver.drivername, "first write", shown(await settled(fs.write(path="/a.txt", content="a"))))
            await as_owner(
                f"ALTER ROLE {role} NOLOGIN",
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{role}'",
            )
            for i in range(3):
                print(driver.drivername, "read", i, "after the login is withdrawn", shown(await settled(fs.read("/a.txt"))))
            await settled(fs.close())
    finally:
        await as_owner(f"DROP SCHEMA {schema} CASCADE", f"DROP OWNED BY {role}", f"DROP ROLE {role}")


async def lock_window() -> None:
    print("## what waits while a batch delete is held after its reads")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    await as_owner(f"CREATE SCHEMA {schema}")
    fs = AsyncVirtualFileSystem(storage=PostgresStorage(url=ASYNCPG, schema=schema))
    try:
        names = [f"/bulk/{i}.txt" for i in range(500)]
        others = [f"/other/{i}.txt" for i in range(6)]
        await fs.write(entries=[Entry(path=p, content="x") for p in (*names, *others)], parents=True)
        await fs.delete("/other/5.txt")
        held, release = asyncio.Event(), asyncio.Event()

        async def freeze() -> None:
            if not held.is_set():
                held.set()
                await release.wait()

        with seams.installed("delete:post-collect", freeze):
            batch = asyncio.create_task(fs.delete(paths=names))
            await held.wait()
            calls = {
                "delete": fs.delete("/other/0.txt"),
                "restore": fs.restore("/trash/other/5.txt"),
                "move": fs.move("/other/1.txt", "/other/m.txt"),
                "copy": fs.copy("/other/2.txt", "/other/c.txt"),
                "write": fs.write(path="/other/new.txt", content="n"),
                "edit": fs.edit("/other/3.txt", old="x", new="y"),
                "chmod": fs.chmod("/other/4.txt", executable=True),
                "read": fs.read("/other/3.txt"),
                "tree": fs.tree("/"),
                "grep": fs.grep("x"),
            }
            tasks = {name: asyncio.create_task(call) for name, call in calls.items()}
            await asyncio.wait(tasks.values(), timeout=4)
            print({name: "returned" if task.done() else "waits" for name, task in tasks.items()})
            release.set()
            await asyncio.gather(batch, *tasks.values(), return_exceptions=True)
            print({name: shown(task.exception() or task.result())[:60] for name, task in tasks.items()})
    finally:
        await fs.close()
        await as_owner(f"DROP SCHEMA {schema} CASCADE")


async def parents() -> None:
    print("## eight batches of creates under the same 500 directories, each in an order of its own")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    await as_owner(f"CREATE SCHEMA {schema}")
    storage = PostgresStorage(url=ASYNCPG, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    codes: Counter[str] = Counter()

    @event.listens_for(storage.engine.sync_engine, "handle_error")
    def note(context) -> None:
        codes[str(getattr(context.original_exception, "sqlstate", None))] += 1

    try:
        await fs.write(entries=[Entry(path=f"/d/{i:04}", kind="directory") for i in range(500)], parents=True)
        for trial in range(4):

            def batch(k: int) -> list[Entry]:
                order = list(range(500))
                random.Random(trial * 100 + k).shuffle(order)
                return [Entry(path=f"/d/{i:04}/t{trial}k{k}.txt", content="x") for i in order]

            answers = await asyncio.gather(*(fs.write(entries=batch(k)) for k in range(8)), return_exceptions=True)
            print("trial", trial, Counter(shown(a)[:80] for a in answers), "engine errors so far", dict(codes))
    finally:
        await fs.close()
        await as_owner(f"DROP SCHEMA {schema} CASCADE")


async def lost(driver) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    await as_owner(f"CREATE SCHEMA {schema}")
    storage = PostgresStorage(url=driver, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)

    async def end_backends() -> None:
        await as_owner(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            f"WHERE pid <> pg_backend_pid() AND query LIKE '%{schema}%'"
        )

    try:
        await fs.write(path="/a.txt", content="a")
        await end_backends()
        print(driver.drivername, "idle cut, read", shown(await settled(fs.read("/a.txt"))))
        for name in ("write:before-apply", "mutate:before-commit", "mutate:after-commit"):
            tries = [0]

            async def cut(tries=tries) -> None:
                tries[0] += 1
                await end_backends()

            with seams.installed(name, cut):
                print(driver.drivername, "cut at", name, shown(await settled(fs.write(path="/b.txt", content="b"))), "tries", tries[0])
    finally:
        await settled(fs.close())
        await as_owner(f"DROP SCHEMA {schema} CASCADE")


async def sql_ascii() -> None:
    print("## a database made with SQL_ASCII")
    name = f"vfs_p_{uuid4().hex[:8]}"
    await as_owner(f"CREATE DATABASE {name} ENCODING 'SQL_ASCII' TEMPLATE template0 LC_COLLATE 'C' LC_CTYPE 'C'")
    url = ASYNCPG.set(database=name)
    try:
        await as_owner("CREATE EXTENSION vector", url=url)
        fs = AsyncVirtualFileSystem(storage=PostgresStorage(url=url))
        print("write", shown(await settled(fs.write(path="/a.txt", content="é" * 4000))))
        print("read", shown(await settled(fs.read("/a.txt"))))
        print("grep", shown(await settled(fs.grep("é"))))
        for window in ((0, 3), (1, 3), (0, 4)):
            print("read", window, shown(await settled(fs.read("/a.txt", range=window))))
        await settled(fs.close())
    finally:
        await as_owner(f"DROP DATABASE {name} WITH (FORCE)")


async def main() -> None:
    steps = [connects, lock_window, parents, lambda: lost(ASYNCPG), lambda: lost(PSYCOPG), sql_ascii]
    for step in steps:
        try:
            await asyncio.wait_for(step(), timeout=90)
        except Exception as exc:
            print("STEP FAILED", type(exc).__name__, str(exc)[:300])


asyncio.run(main())
