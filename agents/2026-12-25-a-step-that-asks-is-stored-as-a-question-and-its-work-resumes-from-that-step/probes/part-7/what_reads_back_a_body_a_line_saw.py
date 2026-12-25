"""Which key reads back the body a line's `cat` saw, after each thing that can happen to its file, and what it costs.

Run once with SQLite in memory and once with VFS_PROBE_PG set to a Postgres URL. Prints states and statement counts.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid

from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Principal, VersionReadTarget
from vfs.paths import Path
from vfs.results import ResultError
from vfs.storage.backends.database import DatabaseStorage

ALICE, BOB = Authority.of(Principal("alice")), Authority.of(Principal("bob"))
SEEN = frozenset({"content", "data", "content_hash"})


async def nothing(fs, p): ...
async def rewritten(fs, p): await fs.write(path=p, content="new\n", authority=ALICE)
async def appended(fs, p): await fs.write(path=p, content="more\n", append=True, authority=ALICE)
async def chmodded(fs, p): await fs.chmod(p, executable=True, authority=ALICE)
async def moved(fs, p): await fs.move(p, p + ".moved", authority=ALICE)
async def deleted(fs, p): await fs.delete(p, authority=ALICE)
async def made_again(fs, p): await fs.delete(p, authority=ALICE); await fs.write(path=p, content="other\n", authority=ALICE)
async def replaced_by_move(fs, p):
    await fs.write(path=p + ".x", content="other\n", authority=ALICE); await fs.move(p + ".x", p, replace=True, authority=ALICE)
async def replaced_by_copy(fs, p):
    await fs.write(path=p + ".x", content="other\n", authority=ALICE); await fs.copy(p + ".x", p, replace=True, authority=ALICE)
async def chmod_then_read(fs, p): await fs.write(path=p, content="new\n", authority=ALICE); await fs.chmod(p, executable=True, authority=ALICE)
async def destroyed(fs, p): await fs.delete(p, authority=ALICE); await fs.destroy("/trash" + p, authority=Authority.system())


async def main() -> None:
    url = os.environ.get("VFS_PROBE_PG")
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    if url:
        engine = create_async_engine(url)
        async with engine.begin() as c:
            await c.execute(text(f"CREATE SCHEMA {schema}"))
        storage = DatabaseStorage(url=url, schema=schema)
    else:
        engine = None
        storage = DatabaseStorage(url="sqlite+aiosqlite:///" + sys.argv[1])
    ran: list[str] = []
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.mkdir("/w", authority=ALICE)
    event.listen(Engine, "before_cursor_execute", lambda c, cur, s, *a: ran.append(s))
    print(f"### {"postgres 16" if url else "sqlite"}\n")
    print("traits:", {k: v for k, v in storage.traits().items() if k in ("session_changes", "vid", "versions")}, "\n")
    print("| What happened to the file since | By its path | By its id | The id's vid at the version seen is the vid seen |")
    print("|---|---|---|---|")
    try:
        for what in (nothing, rewritten, appended, chmodded, chmod_then_read, moved, deleted, made_again, replaced_by_move, replaced_by_copy, destroyed):
            for form, body in (("text", {"content": "one\n"}), ("bytes", {"data": b"\xff\x00one"})):
                if form == "bytes" and what is appended:
                    continue
                p = f"/w/{what.__name__}_{form}"
                await fs.write(path=p, authority=ALICE, **body)
                if what is chmod_then_read:
                    await fs.chmod(p, executable=True, authority=ALICE)
                row = (await fs.read(p, columns=SEEN, authority=ALICE)).rows[0]
                saw = row.data if row.data is not None else (row.content or "").encode()
                found = await storage.find_entries(entries=(), paths=[p], authority=ALICE)
                assert not isinstance(found, ResultError)
                entry = found[1][p].entry_id
                await what(fs, p)

                async def by(entry_id):
                    got = await storage.read_versions(targets=[VersionReadTarget(Path(p), row.version, SEEN, entry_id=entry_id)], authority=ALICE)
                    if not got.rows:
                        return str(got.errors[0].kind)
                    r = got.rows[0]
                    b = r.data if r.data is not None else (r.content or "").encode()
                    return f"{'the body seen' if b == saw else 'ANOTHER BODY'}, hash {'equal' if r.content_hash == row.content_hash else 'differs'}, vid {'equal' if r.vid == row.vid else 'differs'}"

                now = await storage.find_entries(entries=[(entry, row.version)], paths=(), authority=ALICE)
                same = now[0][entry].before_vid == row.vid if entry in now[0] else "no such entry"
                print(f"| {what.__name__}, {form} | {await by(None)} | {await by(entry)} | {same} |")
        print("\nStatements, transaction control left out:\n")
        paths = [f"/w/many{n}" for n in range(1000)]
        from vfs.models import Entry
        await fs.write([Entry(path=Path(p), content=f"{p}\n") for p in paths], authority=ALICE)
        rows = {str(r.path): r for r in (await fs.read(paths=paths, columns=SEEN, authority=ALICE)).rows}

        def count():
            n = len([s for s in ran if s.split()[0].upper() in ("SELECT", "WITH")])
            ran.clear()
            return n

        for size in (1, 1000):
            some = paths[:size]
            count()
            found = await storage.find_entries(entries=(), paths=some, authority=ALICE)
            a = count()
            ids = [(found[1][p].entry_id, rows[p].version) for p in some]
            await storage.find_entries(entries=ids, paths=(), authority=ALICE)
            b = count()
            await storage.read_versions(targets=[VersionReadTarget(Path(p), rows[p].version, SEEN, entry_id=i) for p, (i, _) in zip(some, ids)], authority=ALICE)
            print(f"- {size} files: {a} to find ids by path, {b} to prove them by vid, {count()} to read the bodies")
        await fs.grant("/w", "bob", "read", authority=Authority.system())
        t = VersionReadTarget(Path("/w/many0"), 1, SEEN, entry_id=ids[0][0])
        await fs.set_posture("/w", "none", authority=Authority.system())
        got = await storage.read_versions(targets=[t], authority=BOB)
        print("- bob, with a grant at the folder:", [str(e.kind) for e in got.errors] or "the body")
        await fs.revoke("/w", "bob", authority=Authority.system())
        got = await storage.read_versions(targets=[t], authority=BOB)
        print("- bob, after the revoke:", [str(e.kind) for e in got.errors] or "the body")
    finally:
        await fs.close()
        if engine is not None:
            async with engine.begin() as c:
                await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            await engine.dispose()


asyncio.run(main())
