"""What several processes of one application answer when each writes the same manuals at once.

Run from the repository root, with a Postgres server whose URL is in ``VFS_TEST_POSTGRES_URL``:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@localhost:5432/vfs \
        uv run --no-sync python agents/2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/probes/what_many_processes_writing_the_same_manuals_at_once_answer.py

Nothing of the rebuild is built. The probe stands in for it with what exists: each "process" is a file
system with its own storage object and engine on one schema of the server, and each sends, at the
same moment, one batch ``write`` by the system of the same 112 manuals beneath ``/shipped``, in the
same sorted order. It runs that with 2, 4 and 8 file systems, first on a fresh schema and then again
with the rows present, and prints what each write answered and how many live rows and versions stand
after. It also runs the same with a SQLite file shared by four file systems. Nothing is asserted.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import text

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.native import extension
from vfs.shell.manuals import HOST_MANUALS
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.tools import shipped_words

SYSTEM = Authority.system()
HEAD = "/shipped"


def entries() -> list[Entry]:
    native = extension()
    host = dict(HOST_MANUALS)
    names = [*shipped_words(), *(name for name in native.SHELL_BUILTINS if name != ".")]
    texts = {name: host.get(name) or native.shell_manual(name) or "" for name in names}
    return [Entry(path=f"{HEAD}/{name}", content=body, executable=True) for name, body in sorted(texts.items())]


def outcome(answer: Any) -> str:
    if answer.success:
        return f"ok, {len(answer.rows)} rows"
    return f"refused: {answer.errors[0].kind.value}: {answer.errors[0].message[:90]}"


async def count(storage: Any, schema: str | None = None) -> tuple[int, int]:
    """(live rows beneath the head, versions of them), read straight from the tables."""
    async with storage.engine.connect() as conn:
        prefix = f'"{schema}".' if schema else ""
        live = await conn.execute(
            text(f"SELECT count(*) FROM {prefix}vfs_entries WHERE path LIKE :p AND deleted_at IS NULL"),
            {"p": HEAD + "/%"},
        )
        versions = await conn.execute(
            text(
                f"SELECT count(*) FROM {prefix}vfs_versions v JOIN {prefix}vfs_entries e "
                "ON e.entry_id = v.entry_id WHERE e.path LIKE :p"
            ),
            {"p": HEAD + "/%"},
        )
        return int(live.scalar_one()), int(versions.scalar_one())


async def race(systems: list[AsyncVirtualFileSystem], batch: list[Entry], label: str, schema: str | None = None) -> None:
    answers = await asyncio.gather(
        *(fs.write(batch, parents=True, authority=SYSTEM) for fs in systems), return_exceptions=True
    )
    shown = Counter(repr(a)[:120] if isinstance(a, BaseException) else outcome(a) for a in answers)
    live, versions = await count(systems[0].mounts()[0].storage, schema)
    print(f"| {label} | {len(systems)} | {dict(shown)} | {live} | {versions} |")


async def postgres(url: str, batch: list[Entry]) -> None:
    print("\n## Postgres, one schema per run\n")
    print("| Run | File systems | What the writes answered | Live rows after | Versions after |")
    print("|---|---|---|---|---|")
    for size in (2, 4, 8):
        schema = f"probe_{uuid.uuid4().hex[:10]}"
        maker = PostgresStorage(url=url)
        async with maker.engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        await maker.close()
        systems = [AsyncVirtualFileSystem(storage=PostgresStorage(url=url, schema=schema)) for _ in range(size)]
        try:
            await systems[0].stat("/", authority=SYSTEM)
            await asyncio.gather(*(fs.stat("/", authority=SYSTEM) for fs in systems[1:]))
            await race(systems, batch, "fresh rows", schema)
            await race(systems, batch, "rows present", schema)
        finally:
            for fs in systems:
                await fs.close()
            dropper = PostgresStorage(url=url)
            async with dropper.engine.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await dropper.close()


async def sqlite(batch: list[Entry]) -> None:
    print("\n## A SQLite file shared by four file systems\n")
    print("| Run | File systems | What the writes answered | Live rows after | Versions after |")
    print("|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as scratch:
        db = os.path.join(scratch, "shared.db")
        first = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db))
        await first.stat("/", authority=SYSTEM)
        systems = [first, *(AsyncVirtualFileSystem(storage=SQLiteStorage(path=db)) for _ in range(3))]
        try:
            await race(systems, batch, "fresh rows")
            await race(systems, batch, "rows present")
        finally:
            for fs in systems:
                await fs.close()


async def main() -> None:
    batch = entries()
    print(f"{len(batch)} manuals in one batch, sorted by path.")
    url = os.environ.get("VFS_TEST_POSTGRES_URL")
    if url:
        await postgres(url, batch)
    await sqlite(batch)


asyncio.run(main())
