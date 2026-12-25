"""What SQLite answers for the cases of part 3: attached settings, shared memory, a held writer, a lost connection.

    timeout 300 uv run python what_sqlite_answers.py

Prints settings, kinds and counts, never seconds. Every store is in memory or in a temporary directory.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path as File

from sqlalchemy import event

import prototype
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage, seams

DATABASE_SCOPED = ("page_size", "journal_mode", "synchronous", "cache_size", "mmap_size")


def shown(answer) -> str:
    return "served" if not answer.errors else str([(str(e.kind), e.retryable, e.message[-90:]) for e in answer.errors])


def file(name: str) -> dict:
    return {"entries": [Entry(path=Path(name), content="x")]}


async def attached(prototyped: bool) -> None:
    print(f"## a mount in an attached schema, {'settings sent with the schema' if prototyped else 'today'}")
    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/main.db", schema="tenant")

        def attach(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute(f"ATTACH DATABASE '{folder}/tenant.db' AS tenant")
            cursor.close()

        event.listen(storage.engine.sync_engine, "connect", attach)
        sent = []
        if prototyped:

            def once(connection, record, _proxy) -> None:
                if record.info.get("settled"):
                    return
                record.info["settled"] = True
                cursor = connection.cursor()
                for pragma in ('PRAGMA "tenant".synchronous = FULL', 'PRAGMA "tenant".mmap_size = 8589934592', 'PRAGMA "tenant".cache_size = -262144'):
                    sent.append(pragma)
                    cursor.execute(pragma)
                cursor.close()

            event.listen(storage.engine.sync_engine, "checkout", once, insert=True)

            async def file_settings() -> None:
                async with storage._host.session_factory() as session:
                    conn = await session.connection(execution_options={"vfs_no_begin": True})
                    for schema in ('"main"', '"tenant"'):
                        await conn.exec_driver_sql(f"PRAGMA {schema}.page_size = 16384")
                        await conn.exec_driver_sql(f"PRAGMA {schema}.journal_mode = WAL")

            storage._host.apply_file_settings = file_settings
        print("first touch", shown(await storage.first_touch()))
        for n in range(3):
            assert (await storage.write(**file(f"/{n}.txt"))).success
        async with storage.engine.connect() as conn:
            for name in ("main", "tenant"):
                values = {s: (await conn.exec_driver_sql(f"PRAGMA {name}.{s}")).scalar_one() for s in DATABASE_SCOPED}
                print(name, values)
        if prototyped:
            print("settings sent to tenant over the calls", Counter(sent))
        await storage.close()


async def never_attached() -> None:
    print("## a schema nobody attached")
    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/main.db", schema="tenant")
        print("today", shown(await storage.first_touch()))
        await storage.close()


async def shared(url: str) -> None:
    print("## two storages on", url)
    first, second = DatabaseStorage(url=url), DatabaseStorage(url=url)
    print("first touch of the first", shown(await first.first_touch()))
    print("first touch of the second", shown(await second.first_touch()))
    answers = await asyncio.gather(*(s.write(**file(f"/{n}{i}.txt")) for i in range(4) for n, s in (("a", first), ("b", second))))
    for name, own in (("first", answers[::2]), ("second", answers[1::2])):
        print(name, Counter("served" if a.success else str(a.errors[0].kind) for a in own))
    print("one file seen by the other", shown(await second.stat(path=Path("/a0.txt"))))
    await first.close()
    print("the second once the first is closed", shown(await second.write(**file("/later.txt"))))
    await second.close()


async def held() -> None:
    print("## a write while another process's writer never lets go, the wait cut to nothing")
    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/a.db")
        await storage.first_touch()
        begins = []

        @event.listens_for(storage.engine.sync_engine, "checkout")
        def impatient(connection, _record, _proxy) -> None:
            connection.cursor().execute("PRAGMA busy_timeout = 0")

        @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
        def begun(_c, _k, statement, *_rest) -> None:
            begins.append(statement) if statement.startswith("BEGIN IMMEDIATE") else None

        rival = sqlite3.connect(f"{folder}/a.db", isolation_level=None)
        rival.execute("BEGIN IMMEDIATE")
        print(shown(await storage.write(**file("/late.txt"))), "attempts", len(begins))
        print("a read beside it", shown(await storage.stat(path=Path("/"))))
        rival.close()
        await storage.close()


async def lost(url: str) -> None:
    print("## the driver's connection closed under a write,", "in memory" if url.endswith("//") else "in a file")
    storage = DatabaseStorage(url=url)
    await storage.write(**file("/before.txt"))
    cuts, tries, seen = [1], [0], []
    sessions = storage._host.session_factory

    def opened():
        tries[0] += 1
        return sessions()

    storage._host.session_factory = opened

    async def cut() -> None:
        if cuts[0]:
            cuts[0] = 0
            await seen[-1]._connection.close()

    @event.listens_for(storage.engine.sync_engine, "checkout")
    def note(connection, _record, _proxy) -> None:
        seen.append(connection)

    with seams.installed("write:before-apply", cut):
        print("the write", shown(await storage.write(**file("/after.txt"))), "attempts", tries[0])
    print("the next call finds the file written before", shown(await storage.stat(path=Path("/before.txt"))))
    await storage.close()


async def main() -> None:
    await attached(False)
    await attached(True)
    await never_attached()
    await shared("sqlite+aiosqlite:///file::memory:?cache=shared&uri=true")
    await shared("sqlite+aiosqlite:///file:held?mode=memory&cache=shared&uri=true")
    await shared("sqlite+aiosqlite:///file:/memx?vfs=memdb&uri=true")
    await shared("sqlite+aiosqlite:///file::memory:?uri=true")
    await held()
    with tempfile.TemporaryDirectory() as folder:
        await lost("sqlite+aiosqlite://")
        await lost(f"sqlite+aiosqlite:///{File(folder) / 'a.db'}")
        prototype.install()
        print("# under the prototype")
        await lost("sqlite+aiosqlite://")
        await lost(f"sqlite+aiosqlite:///{File(folder) / 'b.db'}")


asyncio.run(main())
