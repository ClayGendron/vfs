"""What each verb and each pass answers today for a stored text that is not UTF-8, by when the damage was done.

States and counts only. Run from the repository root: `uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import tempfile
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.documents import pdf_bytes
from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage

SYSTEM = Authority.system()
PLANT = (
    "UPDATE vfs_content SET content = CAST(:data AS TEXT) "
    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :path)"
)
ROW = (
    "SELECT e.chunked, e.encoded, e.indexable, e.render_status, "
    "(SELECT count(*) FROM vfs_chunks c WHERE c.entry_id = e.entry_id), "
    "(SELECT count(*) FROM vfs_fresh f WHERE f.entry_id = e.entry_id) FROM vfs_entries e WHERE e.path = :path"
)


def store() -> SQLiteStorage:
    return SQLiteStorage(path=tempfile.mkdtemp() + "/v.db")


async def plant(storage: SQLiteStorage, path: str, data: bytes) -> None:
    async with storage._host.session_factory() as session:
        await session.execute(text(PLANT), {"data": data, "path": path})
        await session.commit()


async def row(storage: SQLiteStorage, path: str) -> str:
    async with storage._host.session_factory() as session:
        found = (await session.execute(text(ROW), {"path": path})).one()
    return "chunked={} encoded={} indexable={} render={} chunks={} fresh={}".format(*found)


async def tell(label: str, call: object) -> None:
    try:
        answer = await call
    except BaseException as exc:
        print(f"- {label}: RAISED {type(exc).__name__}: {str(exc)[:110]!r}")
        return
    said = [(str(e.severity), str(e.path), e.message[:130]) for e in answer.errors if e.severity != "info"]
    rows = [str(r.path) for r in getattr(answer, "rows", [])]
    print(f"- {label}: success={answer.success} rows={rows} errors={said}")


async def write(storage: SQLiteStorage, files: dict[str, str | bytes]) -> None:
    entries = [Entry(path=p, content=b) if isinstance(b, str) else Entry(path=p, data=b) for p, b in files.items()]
    answer = await storage.write(entries=entries, parents=True, authority=SYSTEM)
    assert answer.success, answer.errors


async def main() -> None:
    print("# What a damaged body does today\n\n## The verb, over a file awaiting the index")
    storage = store()
    fs = AsyncVirtualFileSystem(storage=storage)
    await write(storage, {"/ok.md": "needle here\n", "/bad.md": "needle one\nplain\nneedle two\n"})
    await plant(storage, "/bad.md", b"needle one\nplain \xff\nneedle two\n")
    ask = {"authority": SYSTEM}
    await tell("lines, the bad byte on no line that is served", fs.grep("needle", **ask))
    await tell("lines, with a context line that holds it", fs.grep("needle", after_context=1, **ask))
    await tell("count", fs.grep("needle", output_mode="count", **ask))
    await tell("files", fs.grep("needle", output_mode="files", **ask))
    only = {"columns": frozenset({"path", "content"}), "authority": SYSTEM}
    await tell("lines, content asked for, clean lines", storage.grep(pattern="needle", **only))
    await plant(storage, "/bad.md", b"needle \xed\xa0\x80\n")
    answer = await storage.grep(pattern="needle", **ask)
    held = {str(r.path): r.lines[0].content for r in answer.rows}["/bad.md"]
    print(f"- an encoded surrogate in a line is served as {held!a}")
    try:
        answer.model_dump_json()
        print("- and the answer turns into JSON")
    except Exception as exc:
        print(f"- and the answer does not turn into JSON: {type(exc).__name__}")
    await storage.close()

    print("\n## A pass, by when the damage was done")
    for when in ("before any pass", "after the pass that indexed it"):
        for verb in ("refresh", "rebuild"):
            storage = store()
            await write(storage, {"/ok.md": "needle here\n"})
            assert (await storage.rebuild()).success
            await write(storage, {"/bad.md": "needle there\n"})
            if when != "before any pass":
                assert (await storage.refresh()).success
            await plant(storage, "/bad.md", b"needle \xff\n")
            await write(storage, {"/new.md": "needle new\n"})
            await tell(f"{when}, {verb}", getattr(storage, verb)())
            print(f"  - /bad.md: {await row(storage, '/bad.md')}")
            print(f"  - /new.md: {await row(storage, '/new.md')}")
            await storage.close()

    print("\n## A damaged rendering, and a twin of its bytes")
    storage = store()
    await write(storage, {"/a.pdf": pdf_bytes(["needle in a pdf"])})
    await tell("rebuild", storage.rebuild())
    await plant(storage, "/a.pdf", b"needle \xff in a pdf\n")
    await write(storage, {"/b.pdf": pdf_bytes(["needle in a pdf"])})
    await tell("refresh over a new file of the same bytes", storage.refresh())
    print(f"  - /b.pdf: {await row(storage, '/b.pdf')}")
    await storage.close()

    print("\n## What mends the file")
    storage = store()
    await write(storage, {"/a.md": "needle here\n", "/a.pdf": pdf_bytes(["needle in a pdf"])})
    assert (await storage.rebuild()).success
    for path, body in (("/a.md", "needle here\n"), ("/a.pdf", pdf_bytes(["needle in a pdf"]))):
        await plant(storage, path, b"needle \xff\n")
        await write(storage, {path: body})
        print(f"- {path} after the same body is written again: {await row(storage, path)}")
        await tell("  read", storage.read(path=path, columns=frozenset({"content"}), authority=SYSTEM))
        await tell("  refresh", storage.refresh())
        print(f"  - then: {await row(storage, path)}")
    await storage.close()

    print("\n## Postgres 16, a UTF-8 database")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    engine = create_async_engine("postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")
    async with engine.connect() as conn:
        print("- server_encoding:", (await conn.execute(text("SHOW server_encoding"))).scalar())
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"CREATE TABLE {schema}.t (body text)"))
        for shape in ("E'needle \\xff'", "convert_from('\\x6eff'::bytea, 'UTF8')", "E'\\xed\\xa0\\x80'"):
            try:
                async with engine.begin() as conn:
                    await conn.exec_driver_sql(f"INSERT INTO {schema}.t VALUES ({shape})")
                print(f"- {shape}: stored")
            except Exception as exc:
                print(f"- {shape}: refused, {str(exc.orig)[:110]}")
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
