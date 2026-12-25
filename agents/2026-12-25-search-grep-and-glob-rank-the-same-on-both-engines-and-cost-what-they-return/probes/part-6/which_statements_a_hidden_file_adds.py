"""What a scoped call sends at a hidden file, at a path that holds nothing beside it, and at a hidden folder.

SQLite and Postgres (a schema of its own), one caller whose rights are already loaded by one call
of each verb. Counts of statements, and the tables of the statements one call sends and the other does not.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
from collections import Counter
from pathlib import Path as DiskPath
from uuid import uuid4

from sqlalchemy import event, text

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, SQLiteStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
DSN = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


def gist(sql: str) -> str:
    tables = re.findall(r"(?:FROM|JOIN)\s+(?:\S+\.)?\"?(vfs_\w+)", sql)
    where = sql.split("WHERE", 1)[-1]
    keyed = "path IN" if "path IN" in where else "id IN" if re.search(r"\bid IN", where) else "no list"
    return f"{'+'.join(dict.fromkeys(tables))} ({keyed})"


async def run(label: str, storage: SQLiteStorage | PostgresStorage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    body = "refund words in a row here\n"
    made = [Entry(path=f"/other/d{i % 5}/f{i}.txt", content=body) for i in range(50)]
    made.append(Entry(path="/hid/only.txt", content=body))
    assert (await fs.write(made, parents=True, authority=SYSTEM)).success
    await fs.set_posture("/", "read", authority=SYSTEM)
    await fs.set_posture("/hid", "none", authority=SYSTEM)
    await storage.rebuild()
    sent: list[str] = []

    def before(conn: object, cursor: object, sql: str, *_: object) -> None:
        if not sql.lstrip().upper().startswith(("PRAGMA", "BEGIN", "ANALYZE", "SAVEPOINT", "RELEASE", "SET")):
            sent.append(sql)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", before)
    calls = {
        "glob": lambda path: fs.glob("*", paths=[path], authority=BOB),
        "grep": lambda path: fs.grep("refund", paths=[path], output_mode="files", authority=BOB),
        "search": lambda path: fs.search("refund", paths=[path], authority=BOB),
    }
    print(f"\n## {label}\n")
    for verb, call in calls.items():
        await call("/other")
        await call("/hid/absent.txt")
        seen: dict[str, Counter[str]] = {}
        for path in ("/hid/only.txt", "/hid/absent.txt", "/other/absent.txt", "/hid"):
            sent.clear()
            result = await call(path)
            assert not result.rows
            seen[path] = Counter(gist(sql) for sql in sent)
        print(f"- {verb}: " + ", ".join(f"{path} {sum(count.values())}" for path, count in seen.items()))
        extra = seen["/hid/only.txt"] - seen["/hid/absent.txt"]
        print(f"  - sent at the hidden file alone: {dict(extra) or 'nothing'}")
    await fs.close()


async def main() -> None:
    print("# What a hidden file adds")
    with tempfile.TemporaryDirectory() as home:
        await run("SQLite", SQLiteStorage(path=DiskPath(home) / "a.db"))
    schema = f"vfs_p_{uuid4().hex[:8]}"
    storage = PostgresStorage(url=DSN, schema=schema)
    try:
        await run("Postgres 16", storage)
    finally:
        cleaner = PostgresStorage(url=DSN, schema=schema)
        async with cleaner._host.engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await cleaner.close()


asyncio.run(main())
