"""Run the calls the notebook guide and the pipeline guide would show, and print what each meets.

With the word ``postgres`` it runs the notebook's loop cases on the server of the ground rules, in a schema of its own.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import warnings
from itertools import islice
from uuid import uuid4

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, PostgresStorage, SQLiteStorage, VirtualFileSystem

SERVER = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()


def line(title: str, what: object) -> None:
    print(f"- {title}: {what}")


def met(call) -> str:
    try:
        return f"served, {call()!r}"[:200]
    except BaseException as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"[-160:]


async def met_async(awaitable) -> str:
    try:
        return f"served, {await awaitable!r}"[:200]
    except BaseException as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"[-160:]


async def under_a_running_loop() -> None:
    print("\n## A cell, whose loop is running\n")
    fs = VirtualFileSystem()
    with warnings.catch_warnings(record=True) as heard:
        warnings.simplefilter("always")
        fs.write(path="/a.md", content="one\n")
        fs.read("/a.md")
    line("plain face, two calls, warnings heard", [(w.category.__name__, str(w.message)) for w in heard])
    line("`await` on the plain face", await met_async_of(lambda: fs.read("/a.md")))
    fs.close()
    line("plain face after close", fs.read("/a.md").errors[0].message)
    afs = AsyncVirtualFileSystem()
    line("async face with `await`", str(await afs.write(path="/a.md", content="one\n")).splitlines()[0])
    made = afs.read("/a.md")
    line("`asyncio.run` in a cell", met(lambda: asyncio.run(made)))
    made.close()
    forgot = afs.read("/a.md")
    line("async face with no `await`", type(forgot).__name__)
    forgot.close()
    await afs.close()


async def met_async_of(call) -> str:
    try:
        await call()
        return "served"
    except BaseException as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"


def two_loops(make) -> None:
    fs = AsyncVirtualFileSystem(storage=make())
    first = asyncio.run(fs.write(path="/a.md", content="one\n", authority=SYSTEM))
    line("first `asyncio.run`", first.success)

    async def again() -> str:
        answer = await fs.read("/a.md", authority=SYSTEM)
        return f"success={answer.success} errors={[(str(e.kind), e.message) for e in answer.errors]}"

    line("second `asyncio.run` on the same file system", met(lambda: asyncio.run(again())))


def batches(source, size):
    source = iter(source)
    while batch := list(islice(source, size)):
        yield batch


def pipeline(folder: str) -> None:
    print("\n## A pipeline\n")
    storage = SQLiteStorage(path=f"{folder}/p.db")
    fs = VirtualFileSystem(storage=storage)
    sent = []
    records = ((f"/tickets/2026/{n:05d}.md", f"ticket {n} refund\n") for n in range(2_000))
    fs.stat("/", authority=SYSTEM)
    event.listen(storage.engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2]))
    for number, batch in enumerate(batches(records, 1_000)):
        sent.clear()
        entries = (Entry(path=path, content=content) for path, content in batch)
        done = fs.write(entries, parents=True, request_key=f"tickets-{number}", authority=SYSTEM)
        line(f"batch {number} of 1,000 from a generator", f"{done} (statements {len(sent)})")
    small = [Entry(path=f"/tickets/2027/{n}.md", content="x\n") for n in range(10)]
    sent.clear()
    fs.write(small, parents=True, request_key="small", authority=SYSTEM)
    line("a batch of 10, statements", len(sent))
    again = fs.write(small, parents=True, request_key="small", authority=SYSTEM)
    line("the same batch and key again", (again.success, [(str(e.kind), str(e.severity)) for e in again.errors], again.rows[0].version))
    other = fs.write(small[:5], parents=True, request_key="small", authority=SYSTEM)
    line("another batch under that key", (other.success, [(str(e.kind), e.message) for e in other.errors]))
    anonymous = fs.write(small, parents=True, request_key="k")
    line("a key with no caller named", (anonymous.success, [(str(e.kind), e.message) for e in anonymous.errors]))
    bad = [Entry(path="/tickets/ok.md", content="x"), Entry(path="/tickets/2026", content="x")]
    refused = fs.write(bad, authority=SYSTEM)
    line("one bad entry", (refused.success, [(e.path, str(e.kind), e.retryable) for e in refused.failures], fs.stat("/tickets/ok.md", authority=SYSTEM).success))
    unchanged = fs.write(small, authority=SYSTEM)
    line("the same bodies with no key", str(unchanged).splitlines()[0])
    fs.close()


async def on_postgres() -> str:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    engine = create_async_engine(SERVER)
    async with engine.begin() as made:
        await made.execute(text(f"CREATE SCHEMA {schema}"))
    await engine.dispose()
    return schema


async def drop(schema: str) -> None:
    engine = create_async_engine(SERVER)
    async with engine.begin() as dropped:
        await dropped.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    await engine.dispose()


if sys.argv[1:] == ["postgres"]:
    print("\n## One async file system under two loops, on Postgres\n")
    schema = asyncio.run(on_postgres())
    try:
        two_loops(lambda: PostgresStorage(url=SERVER, schema=schema))
    finally:
        asyncio.run(drop(schema))
else:
    asyncio.run(under_a_running_loop())
    print("\n## One async file system under two loops, in memory\n")
    two_loops(InMemoryStorage)
    with tempfile.TemporaryDirectory() as folder:
        print("\n## One async file system under two loops, on a SQLite file\n")
        two_loops(lambda: SQLiteStorage(path=f"{folder}/l.db"))
        pipeline(folder)
