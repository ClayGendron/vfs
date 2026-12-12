"""Check every final SQL leaf and separately build the ten-million-file result directly from text."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from contextlib import closing, nullcontext
from pathlib import Path

from estate import LEAVES
from leaf import CHUNKS, WIDTH, Store, build, pack, rss


def prove(records, db):
    clock = time.monotonic()
    cpu = time.process_time()
    digest = hashlib.sha256()
    rows = payload = chunks = pages = 0
    if db:
        assert db.one(
            "select count(*) from inventory where cold=? and folded=? and active=1 and retired=1", LEAVES, LEAVES
        ) == len(records)
    for b, record in enumerate(records):
        if db:
            assert db.one(f"select count(*) from fresh{b}_part") == record["rows"] - rows
        for page in range(1, LEAVES + 1):
            start = pages * WIDTH
            if db:
                part = db.get(f"fresh{b}", page)
                assert len(part[b"m"]) == 52 * WIDTH
                chunks += CHUNKS * WIDTH
            else:
                # Start from the final file versions. No merger, masks, deltas, or previously constructed postings.
                part, stats = build([(i, 2 if i % 10 == 0 else 1) for i in range(start + 1, start + WIDTH + 1)])
                assert stats[0] == CHUNKS * WIDTH
                chunks += stats[0]
            raw = pack(part)
            digest.update(raw)
            rows += len(part)
            payload += len(raw)
            pages += 1
        assert record["phase"] == "folded" and record["group"] == b + 1
        assert digest.hexdigest() == record["digest"]
        assert rows == record["rows"] and payload == record["framed_bytes"]
        if (b + 1) % 10 == 0:
            print(
                json.dumps(
                    dict(
                        source=("pg" if db.pg else "sqlite") if db else "direct",
                        checks=b + 1,
                        pages=pages,
                        files=pages * WIDTH,
                        chunks=chunks,
                        rows=rows,
                        framed_bytes=payload,
                        digest=digest.hexdigest(),
                        peak_kib=rss(),
                        seconds=round(time.monotonic() - clock, 4),
                        client_cpu=round(time.process_time() - cpu, 4),
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("target", help="dbname=... or SQLite file, or direct for a full independent extraction")
    p.add_argument("evidence", type=Path)
    args = p.parse_args()
    history = [json.loads(r) for r in args.evidence.read_text().splitlines()]
    assert len(history) == 200
    with nullcontext(None) if args.target == "direct" else closing(Store(args.target)) as source:
        prove(history[100:], source)
