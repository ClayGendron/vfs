"""Differential: Visibility.entries() (visible_span_entries SQL) vs Visibility.holds (the Python authority).

usage: fuzz_visible.py URL SEEDS
Random tree, random postures (files and folders), grants to a user and a group, files owned by named callers.
"""
import asyncio, random, sys
from sqlalchemy import select
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.rights import RightsCache, Resolution, Visibility, resolve_authority, RIGHTS_FIELDS
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path

URL, SEEDS = sys.argv[1], int(sys.argv[2])
SYSTEM = Authority.system()
LEVELS = ["none", "list", "read", "write", "read_write"]


async def one(seed: int) -> int:
    rng = random.Random(seed)
    st = DatabaseStorage(url=URL.replace("SEED", str(seed)))
    dirs = ["/a", "/a/b", "/a/b/c", "/a/d", "/e", "/e/f", "/g", "/a/b0", "/a/b/c/x"]
    files = [f"{d}/f{i}.md" for d in dirs for i in range(3)]
    owners = {}
    for f in files:
        who = rng.choice([None, "u1", "u2", "grp"])
        auth = SYSTEM if who in (None, "grp") else Authority.of(Principal(who))
        r = await st.write(entries=[Entry(path=Path(f), content="x\n")], parents=True, authority=SYSTEM)
        assert r.success, r.errors
        owners[f] = who
    await st.add_member(group="team", member="u1", authority=SYSTEM)
    for p in rng.sample(dirs + files, 6):
        await st.set_posture(path=Path(p), posture=rng.choice(["none", "list", "read", "read_write"]), authority=SYSTEM)
    for p in rng.sample(dirs + files, 4):
        await st.grant(path=Path(p), principal=rng.choice(["u1", "group:team", "u2"]), level=rng.choice(["list", "read", "read_write"]), authority=SYSTEM)
    host = st._host
    bad = 0
    async with host.session_factory() as session:
        e = host.tables.entry
        # set owners directly so owner arms are exercised
        for f, who in owners.items():
            if who is not None:
                await session.execute(e.update().where(e.c.path == f).values(owner_id=who if who != "grp" else "group:team"))
        await session.commit()
        for who in ["u1", "u2", "u3"]:
            res = await resolve_authority(session, host.tables, host.profile, host.membership_budget,
                                          Authority.of(Principal(who)), cache=None)
            if not isinstance(res, Resolution):
                continue
            for need in ("list", "read"):
                view = Visibility(res, need, host.tables, host.profile, host.membership_budget, host.parameter_budget)
                vis = view.entries()
                rows = (await session.execute(select(e.c.entry_id, e.c.path, *(e.c[f] for f in sorted(RIGHTS_FIELDS))))).mappings().all()
                truth = {r["entry_id"] for r in rows if view.holds(r, need)}
                if vis is None:
                    continue
                got = set((await session.execute(select(vis.c.entry_id))).scalars())
                gotlist = list((await session.execute(select(vis.c.entry_id))).scalars())
                path_of = {r["entry_id"]: r["path"] for r in rows}
                if got != truth or len(gotlist) != len(got):
                    bad += 1
                    print(f"seed {seed} {who} {need}: extra={sorted(path_of[x] for x in got - truth)} missing={sorted(path_of[x] for x in truth - got)} dups={len(gotlist)-len(got)}")
    await st.close()
    return bad


async def main():
    total = 0
    for s in range(SEEDS):
        total += await one(s)
    print("mismatching views:", total)


asyncio.run(main())
