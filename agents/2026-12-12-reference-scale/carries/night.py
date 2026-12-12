"""Stream one day of disjoint changes through persisted, variable-width runs with binary carries."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import time
from collections import Counter, deque
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from day import GRAMS, TERMS
from estate import stats, table
from leaf import WIDTH, Fold, Store, build, pack, rss

STRIDE = 222
CODEC = struct.Struct("<QI10I")
QUERY = [*GRAMS, *TERMS]
VALIDATION = {1, 39, 40, 41, 47, 48, 63, 64, 65, 95, 96}


def night(tick, start):
    return start <= tick < start + 24


def extent(first, last, start, bands):
    # Aligned boundaries for this OUTPUT only. Older inputs differ and must be sliced.
    bursts = sum(night(t, start) for t in range(first, last + 1))
    ordinary = last - first + 1 - bursts
    pos = base = 0
    for band in range(bands):
        width = bursts + (ordinary if band % 18 == 0 else 0)
        if pos + width > WIDTH:
            yield base, band, pos
            base, pos = band, 0
        pos += width
    yield base, bands, pos


def entries(first, last, start, lo, hi):
    for b in range(lo, hi):
        for t in range(first, last + 1):
            if b % 18 == 0 or night(t, start):
                yield b * STRIDE + t, 1 + t % 2


@dataclass
class Segment:
    start: int
    end: int
    spans: list
    measures: Counter

    def name(self):
        return f"delta{self.end}"


class Cursor:
    """Retain at most the current leaf of a prior segment. Re-slice on the target's boundaries."""

    def __init__(self, segment):
        self.segment = segment
        self.spans = deque(enumerate(segment.spans, 1))
        self.data = self.items = None

    def merge(self, db, folder, lo, hi, into, work):
        while self.spans:
            page, (a, b, count) = self.spans[0]
            if a >= hi:
                break
            if self.data is None:
                self.data = db.get(self.segment.name(), page)
                self.items = [r[0] for r in CODEC.iter_unpack(self.data[b"m"])]
                assert len(self.items) == count
                work.update(input_pages=1, input_keys=len(self.data), input_docs=count)
            assert lo < b and self.items is not None
            dead = [i for i in self.items if not lo * STRIDE < i < hi * STRIDE]
            if len(dead) < count:
                work.update(merge_frames=1, decoded_docs=count, clipped_docs=len(dead))
                into = folder.merge(self.data.copy(), into, dead)
            if b > hi:
                break
            self.data = self.items = None
            self.spans.popleft()
        return into


def persist(db, tick, page, data):
    db.sql("begin")
    db.put(f"delta{tick}", page, data)
    assert db.sql("update journal set page=? where tick=? and page=?", page, tick, page - 1).rowcount == 1
    db.sql("commit")


def publish(db, tick, live, older):
    root = ",".join(str(s.end) for s in live)
    db.sql("begin")
    assert db.sql("update head set tick=?,pointer=? where tick=?", tick, root, tick - 1).rowcount == 1
    db.sql("commit")
    # This throughput experiment has no overlapping reader. Drop only after publishing.
    for s in older:
        db.sql(f"drop table {s.name()}_part")


def costs(data):
    result = Counter()
    for kind, keys in [("g", GRAMS), ("t", TERMS)]:
        result[kind] += sum(k in data for k in keys)
        result[kind + "_bytes"] += sum(len(data.get(k, b"")) for k in keys)
    return result


def prices(db, live, target, all_leaves):
    result = Counter()
    for s in live:
        p = next(p for p, (a, b, _) in enumerate(s.spans, 1) if a <= target < b)
        part = f"{s.name()}_part"
        bind = ",".join("?" for _ in QUERY)
        rows = dict(db.sql(f"select k,v from {part} where p=? and k in ({bind})", p, *QUERY))
        result.update(costs(rows))
        if all_leaves:
            observed = Counter()
            for k, n, size in db.sql(
                f"select k,count(*),sum(length(v)) from {part} where k in ({bind}) group by k", *QUERY
            ):
                kind = "g" if k in GRAMS else "t"
                observed[kind] += n
                observed[kind + "_bytes"] += size
            assert observed == s.measures
    return result


def verify(db, live, start, all_leaves):
    checks = chunks = 0
    digest = hashlib.sha256()
    for s in live:
        if not all_leaves and s != live[-1]:
            continue
        for p, (lo, hi, n) in enumerate(s.spans, 1):
            if all_leaves or p in (1, len(s.spans)):
                expected, stat = build(list(entries(s.start, s.end, start, lo, hi)))
                assert stat[0] == n * 10
                assert db.get(s.name(), p) == expected
                digest.update(pack(expected))
                checks += 1
                chunks += stat[0]
    return dict(checked=checks, checked_chunks=chunks, clean=digest.hexdigest())


def run(db, folder, start, bands):
    live = []
    db.sql("create table journal(tick int primary key, page int)")
    db.sql("create table head(tick int, pointer text)")
    db.sql("insert into head values(0,'')")
    for tick in range(1, 97):
        db.calls = 0
        timer = time.monotonic()
        work = Counter()
        first = tick - (tick & -tick) + 1
        older = []
        while live and live[-1].end >= first:
            older.append(live.pop())
        cursors = [Cursor(s) for s in older]
        segment = Segment(first, tick, list(extent(first, tick, start, bands)), Counter())
        table(db, segment.name())
        db.sql("insert into journal values(?,0)", tick)
        digest = hashlib.sha256()
        for p, (lo, hi, n) in enumerate(segment.spans, 1):
            new = list(entries(tick, tick, start, lo, hi))
            data = build(new)[0] if new else {b"m": b""}
            for cursor in cursors:
                data = cursor.merge(db, folder, lo, hi, data, work)
            meta = [(i, v) for i, v, *_ in CODEC.iter_unpack(data[b"m"])]
            assert meta == list(entries(first, tick, start, lo, hi)) and len(meta) == n
            raw = pack(data)
            digest.update(raw)
            work.update(fresh=len(new), written=n, pages=1, keys=len(data), framed=len(raw))
            segment.measures.update(costs(data))
            persist(db, tick, p, data)
        assert all(not c.spans for c in cursors)
        assert work["input_docs"] + work["fresh"] == work["written"]
        live.append(segment)
        assert len(live) == tick.bit_count()
        publish(db, tick, live, older)
        elapsed = time.monotonic() - timer
        calls = db.calls
        check_all = tick == 96
        extra = verify(db, live, start, check_all)
        narrow = prices(db, live, bands // 2, tick in VALIDATION)
        combined = sum((s.measures for s in live), Counter())
        print(
            json.dumps(
                dict(
                    engine="pg" if db.pg else "sqlite",
                    night_start=start,
                    bands=bands,
                    tick=tick,
                    first=first,
                    runs=len(live),
                    work=work,
                    calls=calls,
                    seconds=round(elapsed, 5),
                    digest=digest.hexdigest(),
                    client_kib=rss(),
                    helper_kib=next(
                        int(line.split()[1])
                        for line in Path(f"/proc/{folder.proc.pid}/status").read_text().splitlines()
                        if line.startswith("VmHWM:")
                    ),
                    db_bytes=stats(db),
                    single=narrow,
                    whole=combined,
                    aggregated=tick in VALIDATION,
                    **extra,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--start", type=int, choices=[1, 41], default=41)
    parser.add_argument("--bands", type=int, default=45000)
    parser.add_argument("--exe", type=Path, required=True)
    options = parser.parse_args()
    with closing(Store(options.target)) as db, closing(Fold(options.exe)) as folder:
        run(db, folder, options.start, options.bands)
