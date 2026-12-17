"""Fuzz row_visible (SQL) against Rights.admits (Python) on SQLite and Postgres. Usage: fuzz_rowvis.py <trials>."""

import asyncio
import random
import sys

from sqlalchemy import Column, Integer, MetaData, String, Table, insert, select
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE
from vfs.storage.backends.database.ranges import row_visible, visible_span_entries
from vfs.storage.grants import OwnerArm, Rights, cover_all

ALPHA = "ab-0._%é/"


def seg(rng):
    return "".join(rng.choice("ab-0._%é") for _ in range(rng.randint(1, 3)))


def rpath(rng):
    return "/" + "/".join(seg(rng) for _ in range(rng.randint(1, 4)))


def table(pg):
    md = MetaData()
    return md, Table(
        "t", md,
        Column("id", Integer, primary_key=True),
        Column("entry_id", Integer),
        Column("path", String(400, collation="C") if pg else String(400)),
        Column("owner_id", String(20)),
        Column("everyone_level", Integer),
        Column("kind", String(20)),
    )


async def run(url, profile, pg, trials, seed):
    rng = random.Random(seed)
    eng = create_async_engine(url)
    md, t = table(pg)
    bad = 0
    async with eng.begin() as c:
        await c.run_sync(md.drop_all)
        await c.run_sync(md.create_all)
        paths = sorted({rpath(rng) for _ in range(1500)})
        rows = [
            {"id": i, "entry_id": i, "path": p, "owner_id": rng.choice(["bob", "ann", "zed", None]),
             "everyone_level": rng.randint(0, 4), "kind": rng.choice(["file", "directory"])}
            for i, p in enumerate(paths)
        ]
        await c.execute(insert(t), rows)
    for trial in range(trials):
        pool = paths + [rpath(rng) for _ in range(20)]
        n_grants = rng.choice([0, 1, 3, 9, 15, 40])
        spans = cover_all(sorted({rng.choice(pool) for _ in range(n_grants)})) if n_grants else ()
        holes = cover_all(sorted({rng.choice(pool) for _ in range(rng.choice([0, 0, 1, 3, 12]))}))
        sealed = cover_all(sorted({rng.choice(pool) for _ in range(rng.choice([0, 0, 1, 10]))}))
        arms = []
        for owner in ("bob", "ann"):
            k = rng.choice([0, 0, 1, 2, 12])
            if k:
                arms.append(OwnerArm(owner, tuple(sorted({rng.choice(pool) for _ in range(k)} | ({"/"} if rng.random() < 0.3 else set())))))
        try:
            rights = Rights("read", spans or (), tuple(arms), (), holes or (), sealed or ())
        except Exception as exc:  # noqa: BLE001
            print("construct", exc)
            continue
        if rights.whole:
            continue
        pred, _ = row_visible(t, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), rights.need, profile)
        async with eng.connect() as c:
            got = {r[0] for r in await c.execute(select(t.c.path).where(pred))}
        vis = visible_span_entries(t, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), rights.need, profile)
        async with eng.connect() as c:
            ids = [r[0] for r in await c.execute(select(vis.c.entry_id))]
        if len(ids) != len(set(ids)):
            print(profile.name, "trial", trial, "duplicate ids in UNION ALL", len(ids) - len(set(ids)))
        got2 = {rows[i]["path"] for i in ids}
        want = {r["path"] for r in rows if rights.admits(r["path"], r["owner_id"], r["everyone_level"])}
        if got2 != want:
            print(profile.name, "trial", trial, "span_entries extra", sorted(got2 - want)[:5], "missing", sorted(want - got2)[:5])
        if got != want:
            bad += 1
            if bad <= 3:
                print(profile.name, "trial", trial, "extra", sorted(got - want)[:5], "missing", sorted(want - got)[:5])
                print("  spans", len(rights.spans), "holes", len(holes), "sealed", len(sealed), "arms", arms[:2])
    await eng.dispose()
    print(profile.name, "trials", trials, "mismatches", bad)


async def main(trials):
    await run("sqlite+aiosqlite:////tmp/claude-0/s/369549116152/scratchpad/agents/globgrep137/fuzz.db", SQLITE, False, trials, 1)
    await run("postgresql+asyncpg://vfs:vfs@localhost:15416/rv_globgrep137", POSTGRESQL, True, trials, 1)


asyncio.run(main(int(sys.argv[1])))
