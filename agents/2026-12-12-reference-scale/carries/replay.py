"""Compare re-slicing with single-pass partitioning on identical committed inputs to carry 64."""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import struct
import time
from collections import Counter, deque
from contextlib import closing
from pathlib import Path

from estate import table
from leaf import LENGTH, Fold, Store, block, build, fields, pack, rss
from night import CODEC, STRIDE, Cursor, Segment, entries, extent, persist

TICK = 64
START = 41
ORDER = ("slice", "route", "route", "slice")
HERE = Path(__file__).parent


def segments(bands):
    # The six prior roots required by the binary carry at tick 64.
    out = []
    for end in (63, 62, 60, 56, 48, 32, 64):
        first = end - (end & -end) + 1
        out.append(Segment(first, end, list(extent(first, end, START, bands)), Counter()))
    return out


def seed(db, segments, baseline):
    db.sql("create table journal(tick int primary key, page int)")
    for s in segments:
        table(db, s.name())
        digest = hashlib.sha256()
        db.sql("insert into journal values(?,0)", s.end)
        for p, (lo, hi, n) in enumerate(s.spans, 1):
            data, stats = build(list(entries(s.start, s.end, START, lo, hi)))
            assert stats[0] == 10 * n
            persist(db, s.end, p, data)
            digest.update(pack(data))
        if baseline:
            assert digest.hexdigest() == baseline[s.end - 1]["digest"]


class Stream:
    def __init__(self, kernel, prior, output):
        self.proc = kernel.proc
        self.proc.stdin.write(block(b"".join(struct.pack("<Q", STRIDE * hi) for _, hi, _ in output.spans)))
        self.sources = [(s.name(), deque(enumerate(s.spans, 1))) for s in prior]

    def advance(self, db, hi, incoming, work):
        frame = bytearray(pack(incoming))
        for name, spans in self.sources:
            while spans and spans[0][1][0] < hi:
                page, (_, _, count) = spans.popleft()
                leaf = db.get(name, page)
                assert len(leaf[b"m"]) == CODEC.size * count
                work.update(input_pages=1, input_keys=len(leaf), input_docs=count, decoded_docs=count)
                frame.extend(pack(leaf))
        self.proc.stdin.write(block(frame))
        self.proc.stdin.flush()
        n = LENGTH.unpack(self.proc.stdout.read(4))[0]
        result = self.proc.stdout.read(n)
        assert len(result) == n
        work["peak_held"] = struct.unpack_from("<Q", result)[0]
        work.update(merge_frames=1)
        stream = fields(result[8:])
        return dict(zip(stream, stream, strict=True))


def trial(db, bands, segments, opt, arm, repeat):
    prior = segments[:-1]
    output = segments[-1]
    work = Counter()
    table(db, output.name())
    db.sql("insert into journal values(?,0)", TICK)
    digest = hashlib.sha256()
    proc_cpu = time.process_time()
    previous = resource.getrusage(resource.RUSAGE_CHILDREN)
    db.calls = 0
    helper_peak = 0
    start = time.monotonic()
    with closing(Fold(opt.route if arm == "route" else opt.exe)) as kernel:
        source = Stream(kernel, prior, output) if arm == "route" else None
        readers = [Cursor(s) for s in prior] if not source else []
        for p, (lo, hi, n) in enumerate(output.spans, 1):
            incoming = build(list(entries(TICK, TICK, START, lo, hi)))[0]
            if source:
                data = source.advance(db, hi, incoming, work)
            else:
                data = incoming
                for cursor in readers:
                    data = cursor.merge(db, kernel, lo, hi, data, work)
            assert len(data[b"m"]) == n * CODEC.size
            raw = pack(data)
            digest.update(raw)
            work.update(pages=1, written=n, keys=len(data), framed=len(raw))
            persist(db, TICK, p, data)
            if p == 1 or p % 50 == 0:
                lines = Path(f"/proc/{kernel.proc.pid}/status").read_text().splitlines()
                helper_peak = max(
                    helper_peak, next(int(line.split()[1]) for line in lines if line.startswith("VmHWM:"))
                )
    elapsed = time.monotonic() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    helper_cpu = after.ru_utime + after.ru_stime - previous.ru_utime - previous.ru_stime
    parent_cpu = time.process_time() - proc_cpu
    result = dict(
        engine="pg" if db.pg else "sqlite",
        bands=bands,
        order=repeat,
        arm=arm,
        digest=digest.hexdigest(),
        work=work,
        calls=db.calls,
        elapsed=round(elapsed, 5),
        helper_cpu=round(helper_cpu, 5),
        client_cpu=round(parent_cpu, 5),
        sampled_helper_kib=helper_peak,
        client_peak_kib=rss(),
    )
    proof = hashlib.sha256()
    for page in range(1, len(output.spans) + 1):
        proof.update(pack(db.get(output.name(), page)))
    assert digest.digest() == proof.digest()
    db.sql(f"drop table {output.name()}_part")
    db.sql("delete from journal where tick=?", TICK)
    return result


def inputs(engine):
    return [json.loads(line) for line in (HERE / f"{engine}-41.jsonl").read_text().splitlines()]


def check(rows):
    assert len(rows) == 8
    for engine in ("pg", "sqlite"):
        prev = inputs(engine)[TICK - 1]
        arm = [r for r in rows if r["engine"] == engine]
        assert len(arm) == 4 and tuple(r["arm"] for r in arm) == ORDER
        assert len({r["calls"] for r in arm}) == 1
        for i, r in enumerate(arm):
            w = r["work"]
            assert r["order"] == i and r["digest"] == prev["digest"]
            for k in ("pages", "written", "keys", "framed", "input_docs", "input_keys", "input_pages"):
                assert w[k] == prev["work"][k]
            if r["arm"] == "slice":
                assert w["decoded_docs"] == prev["work"]["decoded_docs"] == 8489296
                assert w["merge_frames"] == 8506
            else:
                assert w["decoded_docs"] == w["input_docs"] == 1135000
                assert w["merge_frames"] == w["pages"] == 1250
                assert w["peak_held"] <= 7000


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("target", nargs="?")
    parser.add_argument("--bands", type=int, default=45000)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--route", type=Path)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    if options.check:
        check([json.loads(line) for line in (HERE / "replay.jsonl").read_text().splitlines()])
        return
    layout = segments(options.bands)
    with closing(Store(options.target)) as db:
        engine = "pg" if db.pg else "sqlite"
        baseline = inputs(engine) if options.bands == 45000 else []
        seed(db, layout[:-1], baseline)
        expected = baseline[TICK - 1]["digest"] if baseline else None
        for repeat, arm in enumerate(ORDER):
            result = trial(db, options.bands, layout, options, arm, repeat)
            expected = expected or result["digest"]
            assert result["digest"] == expected
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
