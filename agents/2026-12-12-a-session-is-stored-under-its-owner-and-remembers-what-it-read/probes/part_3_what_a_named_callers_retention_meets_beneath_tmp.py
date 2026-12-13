"""What a named caller's retention pass on an open root meets once a posture row and a deleted file stand beneath /tmp.

Run from the repository root, with the scratch Postgres up:

    uv run --no-sync python <this file>

It runs on SQLite in memory and on Postgres, in a schema of its own that it drops, with a trash
retention of 0 days, so every deleted row is expired at once. The system authority makes
``/tmp/ann/s1`` and sets everyone at ``none`` at ``/tmp``, which stands in for the posture row
``make_session_folder`` writes, and deletes a file inside the folder, which stands in for a
session's own delete. ``ann`` is a named caller on the default open root and runs
``fs.destroy("/.vfs/trash")``, the retention pass, after each step.

Three designs, each a patch of this process alone; nothing of ``src/`` is changed:

- dev as it is.
- the review's fix: ``posture_below_open`` leaves out the posture row at ``/tmp``.
- the fix decided: the same, and the two reads of expired roots a named caller's pass sends, the
  plan's and the slice's, leave out a root beneath ``/tmp``, so its pass neither destroys nor is
  refused by a session's deleted file.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import and_, not_, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.storage.backends.database import retention, trash
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
URL = "postgresql+psycopg://postgres@/vfs?host=/var/run/postgresql&port=15419"
SCHEMA = "amend_part_3_retention"

_ORIGINAL_BELOW_OPEN = trash.posture_below_open
_ORIGINAL_ROOTS = trash.tombstoned_roots


async def below_open_but_tmp(session: AsyncSession, tables: Any) -> bool:
    grants = tables.grants
    below = (
        (grants.c.principal_id == trash.EVERYONE_NAME)
        & (grants.c.level != "read_write")
        & (grants.c.path_prefix != "/tmp")
    )
    return (await session.execute(select(grants.c.path_prefix).where(below).limit(1))).first() is not None


def roots_but_tmp(entry: Any) -> Any:
    return and_(_ORIGINAL_ROOTS(entry), not_(and_(entry.c.path > "/tmp/", entry.c.path < "/tmp0")))


def patch(*, posture: bool, roots: bool) -> None:
    below = below_open_but_tmp if posture else _ORIGINAL_BELOW_OPEN
    trash.posture_below_open = below  # type: ignore[assignment]
    retention.posture_below_open = below  # type: ignore[assignment]
    trash.tombstoned_roots = roots_but_tmp if roots else _ORIGINAL_ROOTS  # type: ignore[assignment]


def told(result: Any) -> str:
    if result.success:
        return f"success, {len(result.rows)} rows destroyed: {sorted(str(row.path) for row in result.rows)}"
    return ", ".join(sorted({str(error.kind.value) for error in result.errors}))


def engine_of(storage: object) -> AsyncEngine:
    for holder in (storage, getattr(storage, "_host", None)):
        if holder is not None and hasattr(holder, "__dict__"):
            for value in vars(holder).values():
                if isinstance(value, AsyncEngine):
                    return value
    raise LookupError("no engine")


async def in_trash(storage: object, prefix: str) -> list[str]:
    async with engine_of(storage).connect() as c:
        rows = await c.execute(text(f"SELECT path FROM {prefix}vfs_entries WHERE deleted_at IS NOT NULL ORDER BY path"))
        return [row.path for row in rows]


async def drop_schema() -> None:
    admin = create_async_engine(URL)
    async with admin.begin() as c:
        await c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
    await admin.dispose()


async def run(engine_name: str, design: str) -> None:
    pg = engine_name == "Postgres 16"
    if pg:
        await drop_schema()
    storage = PostgresStorage(url=URL, schema=SCHEMA, trash_days=0) if pg else InMemoryStorage(trash_days=0)
    prefix = f"{SCHEMA}." if pg else ""
    fs = AsyncVirtualFileSystem(storage=storage)
    posture = design != "dev as it is"
    roots = design == "the fix decided"
    print(f"### {engine_name}, {design}\n")
    try:
        await fs.write(path="/docs/a.md", content="a\n", parents=True, authority=ANN)
        await fs.delete("/docs/a.md", authority=ANN)
        print("- before any session, ann's retention pass:", told(await fs.destroy("/.vfs/trash", authority=ANN)))
        await fs.mkdir("/tmp/ann/s1", parents=True, authority=SYSTEM)
        print("- the system sets everyone at none at /tmp:", (await fs.set_posture("/tmp", "none", authority=SYSTEM)).success)
        await fs.write(path="/docs/b.md", content="b\n", authority=ANN)
        await fs.delete("/docs/b.md", authority=ANN)
        patch(posture=posture, roots=roots)
        print("- after the posture row, ann's retention pass:", told(await fs.destroy("/.vfs/trash", authority=ANN)))
        patch(posture=False, roots=False)
        await fs.write(path="/tmp/ann/s1/cut.txt", content="c\n", authority=SYSTEM)
        await fs.delete("/tmp/ann/s1/cut.txt", authority=SYSTEM)
        await fs.write(path="/docs/c.md", content="c\n", authority=ANN)
        await fs.delete("/docs/c.md", authority=ANN)
        print("- in the trash before the pass:", await in_trash(storage, prefix))
        patch(posture=posture, roots=roots)
        print("- after a deleted file beneath /tmp, ann's retention pass:", told(await fs.destroy("/.vfs/trash", authority=ANN)))
        patch(posture=False, roots=False)
        print("- in the trash after it:", await in_trash(storage, prefix))
        print("- then the system's retention pass:", told(await fs.destroy("/.vfs/trash", authority=SYSTEM)))
        print("- in the trash after it:", await in_trash(storage, prefix))
        print()
    finally:
        patch(posture=False, roots=False)
        await fs.close()
        if pg:
            await drop_schema()


async def main() -> None:
    for engine_name in ("SQLite in memory", "Postgres 16"):
        for design in ("dev as it is", "the review's fix", "the fix decided"):
            await run(engine_name, design)


if __name__ == "__main__":
    asyncio.run(main())
