"""The fact each row of decision 16 gives, made from a preview's own reads, beside the storage's fact for the same call.

Run with: uv run python <this file>. SQLite in a temporary file and Postgres 16, at the root and on a mount; prints facts.
"""

import asyncio
import secrets
import tempfile
from pathlib import Path as OsPath

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, EditOperation, Principal, decisions
from vfs.results import ErrorKind, classified
from vfs.results.envelope import stale_vid
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.editing import applied_text

PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))


def held_by(fs, fact, path):
    """*fact* with the mount that holds *path* as its `source`, as every answer of a storage gets it."""
    return fact.model_copy(update={"source": fs._mount_path_of(path)})


async def fact_of(fs, verb, path, *, vid=None, absent=False, edits=None):
    """The rows of decision 16, in their order, over the reads of a preview; `None` where a person would be asked."""
    with decisions.within(fs):
        seen = await fs.stat(path, authority=ANN)
        row = seen.rows[0] if seen.rows else None
        if verb == "write" and (absent or vid == "absent"):
            if row is None:
                return None
            data = {"kind": row.kind, "version": row.version, "vid": row.vid}
            if row.content_hash is not None:
                data["content_hash"] = row.content_hash
            return held_by(fs, classified(ErrorKind.exists, row.path, data=data), row.path)
        if row is None:
            return seen.failures[0] if verb != "write" or vid is not None else None
        if vid is not None and vid != row.vid:
            return held_by(fs, stale_vid(row.path, row.version, row.vid), row.path)
        if edits is not None and row.kind == "file":
            text = (await fs.read(path, authority=ANN)).rows[0]
            if text.content is not None:
                told = applied_text(text.path, kind=text.kind, content=text.content, edits=edits)
                return None if isinstance(told, str) else held_by(fs, told, row.path)
        return None


async def walk(storage: DatabaseStorage, mounted: bool) -> None:
    fs = AsyncVirtualFileSystem()
    top = ""
    if mounted:
        await fs.add_mount(storage, "/m")
        top = "/m"
    else:
        await fs.close()
        fs = AsyncVirtualFileSystem(storage=storage)
    f, d, b, n, deep = (f"{top}/{x}" for x in ("f.txt", "d", "b.bin", "none.txt", "no/such/f.txt"))
    await fs.write(path=f, content="one\ntwo\nthree\n", authority=ANN)
    stale = (await fs.stat(f, authority=ANN)).rows[0].vid
    await fs.write(path=f, content="one\ntwo\nthree\nfour\n", authority=ANN)
    await fs.write(path=f"{d}/x", content="x", parents=True, authority=ANN)
    await fs.write(path=b, data=b"\x00\x01", authority=ANN)
    lost, twice = [EditOperation(old="zz", new="y")], [EditOperation(old="t", new="T")]
    judged = [
        (
            "write if_absent, a file",
            ("write", f, {"absent": True}),
            lambda: fs.write(path=f, content="x", if_absent=True, authority=ANN),
        ),
        (
            "write if_absent, a directory",
            ("write", d, {"absent": True}),
            lambda: fs.write(path=d, content="x", if_absent=True, authority=ANN),
        ),
        (
            "write if_absent, a bytes file",
            ("write", b, {"absent": True}),
            lambda: fs.write(path=b, content="x", if_absent=True, authority=ANN),
        ),
        (
            "write if_vid absent, a file",
            ("write", f, {"vid": "absent"}),
            lambda: fs.write(path=f, content="x", if_vid="absent", authority=ANN),
        ),
        (
            "write if_vid absent, a directory",
            ("write", d, {"vid": "absent"}),
            lambda: fs.write(path=d, content="x", if_vid="absent", authority=ANN),
        ),
        ("edit, nothing there", ("edit", n, {"edits": lost}), lambda: fs.edit(n, "zz", "y", authority=ANN)),
        ("edit, no folder there", ("edit", deep, {"edits": lost}), lambda: fs.edit(deep, "zz", "y", authority=ANN)),
        ("delete, nothing there", ("delete", n, {}), lambda: fs.delete(n, authority=ANN)),
        ("delete, no folder there", ("delete", deep, {}), lambda: fs.delete(deep, authority=ANN)),
        ("move, nothing there", ("move", n, {}), lambda: fs.move(n, f"{top}/z", authority=ANN)),
        (
            "write with a vid, nothing there",
            ("write", n, {"vid": stale}),
            lambda: fs.write(path=n, content="x", if_vid=stale, authority=ANN),
        ),
        (
            "write with a vid, no folder there",
            ("write", deep, {"vid": stale}),
            lambda: fs.write(path=deep, content="x", if_vid=stale, authority=ANN),
        ),
        (
            "write, stale",
            ("write", f, {"vid": stale}),
            lambda: fs.write(path=f, content="x", if_vid=stale, authority=ANN),
        ),
        (
            "write, a vid at a directory",
            ("write", d, {"vid": stale}),
            lambda: fs.write(path=d, content="x", if_vid=stale, authority=ANN),
        ),
        (
            "edit, stale and a text not there",
            ("edit", f, {"vid": stale, "edits": lost}),
            lambda: fs.edit(f, "zz", "y", if_vid=stale, authority=ANN),
        ),
        (
            "edit, a vid at a directory",
            ("edit", d, {"vid": stale, "edits": lost}),
            lambda: fs.edit(d, "zz", "y", if_vid=stale, authority=ANN),
        ),
        (
            "edit, a stale vid at a bytes file",
            ("edit", b, {"vid": stale, "edits": lost}),
            lambda: fs.edit(b, "zz", "y", if_vid=stale, authority=ANN),
        ),
        ("delete, stale", ("delete", f, {"vid": stale}), lambda: fs.delete(f, if_vid=stale, authority=ANN)),
        (
            "delete, a stale vid at a full folder",
            ("delete", d, {"vid": stale}),
            lambda: fs.delete(d, if_vid=stale, authority=ANN),
        ),
        ("move, stale", ("move", f, {"vid": stale}), lambda: fs.move(f, f"{top}/z", if_vid=stale, authority=ANN)),
        ("edit, a text not there", ("edit", f, {"edits": lost}), lambda: fs.edit(f, "zz", "y", authority=ANN)),
        ("edit, a text there twice", ("edit", f, {"edits": twice}), lambda: fs.edit(f, "t", "T", authority=ANN)),
        ("move, nothing there and a target that stands", ("move", n, {}), lambda: fs.move(n, f, authority=ANN)),
        ("edit of a directory", ("edit", d, {"edits": lost}), lambda: fs.edit(d, "zz", "y", authority=ANN)),
        ("edit of a bytes file", ("edit", b, {"edits": lost}), lambda: fs.edit(b, "zz", "y", authority=ANN)),
        ("write over a directory", ("write", d, {}), lambda: fs.write(path=d, content="x", authority=ANN)),
        ("write with no folder there", ("write", deep, {}), lambda: fs.write(path=deep, content="x", authority=ANN)),
        (
            "delete of a full folder without cascade",
            ("delete", d, {}),
            lambda: fs.delete(d, cascade=False, authority=ANN),
        ),
        ("move onto a file without replace", ("move", b, {}), lambda: fs.move(b, f, authority=ANN)),
    ]
    for verb, call in (
        ("edit", lambda at: fs.edit(at, "zz", "y", if_vid="absent", authority=ANN)),
        ("delete", lambda at: fs.delete(at, if_vid="absent", authority=ANN)),
        ("move", lambda at: fs.move(at, f"{top}/z", if_vid="absent", authority=ANN)),
    ):
        for at in (f, n):
            judged.append(
                (
                    f"{verb} with absent, {'a file' if at == f else 'nothing there'}",
                    (verb, at, {"vid": "absent"}),
                    lambda call=call, at=at: call(at),
                )
            )
    same = 0
    for title, (verb, path, kw), call in judged:
        ours = await fact_of(fs, verb, path, **kw)
        got = await call()
        theirs = got.failures[0] if got.failures else None
        if ours is not None and theirs is not None and ours.model_dump() == theirs.model_dump():
            same += 1
            continue
        if ours is not None and theirs is not None:
            a, b2 = ours.model_dump(), theirs.model_dump()
            print("   differs in", {k: (a.get(k), b2.get(k)) for k in {*a, *b2} if a.get(k) != b2.get(k)})
        for who, fact in (("the preview", ours), ("the storage", theirs)):
            print(
                f"  {title}: {who}: {None if fact is None else (str(fact.kind), str(fact.path), fact.message, fact.data)}"
            )
    print(f"  equal in every field: {same} of {len(judged)}")
    await fs.close()


async def main() -> None:
    for mounted in (False, True):
        where = "on a mount" if mounted else "at the root"
        with tempfile.TemporaryDirectory() as folder:
            print(f"SQLite, {where}")
            await walk(DatabaseStorage(url=f"sqlite+aiosqlite:///{OsPath(folder) / 'p.db'}"), mounted)
        schema = f"vfs_p_{secrets.token_hex(4)}"
        admin = create_async_engine(PG)
        async with admin.begin() as c:
            await c.execute(sa.text(f"CREATE SCHEMA {schema}"))
        try:
            print(f"Postgres 16, {where}")
            await walk(DatabaseStorage(url=PG, schema=schema), mounted)
        finally:
            async with admin.begin() as c:
                await c.execute(sa.text(f"DROP SCHEMA {schema} CASCADE"))
            await admin.dispose()


asyncio.run(main())
