"""Differential for an owner beside its spans: bob owns files in many folders, interleaved with strong hidden ones.

usage: ownerdiff.py <sqlite|pg> <seed>
Each check compares bob's top-k (small window) with the system's answer kept to the rows bob can read.
"""
from __future__ import annotations

import asyncio
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
from crowd import drop, store  # noqa: E402

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import search as S
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
WEAK = "alpha " + " ".join(f"filler{i}" for i in range(40)) + "\n"
STRONG = "alpha alpha alpha\n"
SMALL, BIG = 8, 100_000
FOLDERS = [f"/d{i:02}" for i in range(12)]


async def readable(st, cache, p):
    if p not in cache:
        cache[p] = (await st.read(path=Path(p), authority=BOB)).success
    return cache[p]


async def check(st, tag, problems):
    S.FUSION_K = BIG
    sysres = await st.search(query="alpha", limit=5000, authority=SYSTEM)
    assert sysres.success and not [e for e in sysres.errors if e.kind == "vfs.truncated"], sysres.errors
    sysrows = [(str(r.path), round(r.score, 6)) for r in sysres.rows]
    cache: dict = {}
    expect = [(p, s) for p, s in sysrows if await readable(st, cache, p)]
    sysmap = dict(sysrows)
    S.FUSION_K = SMALL
    for limit in (3, 8):
        res = await st.search(query="alpha", limit=limit, authority=BOB)
        got = [str(r.path) for r in res.rows]
        trunc = [e.data for e in res.errors if "trunc" in str(e.kind)]
        leaks = [p for p in got if not await readable(st, cache, p)]
        if leaks:
            problems.append((tag, limit, "LEAK", leaks))
        es = sorted((s for _, s in expect), reverse=True)[:limit]
        gs = sorted((sysmap.get(p, -1.0) for p in got), reverse=True)
        if len(gs) != len(es):
            problems.append((tag, limit, "SHORT", len(gs), len(es), trunc))
        elif gs != es:
            problems.append((tag, limit, "SCORES", gs[:5], es[:5]))
    S.FUSION_K = BIG
    return len(expect)


async def main(engine: str, seed: int):
    rng = random.Random(seed)
    st, handle = await store(engine, f"odiff{seed}")
    problems: list = []
    log = []
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        for d in FOLDERS:
            assert (await st.grant(path=Path(d), principal="bob", level="read_write", authority=SYSTEM)).success
        mine = [f"{d}/f{j:03}.txt" for d in FOLDERS for j in range(0, 200, 25)]
        r = await st.write(entries=[Entry(path=Path(p), content=WEAK) for p in mine], parents=True, authority=BOB)
        assert r.success, r.errors
        hidden = [f"{d}/f{j:03}.txt" for d in FOLDERS for j in range(200) if j % 25]
        hidden += [f"/x{i}/h{j}.txt" for i in range(3) for j in range(30)]
        r = await st.write(entries=[Entry(path=Path(p), content=STRONG) for p in hidden], parents=True, authority=SYSTEM)
        assert r.success, r.errors
        for d in FOLDERS:
            assert (await st.revoke(path=Path(d), principal="bob", authority=SYSTEM)).success
        assert (await st.rebuild()).success
        log.append(("start", await check(st, "start", problems)))
        owned = list(mine)
        for step in range(14):
            op = rng.choice(["move", "movehidden", "trash", "regrant", "newowned", "overwrite", "movedir"])
            if op == "move" and owned:
                src = owned.pop(rng.randrange(len(owned)))
                dst = f"{rng.choice(FOLDERS)}/f{rng.randrange(200):03}b{step}.txt"
                r = await st.move(operations=[ResolvedPair(Path(src), Path(dst))], authority=SYSTEM)
                owned.append(dst if r.success else src)
            elif op == "movehidden":
                src = f"/x{rng.randrange(3)}"
                dst = f"{rng.choice(FOLDERS)}/sub{step}"
                r = await st.move(operations=[ResolvedPair(Path(src), Path(dst))], authority=SYSTEM)
            elif op == "movedir":
                src = rng.choice(FOLDERS)
                dst = f"{rng.choice(FOLDERS)}/in{step}"
                r = await st.move(operations=[ResolvedPair(Path(src), Path(dst))], authority=SYSTEM)
                if r.success:
                    owned = [dst + p[len(src):] if p.startswith(src + "/") else p for p in owned]
                    FOLDERS.remove(src)
                    await st.mkdir(path=Path(src), authority=SYSTEM) if hasattr(st, "mkdir") else None
                    FOLDERS.append(src)
            elif op == "trash" and owned:
                src = owned.pop(rng.randrange(len(owned)))
                r = await st.delete(path=Path(src), authority=SYSTEM)
            elif op == "regrant":
                d = rng.choice(FOLDERS)
                r = await st.grant(path=Path(d), principal="bob", level="read", authority=SYSTEM)
                if rng.random() < 0.5:
                    log.append((step, "regrant-check", await check(st, f"step{step}:regrant-held", problems)))
                    r = await st.revoke(path=Path(d), principal="bob", authority=SYSTEM)
            elif op == "newowned":
                d = rng.choice(FOLDERS)
                assert (await st.grant(path=Path(d), principal="bob", level="read_write", authority=SYSTEM)).success
                p = f"{d}/f{rng.randrange(200):03}n{step}.txt"
                r = await st.write(entries=[Entry(path=Path(p), content=WEAK)], parents=True, authority=BOB)
                if r.success:
                    owned.append(p)
                assert (await st.revoke(path=Path(d), principal="bob", authority=SYSTEM)).success
            elif op == "overwrite" and owned:
                p = rng.choice(owned)
                r = await st.write(entries=[Entry(path=Path(p), content=WEAK + "alpha\n")], authority=SYSTEM)
            else:
                continue
            phase = rng.random()
            if phase < 0.45:
                assert (await st.refresh()).success
            elif phase < 0.6:
                assert (await st.rebuild()).success
            log.append((step, op, getattr(r, "success", None), await check(st, f"step{step}:{op}", problems)))
        assert (await st.refresh()).success
        log.append(("final-refresh", await check(st, "final-refresh", problems)))
        assert (await st.rebuild()).success
        log.append(("final-rebuild", await check(st, "final-rebuild", problems)))
    finally:
        await st.close()
        await drop(engine, handle)
    print(engine, seed, "steps", log)
    print(engine, seed, "problems", len(problems))
    for p in problems[:12]:
        print("  ", p)


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
