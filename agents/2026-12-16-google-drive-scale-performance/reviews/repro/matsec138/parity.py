"""Parity harness: same seeded world, ls and single-dir glob for a high-share caller.

Run under one checkout's venv; writes JSON of every answer. Under PR 138 it runs each query
cold, settles materialization, checks a state row exists, then runs warm.
usage: parity.py <sqlite|pg> <seed> <out.json> <tag>
"""

from __future__ import annotations

import asyncio
import json
import random
import sys

from sqlalchemy import func, select, update

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
NAMES = ["a", "b", "d", "d-x", "d.x", "d0", "100%", "under_score", "_", "%", "é", "日本", "sp ace", "D", "z", "a b"]


def build_world(rng: random.Random):
    files: set[str] = set()
    dirs: set[str] = set()

    def walk(prefix: str, depth: int) -> None:
        n = rng.randint(1, 5)
        for name in rng.sample(NAMES, n):
            p = f"{prefix}/{name}"
            if depth < 3 and rng.random() < 0.5:
                dirs.add(p)
                walk(p, depth + 1)
            else:
                files.add(p + ".txt" if rng.random() < 0.5 else p)

    walk("", 0)
    # A long chain near the stored path limit, a unicode-heavy segment, and wide dirs past the skip-scan cap.
    long = "/L" + "x" * 250 + "/" + "y" * 250 + "/" + "z" * 250 + "/" + "é" * 100
    files.add(long + "/f")
    files.add("/uni/" + "é" * 80 + "/f%_.txt")
    for i in range(80):
        files.add(f"/shares/s{i:03d}/doc.txt")
        files.add(f"/shares/s{i:03d}/sub/x{'%' if i % 3 == 0 else '_'}y")
    for i in range(300):
        files.add(f"/wide/w{i:03d}")
        files.add(f"/owned/o{i:03d}")
    # Remove files that collide with a directory name.
    files = {f for f in files if f not in dirs and not any(d.startswith(f + "/") for d in files if d != f)}
    return sorted(files)


async def main() -> None:
    engine, seed, out, tag = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
    rng = random.Random(seed)
    if engine == "pg":
        storage = PostgresStorage(
            url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema=f"p_{tag}_{seed}"
        )
    else:
        storage = InMemoryStorage()
    files = build_world(rng)
    import os
    if os.environ.get("KF") == "1":
        storage._host.keeps_folders = True
        files += ["/tmp/s1/a.txt", "/tmp/s1/b/c.txt", "/tmp/pubtmp/x", "/tmp-x/y", "/tmp0/z"]
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    w = await storage.write(entries=[Entry(path=Path(f), content="x") for f in files], parents=True, authority=SYSTEM)
    assert w.success, w.errors
    all_paths = set()
    for f in files:
        parts = f.split("/")
        for i in range(2, len(parts) + 1):
            all_paths.add("/".join(parts[:i]))
    all_sorted = sorted(all_paths)
    dirs = sorted({p.rsplit("/", 1)[0] or "/" for p in all_paths})
    candidates = [p for p in all_sorted if not p.startswith(("/wide/", "/owned/"))]
    shares = [p for p in candidates if p.startswith("/shares/")]
    others = [p for p in candidates if not p.startswith("/shares")]
    granted = rng.sample(shares, 45) + rng.sample(others, min(len(others), 12))
    for p in granted:
        lvl = rng.choice(["list", "read", "read", "read_write"])
        assert (await storage.grant(path=Path(p), principal="u", level=lvl, authority=SYSTEM)).success
    assert (await storage.add_member(group="group:g1", member="u", authority=SYSTEM)).success
    assert (await storage.add_member(group="group:g2", member="group:g1", authority=SYSTEM)).success
    for p in rng.sample(candidates, 6):
        assert (await storage.grant(path=Path(p), principal=rng.choice(["group:g1", "group:g2"]), level="read", authority=SYSTEM)).success
    for p in rng.sample([d for d in dirs if d != "/"], min(3, len(dirs) - 1)):
        assert (await storage.set_posture(path=Path(p), posture=rng.choice(["list", "read"]), authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/wide"), posture="list", authority=SYSTEM)).success
    if os.environ.get("KF") == "1":
        for p in ["/tmp/s1/a.txt", "/tmp-x/y"]:
            assert (await storage.grant(path=Path(p), principal="u", level="read", authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/tmp/pubtmp"), posture="list", authority=SYSTEM)).success
        candidates = candidates + ["/tmp/s1/b/c.txt", "/tmp0/z"]
    owned = rng.sample(candidates, 8) + [c for c in candidates if c.startswith(("/tmp/", "/tmp0"))] + [f"/owned/o{i:03d}" for i in range(300)]
    host = storage._host
    async with host.session_factory() as session, session.begin():
        await session.execute(update(host.tables.entry).where(host.tables.entry.c.path.in_(owned)).values(owner_id="u"))
    caller = Authority.of(Principal("u"))

    async def queries():
        res = {}
        for d in dirs:
            r = await storage.ls(path=Path(d), authority=caller)
            res[f"ls {d}"] = [r.success, [(str(x.path), x.kind) for x in r.rows], sorted(e.kind.value for e in r.errors)]
            pat = "/*" if d == "/" else d + "/*"
            g = await storage.glob(patterns=(pat,), authority=caller)
            res[f"glob {pat}"] = [g.success, [(str(x.path), x.kind) for x in g.rows], sorted(e.kind.value for e in g.errors)]
            base = "" if d == "/" else d
            g = await storage.glob(patterns=(base + "/*.txt", base + "/?"), globs_not=(base + "/a*",), authority=caller)
            res[f"glob2 {d}"] = [g.success, [(str(x.path), x.kind) for x in g.rows], sorted(e.kind.value for e in g.errors)]
            g = await storage.glob(patterns=(base + "/[a-d]*",), ext=("txt",), authority=caller)
            res[f"glob3 {d}"] = [g.success, [(str(x.path), x.kind) for x in g.rows], sorted(e.kind.value for e in g.errors)]
        for pats in [("/**",), ("/**/*.txt",), ("/shares/**",), ("/**/x*y",)]:
            g = await storage.glob(patterns=pats, authority=caller)
            res[f"rglob {pats}"] = [g.success, [(str(x.path), x.kind) for x in g.rows], sorted(e.kind.value for e in g.errors)]
        gr = await storage.grep(pattern="x", authority=caller)
        res["grep x"] = [gr.success, sorted({str(h.path) for h in gr.rows}), sorted(e.kind.value for e in gr.errors)]
        for pat in ["/nonexistent/*", "/mine/m.txt/*", "/shares/s000/doc.txt/*"]:
            g = await storage.glob(patterns=(pat,), authority=caller)
            res[f"glob {pat}"] = [g.success, [(str(x.path), x.kind) for x in g.rows], sorted(e.kind.value for e in g.errors)]
            r = await storage.ls(path=Path(pat[:-2]), authority=caller)
            res[f"ls {pat[:-2]}"] = [r.success, [(str(x.path), x.kind) for x in r.rows], sorted(e.kind.value for e in r.errors)]
        return res

    result = {"cold": await queries()}
    if hasattr(host, "settle_rights_materialization"):
        await host.settle_rights_materialization()
        async with host.session_factory() as session:
            result["states"] = (await session.execute(select(func.count()).select_from(host.tables.caller_span_state))).scalar_one()
        result["warm"] = await queries()
    await storage.close()
    with open(out, "w") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=0)


asyncio.run(main())
