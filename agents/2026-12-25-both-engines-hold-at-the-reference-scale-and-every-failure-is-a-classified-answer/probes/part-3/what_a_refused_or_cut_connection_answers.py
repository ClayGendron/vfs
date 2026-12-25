"""What each way of refusing or cutting a Postgres connection answers, on the tree and under the prototype.

    timeout 500 uv run python what_a_refused_or_cut_connection_answers.py today
    timeout 500 uv run python what_a_refused_or_cut_connection_answers.py prototype

Prints the kind, the flag, the engine's code and the number of attempts, never seconds. It makes one role and one
schema for each driver, with a random suffix, and drops them.
"""

from __future__ import annotations

import asyncio
import sys
from uuid import uuid4

import asyncpg
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.util.concurrency import await_only

import prototype
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams
from vfs.storage.backends.postgres import PostgresStorage

OWNER = make_url("postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")


async def as_owner(*statements: str) -> None:
    engine = create_async_engine(OWNER, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        for statement in statements:
            await conn.execute(text(statement))
    await engine.dispose()


async def answered(call) -> str:
    try:
        answer = await asyncio.wait_for(call, 60)
    except Exception as exc:
        return f"RAISED {type(exc).__module__}.{type(exc).__name__}: {str(exc)[:70]!r}"
    if answer is None:
        return "None"
    errors = getattr(answer, "errors", None)
    errors = [answer] if errors is None else errors
    return "served" if not errors else "; ".join(
        f"{e.kind} retryable={e.retryable} {(e.data or {}).get('vfs.engine_error')} {e.message[:110]!r}" for e in errors
    )


def file(name: str, content: str = "x") -> dict:
    return {"entries": [Entry(path=Path(name), content=content)]}


def counted(storage: PostgresStorage) -> list[int]:
    """The sessions the storage's attempts open from now on, first touch being over."""
    sessions, tries = storage._host.session_factory, [0]

    def opened():
        tries[0] += 1
        return sessions()

    storage._host.session_factory = opened
    return tries


async def on(driver: str) -> None:
    tail = uuid4().hex[:8]
    role, schema = f"vfs_r_{tail}", f"vfs_p_{tail}"
    await as_owner(f"CREATE ROLE {role} LOGIN PASSWORD 'p'", f"CREATE SCHEMA {schema} AUTHORIZATION {role}")
    url = OWNER.set(drivername=driver, username=role, password="p")
    end = f"SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE usename = '{role}'"

    def storage(at=url, **arguments) -> PostgresStorage:
        return PostgresStorage(url=at, schema=schema, engine_arguments=arguments or None)

    def say(what: str, answer: str) -> None:
        print(f"{driver.split('+')[1]:8} {what}: {answer}")

    try:
        refused = {
            "a wrong password": storage(url.set(password="no")),
            "a missing database": storage(url.set(database="vfs_absent")),
            "a port nobody listens on": storage(url.set(port=1)),
            "a host with no address": storage(url.set(host="no-such-host.invalid")),
            "an argument the driver does not know": storage(connect_args={"nonsense": 1}),
            "a value the driver refuses": storage(url.update_query_dict({"ssl" if "asyncpg" in driver else "sslmode": "sideways"})),
        }
        for what, mount in refused.items():
            say(what, await answered(mount.write(**file("/a.txt"))))
            if what == "a wrong password":
                say(f"{what}, install_extensions", await answered(mount._host.install_extensions()))
            await mount.close()
        # A pool the application made: its creator opens the connections, and do_connect is never sent.
        bad = create_async_engine(url.set(password="no"))
        mount = storage(pool=bad.sync_engine.pool)
        say("a wrong password in a pool the application made", await answered(mount.write(**file("/a.txt"))))
        await mount.close()

        mount = storage()
        say("first write", await answered(mount.write(**file("/a.txt"))))
        tries = counted(mount)
        await as_owner(end)
        say("an idle cut, then a read", f"{await answered(mount.stat(path=Path('/a.txt')))}, attempts {tries[0]}")
        await as_owner(end)
        tries[0] = 0
        say("an idle cut, then a write", f"{await answered(mount.write(**file('/b.txt')))}, attempts {tries[0]}")

        for cuts in (1, 9):
            left = [cuts]

            async def cut(left=left) -> None:
                if left[0]:
                    left[0] -= 1
                    await as_owner(end)

            tries[0] = 0
            with seams.installed("write:before-apply", cut):
                say(f"{cuts} cut(s) before the statement", f"{await answered(mount.write(**file(f'/c{cuts}.txt')))}, attempts {tries[0]}")
        left = [1]

        async def cut_once() -> None:
            if left[0]:
                left[0] = 0
                await as_owner(end)

        tries[0] = 0
        with seams.installed("mutate:before-commit", cut_once):
            say("a cut before the commit", f"{await answered(mount.write(**file('/d.txt')))}, attempts {tries[0]}")

        if "asyncpg" in driver:
            real, left = asyncpg.Connection.copy_records_to_table, [1]

            async def cut_copy(self, *args, **kwargs):
                if left[0]:
                    left[0] = 0
                    await as_owner(end)
                return await real(self, *args, **kwargs)

            asyncpg.Connection.copy_records_to_table = cut_copy
            tries[0] = 0
            say("a cut inside the COPY of a bulk insert", f"{await answered(mount.write(**file('/e.txt')))}, attempts {tries[0]}")
            asyncpg.Connection.copy_records_to_table = real

        # The connection is made and is cut before the dialect has set it up.
        fresh = storage()
        left = [1]

        def cut_new(_connection, _record) -> None:
            if left[0]:
                left[0] = 0
                await_only(as_owner(end))

        event.listen(fresh.engine.sync_engine, "connect", cut_new, insert=True)
        say("a cut while a new connection is set up", await answered(fresh.write(**file("/f.txt"))))
        await fresh.close()

        table = mount._host.tables.entry.fullname
        await as_owner(f"ALTER TABLE {table} OWNER TO vfs")
        say("a table's rights withdrawn under a verb", await answered(mount.stat(path=Path("/a.txt"))))
        await as_owner(f"ALTER ROLE {role} NOLOGIN", end)
        for n in (1, 2):
            tries[0] = 0
            say(f"the login withdrawn, call {n}", f"{await answered(mount.stat(path=Path('/a.txt')))}, attempts {tries[0]}")
        await mount.close()
    finally:
        await as_owner(f"DROP SCHEMA {schema} CASCADE", f"DROP OWNED BY {role}", f"DROP ROLE {role}")


async def main() -> None:
    for driver in ("postgresql+asyncpg", "postgresql+psycopg"):
        await on(driver)


if sys.argv[1] == "prototype":
    prototype.install()
asyncio.run(main())
