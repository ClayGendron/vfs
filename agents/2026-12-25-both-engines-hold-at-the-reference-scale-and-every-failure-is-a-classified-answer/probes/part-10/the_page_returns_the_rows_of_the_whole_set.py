"""Random trees, postures, owners and grants: every page of the prototype against the rows ``dev``'s visible set admits.

The expected rows are the live rows beneath the folder that ``Visibility.holds`` admits at ``list``, read with no
limit. A page starts after a random row's path, a random directory's path or nothing. The caller holds up to 30
grants, so on Postgres both shapes run: the pieces sent as values, and the grants read by the statement.
It also prints what ``tree`` shows of a hidden folder whose one visible row lies beneath the bound.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio
import random

from candidate import run
from sqlalchemy import select
from world import ANN, SYSTEM, analyze, ok, store

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.descent import liveness_filters

LEVELS = ("none", "list", "read")


async def expected(storage, root: str) -> list[tuple[str, int]]:
    host, entry = storage._host, storage._host.tables.entry
    async with host.session_factory() as session:
        view = view_for(await storage._resolution(session, ANN), "list", host, ANN, stamps=False)
        rows = (await session.execute(select(entry).where(*liveness_filters(entry, host.profile, include_meta=False)))).mappings()
        stem = "/" if root == "/" else root + "/"
        found = [r for r in rows if r["path"].startswith(stem) and r["path"] != root and view.holds(r, "list")]
        shape = "grants read" if view.grants_read is not None else "pieces sent"
    return sorted((r["path"], r["depth"]) for r in found), shape


async def main() -> None:
    chance = random.Random(10)
    print("engine | world | statistics | shape | visible rows | pages compared | pages that differ")
    for engine in ("sqlite", "pg"):
        for at in range(6):
            many = at % 2 == 1
            async with store(engine, decided=True) as storage:
                names = ["a", "a!", "a.txt", "b", "b0", "c"]
                paths = {"/" + "/".join(chance.choice(names) for _ in range(chance.randint(1, 5))) for _ in range(220)}
                parents = {p.rsplit("/", n)[0] for p in paths for n in range(1, p.count("/"))}
                files = [Entry(path=Path(p), content="x") for p in sorted(paths - parents)]
                ok(await storage.write(entries=files, parents=True, authority=SYSTEM))
                folders = sorted(parents)
                for folder in ["/", *chance.sample(folders, 8)]:
                    ok(await storage.set_posture(path=Path(folder), posture=chance.choice(LEVELS), authority=SYSTEM))
                for path in chance.sample([*folders, *(str(f.path) for f in files)], 30 if many else 5):
                    ok(await storage.grant(path=Path(path), principal="ann", level=chance.choice(("read", "read_write")), authority=SYSTEM))
                entry = storage._host.tables.entry
                async with storage._host.engine.begin() as connection:
                    mine = [str(f.path) for f in chance.sample(files, 25)]
                    await connection.execute(entry.update().where(entry.c.path.in_(mine)).values(owner_id="ann"))
                ok(await storage.delete(paths=[Path(str(f.path)) for f in chance.sample(files, 15)], authority=SYSTEM))
                if at >= 3:
                    await analyze(storage)
                compared = wrong = 0
                sizes = []
                for root in ("/", *chance.sample([f for f in folders if f.count("/") == 1], 2)):
                    whole, shape = await expected(storage, root)
                    sizes.append(len(whole))
                    base = 0 if root == "/" else root.count("/")
                    starts = [None, *chance.sample([p for p, _ in whole], min(3, len(whole))), root.rstrip("/") + "/a", root.rstrip("/") + "/b0"]
                    for after in starts:
                        for bound in (None, 1, 2, 4):
                            for limit in (1, 7, None):
                                got, _ = await run(storage, ANN, root, after=after, limit=limit, max_depth=bound)
                                want = [p for p, d in whole if (after is None or p > after) and (bound is None or d <= base + bound)]
                                compared += 1
                                wrong += got != want[:limit]
                print(engine, at, at >= 3, shape, sizes, compared, wrong, sep=" | ", flush=True)
    async with store("sqlite") as storage:
        ok(await storage.write(entries=[Entry(path=Path("/h/x/y/f.txt"), content="x")], parents=True, authority=SYSTEM))
        ok(await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM))
        ok(await storage.grant(path=Path("/h/x/y"), principal="ann", level="read", authority=SYSTEM))
        for bound in (None, 1, 2, 3):
            answer = ok(await storage.tree(path=Path("/"), max_depth=bound, authority=ANN))
            print("tree / max_depth =", bound, "shows", [str(row.path) for row in answer.rows])
        print("ls / shows", [str(row.path) for row in ok(await storage.ls(path=Path("/"), authority=ANN)).rows])


asyncio.run(main())
