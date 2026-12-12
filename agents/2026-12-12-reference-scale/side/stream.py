"""Bound the side-pass diff, then export a graph in target order to a disk-backed kernel.

File and directory ids are dense, with only one outbound reference per file.
Use a disposable on-disk database. All fixture tables are temporary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import struct
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from leaf import Store

from vfs.models.signals import centrality_prior
from vfs.storage.backends.database.segments import path_segments
from vfs.storage.ranking import InDegree, Katz, PageRank

PAGE = 2000
ANCESTORS = ["/", "/r", "/r/a", "/r/a/b", "/r/a/b/c"]


def log(db, n, what, since, **kw):
    print(
        json.dumps(
            dict(
                engine="pg" if db.pg else "sqlite",
                n=n,
                phase=what,
                seconds=round(time.monotonic() - since, 5),
                client_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                **kw,
            )
        ),
        flush=True,
    )


def fixture(db, n):
    dirs = 5 + n // 10
    # SQL ids equal the dense indices in the native oracle. Each file and each directory has one parent except root.
    db.sql("create temp table node(i integer primary key,path text,parent int,isdir int,encoded int)")
    for i, path in enumerate(ANCESTORS):
        db.sql("insert into node values(?,?,?,1,1)", i, path, i - 1)
    for count, values in (
        (n // 10, "i+5,'/r/a/b/c/g'||i,4,1,1"),
        (n, f"i+{dirs},'/r/a/b/c/g'||(i/10)||'/f'||i,5+i/10,0,1"),
    ):
        if db.pg:
            db.sql(f"insert into node select {values} from generate_series(0,{count - 1}) as u(i)")
        else:
            db.sql(f"""with recursive ids(i) as (select 0 union all select i+1 from ids where i<{count - 1})
                    insert into node select {values} from ids""")
    db.sql("create temp table seg(i integer,name text,primary key(i,name))")
    for j, key in enumerate(["r", "a", "b", "c"], 1):
        db.sql("insert into seg select i,? from node where i>?", key, j)
    db.sql("insert into seg select i,'g'||(parent-5) from node where isdir=0")
    db.sql("create temp table tree as select i,parent from node where i>0")
    db.sql("create unique index on_child on tree(i)")
    db.sql("create index flag_seek on node(i) where isdir=1 and encoded=0")
    # Ten consecutive ids form one family. The 15x stride creates uneven in-degree and distant sources.
    db.sql(
        f"create temp table links as select (i-{dirs}) as src,(15*(i-{dirs})+23) - "
        f"((15*(i-{dirs})+23)/{n})*{n} as dst from node where isdir=0"
    )
    db.sql("create index on_target on links(dst,src)")
    db.sql("delete from seg where i=? and name='b'", dirs + 1)
    db.sql("insert into seg values(?,'orphan')", n + dirs)
    db.sql("update tree set parent=1 where i=?", dirs + 5)
    db.sql("insert into tree values(?,1)", n + dirs + 1)
    db.sql("update node set encoded=0 where i=5")
    for table in ("node", "seg", "tree", "links"):
        db.sql(f"analyze {table}")
    return dirs


def audit(db, n, dirs):
    """One id interval at a time, including beyond the final entry for orphan detection."""
    start = time.monotonic()
    db.calls = 0
    hi = max(db.one(f"select max(i) from {table}") for table in ("node", "seg", "tree"))
    changes = []
    counts = [0] * 3
    flag = db.sql("select i from node where isdir=1 and encoded=0").fetchall()
    for low in range(0, hi + 1, PAGE):
        db.sql("begin isolation level repeatable read" if db.pg else "begin")
        phase = []
        for select in ("i,path,parent from node", "i,name from seg", "i,parent from tree"):
            phase.append(db.sql(f"select {select} where i>=? and i<? order by i", low, low + PAGE).fetchall())
        db.sql("commit")
        entries, segs, edges = phase
        for j, rows in enumerate(phase):
            counts[j] += len(rows)
        terms = {(i, t) for i, path, _ in entries for t in path_segments(path)}
        tree = {(i, parent) for i, _, parent in entries if parent >= 0}
        segdiff = terms ^ set(segs)
        edgediff = tree ^ set(edges)
        if segdiff or edgediff:
            changes.append([sorted(segdiff), sorted(edgediff)])
    assert flag == [(5,)]
    assert counts == [n + dirs, 5 * n + 4 * (dirs - 5) + 6, n + dirs]
    assert {tuple(x) for s, e in changes for x in s} == {(dirs + 1, "b"), (n + dirs, "orphan")}
    assert {tuple(x) for s, e in changes for x in e} == {(dirs + 5, 1), (dirs + 5, 5), (n + dirs + 1, 1)}
    log(db, n, "mirrors", start, rows=counts, drift=changes, flags=len(flag), calls=db.calls)


def export(db, n, root):
    start = time.monotonic()
    marker = (-1, -1)
    count = 0
    with (root / "links").open("wb") as fp:
        while rows := db.sql(
            "select dst,src from links where (dst,src)>(?,?) order by dst,src limit 4000", *marker
        ).fetchall():
            fp.write(b"".join(struct.pack("<QQ", *r) for r in rows))
            marker = rows[-1]
            count += len(rows)
    assert count == n
    log(db, n, "export", start, edges=count)


def reference(n, dirs, measure):
    parents = [-1, 0, 1, 2, 3] + [4] * (dirs - 5) + [5 + i // 10 for i in range(n)]
    files = [False] * dirs + [True] * n
    targets = [dirs + (i * 15 + 23) % n for i in range(n)]
    return centrality_prior(dirs + n, range(dirs, dirs + n), targets, parents, files, measure, 0.2)[dirs:]


def signals(db, n, dirs, root, exe, check):
    for measure in (InDegree(), PageRank(), Katz()):
        name = type(measure).__name__
        start = time.monotonic()
        child = subprocess.run([exe, str(root), str(n), name], check=True, timeout=300, capture_output=True, text=True)
        with (root / "out").open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        elapsed = time.monotonic() - start
        matched = 0
        if check:
            oracle = reference(n, dirs, measure)
            observed = [v for (v,) in struct.iter_unpack("<d", (root / "out").read_bytes())]
            assert observed == oracle, (name, max(abs(x - y) for x, y in zip(oracle, observed, strict=True)))
            matched = len(observed)
        log(
            db,
            n,
            name,
            start,
            worker_seconds=round(elapsed, 5),
            worker_kib=int(child.stdout.split()[1]),
            digest=digest,
            matched=matched,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("n", type=int)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--exe", default="../spill")
    args = parser.parse_args()
    with closing(Store(args.target)) as store, tempfile.TemporaryDirectory() as scratch:
        if not store.pg:
            store.sql("pragma temp_store=file")
            store.sql("pragma temp.cache_size=-4096")
        root = Path(scratch)
        dirs = fixture(store, args.n)
        audit(store, args.n, dirs)
        export(store, args.n, root)
        signals(store, args.n, dirs, root, args.exe, args.check)
