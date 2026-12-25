"""Decision 8's proof in the order a stop asks it: the file is read, then changed, and only then looked for by its path.

SQLite by a file named in argv, or Postgres where VFS_PROBE_PG is set. Prints states and counts, no seconds.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.results import ResultError
from vfs.storage.backends.database import DatabaseStorage

ALICE = Authority.of(Principal("alice"))
SEEN = frozenset({"content", "data", "content_hash"})


async def nothing(fs, p): ...
async def rewritten(fs, p): await fs.write(path=p, content="new\n", authority=ALICE)
async def mode_changed(fs, p): await fs.chmod(p, executable=True, authority=ALICE)
async def moved(fs, p): await fs.move(p, p + ".m", authority=ALICE)
async def moved_and_back(fs, p): await moved(fs, p); await fs.move(p + ".m", p, authority=ALICE)
async def deleted(fs, p): await fs.delete(p, authority=ALICE)
async def deleted_and_restored(fs, p): await deleted(fs, p); await fs.restore(p, authority=ALICE)
async def made_again(fs, p): await deleted(fs, p); await fs.write(path=p, content="one\n", authority=ALICE)
async def replaced_by_mv(fs, p):
    await fs.write(path=p + ".x", content="one\n", authority=ALICE); await fs.move(p + ".x", p, replace=True, authority=ALICE)
async def replaced_by_cp(fs, p):
    await fs.write(path=p + ".x", content="other\n", authority=ALICE); await fs.copy(p + ".x", p, replace=True, authority=ALICE)


async def main() -> None:
    url = os.environ.get("VFS_PROBE_PG")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    engine = None
    if url:
        engine = create_async_engine(url)
        async with engine.begin() as c:
            await c.execute(text(f"CREATE SCHEMA {schema}"))
        storage = DatabaseStorage(url=url, schema=schema)
    else:
        storage = DatabaseStorage(url="sqlite+aiosqlite:///" + sys.argv[1])
    fs = AsyncVirtualFileSystem(storage=storage)

    async def prove(path, row):
        """The id the rule accepts, or why it accepts none, and how many questions it took."""
        found = await storage.find_entries(entries=(), paths=[path], authority=Authority.system())
        if isinstance(found, ResultError):
            return None, f"refused, {found.kind}", 1
        now = found[1].get(path)
        if now is None or now.entry_id is None:
            return None, "no live entry at the path", 1
        if now.vid == row.vid:
            return now.entry_id, "proved by its vid", 1
        older = await storage.find_entries(entries=[(now.entry_id, row.version)], paths=(), authority=Authority.system())
        entry = older[0].get(now.entry_id)
        if entry is not None and entry.before_vid == row.vid:
            return now.entry_id, "proved at the version read", 2
        return None, "another entry stands there", 2

    print(f"### {'postgres 16' if url else 'sqlite'}\n")
    print("| Between the read and the stop | The rule's answer | Questions | The id is the file's |")
    print("|---|---|---|---|")
    try:
        await fs.mkdir("/w", authority=ALICE)
        for what in (nothing, rewritten, mode_changed, moved, moved_and_back, deleted, deleted_and_restored, made_again,
                     replaced_by_mv, replaced_by_cp):
            p = f"/w/{what.__name__}"
            await fs.write(path=p, content="one\n", authority=ALICE)
            row = (await fs.read(p, columns=SEEN, authority=ALICE)).rows[0]
            before = await storage.find_entries(entries=(), paths=[p], authority=Authority.system())
            true_id = before[1][p].entry_id
            await what(fs, p)
            got, said, asked = await prove(p, row)
            print(f"| {what.__name__} | {said} | {asked} | {'no id' if got is None else got == true_id} |")
        await fs.write(path="/w/t", content="one\n", authority=ALICE)
        await fs.delete("/w/t", authority=ALICE)
        read = await fs.read("/trash/w/t", columns=SEEN, authority=ALICE)
        row = read.rows[0]
        run = await fs.cli("cat /trash/w/t", authority=ALICE)
        print(f"\nA file read in the trash: `cat` exits {run.exit_code}; its row has a vid: {row.vid is not None}, a version: {row.version}, its path is {row.path}.\n")
        for path in ("/trash/w/t", "/.vfs/trash/w/t", "/w/t"):
            print(f"- looked for at {path}, with nothing changed since: {(await prove(path, row))[1]}")
    finally:
        await fs.close()
        if engine is not None:
            async with engine.begin() as c:
                await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            await engine.dispose()


asyncio.run(main())
