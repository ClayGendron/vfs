"""Differential: a partial caller's search against the system's answer kept to that caller's readable rows.

usage: diff.py <sqlite|pg> <seed> <steps>
Random moves, renames, deletes, restores, overwrites, copy-with-replace, between rebuilds and partial passes.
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
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
DIRS = ["/a", "/a.bak", "/a/sub", "/b", "/pub", "/pub/hole", "/secret", "/team", "/team/deep/x", "/z"]
WORDS = ["alpha", "beta", "gamma", "delta", "rare"]


def body(rng: random.Random) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(1, 8))]
    filler = [f"f{rng.randint(0, 50)}" for _ in range(rng.randint(0, 30))]
    return " ".join(words + filler) + "\n"


async def readable(st, paths):
    out = {}
    for p in paths:
        if p not in out:
            out[p] = (await st.holds(path=Path(p), level="read", authority=BOB)).success
    return out


async def check(st, tag, rng, problems):
    for q in ("alpha", "rare beta", "gamma delta"):
        sysres = await st.search(query=q, limit=500, authority=SYSTEM)
        assert sysres.success, sysres.errors
        sysrows = [(str(r.path), round(r.score, 6)) for r in sysres.rows]
        can = await readable(st, [p for p, _ in sysrows])
        expect = [(p, s) for p, s in sysrows if can[p]]
        for limit in (3, 10, 500):
            res = await st.search(query=q, limit=limit, authority=BOB)
            got = [(str(r.path), round(r.score, 6)) for r in res.rows]
            leaks = [p for p, _ in got if not (await readable(st, [p]))[p]]
            if leaks:
                problems.append((tag, q, limit, "LEAK", leaks))
            if res.lexical_stats is not None:
                problems.append((tag, q, limit, "STATS", res.lexical_stats))
            if limit == 500:
                if sorted(p for p, _ in got) != sorted(p for p, _ in expect):
                    problems.append((tag, q, limit, "SET", sorted(set(p for p, _ in expect) ^ set(p for p, _ in got))))
            else:
                es = sorted(s for _, s in expect)[::-1][:limit]
                sysmap = dict(sysrows)
                gs = sorted((sysmap.get(p, -1.0) for p, _ in got), reverse=True)
                if len(gs) != len(es):
                    problems.append((tag, q, limit, "SHORT", len(gs), len(es)))
                elif gs != es:
                    problems.append((tag, q, limit, "SCORES", gs, es))
            terms = (res.legs or {}).get("lexical", {}).get("terms")
            if terms is not None and got:
                # every term named must be held by some returned row
                for t in terms:
                    held = False
                    for p, _ in got:
                        r = await st.read(path=Path(p), authority=SYSTEM)
                        if r.success and t in (r.rows[0].content or ""):
                            held = True
                            break
                    if not held:
                        problems.append((tag, q, limit, "TERM", t))


async def main(engine: str, seed: int, steps: int):
    rng = random.Random(seed)
    st, handle = await store(engine, f"diff{seed}")
    problems: list = []
    try:
        assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await st.set_posture(path=Path("/pub"), posture="read", authority=SYSTEM)).success
        assert (await st.set_posture(path=Path("/pub/hole"), posture="none", authority=SYSTEM)).success
        extra = [f"/secret/g{i}" for i in range(10)] if len(sys.argv) > 4 else []
        for g in ("/a", "/team", "/b/one.txt", "/z/p", *extra):
            assert (await st.grant(path=Path(g), principal="bob", level="read", authority=SYSTEM)).success
        files = {}
        n = 0
        for d in DIRS:
            for _ in range(rng.randint(2, 6)):
                n += 1
                files[f"{d}/f{n}.txt"] = body(rng)
        files["/b/one.txt"] = body(rng)
        for g in extra:
            files[f"{g}/k.txt"] = body(rng)
            files[f"{g}.bak/k.txt"] = body(rng)
        files["/z/p/q.txt"] = "alpha rare\n"
        files["/z/p.bak"] = "alpha rare rare\n"
        files["/z/p/inner.txt"] = "alpha\n"
        files["/z/p0"] = "alpha alpha\n"
        r = await st.write(entries=[Entry(path=Path(p), content=c) for p, c in files.items()], parents=True, authority=SYSTEM)
        assert r.success, r.errors
        assert (await st.rebuild()).success
        await check(st, "start", rng, problems)
        trashed = []
        for step in range(steps):
            live = sorted(files)
            op = rng.choice(["move", "move", "movedir", "delete", "restore", "write", "copyrep", "new"])
            try:
                if op == "move" and live:
                    src = rng.choice(live)
                    dst = f"{rng.choice(DIRS)}/m{step}.txt"
                    r = await st.move(operations=[ResolvedPair(Path(src), Path(dst))], parents=True, authority=SYSTEM) if False else await st.move(operations=[ResolvedPair(Path(src), Path(dst))], authority=SYSTEM)
                    if r.success:
                        files[dst] = files.pop(src)
                elif op == "movedir":
                    src = rng.choice(["/a/sub", "/team/deep", "/secret", "/pub/hole", "/a.bak"])
                    dst = rng.choice(["/a", "/team", "/secret", "/pub", "/b"]) + f"/d{step}"
                    r = await st.move(operations=[ResolvedPair(Path(src), Path(dst))], authority=SYSTEM)
                    if r.success:
                        for p in [p for p in files if p.startswith(src + "/")]:
                            files[dst + p[len(src):]] = files.pop(p)
                        await st.mkdir(path=Path(src), authority=SYSTEM) if hasattr(st, "mkdir") else None
                elif op == "delete" and live:
                    src = rng.choice(live)
                    r = await st.delete(path=Path(src), authority=SYSTEM)
                    if r.success:
                        trashed.append((src, files.pop(src)))
                elif op == "restore" and trashed:
                    src, c = trashed.pop(rng.randrange(len(trashed)))
                    dst = f"{rng.choice(DIRS)}/r{step}.txt"
                    r = await st.restore(path=Path(src), to=Path(dst), parents=True, authority=SYSTEM)
                    if r.success:
                        files[dst] = c
                elif op == "write" and live:
                    src = rng.choice(live)
                    c = body(rng)
                    r = await st.write(entries=[Entry(path=Path(src), content=c)], authority=SYSTEM)
                    if r.success:
                        files[src] = c
                elif op == "copyrep" and len(live) > 1:
                    src, dst = rng.sample(live, 2)
                    r = await st.copy(operations=[ResolvedPair(Path(src), Path(dst))], replace=True, authority=SYSTEM)
                    if r.success:
                        files[dst] = files[src]
                elif op == "new":
                    dst = f"{rng.choice(DIRS)}/n{step}.txt"
                    c = body(rng)
                    r = await st.write(entries=[Entry(path=Path(dst), content=c)], parents=True, authority=SYSTEM)
                    if r.success:
                        files[dst] = c
            except Exception as exc:  # noqa: BLE001
                problems.append((step, op, "EXC", repr(exc)[:200]))
            phase = rng.random()
            if phase < 0.3:
                assert (await st.refresh()).success
            elif phase < 0.4:
                assert (await st.rebuild()).success
            await check(st, f"step{step}:{op}", rng, problems)
        assert (await st.refresh()).success
        await check(st, "final-refresh", rng, problems)
        assert (await st.rebuild()).success
        await check(st, "final-rebuild", rng, problems)
    finally:
        await st.close()
        await drop(engine, handle)
    print(engine, seed, "problems", len(problems))
    for p in problems[:15]:
        print("  ", p)


asyncio.run(main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3])))
