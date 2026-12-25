"""What the vids seen at a stop meet when the call is made again, sent as ``if_vids``, on SQLite and on Postgres.

Run with: uv run python <this file>. ``if_vids`` stands for the vids of the preview. Prints answers and states, never a time.
"""

import asyncio
import secrets

import sqlalchemy as sa

from vfs import AsyncVirtualFileSystem, Authority, EditOperation, Entry, Principal
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.vid import ABSENT

PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
ANN = Authority.of(Principal("ann"))


def said(got) -> str:
    return "done" if got.success else "; ".join(f"{e.kind}: {e.message}" for e in got.errors)


async def walk(storage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=ANN)

    async def vid(path):
        got = await fs.stat(path)
        return got.rows[0].vid if got.success else ABSENT

    async def fresh(*paths):
        for path in paths:
            await fs.write(path=path, content="one\n", parents=True)

    await fresh("/w/a.md")
    held = await vid("/w/a.md")
    await fs.write(path="/w/a.md", content="another hand\n")
    print("  a write of a file that moved:", said(await fs.write(path="/w/a.md", content="x", if_vid=held)))
    print("  an edit of a file that moved:", said(await fs.edit("/w/a.md", "another", "x", if_vid=held)))
    print("  a delete of a file that moved:", said(await fs.delete("/w/a.md", if_vid=held)))
    print("  a move of a file that moved:", said(await fs.move("/w/a.md", "/w/z.md", if_vid=held)))
    print("  a write where nothing was and something is:", said(await fs.write(path="/w/a.md", content="x", if_vid=ABSENT)))
    print("  an append where nothing was:", said(await fs.write(path="/w/new.md", content="x", append=True, if_vid=ABSENT)))
    batch = [Entry(path="/w/dir", kind="directory"), Entry(path="/w/dir/f.md", content="x")]
    print("  a batch with a directory's key:", said(await fs.write(batch, if_vids={"/w/dir": ABSENT, "/w/dir/f.md": ABSENT})))
    print("  an edit of two, one never there:", said(await fs.edit(
        paths=["/w/a.md", "/w/none.md"], edits=[EditOperation(old="another", new="x")], if_vids={"/w/none.md": ABSENT})))
    print("  a delete of two, one never there:", said(await fs.delete(paths=["/w/a.md", "/w/none.md"], if_vids={"/w/none.md": ABSENT})))

    print("  -- a folder")
    await fresh("/f/x.md", "/f/deep/y.md")
    folder = await vid("/f")
    await fs.write(path="/f/x.md", content="changed\n")
    print("  its vid after a file in it changed is the same:", folder == await vid("/f"))
    await fs.write(path="/f/deep/z.md", content="made\n")
    print("  after a file two below was made:", folder == await vid("/f"))
    await fs.write(path="/f/q.md", content="made\n")
    print("  after a file was made in it:", folder == await vid("/f"))

    print("  -- moves of one call")
    for title, pairs in (
        ("a to b, then b to c, b not there", [("/m/a.md", "/m/b.md"), ("/m/b.md", "/m/c.md")]),
        ("a file out of a folder, then the folder", [("/m/d/x.md", "/m/x.md"), ("/m/d", "/m/e")]),
        ("a file into a folder, then the folder", [("/m/a.md", "/m/d/a.md"), ("/m/d", "/m/e")]),
        ("two files that share a folder", [("/m/a.md", "/m/b.md"), ("/m/g.md", "/m/h.md")]),
    ):
        await fs.delete("/m")
        await fresh("/m/a.md", "/m/g.md", "/m/d/x.md", "/m/d/y.md")
        seen = {src: await vid(src) for src, _ in pairs}
        held = await fs.move(moves=pairs, if_vids=seen)
        plain = await fs.move(moves=pairs) if not held.success else held
        print(f"  {title}: with the vids {said(held)}; with none {said(plain)}")
    await fs.close()


async def main() -> None:
    print("== sqlite")
    await walk(InMemoryStorage())
    print("== postgres")
    schema = f"vfs_p_{secrets.token_hex(4)}"
    try:
        await walk(PostgresStorage(url=PG, schema=schema))
    finally:
        engine = sa.create_engine(PG.replace("asyncpg", "psycopg"))
        with engine.begin() as connection:
            connection.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        engine.dispose()


asyncio.run(main())
