"""Differential traverse fuzzer: run identical random cases on one checkout, dump JSON results.

usage: uv run --no-sync python fuzz.py ENGINE SEED_START SEED_COUNT OUT.jsonl [--hub]
ENGINE: sqlite | pg  (pg reads VFS_TEST_POSTGRES_URL)
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
import traceback
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
TYPES = ("a", "b", "c")


def gen_case(seed: int, hub) -> dict:
    if hub == "dense":
        return gen_dense(seed)
    if hub == "densefs":
        case = gen_dense(seed)
        r = random.Random(seed + 99)
        for q in case["queries"]:
            if r.random() < 0.5:
                q["types"] = r.choice([["fs"], ["fs", "a"], ["fs", "b", "c"]])
                q["not"] = []
        return case
    rng = random.Random(seed)
    dirs = ["/p", "/q", "/r", "/pub", "/r/x", "/r/x/y", "/r/x/y/z", "/q/s", "/p/t", "/pub/u"]
    files: list[str] = []
    nfiles = rng.randint(45, 70)
    for i in range(nfiles):
        d = rng.choice(dirs)
        files.append(f"{d}/f{i:03d}.md")
    files.append("/r/x/y/z/deep.md")
    nodes = dirs + files
    edges = []
    nedges = rng.randint(30, 140)
    for _ in range(nedges):
        s = rng.choice(nodes)
        t = rng.choice(nodes) if rng.random() > 0.06 else s  # self loops
        edges.append((s, t, rng.choice(TYPES)))
    # parallel edges of different types
    for _ in range(rng.randint(0, 8)):
        s, t, ty = rng.choice(edges)
        edges.append((s, t, rng.choice([x for x in TYPES if x != ty])))
    # cycles
    cyc = rng.sample(nodes, rng.randint(2, 6))
    for i in range(len(cyc)):
        edges.append((cyc[i], cyc[(i + 1) % len(cyc)], "a"))
    if hub:
        h = rng.choice(files)
        for i in range(2000):
            files.append(f"/hub/h{i:04d}.md")
        for i in range(2000):
            if i % 2:
                edges.append((h, f"/hub/h{i:04d}.md", rng.choice(TYPES)))
            else:
                edges.append((f"/hub/h{i:04d}.md", h, rng.choice(TYPES)))
        # chain from some hub leaves
        for i in range(0, 2000, 97):
            edges.append((f"/hub/h{i:04d}.md", rng.choice(nodes), "b"))
    edges = list(dict.fromkeys(edges))
    deleted = rng.sample([f for f in files if not f.startswith("/hub")], rng.randint(0, 4))
    deleted_dirs = ["/q/s"] if rng.random() < 0.3 else []
    # grants
    filesonly = [f for f in files if not f.startswith("/hub") and f not in deleted]
    small = [(p, rng.choice(["list", "read"])) for p in rng.sample(nodes, rng.randint(1, 5))]
    big = [(p, rng.choice(["list", "read"])) for p in rng.sample(filesonly, min(len(filesonly), rng.randint(34, 44)))]
    if hub and rng.random() < 0.5:
        big += [(f"/hub/h{i:04d}.md", "read") for i in range(0, 2000, 3)]
    roady = [("/r/x/y/z/deep.md", "read")] + ([(rng.choice(filesonly), "list")] if rng.random() < 0.5 else [])
    team = [(rng.choice(dirs), rng.choice(["list", "read"]))]
    pub_posture = rng.choice([None, "list", "read"])
    return {
        "seed": seed,
        "dirs": dirs,
        "files": files,
        "edges": edges,
        "deleted": deleted,
        "deleted_dirs": deleted_dirs,
        "grants": {"small": small, "big": big, "roady": roady, "team": team},
        "pub_posture": pub_posture,
        "queries": gen_queries(rng, nodes, hub),
    }


def gen_dense(seed: int) -> dict:
    rng = random.Random(seed * 7919 + 13)
    dirs = ["/p", "/q", "/r", "/pub", "/r/x", "/r/x/y", "/r/x/y/z", "/q/s", "/p/t", "/pub/u", "/h", "/h/k"]
    files = [f"{rng.choice(dirs)}/f{i:03d}.md" for i in range(rng.randint(36, 48))]
    files.append("/r/x/y/z/deep.md")
    nodes = dirs + files
    hot = rng.sample(nodes, rng.randint(10, 18))
    edges = []
    for _ in range(rng.randint(60, 160)):
        pool = hot if rng.random() < 0.7 else nodes
        s = rng.choice(pool)
        t = rng.choice(pool) if rng.random() > 0.05 else s
        edges.append((s, t, rng.choice(TYPES)))
    for _ in range(rng.randint(2, 10)):
        s, t, ty = rng.choice(edges)
        edges.append((t, s, ty))
        edges.append((s, t, rng.choice([x for x in TYPES if x != ty])))
    edges = list(dict.fromkeys(edges))
    deleted = rng.sample(files, rng.randint(0, 3))
    deleted_dirs = ["/h/k"] if rng.random() < 0.3 else []
    live = [f for f in files if f not in deleted]
    big = [(p, rng.choice(["list", "read", "read"])) for p in rng.sample(live, min(len(live), rng.randint(33, 40)))]
    small = [(p, rng.choice(["list", "read"])) for p in rng.sample(live, rng.randint(4, 12))]
    small += [(rng.choice(dirs), "list")] if rng.random() < 0.5 else []
    roady = [("/r/x/y/z/deep.md", "read")] + [(p, "read") for p in rng.sample(live, rng.randint(3, 10))]
    team = [(rng.choice(dirs), rng.choice(["list", "read"]))] + [(p, "read") for p in rng.sample(live, 5)]
    pub_posture = rng.choice([None, "list", "read"])
    weights = {i: (round(rng.random(), 3), round(rng.random(), 3)) for i in range(len(edges)) if rng.random() < 0.5}
    queries = []
    for caller in CALLERS:
        for _ in range(50):
            method = rng.choice(["outbound", "inbound", "neighborhood", "meet", "meet"])
            k = rng.choice([2, 2, 3]) if method == "meet" else rng.choice([1, 1, 2])
            seeds = rng.sample(hot if rng.random() < 0.8 else nodes, k)
            queries.append(
                {
                    "caller": caller,
                    "method": method,
                    "seeds": seeds,
                    "depth": rng.choice([1, 2, 3, 4, 5, 6, 7, None]),
                    "limit": rng.choice([None, None, None, 1, 2, 4, 7]),
                    "types": rng.choice([[], [], [], ["a"], ["a", "b"]]),
                    "not": rng.choice([[], [], [], ["c"]]),
                    "minimal": rng.random() < 0.3,
                }
            )
    return {
        "seed": seed,
        "dirs": dirs,
        "files": files,
        "edges": edges,
        "weights": weights,
        "deleted": deleted,
        "deleted_dirs": deleted_dirs,
        "grants": {"small": small, "big": big, "roady": roady, "team": team},
        "pub_posture": pub_posture,
        "deep_posture": rng.choice([None, "/r/x/y", "/h/k"]),
        "queries": queries,
    }


CALLERS = ("system", "small", "big", "roady", "gm", "anon")


def gen_queries(rng: random.Random, nodes: list[str], hub: bool) -> list[dict]:
    qs = []
    per = 10 if hub else 40
    for caller in CALLERS:
        for _ in range(per):
            method = rng.choice(["outbound", "inbound", "neighborhood", "meet"])
            if method == "meet":
                seeds = rng.sample(nodes, rng.choice([2, 2, 2, 3]))
            else:
                seeds = rng.sample(nodes, rng.choice([1, 1, 1, 2, 3]))
            qs.append(
                {
                    "caller": caller,
                    "method": method,
                    "seeds": seeds,
                    "depth": rng.choice([1, 2, 2, 3, 3, 4, 6, 7, None]),
                    "limit": rng.choice([None, None, None, 1, 2, 3, 5, 8]),
                    "types": rng.choice([[], [], ["a"], ["a", "b"], ["c"]]),
                    "not": rng.choice([[], [], [], ["c"], ["a"]]),
                    "minimal": rng.random() < 0.3,
                }
            )
    return qs


def authority(caller: str) -> Authority:
    if caller == "system":
        return SYSTEM
    if caller == "anon":
        return Authority.anonymous()
    return Authority.of(Principal(caller))


async def must(coro, what):
    r = await coro
    if not r.success:
        raise RuntimeError(f"{what}: {r}")
    return r


async def build(storage, case: dict) -> None:
    entries = [Entry(path=Path(f), content=f"x{f}") for f in case["files"]]
    for d in case["dirs"]:
        await must(storage.mkdir(path=Path(d), parents=True, authority=SYSTEM), "mkdir")
    for i in range(0, len(entries), 500):
        await must(storage.write(entries=entries[i : i + 500], parents=True, authority=SYSTEM), "write")
    w = {int(k): v for k, v in case.get("weights", {}).items()}
    es = [
        Edge(source=Path(s), target=Path(t), edge_type=ty, weight=w.get(i, (None, None))[0], distance=w.get(i, (None, None))[1])
        for i, (s, t, ty) in enumerate(case["edges"])
    ]
    for i in range(0, len(es), 500):
        await must(storage.mkedge(edges=es[i : i + 500], authority=SYSTEM), "mkedge")
    # weights on a few edges via a second mkedge would conflict; keep plain
    await must(storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM), "posture")
    if case["pub_posture"]:
        await must(storage.set_posture(path=Path("/pub"), posture=case["pub_posture"], authority=SYSTEM), "pubposture")
    if case.get("deep_posture"):
        await must(storage.set_posture(path=Path(case["deep_posture"]), posture="list", authority=SYSTEM), "deepp")
    for who in ("small", "big", "roady"):
        for p, lvl in case["grants"][who]:
            await must(storage.grant(path=Path(p), principal=who, level=lvl, authority=SYSTEM), "grant")
    for p, lvl in case["grants"]["team"]:
        await must(storage.grant(path=Path(p), principal="group:team", level=lvl, authority=SYSTEM), "grant")
    await must(storage.add_member(group="group:team", member="gm", authority=SYSTEM), "member")
    if case["deleted"]:
        await must(storage.delete(paths=[Path(p) for p in case["deleted"]], authority=SYSTEM), "delete")
    if case["deleted_dirs"]:
        await must(storage.delete(paths=[Path(p) for p in case["deleted_dirs"]], authority=SYSTEM), "deldir")
    host = storage._host
    settle = getattr(host, "settle_rights_materialization", None)
    for c in CALLERS:
        await storage.stat(path=Path("/p"), authority=authority(c))
    if settle is not None:
        await settle()
        for c in CALLERS:
            await storage.stat(path=Path("/p"), authority=authority(c))
        await settle()


def summarize(res) -> dict:
    out = {"success": bool(res.success)}
    out["nodes"] = [
        [str(n.path), n.depth, n.kind, sorted(getattr(n, "populated", ()) or ()), n.size_bytes] for n in res.nodes
    ]
    out["edges"] = [[str(e.source), str(e.target), e.type, e.weight, e.distance] for e in res.edges]
    out["errors"] = [
        [str(e.kind), str(getattr(e, "severity", "")), getattr(e, "detail", None), _jsonable(getattr(e, "data", None))]
        for e in res.errors
    ]
    return out


def _jsonable(v):
    try:
        json.dumps(v)
        return v
    except TypeError:
        return repr(v)


async def run_case(storage, case: dict) -> list[dict]:
    await build(storage, case)
    results = []
    for q in case["queries"]:
        kw = dict(
            method=q["method"],
            paths=[Path(s) for s in q["seeds"]],
            depth=q["depth"],
            limit=q["limit"],
            edge_types=tuple(q["types"]),
            edge_types_not=tuple(q["not"]),
            minimal=q["minimal"],
            authority=authority(q["caller"]),
        )
        try:
            res = await storage.traverse(**kw)
            results.append(summarize(res))
        except Exception as exc:  # noqa: BLE001
            results.append({"exception": f"{type(exc).__name__}: {str(exc)[:300]}"})
    return results


async def pg_storage():
    from vfs.storage.backends.postgres import PostgresStorage

    url = os.environ["VFS_TEST_POSTGRES_URL"]
    schema = f"fz_{uuid4().hex[:12]}"
    eng = create_async_engine(url)
    async with eng.begin() as c:
        await c.execute(text(f"CREATE SCHEMA {schema}"))
    await eng.dispose()
    return PostgresStorage(url=url, schema=schema), schema


async def drop_schema(schema):
    eng = create_async_engine(os.environ["VFS_TEST_POSTGRES_URL"])
    async with eng.begin() as c:
        await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    await eng.dispose()


COUNTS: dict = {}


def instrument() -> None:
    from vfs.storage.backends.database import traverse as tm

    for name in ("_cte_frontier_walk", "_cte_meet_walk", "frontier_walk", "meet_walk"):
        fn = getattr(tm, name, None)
        if fn is None:
            continue

        def wrap(fn=fn, name=name):
            async def inner(*a, **k):
                COUNTS[name] = COUNTS.get(name, 0) + 1
                return await fn(*a, **k)

            return inner

        setattr(tm, name, wrap())


async def main() -> None:
    instrument()
    engine, start, count, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    hub = "densefs" if "--densefs" in sys.argv else ("dense" if "--dense" in sys.argv else ("--hub" in sys.argv))
    with open(out, "w") as fh:
        for seed in range(start, start + count):
            case = gen_case(seed, hub)
            schema = None
            if engine == "pg":
                storage, schema = await pg_storage()
            else:
                storage = InMemoryStorage()
            try:
                results = await run_case(storage, case)
                fh.write(json.dumps({"seed": seed, "results": results}) + "\n")
            except Exception:  # noqa: BLE001
                fh.write(json.dumps({"seed": seed, "build_error": traceback.format_exc()[-1500:]}) + "\n")
            finally:
                await storage.close()
                if schema:
                    await drop_schema(schema)
            fh.flush()
    print("COUNTS", COUNTS, file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main())
