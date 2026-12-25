"""What the tree at 0b0dbfda answers on SQLite for the sources of this plan. Prints states and counts, never seconds.

    timeout 240 uv run python part_1_what_sqlite_answers_today.py
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as OsPath

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage

ANN = Authority.of(Principal("ann"))


def spy(storage) -> list[str]:
    seen: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        seen.append(statement)

    return seen


def verbs(seen: list[str]) -> int:
    skip = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK", "ANALYZE")
    return sum(1 for s in seen if not s.lstrip().upper().startswith(skip) and "sqlite_stat1" not in s)


async def times_and_revisions() -> None:
    print("## a grant's time and revision")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.mkdir("/docs")
    system = Authority.system()
    given = (await fs.grant("/docs", "ann", "read", authority=system)).grants[0]
    listed = [g for g in (await fs.grants("/docs", authority=system)).grants if g.principal_id == "ann"][0]
    print("grant  tz", given.granted_at.tzinfo, "revision", given.revision)
    print("grants tz", listed.granted_at.tzinfo, "revision", listed.revision)
    wrote = (await fs.write(path="/docs/a.txt", content="a")).rows[0]
    row = (await fs.stat("/docs/a.txt")).rows[0]
    print("write fields with a time:", {k: v for k, v in wrote.model_dump().items() if k.endswith("_at")})
    print("stat updated_at tz", getattr(row.updated_at, "tzinfo", "no field"))
    await fs.close()


async def surrogate() -> None:
    print("## a name that holds an unpaired surrogate")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for label, call in {
        "write": lambda: fs.write(path="/a\ud800.txt", content="x"),
        "read": lambda: fs.read("/a\ud800.txt"),
        "write body": lambda: fs.write(path="/ok.txt", content="x\ud800"),
        "glob": lambda: fs.glob("/a\ud800*"),
        "grep": lambda: fs.grep("a\ud800"),
        "grant": lambda: fs.grant("/", "b\ud800", "read", authority=Authority.system()),
    }.items():
        try:
            answer = await call()
            print(label, "answered", answer.success, [str(e.kind) for e in answer.errors])
        except BaseException as exc:
            print(label, "RAISED", type(exc).__name__)
    await fs.close()


async def moves(root: OsPath) -> None:
    print("## statements a batch sends, by verb and size")
    for size in (50, 100, 200):
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{root}/m{size}.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        await fs.mkdir("/a")
        await fs.mkdir("/b")
        counts = {}
        seen = spy(storage)

        async def counted(name: str, call) -> None:
            seen.clear()
            answer = await call
            counts[name] = (verbs(seen), answer.success)

        await counted("write", fs.write(entries=[Entry(path=f"/a/{i}.txt", content="x") for i in range(size)]))
        await counted("copy", fs.copy(copies=[(f"/a/{i}.txt", f"/b/c{i}.txt") for i in range(size)]))
        await counted("move", fs.move(moves=[(f"/a/{i}.txt", f"/b/{i}.txt") for i in range(size)]))
        await counted("chmod", fs.chmod(paths=[f"/b/{i}.txt" for i in range(size)], executable=True))
        await counted("delete", fs.delete(paths=[f"/b/{i}.txt" for i in range(size)]))
        await counted("restore", fs.restore(paths=[f"/trash/b/{i}.txt" for i in range(size)]))
        await counted("mkdirs", fs.write(entries=[Entry(path=f"/d{i}", kind="directory") for i in range(size)]))
        print(size, counts)
        await fs.close()


async def attached(root: OsPath) -> None:
    print("## a mount in an attached schema")
    tenant = root / "tenant.db"
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{root}/main.db", schema="tenant")

    @event.listens_for(storage.engine.sync_engine, "connect")
    def attach(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute(f"ATTACH DATABASE '{tenant}' AS tenant")
        cursor.close()

    fs = AsyncVirtualFileSystem(storage=storage)
    print("write", (await fs.write(path="/a.txt", content="a")).success)
    async with storage.engine.connect() as conn:
        for name in ("main", "tenant"):  # tenant holds the mount
            for setting in ("page_size", "cache_size", "mmap_size", "journal_mode"):
                print(name, setting, (await conn.exec_driver_sql(f"PRAGMA {name}.{setting}")).scalar())
    await fs.close()


async def shared_memory() -> None:
    print("## two storages on one shared-memory database")
    url = "sqlite+aiosqlite:///file:probe9?mode=memory&cache=shared&uri=true"
    keep = sqlite3.connect("file:probe9?mode=memory&cache=shared", uri=True)
    two = [AsyncVirtualFileSystem(storage=DatabaseStorage(url=url)) for _ in range(2)]
    for i, fs in enumerate(two):
        try:
            answer = await fs.write(path=f"/first{i}.txt", content="x")
            print("first write", i, answer.success, [str(e.kind) for e in answer.errors], answer.error_message)
        except Exception as exc:
            print("first write", i, "RAISED", type(exc).__name__, str(exc)[:120])
    answers = await asyncio.gather(*(two[i % 2].write(path=f"/w{i}.txt", content="x") for i in range(8)), return_exceptions=True)
    print("eight at once:", [getattr(a, "success", type(a).__name__) for a in answers])
    for fs in two:
        await fs.close()
    keep.close()


class Slow(InMemoryStorage):
    """A mounted storage whose reads never answer."""

    stuck = False

    async def stat(self, **kwargs):
        if self.stuck:
            await asyncio.Event().wait()
        return await super().stat(**kwargs)


class Counting(InMemoryStorage):
    """A mounted storage that counts its stats."""

    stats = 0

    async def stat(self, **kwargs):
        self.stats += 1
        return await super().stat(**kwargs)


async def mounts() -> None:
    print("## a stuck mount, and the stats of a drained tree")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.write(path="/r.txt", content="r")
    slow = Slow()
    await fs.add_mount(slow, "/slow")
    slow.stuck = True
    try:
        answer = await asyncio.wait_for(fs.ls("/"), timeout=2)
        print("ls / answered", len(answer.rows))
    except TimeoutError:
        print("ls / gave no answer within the probe's bound")
    slow.stuck = False
    await fs.close()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for i in range(5):
        await fs.write(path=f"/o/f{i}", content="x", parents=True)
    children = [Counting(), Counting()]
    for name, child in zip(("m", "n"), children, strict=True):
        await fs.add_mount(child, f"/{name}")
        for i in range(5):
            await fs.write(path=f"/{name}/f{i}", content="x")
    for child in children:
        child.stats = 0
    pages, after = 0, None
    while True:
        page = await fs.tree("/", limit=4, after=after)
        pages += 1
        after = page.next_after
        if after is None:
            break
    print("tree drained in", pages, "pages; stats of the two mounted roots:", [c.stats for c in children])
    await fs.close()


async def deleted_rows(root: OsPath) -> None:
    print("## a named caller's tree beside deleted rows at one path (SQLite progress ticks of 100 steps)")
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{root}/t.db")
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    @event.listens_for(storage.engine.sync_engine, "connect")
    def count(connection, _record) -> None:
        connection.run_async(lambda driver: driver.set_progress_handler(tick, 100))

    fs = AsyncVirtualFileSystem(storage=storage)
    system = Authority.system()
    await fs.mkdir("/p", authority=system)
    await fs.write(path="/p/keep.txt", content="k", authority=system)
    await fs.grant("/p", "ann", "read_write", authority=system)
    for posture in ("open", "closed"):
        if posture == "closed":
            await fs.set_posture("/", "none", authority=system)
        for more in (0, 300, 600):
            for _ in range(more):
                await fs.write(path="/p/f.txt", content="x", authority=system)
                await fs.delete("/p/f.txt", authority=system)
            for verb in ("tree", "ls"):
                await getattr(fs, verb)("/p", authority=ANN)
                ticks[0] = 0
                answer = await getattr(fs, verb)("/p", authority=ANN)
                print(posture, verb, "deleted since the last line", more, "rows", len(answer.rows), "ticks", ticks[0])
    await fs.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as name:
        root = OsPath(name)
        for step in (
            times_and_revisions(),
            surrogate(),
            moves(root),
            attached(root),
            shared_memory(),
            mounts(),
            deleted_rows(root),
        ):
            try:
                await step
            except Exception as exc:
                print("STEP FAILED", type(exc).__name__, str(exc)[:300])


asyncio.run(main())
