"""What the storage's passes answer without an index, beside a rival, and when the storage closes under them;
what one question of rights over a page of paths costs; and a pass run as the plan's methods would, from both faces."""

from __future__ import annotations

import asyncio
import sys
import tempfile

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, PostgresStorage, Principal, SQLiteStorage
from vfs import VirtualFileSystem
from vfs.paths import Path
from vfs.storage.backends.database.seams import installed

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))


def said(result) -> str:  # noqa: ANN001
    return f"success={result.success} {[(e.kind.value, e.retryable, e.message[:110]) for e in result.errors]}"


async def passes() -> None:
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=f"{folder}/a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        await fs.write([Entry(path=f"/f{i}.md", content="alpha\n") for i in range(3)], authority=SYSTEM)
        print(f"- refresh before any rebuild: {said(await storage.refresh())}")
        rival = []

        async def meet() -> None:
            rival.append(await storage.rebuild())
            rival.append(await fs.write(path="/new.md", content="beta\n", authority=SYSTEM))

        with installed("rebuild:before-publish", meet):
            print(f"- the pass that holds the lease: {said(await storage.rebuild())}")
        print(f"- a rival pass meanwhile: {said(rival[0])}")
        print(f"- a write meanwhile: {said(rival[1])}")
        await fs.write(path="/f9.md", content="gamma\n", authority=SYSTEM)
        closing = []

        async def close() -> None:
            closing.append(asyncio.create_task(fs.close()))
            await asyncio.sleep(0.05)

        with installed("rebuild:before-publish", close):
            try:
                print(f"- a pass the close overtook: {said(await storage.rebuild())}")
            except BaseException as exc:  # noqa: BLE001
                print(f"- a pass the close overtook RAISED {type(exc).__name__}: {str(exc)[:120]}")
        await closing[0]


async def question(storage) -> None:  # noqa: ANN001
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.write([Entry(path="/open/a.md", content="x\n")], parents=True, authority=SYSTEM)
    sent: list[str] = []
    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2]))
    for count in (1, 100, 4096):
        paths = [Path(f"/open/d{i // 16}/f{i}.md") for i in range(count)]
        await storage.rungs_at(paths=paths, authority=ANN)
        sent.clear()
        answer = await storage.rungs_at(paths=paths, authority=ANN)
        print(f"- rungs_at over {count} paths: {len(sent)} statements, {len(answer.rungs)} answered")
    sent.clear()
    await storage.rungs_at(paths=[Path("/open/a.md")], authority=SYSTEM)
    print(f"- rungs_at for the system actor: {len(sent)} statements")
    await fs.close()


def sync_face() -> None:
    storage = InMemoryStorage()
    fs = VirtualFileSystem(storage=storage)
    fs.write([Entry(path="/a.md", content="alpha\n")], authority=SYSTEM)

    async def run():  # noqa: ANN202
        return (await storage.rebuild()).with_mount("/")

    print(f"- the pass sent to the sync face's own loop, in memory: {said(fs._await('rebuild', run))}")
    fs.close()


async def postgres() -> None:
    schema = "vfs_p_" + sys.argv[1]
    from sqlalchemy import text  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import create_async_engine  # noqa: PLC0415

    url = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        await question(PostgresStorage(url=url, schema=schema))
    finally:
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


print("# What a pass answers when it may not run, and what the question of rights costs\n")
print("Output of this probe at `0b0dbfda`.\n\n## A pass on a SQLite file\n")
asyncio.run(passes())
print("\n## The question of rights, SQLite\n")
asyncio.run(question(InMemoryStorage()))
print("\n## The question of rights, Postgres 16.16\n")
asyncio.run(postgres())
print("\n## The sync face\n")
sync_face()
