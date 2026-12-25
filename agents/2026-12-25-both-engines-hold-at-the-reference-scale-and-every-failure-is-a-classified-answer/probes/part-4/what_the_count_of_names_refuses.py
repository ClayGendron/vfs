"""A prototype of decision 9: after the pass's own insert of the meta row, are there names beside the new root?"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as FsPath
from uuid import uuid4

from sqlalchemy import event, inspect, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, MountError, PostgresStorage, SQLiteStorage
from vfs.authority import Authority
from vfs.models import Entry
from vfs.models.rows import SCHEMA_FORMAT_VERSION
from vfs.paths import Path

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SINGLE = ("vfs_index_state", "vfs_lock", "vfs_grants", "vfs_rights_history", "vfs_principal_revisions")


class HoldsNames(Exception):
    """The store holds names under a meta row this pass wrote."""


def counting(storage):
    host, provision = storage._host, storage._host._provision

    async def then_count(conn) -> None:
        await provision(conn)
        if len((await conn.execute(select(host.tables.entry.c.id).limit(2))).all()) == 2:
            raise HoldsNames

    host._provision = then_count
    return storage


def damage(schema: str | None, *, meta: str, others: bool, root: bool, names: bool) -> list[str]:
    at = f"{schema}." if schema else ""
    out = [f"{'DROP TABLE' if meta == 'dropped' else 'DELETE FROM'} {at}vfs_meta"]
    out += [f"DELETE FROM {at}{table}" for table in SINGLE] if others else []
    out += [f"DELETE FROM {at}vfs_entries WHERE path = '/'"] if root else []
    return out + ([f"DELETE FROM {at}vfs_entries"] if names else [])


CASES = {
    "the meta row gone, with the other single rows and the root": dict(meta="emptied", others=True, root=True, names=False),
    "the meta table gone, with the other single rows and the root": dict(meta="dropped", others=True, root=True, names=False),
    "the meta table gone alone": dict(meta="dropped", others=False, root=False, names=False),
    "the meta table gone, with every name": dict(meta="dropped", others=True, root=True, names=True),
}


async def each(name: str, make, drop) -> None:
    print(f"\n## {name}\n")
    schema = None
    storage = counting(make())
    sent: list[str] = []
    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2].lstrip()))
    assert (await storage.first_touch()).success
    print(f"- a new store sends {len(sent)} statements with the count, and is served")
    await storage.close()
    for case, how in CASES.items():
        await drop()
        storage = make()
        schema = storage._host.tables.meta.schema
        assert (await storage.write(entries=[Entry(path=Path("/kept.txt"), content="k")])).success
        async with storage._host.engine.begin() as conn:
            for statement in damage(schema, **how):
                await conn.exec_driver_sql(statement)
        await storage.close()
        storage = counting(make())
        try:
            touched = await storage.first_touch()
            said = "served" if touched.success else f"refused by the unique violation: {touched.errors[0].kind.value}"
        except HoldsNames:
            said = "refused by the count"
        async with storage._host.engine.connect() as conn:
            table = await conn.run_sync(lambda c: inspect(c).has_table("vfs_meta", schema=schema))
            rows = (await conn.execute(select(storage._host.tables.meta.c.id))).all() if table else []
            names = (await conn.execute(select(storage._host.tables.entry.c.path))).scalars().all()
        print(f"- {case}: {said}; after it a meta table {table}, its rows {len(rows)}, names {sorted(names)}")
        await storage.close()


async def main() -> None:
    print("# What a count of names after the insert refuses\n\nThe prototype is in the probe. Postgres is 16.16.")
    with tempfile.TemporaryDirectory() as folder:
        file = FsPath(folder) / "a.db"

        async def unlink() -> None:
            for path in FsPath(folder).glob("a.db*"):
                path.unlink()

        await each("SQLite, a file", lambda: SQLiteStorage(path=str(file)), unlink)
        schema = f"vfs_p_{uuid4().hex[:8]}"
        owner = create_async_engine(URL)

        async def clear() -> None:
            async with owner.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))

        try:
            await each("Postgres, asyncpg", lambda: PostgresStorage(url=URL, schema=schema), clear)
        finally:
            await clear()
            await owner.dispose()

        print("\n## An older store mounted, on SQLite\n")
        await unlink()
        storage = SQLiteStorage(path=str(file))
        assert (await storage.first_touch()).success
        async with storage._host.engine.begin() as conn:
            await conn.execute(text(f"UPDATE vfs_meta SET schema_format_version = {SCHEMA_FORMAT_VERSION - 1}"))
        await storage.close()
        system = Authority.system()
        for posture in ("read", None):
            fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(FsPath(folder) / f"root-{posture}.db")))
            try:
                await fs.add_mount(SQLiteStorage(path=str(file)), "/old", posture=posture, authority=system)
                read = await fs.read("/old/a.txt", authority=system)
                print(f"- posture={posture!r}: mounted; its first read answers {read.errors[0].kind.value}")
            except MountError as exc:
                print(f"- posture={posture!r}: MountError, {exc.result.errors[0].kind.value}")
            finally:
                await fs.close()


asyncio.run(main())
