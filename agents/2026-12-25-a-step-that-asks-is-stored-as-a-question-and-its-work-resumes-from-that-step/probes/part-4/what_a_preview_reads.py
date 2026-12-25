"""What the reads of a preview cost and what they show, as a named caller, on SQLite and on Postgres.

Run with: uv run python <this file>. Prints counts of statements and rows, never a time.
"""

import asyncio
import secrets
import tempfile
from pathlib import Path as OsPath

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, Authority, EditOperation, Entry, Principal, decisions
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.editing import applied_text

PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
SYS = Authority.system()
BATCH = 2000


async def walk(storage: DatabaseStorage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.mkdir("/w", authority=ANN)
    await fs.mkdir("/hidden", authority=SYS)
    await fs.set_posture("/hidden", "none", authority=SYS)
    await fs.write(path="/hidden/s.txt", content="secret", authority=SYS)
    await fs.write(path="/w/a.txt", content="one\ntwo\nthree\n", authority=ANN)
    await fs.write(path="/w/b.bin", data=b"\x00\x01", authority=ANN)
    entries = [Entry(path=f"/w/many/{n:05}.txt", content="x\n") for n in range(BATCH)]
    print("  seeded:", (await fs.write(entries, parents=True, authority=ANN)).success)
    sent = recorded(storage)

    async def told(title, call):
        sent.clear()
        with decisions.within(fs):
            got = await call
        rows = [(str(r.path), r.kind, r.size_bytes, r.vid is not None) for r in got.rows]
        kinds = sorted({str(e.kind) for e in got.errors})
        shown = rows if len(rows) < 4 else f"{len(rows)} rows"
        print(
            f"  {title}: success {got.success}; {shown}; errors {len(got.errors)} {kinds}; statements {len(sent.verbs())}"
        )
        return got

    await told("stat of one file", fs.stat("/w/a.txt", authority=ANN))
    got = await told("read of one file", fs.read("/w/a.txt", authority=ANN))
    row = got.rows[0]
    print("    the read's row holds the text and a vid:", row.content == "one\ntwo\nthree\n", row.vid is not None)
    await told("stat of a missing path", fs.stat("/w/none.txt", authority=ANN))
    await told("stat of a path hidden from the caller", fs.stat("/hidden/s.txt", authority=ANN))
    names = [str(e.path) for e in entries]
    await told(f"stat of {BATCH} paths", fs.stat(paths=names, authority=ANN))
    await told(f"stat of {BATCH} paths, one missing", fs.stat(paths=[*names, "/w/none.txt"], authority=ANN))
    await told("stat of a directory", fs.stat("/w/many", authority=ANN))
    await told("read of a bytes file", fs.read("/w/b.bin", authority=ANN))

    print("  -- a change that cannot be made, as the storage answers it today")
    for title, call in (
        ("an edit whose text is not there", fs.edit("/w/a.txt", "four", "4", authority=ANN)),
        ("an edit whose text is there twice", fs.edit("/w/a.txt", "t", "T", authority=ANN)),
        ("an edit of a missing file", fs.edit("/w/none.txt", "a", "b", authority=ANN)),
        ("an edit of a bytes file", fs.edit("/w/b.bin", "a", "b", authority=ANN)),
        ("a delete of a missing file", fs.delete("/w/none.txt", authority=ANN)),
        ("a write with if_absent over a file", fs.write(path="/w/a.txt", content="x", if_absent=True, authority=ANN)),
        ("a write with a stale vid", fs.write(path="/w/a.txt", content="x", if_vid="0" * 32, authority=ANN)),
    ):
        got = await call
        print(f"  {title}: {[(str(e.kind), e.message) for e in got.errors]}")
    for title, edit in (("not there", EditOperation(old="four", new="4")), ("twice", EditOperation(old="t", new="T"))):
        told_by = applied_text(row.path, kind="file", content=row.content, edits=[edit])
        print(f"  applied_text on the text read, {title}: {getattr(told_by, 'message', told_by)!r}")
    await fs.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        print("SQLite")
        await walk(DatabaseStorage(url=f"sqlite+aiosqlite:///{OsPath(folder) / 'p.db'}"))
    schema = f"vfs_p_{secrets.token_hex(4)}"
    admin = create_async_engine(PG)
    async with admin.begin() as c:
        await c.execute(sa.text(f"CREATE SCHEMA {schema}"))
    try:
        print("Postgres 16")
        await walk(DatabaseStorage(url=PG, schema=schema))
    finally:
        async with admin.begin() as c:
            await c.execute(sa.text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


asyncio.run(main())
