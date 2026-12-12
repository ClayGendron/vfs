"""Price path ordinals, both boundary cases and the staged dirty scan, independently of delivery."""

from __future__ import annotations

import argparse
import ctypes
import json
import random
import struct
import time
from contextlib import closing

from day import GRAMS
from leaf import WIDTH, Store, build

from vfs.storage.grants import GrantRow, resolve

DIRTY = 2500
LEVEL_READ = 2


def observe(db, stmt, args):
    """Compare plan rows with cursor output. Count scan tuples, including rows rejected at scan nodes."""
    if db.pg:
        result = db.one("explain (analyze,buffers,format json,timing off) " + stmt, *args)[0]["Plan"]
        scans = []

        def descend(plan):
            if "Scan" in plan["Node Type"] and plan["Node Type"] != "Bitmap Index Scan":
                scans.append(plan)
            for child in plan.get("Plans", []):
                descend(child)

        descend(result)
        visits = sum(
            (p["Actual Rows"] + p.get("Rows Removed by Filter", 0) + p.get("Rows Removed by Index Recheck", 0))
            * p["Actual Loops"]
            for p in scans
        )
        tag = [p["Node Type"] for p in scans]
        blocks = result["Shared Hit Blocks"] + result["Shared Read Blocks"]
        rows = db.sql(stmt, *args).fetchall()
        assert len(rows) == result["Actual Rows"]
    else:
        lib = ctypes.CDLL("libsqlite3.so.0")
        lib.bench_visits.restype = ctypes.c_int64
        tag = [r[-1] for r in db.sql("explain query plan " + stmt, *args).fetchall()]
        lib.bench_visits()
        rows = db.sql(stmt, *args).fetchall()
        visits = lib.bench_visits()
        blocks = None
    return rows, dict(visits=visits, rows=len(rows), plans=tag, blocks=blocks)


def emit(db, n, kind, **data):
    print(json.dumps(dict(engine="pg" if db.pg else "sqlite", n=n, kind=kind, **data)), flush=True)


def refresh(db, n, shape):
    # Materialize only an existing write's dirty bit. Probe the candidate index, no new write statement.
    pattern = "i<=2500" if shape == "local" else f"i % {n // DIRTY}=0"
    if db.pg:
        pattern = pattern.replace("%", "%%")
    db.sql("update source set changed=0 where changed=1")
    db.sql("update source set changed=1 where " + pattern)
    if db.pg:
        db.sql("vacuum analyze source")
    else:
        db.sql("analyze source")
    stmt = "select i,ver,path from source where changed=1 and i>0 order by i"
    rows, metrics = observe(db, stmt, ())
    assert len(rows) == DIRTY
    db.sql("create temp table staged_part(p int,k bytea,v bytea,primary key(p,k))")
    db.calls = 0
    start = time.monotonic()
    docs = db.sql(stmt).fetchall()
    docs.sort(key=lambda row: row[2])
    payload = keys = 0
    db.sql("begin")
    for j in range(0, DIRTY, WIDTH):
        # Same lexical workload in both cells. Stable identities sit beside the path-local ordinals.
        page = docs[j : j + WIDTH]
        fresh, _ = build([(pos, 2) for pos in range(1, len(page) + 1)])
        fresh[b"identity"] = b"".join(struct.pack("<QH", i, len(path)) + path.encode() for i, _, path in page)
        keys += len(fresh)
        payload += sum(map(len, fresh.values()))
        db.put("staged", j // WIDTH, fresh)
    db.sql("commit")
    emit(db, n, shape, **metrics, sql=db.calls, keys=keys, bytes=payload, seconds=round(time.monotonic() - start, 4))
    db.sql("drop table staged_part")


def directory(db, n):
    """Build a sorted projection. The cold fixture's ascending path corresponds to file id."""
    db.sql("create table routing(path text primary key, i int, p int, owner int, lvl int)")
    db.sql("create index by_owner on routing(owner,path)")
    db.sql("create index by_level on routing(lvl,path)")

    def size():
        if db.pg:
            return db.one("select pg_total_relation_size('routing')")
        return (db.one("pragma page_count") - db.one("pragma freelist_count")) * db.one("pragma page_size")

    base = size()
    start = time.monotonic()
    if db.pg:
        db.sql("insert into routing select path,i,(i-1)/1000+1,mod(i,1000),0 from source order by path")
        db.sql("analyze routing")
    else:
        db.sql("insert into routing select path,i,(i-1)/1000+1,i%1000,0 from source order by path")
        db.sql("analyze routing")
    emit(db, n, "directory", seconds=round(time.monotonic() - start, 4), bytes=size() - base)
    if db.pg:
        db.sql("analyze base_part")
    else:
        db.sql("analyze base_part")


def probe(db, n, count, owner=False):
    keys = [*GRAMS, b"tomega", b"tneedle", b"m"]
    if owner:
        visible, stats = observe(db, "select p,i from routing where owner=0", ())
        assert len(visible) == n // 1000
        assert {p for p, _ in visible} == set(range(1, n // WIDTH + 1))
        lo, hi = 1, n // WIDTH
    else:
        # Two fence seeks suffice for this single contiguous range.
        bounds = []
        stats = dict(rows=0, visits=0)
        for op, edge, order in ((">=", 1, "asc"), ("<=", count, "desc")):
            rows, measured = observe(
                db, f"select p,i from routing where path{op}? order by path {order} limit 1", (f"/team/{edge:09d}",)
            )
            assert rows[0][1] == edge
            bounds.append(rows[0][0])
            for k in stats:
                stats[k] += measured[k]
        lo, hi = bounds
    groups = []
    for key in keys:
        rows, m = observe(db, "select v from base_part where k=? and p between ? and ?", (key, lo, hi))
        groups.append((len(rows), m["visits"], sum(len(v) for (v,) in rows), m["blocks"], m["plans"]))

    def cost(r):
        return [sum(a) for a in zip(*(row[:3] for row in r), strict=True)]

    emit(
        db,
        n,
        "owner" if owner else "path",
        visible=count,
        fences=stats,
        grams=cost(groups[:4]),
        terms=cost(groups[4:6]),
        meta=cost(groups[6:]),
        plans=sorted({s for g in groups for s in g[-1]}),
    )


def corrections():
    """Current paths/labels must replace ALL old attributes before a visibility cut."""
    grants = [GrantRow("user", "/pub", "read")]
    rights = resolve({"user": frozenset()}, grants, "read")
    level = rights.need
    initial = {
        i: (f"/pub/{i}" if i % 4 == 0 else f"/other/{i}", "user" if i % 11 == 0 else None, level if i % 23 == 0 else 0)
        for i in range(5000)
    }

    def allowed(m):
        return {i for i, t in m.items() if rights.admits(*t)}

    rng = random.Random(44)
    stale = checks = 0
    for count in (1, 50, 250, 2500):
        changed = {}
        for i in rng.sample(list(initial), count):
            changed[i] = rng.choice(
                [
                    (f"/pub/{i}", None, 0),
                    (f"/new/{i}", None, level),
                    (f"/new/{i}", "user", 0),
                    (f"/hidden/{i}", None, 0),
                    None,
                ]
            )
        live = initial | changed
        expected = allowed({i: t for i, t in live.items() if t is not None})
        old = allowed(initial)
        candidates = (old - set(changed)) | allowed({i: t for i, t in changed.items() if t is not None})
        stale += len(old ^ expected)
        for cut in (1, 2, 100, 2000):
            assert sorted(expected)[:cut] == sorted(candidates)[:cut]
            checks += 1
    print(json.dumps(dict(kind="rights", checks=checks, stale_memberships=stale, read_rank=level)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    args = parser.parse_args()
    corrections()
    with closing(Store(args.target)) as db:
        n = db.one("select count(*) from source")
        assert db.one("select base from progress") == n // WIDTH
        for shape in ("local", "spread"):
            refresh(db, n, shape)
        directory(db, n)
        for count in sorted({n // 1000, n // 100, n // 10, n // 2, 100, 1000, 10000, 50000}):
            probe(db, n, count)
        probe(db, n, n // 1000, owner=True)
