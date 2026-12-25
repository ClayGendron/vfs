"""How many times a drained listing asks each mounted root, and how many it asks at once, at 0b0dbfda. Counts only.

Run from the repository root:
    timeout 200 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import secrets
import sys
from typing import Any

sys.path.insert(0, ".")

from sqlalchemy import event, text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority  # noqa: E402
from vfs.models import Entry  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

SYSTEM = Authority.system()
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


def counting(base: type) -> type:
    class Counted(base):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.roots = 0
            self.others: list[str] = []

        async def stat(self, **kwargs: Any) -> Any:
            self.roots += 1
            return await super().stat(**kwargs)

        async def tree(self, **kwargs: Any) -> Any:
            self.others.append("tree")
            return await super().tree(**kwargs)

        async def glob(self, **kwargs: Any) -> Any:
            self.others.append("glob")
            return await super().glob(**kwargs)

    return Counted


async def drained(fs: Any, verb: str, limit: int, mounted: list[Any], **call: Any) -> tuple[list[str], int, list[int]]:
    for storage in mounted:
        storage.roots, storage.others = 0, []
    rows: list[str] = []
    pages, after = 0, None
    while True:
        page = await getattr(fs, verb)(limit=limit, after=after, authority=SYSTEM, **call)
        assert page.success, page.errors
        pages += 1
        rows += [f"{row.path}:{row.version}" for row in page.rows]
        if (after := page.next_after) is None:
            return rows, pages, [storage.roots for storage in mounted]


async def drains(name: str, make: Any) -> None:
    print(f"\n## {name}")
    mounted = [make("m"), make("n")]
    fs = AsyncVirtualFileSystem(storage=make("root"))
    for index in range(20):
        assert (await fs.write(path=f"/o/f{index:02d}.md", content="x", parents=True, authority=SYSTEM)).success
    for storage, path in zip(mounted, ("/m", "/n"), strict=True):
        await fs.add_mount(storage, path, authority=SYSTEM)
        for index in range(20):
            assert (await fs.write(path=f"{path}/f{index:02d}.md", content="x", authority=SYSTEM)).success
    for verb, limit, call in (
        ("tree", 4, {"path": "/"}),
        ("ls", 2, {"path": "/"}),
        ("ls", 1, {"path": "/"}),
        ("glob", 4, {"pattern": "**"}),
        ("glob", 4, {"pattern": "**/*.md"}),
    ):
        rows, pages, asked = await drained(fs, verb, limit, mounted, **call)
        whole = await getattr(fs, verb)(authority=SYSTEM, **call)
        same = sorted(rows) == sorted(f"{row.path}:{row.version}" for row in whole.rows)
        print(f"- {verb} {call} limit={limit}: pages={pages}, stats of /m and /n={asked}, rows as the unpaged listing={same}")
    seen: list[str] = []
    engine = mounted[0]._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    await mounted[0].stat(path=Path("/"), authority=SYSTEM)
    print(f"- one stat of a mounted root, by the system: {len(seen)} statements")
    seen.clear()
    await mounted[0].stat(path=Path("/"), authority=Authority.anonymous())
    print(f"- one stat of a mounted root, by the anonymous caller: {len(seen)} statements")
    await fs.close()


async def at_once() -> None:
    print("\n## 200 mounts in one directory: the most calls in flight on mounted storages")
    flying, most = 0, 0

    class Slow(BindableStorage):
        async def _fly(self, call: Any) -> Any:
            nonlocal flying, most
            flying += 1
            most = max(most, flying)
            for _ in range(3):
                await asyncio.sleep(0)
            flying -= 1
            return await call

        async def stat(self, **kwargs: Any) -> Any:
            return await self._fly(super().stat(**kwargs))

        async def tree(self, **kwargs: Any) -> Any:
            return await self._fly(super().tree(**kwargs))

    fs = AsyncVirtualFileSystem(storage=BindableStorage())
    for index in range(200):
        await fs.add_mount(Slow(), f"/m{index:03d}")
    for verb, args in (("ls", ("/",)), ("tree", ("/",)), ("glob", ("/*",))):
        most = 0
        answer = await getattr(fs, verb)(*args)
        shown = sum(1 for row in answer.rows if str(row.path).startswith("/m") and row.path != "/mcp")
        print(f"- {verb}: mount points shown={shown}, most in flight={most}")


async def main() -> None:
    print("# What a page asks of the mounted roots, at `0b0dbfda`")
    await drains("SQLite in memory", lambda _name: counting(InMemoryStorage)())
    schemas = {name: f"vfs_p_{secrets.token_hex(4)}" for name in ("root", "m", "n")}
    admin = create_async_engine(URL)
    async with admin.begin() as conn:
        for schema in schemas.values():
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        await drains("Postgres 16", lambda name: counting(DatabaseStorage)(url=URL, schema=schemas[name]))
    finally:
        async with admin.begin() as conn:
            for schema in schemas.values():
                await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()
    await at_once()


asyncio.run(main())
