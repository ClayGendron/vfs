"""The statements of a first touch, on a new store and an old one, and what a store without its meta row is made into."""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as FsPath

from sqlalchemy import event

from vfs import PostgresStorage, SQLiteStorage
from vfs.models import Entry
from vfs.paths import Path
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from uuid import uuid4

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
EMPTIED = ("vfs_meta", "vfs_index_state", "vfs_lock", "vfs_grants", "vfs_rights_history", "vfs_principal_revisions")


def heard(storage) -> list[str]:
    sent: list[str] = []
    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2].lstrip()))
    return sent


async def twice(name: str, make) -> None:
    for which in ("a new store", "the same store again"):
        storage = make()
        sent = heard(storage)
        assert (await storage.first_touch()).success
        meta = sum("schema_format_version" in s and s.startswith("SELECT") for s in sent)
        print(f"- {name}, {which}: {len(sent)} statements, {meta} of them the read of the format number")
        await storage.close()


async def main() -> None:
    print("# What a first touch sends, and what a store with no meta row is made into\n")
    schema = f"vfs_p_{uuid4().hex[:8]}"
    with tempfile.TemporaryDirectory() as folder:
        file = FsPath(folder) / "a.db"
        await twice("SQLite", lambda: SQLiteStorage(path=str(file)))
        try:
            await twice("Postgres", lambda: PostgresStorage(url=URL, schema=schema))
        finally:
            owner = create_async_engine(URL)
            async with owner.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await owner.dispose()

        storage = SQLiteStorage(path=str(file))
        assert (await storage.write(entries=[Entry(path=Path("/kept.txt"), content="k")])).success
        before = storage.mount_identity
        await storage.close()
        conn = sqlite3.connect(file)
        for table in EMPTIED:
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM vfs_entries WHERE path = '/'")
        conn.commit()
        conn.close()
        storage = SQLiteStorage(path=str(file))
        touched = await storage.first_touch()
        read = await storage.read(path=Path("/kept.txt"))
        listed = await storage.ls(path=Path("/"))
        print(f"- a store of one file whose single rows and root are gone: first touch success={touched.success}")
        print(f"- its identity is the one it had: {storage.mount_identity == before}")
        print(f"- the file is read by its path: {read.success}; it is in the listing of /: {[str(p) for p in listed.paths]}")
        await storage.close()


asyncio.run(main())
