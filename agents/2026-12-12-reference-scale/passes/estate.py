"""Exercise the reference-scale posting plan, with independent progress per physical table.

Only for fresh disposable databases. One source record describes a synthetic ten-chunk file.
A generation switch affects one group of path-ordered leaves whose history is disjoint in this fixture.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from contextlib import closing
from pathlib import Path

from leaf import WIDTH, Fold, Store, build, pack, rss

LEAVES = 100


def setup(db, n):
    db.sql("create table inventory(bucket int primary key, cold int, folded int, active int, retired int)")
    db.sql("create table source(i integer primary key, path text, ver int, changed int)")
    db.seed(n)
    db.sql("begin")
    groups = n // (LEAVES * WIDTH)
    for b in range(groups):
        db.sql("insert into inventory values(?,0,0,0,0)", b)
    db.sql("commit")


def table(db, name):
    db.sql(f"create table if not exists {name}_part(p int,k bytea,v bytea,primary key(p,k))")
    db.sql(f"create index if not exists {name}_term on {name}_part(k,p)")


def stats(db):
    if db.pg:
        return db.one("select pg_database_size(current_database())")
    return db.one("pragma page_count") * db.one("pragma page_size")


def persist(db, name, bucket, page, phase, data):
    db.sql("begin")
    db.put(name, page, data)
    rows = db.sql(
        f"update inventory set {phase}=? where bucket=? and {phase}=? and active=0", page, bucket, page - 1
    ).rowcount
    assert rows == 1
    db.sql("commit")


def switch(db, b, old):
    # No readers in this throughput test. The overlapping reader proof lives in pin.py.
    db.sql("begin")
    count = db.sql(
        "update inventory set active=1 where bucket=? and folded=? and cold=? and active=0", b, LEAVES, LEAVES
    )
    assert count.rowcount == 1
    db.sql("commit")
    retire(db, b, old)


def retire(db, b, old):
    db.sql("begin")
    if db.pg:
        db.sql(f"lock table {old}_part in access exclusive mode nowait")
    db.sql(f"drop table {old}_part")
    assert db.sql("update inventory set retired=1 where bucket=? and active=1", b).rowcount == 1
    db.sql("commit")


def one_page(db, folder, old, start, phase, number):
    end = start + WIDTH
    if phase == "cold":
        rows = db.sql("select i,ver from source where i>? and i<=? order by i", start, end).fetchall()
        assert len(rows) == WIDTH
        data, stats = build(rows)
        assert stats[0] == WIDTH * 10
        return data
    base = db.get(old, number)
    changes = {i: 2 for i in range(start + 10, end + 1, 10)}
    incoming, stats = build(list(changes.items()))
    assert stats[0] == WIDTH
    return folder.merge(base, incoming, changes)


def run(db, folder, n, phase):
    initial = stats(db)
    wall = time.monotonic()
    cpu = time.process_time()
    groups = n // (LEAVES * WIDTH)
    assert db.one("select count(*) from inventory") == groups
    written = rows = payload = checks = 0
    digest = hashlib.sha256()
    db.calls = 0
    for b in range(groups):
        prior, cold, folded, live, retired = db.sql("select * from inventory where bucket=?", b).fetchone()
        assert prior == b
        old = f"base{b}"
        if phase == "folded" and live and not retired:
            retire(db, b, old)
        start_page = cold if phase == "cold" else folded
        if start_page == LEAVES and (live or phase == "cold"):
            continue
        name = old if phase == "cold" else f"fresh{b}"
        table(db, name)
        for p in range(start_page + 1, LEAVES + 1):
            start = (b * LEAVES + p - 1) * WIDTH
            data = one_page(db, folder, old, start, phase, p)
            assert len(data[b"m"]) == 52 * WIDTH
            raw = pack(data)
            digest.update(raw)
            written += WIDTH
            rows += len(data)
            payload += len(raw)
            persist(db, name, b, p, phase, data)
            if p == LEAVES:
                truth = [
                    (i, 2 if phase == "folded" and i % 10 == 0 else 1) for i in range(start + 1, start + WIDTH + 1)
                ]
                assert db.get(name, p) == build(truth)[0]
                checks += 1
        if phase == "folded":
            switch(db, b, old)
        print(
            json.dumps(
                dict(
                    engine="pg" if db.pg else "sqlite",
                    phase=phase,
                    group=b + 1,
                    files=written,
                    rows=rows,
                    framed_bytes=payload,
                    peak_kib=rss(),
                    db_bytes=stats(db),
                    start_bytes=initial,
                    digest=digest.hexdigest(),
                    calls=db.calls,
                    checks=checks,
                    seconds=round(time.monotonic() - wall, 4),
                    client_cpu=round(time.process_time() - cpu, 4),
                    child_peak_kib=int(
                        Path(f"/proc/{folder.proc.pid}/status").read_text().split("VmHWM:")[1].split()[0]
                    ),
                )
            ),
            flush=True,
        )
    assert db.one(f"select sum({phase}) from inventory") == n // WIDTH
    assert db.one("select sum(retired) from inventory") == groups * int(phase == "folded")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("phase", choices=["cold", "folded"])
    parser.add_argument("--exe", default="../fold")
    parser.add_argument("--n", type=int, default=10000000)
    parser.add_argument("--init", action="store_true")
    args = parser.parse_args()
    assert args.n % (LEAVES * WIDTH) == 0
    with closing(Store(args.target)) as store, closing(Fold(args.exe)) as kernel:
        if args.init:
            setup(store, args.n)
        run(store, kernel, args.n, args.phase)
