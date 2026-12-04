"""A SQLite file created as UTF-16 before vfs provisions it: a healthy text file reads as a mismatch.

Run: ``uv run python <this file>``. ``CAST(content AS BLOB)`` returns the text in the database's
own encoding, UTF-16 here, so its digest never meets the UTF-8 hash the write recorded.
Run again on 2026-12-04 after first touch reads ``PRAGMA encoding``: the write and the read are each
refused as ``vfs.unavailable.schema``, and no read reports a healthy body as damaged.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage


async def main() -> None:
    folder = tempfile.mkdtemp()
    connection = sqlite3.connect(f"{folder}/probe.db")
    connection.execute("PRAGMA encoding = 'UTF-16le'")
    connection.execute("CREATE TABLE app_own (x)")
    connection.commit()
    connection.close()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/probe.db")
    written = await storage.write(entries=[Entry(path=Path("/f.txt"), content="hello")])
    read = await storage.read(path=Path("/f.txt"))
    print("write", written.success, "read", read.success, [(e.kind, (e.data or {}).get("reason")) for e in read.errors])
    await storage.close()


asyncio.run(main())
