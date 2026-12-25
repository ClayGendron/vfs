"""What one bad row in a batch leaves behind, and what a call beyond the pool is answered.

    timeout 580 uv run python what_one_bad_row_and_a_full_pool_answer.py

Each batch holds 60 good rows and one bad one, by verb, on SQLite and on Postgres. The image is every column of every
table; the commits are the engine's own events. The pool is read as SQLAlchemy built it, then drained with a short wait.
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation

SYSTEM = Authority.system()
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
N = 60


def f(folder, n=N):
    return [Path(f"/{folder}/f{i}.txt") for i in range(n)]


def pairs(a, b):
    return [ResolvedPair(src=x, dest=y) for x, y in zip(a, b, strict=True)]


def news(paths):
    return [Entry(path=p, content="new") for p in paths]


GONE = Path("/s/gone.txt")
CALLS = {
    "write, a path under a file": lambda s: s.write(entries=news([*f("n"), Path("/s/f0.txt/x")]), parents=True, authority=SYSTEM),
    "write if_absent, a path that exists": lambda s: s.write(entries=news([*f("n"), Path("/s/f0.txt")]), if_absent=True, parents=True, authority=SYSTEM),
    "write, a file over a directory": lambda s: s.write(entries=news([*f("n"), Path("/s")]), parents=True, authority=SYSTEM),
    "edit, a file without the text": lambda s: s.edit(paths=[*f("s"), Path("/t/f0.txt")], edits=[EditOperation(old="alpha", new="omega")], authority=SYSTEM),
    "chmod, an absent path": lambda s: s.chmod(paths=[*f("s"), GONE], executable=True, authority=SYSTEM),
    "delete, an absent path": lambda s: s.delete(paths=[*f("s"), GONE], authority=SYSTEM),
    "restore, over a live path": lambda s: s.restore(paths=[*f("d"), Path("/s/f0.txt")], authority=SYSTEM),
    "move, an absent source": lambda s: s.move(operations=pairs([*f("s"), GONE], [*f("z"), Path("/z/x")]), authority=SYSTEM),
    "copy, an occupied destination": lambda s: s.copy(operations=pairs([*f("s"), Path("/s/f0.txt")], [*f("z"), Path("/t/f0.txt")]), authority=SYSTEM),
    "mkedge, an absent target": lambda s: s.mkedge(edges=[Edge(source=a, target=b, edge_type="r") for a, b in zip([*f("s"), Path("/s/f0.txt")], [*f("t"), GONE], strict=True)], authority=SYSTEM),
}


async def image(s):
    async with s._host.engine.connect() as conn:
        tables = s._host.tables.entry.metadata.sorted_tables
        return {t.name: sorted(map(repr, (await conn.execute(select(t))).all())) for t in tables}


async def ddl(sql):
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


async def rows(s, engine):
    made = [Entry(path=p, content="alpha") for p in [*f("s"), *f("d")]] + [Entry(path=p, content="beta") for p in f("t")]
    assert (await s.write(entries=[*made, Entry(path=Path("/z"), kind="directory")], parents=True, authority=SYSTEM)).success
    assert (await s.delete(paths=f("d"), authority=SYSTEM)).success
    await s._host.settle_statistics()
    for name, call in CALLS.items():
        before, commits = await image(s), []

        def record(conn):
            commits.append(1)

        event.listen(s._host.engine.sync_engine, "commit", record)
        answer = await call(s)
        event.remove(s._host.engine.sync_engine, "commit", record)
        same = await image(s) == before
        told = [(str(e.kind), str(e.path)) for e in answer.errors]
        print(f"| {engine} | {name} | {told} | {len(commits)} | {'equal' if same else 'CHANGED'} |", flush=True)


async def main():
    print("| Engine | 60 good rows and | errors | commits | every table |\n|---|---|---|---|---|")
    s = InMemoryStorage()
    await rows(s, "SQLite")
    await s.close()
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    await ddl(f"CREATE SCHEMA {schema}")
    try:
        s = PostgresStorage(url=URL, schema=schema)
        await rows(s, "Postgres")
        pool = s.engine.sync_engine.pool
        print(f"\nThe pool PostgresStorage builds with no engine arguments: size {pool.size()}, overflow {pool._max_overflow}, wait {pool._timeout:g} s.")
        await s.close()
        s = PostgresStorage(url=URL, schema=schema, engine_arguments={"pool_size": 2, "max_overflow": 1, "pool_timeout": 1})
        await s.stat(path=Path("/s"), authority=SYSTEM)
        held = [await s.engine.connect() for _ in range(3)]
        answer = await s.stat(path=Path("/s"), authority=SYSTEM)
        print("With size 2, overflow 1 and a wait of 1 s, three connections held, the next call is answered:")
        print([(str(e.kind), e.retryable, e.message, dict(e.data or {})) for e in answer.errors])
        for conn in held:
            await conn.close()
        again = await s.stat(path=Path("/s"), authority=SYSTEM)
        print(f"After the three are returned: success {again.success}.")
        await s.close()
    finally:
        await ddl(f"DROP SCHEMA {schema} CASCADE")


asyncio.run(main())
