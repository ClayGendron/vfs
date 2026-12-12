"""Compare three actual merge schedules and replay visible grep and BM25 against a clean build."""

from __future__ import annotations

import argparse
import json
import random
import struct
import time
from contextlib import closing
from dataclasses import dataclass

from leaf import CHUNKS, Fold, Store, build, chunk_texts, fields, pack

from vfs.models.code_grams import unique_code_grams
from vfs.models.lexical import BM25_K1, ScoreBlock, idf, score_blocks
from vfs.native import extension

WORDS = ("omega", "needle", "group3")
GRAMS = [b"g" + g.to_bytes(3, "big") for g in sorted(unique_code_grams("omega", folded=True))] + [
    b"g" + min(unique_code_grams("stable", folded=True)).to_bytes(3, "big")
]
TERMS = [b"t" + word.encode() for word in WORDS]
KEYS = [b"m", *GRAMS, *TERMS]


@dataclass
class Run:
    page: int
    changes: dict[int, int]
    age: int


def ids(groups, allow):
    return extension().candidate_ids(groups, sorted(allow), len(allow))[0] if allow and groups else []


def answer(runs, visible):
    """Newest occurrence wins BEFORE candidates, df or mean length. One query, no score pruning."""
    seen = set()
    winners = []
    matches = []
    total = length = 0
    df = [0] * len(TERMS)
    for run, data in reversed(runs):
        files = {i for i, ver in run.changes.items() if ver and i in visible} - seen
        seen.update(run.changes)
        if not files:
            continue
        chunks = []
        for i, _ver, *lens in struct.iter_unpack("<QI10I", data[b"m"]):
            if i in files:
                length += sum(lens)
                total += len(lens)
                chunks.extend(range((i - 1) * CHUNKS + 1, i * CHUNKS + 1))
        assert len(chunks) == len(files) * CHUNKS
        if all(k in data for k in GRAMS):
            candidates = ids([[data[k] for k in GRAMS]], files)
            for i in candidates:
                body = "".join(chunk_texts(i, run.changes[i]))
                if "stable" in body and "omega" in body:
                    matches.append(i)
        blocks = []
        for j, key in enumerate(TERMS):
            stream = fields(data.get(key, b""))
            rows = list(zip(stream, stream, stream, strict=True))
            df[j] += len(ids([[r[0]] for r in rows], chunks))
            blocks.extend((j, *row) for row in rows)
        winners.append((chunks, blocks))
    weights = [idf(freq, total) for freq in df]
    ranks = []
    for chunks, blocks in winners:
        scored = [ScoreBlock(j, (BM25_K1 + 1) * weights[j], docids, tfs, dls) for j, docids, tfs, dls in blocks]
        ranks.extend(score_blocks(scored, weights, length / total, len(chunks), candidates=chunks))
    ranks.sort(key=lambda pair: (-pair[1], pair[0]))
    assert len(ranks) == total
    return sorted(matches), ranks, df, length


def read(db, runs):
    result = {}
    slots = ",".join("?" for _ in KEYS)
    # Real statement binds stay bounded even for the intentionally unmerged control.
    for start in range(0, len(runs), 64):
        pages = [r.page for r in runs[start : start + 64]]
        for p, k, v in db.sql(
            f"select p,k,v from base_part where p in ({','.join('?' for _ in pages)}) and k in ({slots})", *pages, *KEYS
        ):
            result.setdefault(p, {})[k] = v
    return [(r, result[r.page]) for r in runs]


def profile(db, kernel, mode):
    rng = random.Random(37)
    docs = {i: 1 for i in range(1, 1001)}
    data, _ = build(list(docs.items()))
    db.sql("delete from base_part")
    db.put("base", 0, data)
    live = [Run(0, docs.copy(), 0)]
    ticks = []
    db.calls = 0
    written = read_back = rewritten = outbytes = 0
    checked = 0
    start = time.monotonic()
    for turn in range(97):
        if turn:
            changes = {i: rng.choice([0, 1, 2, 2]) for i in rng.sample(range(1, 1001), 10)}
            changes[1] = 1 if turn % 2 else 2
            docs.update(changes)
            incoming, _ = build(sorted(changes.items()))
            age = 1
            while len(live) > 1 and (mode == "rolling" or (mode == "binary" and age == live[-1].age)):
                prev = live.pop()
                earlier = db.get("base", prev.page)
                read_back += len(earlier)
                incoming = kernel.merge(earlier, incoming, changes)
                age += prev.age
                changes = prev.changes | changes
            db.sql("begin")
            db.put("base", turn, incoming)
            db.sql("commit")
            live.append(Run(turn, changes, age))
            written += len(incoming)
            rewritten += len(changes)
            outbytes += len(pack(incoming))
        batch = read(db, live)
        assert len(live) == {"rolling": 1 + int(turn > 0), "binary": 1 + turn.bit_count(), "none": 1 + turn}[mode]
        ticks.append(
            (
                len(live),
                sum(k in GRAMS for _, d in batch for k in d),
                sum(k in TERMS for _, d in batch for k in d),
                sum(len(v) for _, d in batch for k, v in d.items() if k != b"m"),
            )
        )
        if turn in {0, 1, 15, 31, 48, 63, 64, 95, 96}:
            full, _ = build(sorted(docs.items()))
            for visible in (set(docs), {i for i in docs if i % 11 == 1}, set(range(31, 111))):
                oracle = answer([(Run(0, docs, 0), full)], visible)
                candidate = answer(batch, visible)
                assert oracle == candidate, (
                    turn,
                    mode,
                    oracle[0][:3],
                    candidate[0][:3],
                    oracle[1][:3],
                    candidate[1][:3],
                )
                checked += 1
    print(
        json.dumps(
            dict(
                engine="pg" if db.pg else "sqlite",
                mode=mode,
                clean_checks=checked,
                peak=[max(values) for values in zip(*ticks, strict=True)],
                sample=[ticks[i] for i in [0, 48, 63, 96]],
                files_rewritten=rewritten,
                rows_out=written,
                serialized_bytes=outbytes,
                rows_in=read_back,
                sql=db.calls,
                seconds=round(time.monotonic() - start, 3),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--exe", default="../fold")
    args = parser.parse_args()
    with closing(Store(args.target)) as db, closing(Fold(args.exe)) as kernel:
        db.setup()
        for mode in ("binary", "rolling", "none"):
            profile(db, kernel, mode)
