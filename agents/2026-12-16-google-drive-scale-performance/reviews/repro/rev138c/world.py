"""Independent judge: build a random world, ask every set-returning verb, and judge from first principles.

Usage: python world.py SEED ENGINE OUT.json   (ENGINE: pg URL or 'sqlite')
Runs unchanged against the base and the head checkouts.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Edge, Entry
from vfs.paths import Path, TRASH_ROOT
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
RANK = {"none": 0, "list": 1, "read": 2, "add": 3, "contribute": 4, "read_write": 5}
LEVELS = ["list", "read", "add", "contribute", "read_write"]
NAMES = ["a", "a0", "a-x", "a!", "a.b", "a b", "a00", "é", "b", "b0", "~z", "Z"]
CALLERS = {"u8": 3, "u9": 6, "u250": 250, "u2000": 2000}  # pad grant counts on paths that do not exist
TAKEN: list[tuple[str, bool]] = []


def covers(prefix: str, path: str) -> bool:
    return prefix == "/" or path == prefix or path.startswith(prefix + "/")


def build(rng: random.Random):
    dirs = {"/"}
    files = set()

    def grow(parent: str, depth: int) -> None:
        for name in rng.sample(NAMES, rng.randint(2, 6 if depth < 2 else 3)):
            child = ("" if parent == "/" else parent) + "/" + name
            if depth < 4 and rng.random() < 0.55:
                dirs.add(child)
                grow(child, depth + 1)
            else:
                files.add(child)

    grow("/", 0)
    every = sorted(dirs | files)
    groups = ["group:g1", "group:g2", "group:g3", "group:g4", "group:g5", "group:g6"]
    # depth 3 chain g1<g2<g3; diamond g1<g5, g4<g5; g6 in two parents g2 and g4
    memberships = [("group:g2", "group:g1"), ("group:g3", "group:g2"), ("group:g5", "group:g1"),
                   ("group:g5", "group:g4"), ("group:g2", "group:g6"), ("group:g4", "group:g6")]
    callers = list(CALLERS)
    for c in callers:
        memberships.append((rng.choice(["group:g1", "group:g6", "group:g4"]), c))
    principals = ["shared", *groups]
    grants = []
    for _ in range(rng.randint(4, 14)):
        kind = rng.random()
        if kind < 0.55:
            p = rng.choice(every[1:])
        elif kind < 0.7:
            base = rng.choice(every[1:])
            p = base + rng.choice(["0", "-x", "!", "/nope"])
        elif kind < 0.75:
            p = "/nothere/" + rng.choice(NAMES)
        else:
            d = rng.choice(sorted(dirs - {"/"}) or ["/a"])
            p = d
        grants.append((rng.choice(principals), p, rng.choice(LEVELS)))
    if rng.random() < 0.08:
        grants.append((rng.choice(groups), "/", rng.choice(LEVELS)))
    postures = [("/", rng.choice(["none", "none", "list", "read"]))]
    for _ in range(rng.randint(0, 4)):
        postures.append((rng.choice(sorted(dirs)), rng.choice(["none", *LEVELS])))
    owners = {}
    for f in sorted(files):
        r = rng.random()
        owners[f] = None if r < 0.75 else rng.choice(["other", "u250", "u9", "u8"])
    deep = [p for p in every if p.count("/") >= 3]
    trash = rng.sample(deep, min(len(deep), rng.randint(0, 3)))
    return dirs, files, memberships, grants, postures, owners, trash


def judge(world, caller: str, live: set[str]):
    dirs, files, memberships, grants, postures, owners, _ = world
    principals = {caller}
    changed = True
    while changed:
        changed = False
        for g, m in memberships:
            if m in principals and g not in principals:
                principals.add(g)
                changed = True
    held = [(p, RANK[lv]) for pr, p, lv in grants if pr in principals or pr == "shared" and False]
    held = [(p, RANK[lv]) for pr, p, lv in grants if pr in principals]
    held += [(f"/zz/{caller}/p{i:05d}", 5) for i in range(CALLERS[caller])]
    post = {}
    for p, lv in postures:
        post[p] = RANK[lv]

    def rank(path: str) -> int:
        best = 0
        deepest = max((p for p in post if covers(p, path)), key=len)
        best = post[deepest]
        for p, r in held:
            if covers(p, path):
                best = max(best, r)
        if owners.get(path) == caller:
            best = 5
        return best

    return {p: rank(p) for p in live}


async def storage_for(engine: str, schema: str):
    if engine == "sqlite":
        return InMemoryStorage(embedder=HashEmbeddingProvider(16)), None
    eng = create_async_engine(engine)
    async with eng.begin() as c:
        await c.execute(text(f'CREATE SCHEMA "{schema}"'))
    await eng.dispose()
    return PostgresStorage(url=engine, schema=schema, embedder=HashEmbeddingProvider(16)), schema


async def drop(engine: str, schema: str | None):
    if schema is None:
        return
    eng = create_async_engine(engine)
    async with eng.begin() as c:
        await c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    await eng.dispose()


def rows(res):
    return [str(r.path) for r in res.rows]


def kinds(res):
    return sorted(str(e.kind) for e in res.errors)


async def main(seed: int, engine: str, out: str) -> None:
    rng = random.Random(seed)
    world = build(rng)
    dirs, files, memberships, grants, postures, owners, trash = world
    schema = f"rv138c_{uuid.uuid4().hex[:10]}"
    storage, schema = await storage_for(engine, schema)
    try:
        for p, lv in postures[:1]:
            assert (await storage.set_posture(path=Path(p), posture=lv, authority=SYSTEM)).success
        entries = [Entry(path=Path(f), content=f"needle alpha {f} {rng.random()}", owner_id=owners[f]) for f in sorted(files)]
        r = await storage.write(entries=entries, parents=True, authority=SYSTEM)
        assert r.success, r.errors
        for d in sorted(dirs - {"/"}):
            await storage.mkdir(path=Path(d), parents=True, authority=SYSTEM)
        fl = sorted(files)
        edges = [Edge(source=Path(fl[i]), target=Path(fl[(i * 7 + 3) % len(fl)]), edge_type="links") for i in range(len(fl))
                 if fl[i] != fl[(i * 7 + 3) % len(fl)]]
        if edges:
            await storage.mkedge(edges=edges, authority=SYSTEM)
        for p, lv in postures[1:]:
            assert (await storage.set_posture(path=Path(p), posture=lv, authority=SYSTEM)).success
        for g, m in memberships:
            assert (await storage.add_member(group=g, member=m, authority=SYSTEM)).success
        for pr, p, lv in grants:
            res = await storage.grant(path=Path(p), principal=pr, level=lv, authority=SYSTEM)
            assert res.success, (pr, p, res.errors)
        for c, n in CALLERS.items():
            for i in range(n):
                res = await storage.grant(path=Path(f"/zz/{c}/p{i:05d}"), principal=c, level="read_write", authority=SYSTEM)
                assert res.success
        trashed = []
        for t in trash:
            res = await storage.delete(path=Path(t), cascade=True, authority=SYSTEM)
            if res.success:
                trashed.append(t)
        # restore one child of a trashed directory, where any
        restored = []
        for t in trashed:
            if t in dirs:
                kids = [f for f in sorted(files) if f.startswith(t + "/")]
                if kids:
                    res = await storage.restore(path=Path(kids[0]), authority=SYSTEM)
                    restored.append((kids[0], res.success, kinds(res)))
                    break
        await storage.rebuild()
        # live set from the system actor
        tree = await storage.tree(path=Path("/"), authority=SYSTEM)
        live = set(rows(tree)) | {"/"}
        live = {p for p in live if not p.startswith("/.vfs")}
        result = {"restored": restored, "live": sorted(live), "callers": {}}
        for caller in CALLERS:
            who = Authority.of(Principal(caller))
            ranks = judge(world, caller, live)
            out_c: dict = {"judge": ranks}
            stat = {}
            for p in sorted(live):
                s = await storage.stat(path=Path(p), authority=who)
                stat[p] = bool(s.success and s.rows)
            out_c["stat"] = stat
            ls = {}
            for d in sorted(p for p in live if p in dirs or p == "/"):
                whole = await storage.ls(path=Path(d), authority=who)
                ls[d] = {"whole": (rows(whole), kinds(whole))}
                for size in (1, 2, 7, 100):
                    pages, after = [], None
                    for _ in range(400):
                        page = await storage.ls(path=Path(d), limit=size, after=after, authority=who)
                        pages.extend(rows(page))
                        if not page.rows or len(page.rows) < size:
                            break
                        after = page.rows[-1].path
                    ls[d][f"p{size}"] = pages
            out_c["ls"] = ls
            g = await storage.glob(patterns=("**",), authority=who)
            out_c["glob"] = (sorted(rows(g)), kinds(g))
            g2 = await storage.glob(patterns=("/a*/**",), authority=who)
            out_c["glob_a"] = (sorted(rows(g2)), kinds(g2))
            gr = await storage.grep(pattern="needle", authority=who)
            out_c["grep"] = (sorted({str(r.path) for r in gr.rows}), kinds(gr))
            grc = await storage.grep(pattern="needle", output_mode="count", authority=who)
            out_c["grep_count"] = (sorted((str(r.path), getattr(r, "count", None)) for r in grc.rows), kinds(grc))
            se = await storage.search(query="needle alpha", limit=1000, authority=who)
            out_c["search"] = (sorted(str(r.path) for r in se.rows), kinds(se))
            out_c["search_scores"] = sorted((str(r.path), round(float(r.score or 0), 5)) for r in se.rows)
            tr = await storage.tree(path=Path("/"), authority=who)
            out_c["tree"] = (sorted(rows(tr)), kinds(tr))
            trs = await storage.ls(path=Path(TRASH_ROOT), authority=who)
            out_c["trash"] = (sorted(rows(trs)), kinds(trs))
            tv = []
            for f in fl[:4]:
                w = await storage.traverse(method="neighborhood", path=Path(f), depth=3, authority=who)
                nodes = getattr(w, "nodes", getattr(w, "rows", []))
                tv.append((f, sorted(str(getattr(n, "path", n)) for n in nodes), kinds(w)))
            out_c["traverse"] = tv
            result["callers"][caller] = out_c
        result["taken"] = TAKEN
        with open(out, "w") as fh:
            json.dump(result, fh, sort_keys=True)
    finally:
        await storage.close()
        if engine != "sqlite":
            await drop(engine, schema)


if __name__ == "__main__":
    try:
        from vfs.storage.backends.database import rights as _r

        orig = _r.Visibility._reading

        def spy(self):
            got = orig(self)
            TAKEN.append((self.resolution.subject or "-", got is not None))
            return got

        _r.Visibility._reading = spy
    except AttributeError:
        pass
    asyncio.run(main(int(sys.argv[1]), sys.argv[2], sys.argv[3]))
