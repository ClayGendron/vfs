"""Which verbs send more statements for a larger batch, by verb, by caller, by kind of row, on both engines.

    timeout 580 uv run python which_verbs_grow_with_the_batch.py sqlite|postgres

Each file lies in a directory of its own, so a count that grows with the distinct directories is seen too. A batch of 8
and one of 24 are sent on a fresh store each; the slope is the difference over 16. Counts, never seconds. `open` is a
named caller who reaches every row by the open posture and holds no grant.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from collections import Counter

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
CONTROL = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK", "ANALYZE", "SET")


def files(n, root="/s"):
    return [Path(f"{root}/d{i}/f.txt") for i in range(n)]


def dirs(n, root="/s"):
    return [Path(f"{root}/d{i}") for i in range(n)]


async def world(s, n):
    made = [Entry(path=p, content=f"alpha {p}") for p in [*files(n), *files(n, "/t")]]
    made += [Entry(path=Path("/z"), kind="directory")]
    assert (await s.write(entries=made, parents=True, authority=SYSTEM)).success


def pairs(srcs, dests):
    return [ResolvedPair(src=a, dest=b) for a, b in zip(srcs, dests, strict=True)]


def flat(n):
    return [Path(f"/z/g{i}.txt") for i in range(n)]


CALLS = {
    "read": lambda s, n, who: s.read(paths=files(n), authority=who),
    "stat": lambda s, n, who: s.stat(paths=files(n), authority=who),
    "versions": lambda s, n, who: s.versions(paths=files(n), authority=who),
    "ls of directories": lambda s, n, who: s.ls(paths=dirs(n), authority=who),
    "traverse": lambda s, n, who: s.traverse(method="outbound", paths=dirs(n), authority=who),
    "write, new files": lambda s, n, who: s.write(entries=[Entry(path=p, content="x y z") for p in files(n, "/n")], parents=True, authority=who),
    "write, over files": lambda s, n, who: s.write(entries=[Entry(path=p, content="x y z") for p in files(n)], authority=who),
    "write, append": lambda s, n, who: s.write(entries=[Entry(path=p, content="more") for p in files(n)], append=True, authority=who),
    "edit": lambda s, n, who: s.edit(paths=files(n), edits=[EditOperation(old="alpha", new="omega")], authority=who),
    "chmod": lambda s, n, who: s.chmod(paths=files(n), executable=True, authority=who),
    "mkedge": lambda s, n, who: s.mkedge(edges=[Edge(source=a, target=b, edge_type="r") for a, b in zip(files(n), files(n, "/t"), strict=True)], authority=who),
    "rmedge": lambda s, n, who: s.rmedge(edges=[Edge(source=a, target=b, edge_type="r") for a, b in zip(files(n), files(n, "/t"), strict=True)], authority=who),
    "delete, files": lambda s, n, who: s.delete(paths=files(n), authority=who),
    "delete, directories": lambda s, n, who: s.delete(paths=dirs(n), authority=who),
    "restore, files": lambda s, n, who: s.restore(paths=files(n), authority=who),
    "restore, directories": lambda s, n, who: s.restore(paths=dirs(n), authority=who),
    "restore, one directory elsewhere": lambda s, n, who: s.restore(path=Path("/s"), to=Path("/moved"), authority=who),
    "move, files": lambda s, n, who: s.move(operations=pairs(files(n), flat(n)), authority=who),
    "move, directories": lambda s, n, who: s.move(operations=pairs(dirs(n), dirs(n, "/z")), authority=who),
    "move, files over files": lambda s, n, who: s.move(operations=pairs(files(n), files(n, "/t")), replace=True, authority=who),
    "move, one directory": lambda s, n, who: s.move(operations=pairs([Path("/s")], [Path("/moved")]), authority=who),
    "copy, files": lambda s, n, who: s.copy(operations=pairs(files(n), flat(n)), authority=who),
    "copy, directories": lambda s, n, who: s.copy(operations=pairs(dirs(n), dirs(n, "/z")), authority=who),
    "copy, files over files": lambda s, n, who: s.copy(operations=pairs(files(n), files(n, "/t")), replace=True, authority=who),
    "copy, one file to many": lambda s, n, who: s.copy(operations=pairs(files(1) * n, flat(n)), authority=who),
    "copy, one directory": lambda s, n, who: s.copy(operations=pairs([Path("/s")], [Path("/moved")]), authority=who),
    "destroy, one directory": lambda s, n, who: s.destroy(path=Path("/.vfs/trash/s"), authority=who),
}


async def prepare(name, s, n):
    if name == "rmedge":
        assert (await CALLS["mkedge"](s, n, SYSTEM)).success
    if name.startswith("restore, one") or name.startswith("destroy"):
        assert (await s.delete(path=Path("/s"), authority=SYSTEM)).success
    elif name.startswith("restore"):
        assert (await s.delete(paths=files(n) if "files" in name else dirs(n), authority=SYSTEM)).success


async def count(engine, name, n, who):
    schema = None
    if engine == "sqlite":
        s = InMemoryStorage()
    else:
        schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
        await ddl(f"CREATE SCHEMA {schema}")
        s = PostgresStorage(url=URL, schema=schema)
    try:
        await world(s, n)
        await prepare(name, s, n)
        await s._host.settle_statistics()
        sent = []

        def record(conn, cursor, sql, params, context, many):
            if not sql.lstrip().upper().startswith(CONTROL) and "sqlite_stat1" not in sql and "optimize" not in sql:
                sent.append(" ".join(sql.split())[:70])

        event.listen(s._host.engine.sync_engine, "before_cursor_execute", record)
        answer = await CALLS[name](s, n, who)
        event.remove(s._host.engine.sync_engine, "before_cursor_execute", record)
        return Counter(sent), [str(e.kind) for e in answer.errors][:2]
    finally:
        await s.close()
        if schema:
            await ddl(f"DROP SCHEMA {schema} CASCADE")


async def ddl(sql):
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


async def main():
    engine = sys.argv[1]
    print(f"### {engine}\n\n| Call | system 8 | system 24 | a pair or path more | open 8 | open 24 | a pair or path more | errors |\n|---|---|---|---|---|---|---|---|")
    for name, call in CALLS.items():
        cells, errors = [], []
        for who in (SYSTEM, ANN):
            low, e1 = await count(engine, name, 8, who)
            high, e2 = await count(engine, name, 24, who)
            cells += [low.total(), high.total(), f"{(high.total() - low.total()) / 16:g}"]
            errors += e1 + e2
        print(f"| {name} | " + " | ".join(map(str, cells)) + f" | {sorted(set(errors)) or ''} |", flush=True)


asyncio.run(main())
