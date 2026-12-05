"""A create deep in a subtree commits while a cascade delete, a move, a copy or a restore of that subtree runs.

Run from the repository root, with this file's path as PROBE:

    uv run python PROBE postgres URL
    uv run python PROBE sqlite

Each case seeds /a/b/old.md, starts a create (a write of /a/b/new.md, a
write of /a/b/c/d/new.md that makes its parents, or a mkdir -p of
/a/b/c/d), pauses it right after its guarded parent bump (the bump holds
/a/b's row lock, the inserts are uncommitted), then starts the rival
topology call on its own connection and releases the create once the
rival is seen waiting on a lock (Postgres) or after a fixed wait
(SQLite). Every case runs with the create at the engine's write
isolation and again at READ COMMITTED. A row live under a deleted
directory, or a live row whose parent row's path is not its own parent
path, is printed as TORN.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import backend, writes
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
REAL_BUMP = writes._bump_parents
REAL_OPTIONS = backend.op_execution_options
CREATES = ("write", "write-parents", "mkdir-parents")
RIVALS = ("delete", "move", "copy-out", "copy-in", "restore")


async def rows(storage: Any, schema: str | None) -> list[tuple[Any, ...]]:
    table = f"{schema}.vfs_entries" if schema else "vfs_entries"
    async with storage._host.engine.connect() as conn:
        found = await conn.execute(
            text(
                f"SELECT e.path, e.deleted_at IS NOT NULL, p.path, p.deleted_at IS NOT NULL FROM {table} e"
                f" LEFT JOIN {table} p ON p.entry_id = e.parent_id ORDER BY e.path"
            )
        )
        return [tuple(r) for r in found]


def torn(found: list[tuple[Any, ...]]) -> list[str]:
    bad = []
    for path, deleted, parent, parent_deleted in found:
        if deleted or path == "/":
            continue
        expected = path.rsplit("/", 1)[0] or "/"
        if parent_deleted or parent != expected:
            bad.append(f"{path} (parent row at {parent}, deleted={parent_deleted})")
    return bad


def create_call(storage: Any, create: str, top: str) -> Any:
    if create == "write":
        return storage.write(entries=[Entry(path=Path(f"{top}/b/new.md"), content="n")])
    if create == "write-parents":
        return storage.write(entries=[Entry(path=Path(f"{top}/b/c/d/new.md"), content="n")], parents=True)
    return storage.mkdir(path=Path(f"{top}/b/c/d"), parents=True)


def rival_call(storage: Any, rival: str) -> Any:
    if rival == "delete":
        return storage.delete(path=Path("/a"), authority=SYSTEM)
    if rival == "move":
        return storage.move(operations=[ResolvedPair(Path("/a"), Path("/z"))])
    if rival == "copy-out":
        return storage.copy(operations=[ResolvedPair(Path("/a"), Path("/z"))])
    if rival == "copy-in":
        return storage.copy(operations=[ResolvedPair(Path("/q"), Path("/a/b/q"))])
    return storage.restore(path=Path("/r"), authority=SYSTEM)


async def scenario(storage: Any, schema: str | None, create: str, rival: str, url: str | None) -> list[str]:
    seed = [Entry(path=Path("/a/b/old.md"), content="o"), Entry(path=Path("/q/x.md"), content="q")]
    assert (await storage.write(entries=seed, parents=True)).success
    if rival == "restore":
        # The create remakes /r's directories fresh while the restore brings the deleted /r back.
        assert (await storage.write(entries=[Entry(path=Path("/r/b/old.md"), content="o")], parents=True)).success
        assert (await storage.delete(path=Path("/r"), authority=SYSTEM)).success
    bumped, release = asyncio.Event(), asyncio.Event()
    armed = True

    async def paused_bump(*args: Any, **kwargs: Any) -> Any:
        nonlocal armed
        out = await REAL_BUMP(*args, **kwargs)
        if armed:
            armed = False
            bumped.set()
            await release.wait()
        return out

    writes._bump_parents = paused_bump
    lines = []
    try:
        made = asyncio.ensure_future(create_call(storage, create, "/r" if rival == "restore" else "/a"))
        await asyncio.wait_for(bumped.wait(), 10)
        topo = asyncio.ensure_future(rival_call(storage, rival))
        waiting: list[str] = []
        if url is not None:
            eng = create_async_engine(url)
            for _ in range(40):
                await asyncio.sleep(0.05)
                async with eng.connect() as conn:
                    waiting = [
                        r[0]
                        for r in await conn.execute(
                            text(
                                "SELECT left(query, 50) FROM pg_stat_activity"
                                " WHERE wait_event_type = 'Lock' AND datname = current_database()"
                            )
                        )
                    ]
                if waiting or topo.done():
                    break
            await eng.dispose()
        else:
            await asyncio.sleep(0.5)
        lines.append(f"rival done before create commits: {topo.done()}; waiting on a lock: {waiting}")
        release.set()
        m = await asyncio.wait_for(made, 30)
        t = await asyncio.wait_for(topo, 30)
        lines.append(f"create ok={m.success} {[e.kind for e in m.errors]}; rival ok={t.success} {t.errors}")
    finally:
        writes._bump_parents = REAL_BUMP
    bad = torn(await rows(storage, schema))
    lines.append(f"TORN {bad}" if bad else "clean")
    return lines


def read_committed(profile: Any, *, writer: bool) -> dict[str, str | bool]:
    options = REAL_OPTIONS(profile, writer=writer)
    if "isolation_level" in options:
        options["isolation_level"] = "READ COMMITTED"
    return options


async def one(which: str, url: str | None, create: str, rival: str) -> list[str]:
    if which == "postgres":
        assert url is not None
        schema = f"vfs_probe_{uuid.uuid4().hex[:10]}"
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        storage = PostgresStorage(url=url, schema=schema)
        try:
            return await scenario(storage, schema, create, rival, url)
        finally:
            await storage.close()
            async with admin.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            await admin.dispose()
    with tempfile.TemporaryDirectory() as scratch:
        storage = SQLiteStorage(path=os.path.join(scratch, "probe.db"))
        try:
            return await scenario(storage, None, create, rival, None)
        finally:
            await storage.close()


async def main() -> None:
    which = sys.argv[1]
    url = sys.argv[2] if which == "postgres" else None
    isolations = ("default", "read-committed") if which == "postgres" else ("default",)
    for isolation in isolations:
        backend.op_execution_options = read_committed if isolation == "read-committed" else REAL_OPTIONS
        for rival in RIVALS:
            for create in CREATES:
                if rival == "restore" and create == "write":
                    continue
                for line in await one(which, url, create, rival):
                    print(f"{which} {isolation:14} {rival:8} {create:13} {line}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
