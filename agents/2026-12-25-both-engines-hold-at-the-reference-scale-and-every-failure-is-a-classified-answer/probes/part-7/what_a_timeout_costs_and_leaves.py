"""Statements with and without a timeout, and what a cancelled late call leaves on each engine. Counts and states only.

Run from the repository root, on a copy of `src/` that carries the trial patch of this directory:
    PYTHONPATH=<copy>/src timeout 200 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys
import tempfile
from typing import Any

sys.path.insert(0, os.getcwd())

from sqlalchemy import event, text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

SYSTEM = Authority.system()
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
VERBS = (
    ("ls", ("/",), {}),
    ("tree", ("/",), {}),
    ("tree", ("/",), {"limit": 20}),
    ("glob", ("**/*.md",), {}),
    ("glob", ("*.md",), {"paths": ("/m", "/n/f0.md")}),
    ("grep", ("hay",), {}),
    ("search", ("hay",), {}),
)


async def counted(make: Any, timeout: float | None) -> dict[str, int]:
    storages = [make(name) for name in ("root", "m", "n")]
    fs = AsyncVirtualFileSystem(storage=storages[0], mount_timeout=timeout)
    for storage, path in zip(storages[1:], ("/m", "/n"), strict=True):
        await fs.add_mount(storage, path, authority=SYSTEM)
        for index in range(3):
            assert (await fs.write(path=f"{path}/f{index}.md", content="hay\n", authority=SYSTEM)).success
    seen: list[str] = []
    for storage in storages:
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    counts = {}
    for name, args, kwargs in VERBS:
        for _ in range(2):  # the second call counts, so a first touch or a refresh of statistics does not
            seen.clear()
            found = await getattr(fs, name)(*args, authority=SYSTEM, **kwargs)
            assert found.success, found.errors
        counts[f"{name} {args[0]} {kwargs or ''}".rstrip()] = len(seen)
    await asyncio.wait_for(fs.close(), 60)
    return counts


async def same_counts(name: str, make: Any) -> None:
    print(f"\n## {name}: statements of one call, no limit and a limit of 60 s\n")
    none, some = await counted(make, None), await counted(make, 60)
    for call, number in none.items():
        print(f"- {call}: {number} and {some[call]}")


async def late(name: str, make: Any, hold: Any, release: Any) -> None:
    print(f"\n## {name}: a mount whose one connection, or whose tables, another transaction holds\n")
    root, held = make("late_root"), make("late_m")
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(held, "/m", authority=SYSTEM)
    assert (await fs.write(path="/m/a.md", content="hay\n", authority=SYSTEM)).success
    assert (await fs.write(path="/b.md", content="hay\n", authority=SYSTEM)).success
    assert (await fs.grep("hay", authority=SYSTEM)).success
    await fs.update_mount("/m", timeout=2.0, authority=SYSTEM)
    token = await hold()
    found = await fs.grep("hay", authority=SYSTEM)
    print(f"- grep: success={found.success} rows={[str(r.path) for r in found.rows]}", end=" ")
    print(f"errors={[(e.kind.value, e.severity.value, str(e.path)) for e in found.errors]}")
    print(f"- late calls still unwinding when the answer came: {len(fs._late.tasks)}")
    again = await fs.grep("hay", authority=SYSTEM)
    print(f"- the next grep: errors={[(e.kind.value, sorted(e.data)) for e in again.errors]}")
    await release(token)
    if fs._late.tasks:
        await asyncio.wait(tuple(fs._late.tasks), timeout=30)
    print(f"- after the lock is let go: late calls left={len(fs._late.tasks)}", end=", ")
    print(f"connections checked out={getattr(held._host.engine.pool, 'checkedout', lambda: 'one shared')()}")
    alone = await fs.read("/m/a.md", authority=SYSTEM)
    print(f"- a read that names the mount alone: success={alone.success}, the file is whole={alone.rows[0].content == 'hay' + chr(10)}")
    still = await fs.grep("hay", authority=SYSTEM)
    print(f"- a grep after it, inside the timeout: errors={[e.kind.value for e in still.errors]}")
    await fs.update_mount("/m", timeout=60, authority=SYSTEM)
    back = await fs.grep("hay", authority=SYSTEM)
    print(f"- a grep after update_mount(timeout=60): rows={sorted(str(r.path) for r in back.rows)} errors={len(back.errors)}")
    await asyncio.wait_for(fs.close(), 60)


async def main() -> None:
    print("# What a timeout costs, and what a late call leaves, on the trial")
    with tempfile.TemporaryDirectory() as folder:
        number = iter(range(100))

        def files(label: str) -> DatabaseStorage:
            return DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/{label}_{next(number)}.db")

        await same_counts("SQLite", files)
        kept: dict[str, InMemoryStorage] = {}

        def named(label: str) -> InMemoryStorage:
            kept[label] = InMemoryStorage()
            return kept[label]

        async def hold_turn() -> Any:
            session = kept["late_m"]._host.session_factory()
            await session.__aenter__()
            return session

        async def free_turn(session: Any) -> None:
            await session.__aexit__(None, None, None)

        await late("SQLite in memory", named, hold_turn, free_turn)
    admin = create_async_engine(URL)
    schemas: list[str] = []
    latest: dict[str, str] = {}

    async def prepared() -> None:
        async with admin.begin() as conn:
            for _ in range(8):
                schemas.append(f"vfs_p_{secrets.token_hex(4)}")
                await conn.execute(text(f"CREATE SCHEMA {schemas[-1]}"))

    try:
        await prepared()
        free = iter(tuple(schemas))

        def schema(label: str) -> DatabaseStorage:
            latest[label] = next(free)
            return DatabaseStorage(url=URL, schema=latest[label])

        async def hold_table() -> Any:
            conn = await admin.connect()
            tables = await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = :s"), {"s": latest["late_m"]}
            )
            for table in tables.scalars().all():
                await conn.execute(text(f'LOCK TABLE {latest["late_m"]}."{table}" IN ACCESS EXCLUSIVE MODE'))
            return conn

        async def free_table(conn: Any) -> None:
            await conn.rollback()
            await conn.close()

        await same_counts("Postgres 16", schema)
        await late("Postgres 16", schema, hold_table, free_table)
    finally:
        async with admin.begin() as conn:
            for name in schemas:
                await conn.execute(text(f"DROP SCHEMA {name} CASCADE"))
        await admin.dispose()


asyncio.run(main())
