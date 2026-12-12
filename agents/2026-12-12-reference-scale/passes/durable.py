"""Exercise durable tombstones, publication and a concurrent prefix fold over one path interval."""

from __future__ import annotations

import argparse
import json
import math
import random
import struct
import time
from contextlib import closing
from functools import cache

from day import WORDS, Run, answer, read
from leaf import Fold, Store, build, chunk_texts

ENTRY = struct.Struct("<QI")
ROOT = struct.Struct("<II")


def describe(runs):
    return b"".join(ROOT.pack(r.page, r.age) for r in runs)


def restore(db):
    seq, manifest = db.sql("select seq,pages from head where id=1").fetchone()
    index = list(ROOT.iter_unpack(manifest))
    slots = ",".join("?" for _ in index)
    masks = dict(db.sql(f"select p,mask from versions where p in ({slots})", *(i for i, _ in index)))
    return seq, [Run(p, dict(ENTRY.iter_unpack(masks[p])), age) for p, age in index]


def save(db, seq, runs, page, data, commit=True):
    encoded = b"".join(ENTRY.pack(i, v) for i, v in sorted(runs[-1].changes.items()))
    manifest = describe(runs)
    db.sql("begin")
    db.put("base", page, data)
    db.sql("insert into versions values(?,?)", page, encoded)
    assert db.sql("update head set seq=seq+1,pages=? where id=1 and seq=?", manifest, seq).rowcount == 1
    if commit:
        db.sql("commit")
    return len(encoded), len(manifest)


@cache
def expected(i, v):
    # Independent oracle for these lower-case alphanumeric words only.
    texts = chunk_texts(i, v)
    raw = "".join(texts)
    hit = "stable" in raw and "omega" in raw
    chunks = [[word for word in text.split() if len(word) >= 2] for text in texts]
    return hit, [(len(c), [c.count(term) for term in WORDS]) for c in chunks]


def truth(docs, visible):
    matches, rows = [], []
    for i, v in sorted(docs.items()):
        if v and i in visible:
            hit, texts = expected(i, v)
            if hit:
                matches.append(i)
            for j, (dl, freqs) in enumerate(texts, 1):
                rows.append(((i - 1) * 10 + j, dl, freqs))
    length = sum(r[1] for r in rows)
    n = len(rows)
    df = [sum(r[2][w] > 0 for r in rows) for w in range(len(WORDS))]
    idfs = [math.log(1 + (n - f + 0.5) / (f + 0.5)) for f in df]
    ranks = []
    for i, dl, tf in rows:
        norm = 1.2 * (0.25 + 0.75 * dl / (length / n))
        score = sum(w * f * 2.2 / (f + norm) for w, f in zip(idfs, tf, strict=True))
        ranks.append((i, score))
    ranks.sort(key=lambda pair: (-pair[1], pair[0]))
    return matches, ranks, df, length


def verify(db, runs, docs):
    batch = read(db, runs)
    merged = {}
    for run in runs:
        merged.update(run.changes)
    assert merged == docs
    for visible in (set(docs), set(range(31, 111)), {i for i in docs if i % 11 == 1}):
        found, ranks, df, n = answer(batch, visible)
        expected_hits, ordered, frequencies, length = truth(docs, visible)
        assert (found, df, n) == (expected_hits, frequencies, length)
        assert [i for i, _ in ranks] == [i for i, _ in ordered]
        assert all(math.isclose(x, y, rel_tol=1e-12) for (_, x), (_, y) in zip(ranks, ordered, strict=True))


def full(db, kernel, prefix):
    base = db.get("base", prefix[0].page)
    for run in prefix[1:]:
        base = kernel.merge(base, db.get("base", run.page), run.changes)
    return base


def benchmark(target, kernel):
    rng = random.Random(37)
    docs = {i: 1 for i in range(1, 1001)}
    data, _ = build(list(docs.items()))
    with closing(Store(target)) as db:
        db.setup()
        db.sql("create table versions(p integer primary key,mask bytea)")
        db.sql("create table head(id int primary key,seq int,pages bytea)")
        db.sql("insert into head values(1,-1,NULL)")
        save(db, -1, [Run(0, docs.copy(), 0)], 0, data)
    peak = mask = manifests = marked = evaluated = reads = 0
    start = time.monotonic()
    cut = []
    for tick in range(1, 121):
        with closing(Store(target)) as db:
            seq, runs = restore(db)
            assert seq == tick - 1
            if tick in (1, 2, 16, 32, 49, 64, 65, 96, 97, 104, 112, 120):
                verify(db, runs, docs)
                evaluated += 3
            if tick == 97:
                cut = runs.copy()
                frozen = docs.copy()
            changes = {i: rng.choice([0, 1, 2, 2]) for i in rng.sample(range(1, 1001), 10)}
            changes[1] = 1 if tick % 2 else 2
            docs.update(changes)
            entry, _ = build(sorted(changes.items()))
            age = 1
            while len(runs) > max(1, len(cut)) and runs[-1].age == age:
                previous = runs.pop()
                entry = kernel.merge(db.get("base", previous.page), entry, changes)
                age += previous.age
                changes = previous.changes | changes
            runs.append(Run(tick, changes, age))
            assert len(runs) == (1 + tick.bit_count() if tick <= 96 else 3 + (tick - 96).bit_count())
            peak = max(peak, len(runs))
            marked += sum(v == 0 for v in changes.values())
            reads += sum(len(r.changes) * ENTRY.size for r in runs)
            if tick == 64:
                save(db, seq, runs, tick, entry, False)
                db.close()
                with closing(Store(target)) as other:
                    assert restore(other)[0] == seq
                    assert other.one("select count(*) from versions where p=64") == 0
                    assert other.one("select count(*) from base_part where p=64") == 0
                    added, summary = save(other, seq, runs, tick, entry)
            else:
                added, summary = save(db, seq, runs, tick, entry)
            mask += added
            manifests += summary
    with closing(Store(target)) as db:
        seq, runs = restore(db)
        assert runs[: len(cut)] == cut and seq == 120
        verify(db, runs, docs)
        output = full(db, kernel, cut)
        assert output == build(sorted(frozen.items()))[0]
        db.sql("begin")
        db.put("base", 121, output)
        db.sql("insert into versions values(121,?)", b"".join(ENTRY.pack(i, v) for i, v in sorted(frozen.items())))
        next_root = describe([Run(121, frozen, 0), *runs[len(cut) :]])
        cas = "update head set seq=seq+1,pages=? where id=1 and seq=?"
        assert db.sql(cas, next_root, 96).rowcount == 0
        assert db.sql(cas, next_root, seq).rowcount == 1
        db.sql("commit")
    with closing(Store(target)) as db:
        seq, runs = restore(db)
        assert seq == 121 and len(runs) == 3
        verify(db, runs, docs)
        evaluated += 6
        assert full(db, kernel, runs) == build(sorted(docs.items()))[0]
        print(
            json.dumps(
                dict(
                    engine="pg" if db.pg else "sqlite",
                    ticks=120,
                    views=evaluated,
                    mask=mask,
                    roots=manifests,
                    tombstones=marked,
                    mask_scan_bytes=reads,
                    peak=peak,
                    after_fold=len(runs),
                    rollbacks=1,
                    stale_rejected=1,
                    seconds=round(time.monotonic() - start, 3),
                )
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--exe", default="../fold")
    args = parser.parse_args()
    with closing(Fold(args.exe)) as folder:
        benchmark(args.target, folder)
