"""Random trees, postures, owners and grants: every page of the amended read against the rows ``Rights.admits``.

The expected rows are the live rows beneath the folder that the caller's rights admit at ``list``, judged in Python.
Each tree is read six ways: as it stands; with a hole, as while a change of posture is in flight; with a sealed
region; with a sealed region and one folder in it joined, as in a session's folder; with a sealed
region beside a widened one; and with a widened region alone. The
limits are 1, 7 and none, and a whole call is read in pages of 25 rows.

    uv run python <this file>
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import replace

from amended import amended_schema, run
from sqlalchemy import select

import world

world.decided_schema = amended_schema
from world import ANN, SYSTEM, analyze, ok, store

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.caller_rights import view_for
from vfs.storage.backends.database.descent import liveness_filters
from vfs.storage.grants import cover, union

LEVELS = ("none", "list", "read")


async def expected(storage, root: str, reshape):
    host, entry = storage._host, storage._host.tables.entry
    async with host.session_factory() as session:
        view = view_for(await storage._resolution(session, ANN), "list", host, ANN, stamps=False)
        view.rights = reshape(view.rights)
        rows = (await session.execute(select(entry).where(*liveness_filters(entry, host.profile, include_meta=False)))).mappings()
        stem = "/" if root == "/" else root + "/"
        found = [r for r in rows if r["path"].startswith(stem) and r["path"] != root and view.rights.admits(r["path"], r["owner_id"], r["everyone_level"])]
        shape = "grants read" if view.grants_read is not None else "pieces sent"
    return sorted((r["path"], r["depth"]) for r in found), shape


async def main() -> None:
    chance = random.Random(10)
    print("| engine | world | statistics | rights | shape | visible rows | pages compared | pages that differ |\n|---|---|---|---|---|---|---|---|")
    for engine in ("sqlite", "pg"):
        for at in range(4):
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
                if at >= 2:
                    await analyze(storage)
                region, inner = chance.sample([f for f in folders if f.count("/") == 1], 1)[0], None
                inner = next((f for f in folders if f.startswith(region + "/")), region + "/none")
                shapes = {
                    "as they stand": lambda r: r,
                    "a hole": lambda r: replace(r, holes=cover(region)),
                    "sealed": lambda r: r.sealed_at(region),
                    "sealed, one folder joined": lambda r: r.sealed_at(region).with_folder(inner, itself=False),
                    "sealed, and widened elsewhere": lambda r: replace(
                        r, spans=union(r.spans, cover("/b")), widened=cover("/b")
                    ).sealed_at(region if region != "/b" else "/c"),
                    "widened": lambda r: replace(r, spans=union(r.spans, cover(region)), widened=cover(region)),
                }
                for told, reshape in shapes.items():
                    compared = wrong = 0
                    sizes = []
                    for root in ("/", region):
                        whole, shape = await expected(storage, root, reshape)
                        sizes.append(len(whole))
                        base = 0 if root == "/" else root.count("/")
                        starts = [None, *chance.sample([p for p, _ in whole], min(2, len(whole))), root.rstrip("/") + "/b0"]
                        for after in starts:
                            for bound in (None, 1, 3):
                                for limit in (1, 7, None):
                                    got, _ = await run(storage, ANN, root, after=after, limit=limit, max_depth=bound, reshape=reshape, fill=25)
                                    want = [p for p, d in whole if (after is None or p > after) and (bound is None or d <= base + bound)]
                                    compared += 1
                                    wrong += got != want[:limit]
                    print(f"| {engine} | {at} | {at >= 2} | {told} | {shape} | {sizes} | {compared} | {wrong} |", flush=True)


asyncio.run(main())
