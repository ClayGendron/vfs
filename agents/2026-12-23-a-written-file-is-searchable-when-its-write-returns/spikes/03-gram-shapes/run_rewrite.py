"""The same file edited ten times before a refresh: what each shape must replace, and what is left if it does not.

    uv run python run_rewrite.py sqlite|postgres

A tier of 2,500 files, 100 of them edited ten times. An edit takes out one line in fifty and puts in lines
of another file. Costs are per edit; ghosts are counted over identifiers taken from the lines edits removed.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import re
import time
from typing import Any

from common import ms, save
from corpus import all_grams, load
from engines import Lite, Pg
from shapes import Buckets, Forward, Loose, Signature

TIER, EDITED, EDITS, PROBES = 2500, 100, 10, 300


def edited_bodies(bodies: list[str], rng: random.Random) -> tuple[list[list[str]], list[str]]:
    """Per edited file its successive bodies, and the lines the edits removed."""
    chains, removed = [], []
    for place in range(EDITED):
        lines, chain = bodies[place].split("\n"), []
        donor = [line for line in bodies[place + 5000].split("\n") if line.strip()] or ["x"]
        for _ in range(EDITS):
            for _ in range(max(1, len(lines) // 50)):
                at = rng.randrange(len(lines))
                removed.append(lines[at])
                lines[at] = rng.choice(donor)
            chain.append("\n".join(lines))
        chains.append(chain)
    return chains, removed


async def replace(db: Any, shape: Any, how: str, entry: int, old: Any, new: Any, segment: tuple[int, int]) -> None:
    pg = db.name == "postgres"
    if how == "delete-by-entry":
        await db.execute_in("DELETE FROM loose WHERE entry", [entry])
    elif how == "delete-by-old-grams":
        await db.execute_in(f"DELETE FROM loose WHERE entry = {entry} AND gram", list(old))
    elif how == "delete-by-segment":
        await db.execute_in(f"DELETE FROM buckets WHERE segment = {segment[0]} AND bucket", list(range(shape.count)))
        await db.execute_in("DELETE FROM bucket_writes WHERE segment", [segment[0]])
    if how == "upsert":
        ((table, (columns, rows)),) = shape.encode([(entry, new)], segment[1]).items()
        marks = ",".join(f"${i}" if pg else "?" for i in range(1, len(columns) + 1))
        sets = ",".join(f"{c}=excluded.{c}" for c in columns[1:])
        sql = f"INSERT INTO {table}({','.join(columns)}) VALUES ({marks}) ON CONFLICT(entry) DO UPDATE SET {sets}"
        if pg:
            await db.db.execute(sql, *rows[0])
        else:
            db.db.execute(sql, rows[0])
        db.stats.update(statements=1, binds=len(columns), rows=1)
        return
    if how == "leave":
        fresh = sorted(set(new) - set(old))
        await db.insert("loose", ("gram", "entry"), [(g, entry) for g in fresh])
        return
    for table, (columns, rows) in shape.encode([(entry, new)], segment[1]).items():
        await db.insert(table, columns, rows)


async def run_one(db: Any, shape: Any, how: str, grams: Any, chains: Any) -> dict[str, Any]:
    for sql in shape.ddl(db.name):
        await db.run(sql)
    for first in range(1, TIER + 1, 50):
        await db.begin()
        for entry in range(first, first + 50):
            for table, (columns, rows) in shape.encode([(entry, grams[entry - 1])], entry).items():
                await db.insert(table, columns, rows)
        await db.commit()
    if db.name == "postgres":
        await db.run("VACUUM ANALYZE")
    before_size = await db.size(shape.tables)
    held = [set(grams[e]) for e in range(EDITED)]
    segment = {e: e + 1 for e in range(EDITED)}
    await db.settle()
    db.stats.clear()
    times, next_segment = [], TIER + 1
    mark = await db.log_mark()
    for step in range(EDITS):
        for e in range(EDITED):
            old = held[e] if how == "leave" else (grams[e] if step == 0 else chains[e][step - 1])
            new = chains[e][step]
            start = time.perf_counter()
            await db.begin()
            await replace(db, shape, how, e + 1, old, new, (segment[e], next_segment))
            await db.commit()
            times.append(time.perf_counter() - start)
            segment[e], next_segment = next_segment, next_segment + 1
            held[e] |= set(new)
    after = await db.log_mark()
    edits = EDITED * EDITS
    out = {
        "how": how,
        "median_ms": ms(sorted(times)[edits // 2]),
        "per_edit": {k: round(v / edits, 1) for k, v in db.stats.items()},
        "wal_per_edit": round((after[0] - mark[0]) / edits),
        "wal_page_images_per_edit": round((after[1] - mark[1]) / edits),
        "size_before": before_size,
        "size_after": await db.size(shape.tables),
    }
    for table in shape.tables:
        await db.run(f"DROP TABLE {table}")
    return out


def ghosts(grams: Any, chains: Any, removed: list[str], rng: random.Random) -> dict[str, Any]:
    """Over the edited files: candidates from every version's grams against the live version's, and today's need."""
    words = sorted({w for line in removed for w in re.findall(r"[A-Za-z_]{8,16}", line)})
    probes = rng.sample(words, min(PROBES, len(words)))
    plans = [set(g) for g in all_grams(probes)]
    live = [set(chain[-1]) for chain in chains]
    union = [set(grams[e]).union(*map(set, chains[e])) for e in range(EDITED)]
    per_version = [[set(grams[e]), *map(set, chains[e])] for e in range(EDITED)]
    true = sum(plan <= one for plan in plans for one in live)
    mixed = sum(plan <= one for plan in plans for one in union)
    kept = sum(any(plan <= v for v in versions) for plan in plans for versions in per_version)
    return {"probes": len(probes), "live": true, "one_row_set_a_file_no_version": mixed, "every_version_kept": kept}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    _names, bodies, grams = load()
    rng = random.Random(5)
    chains, removed = edited_bodies(bodies, rng)
    flat = all_grams([body for chain in chains for body in chain])
    chains_grams = [flat[e * EDITS : (e + 1) * EDITS] for e in range(EDITED)]
    out: dict[str, Any] = {"ghosts": ghosts(grams, chains_grams, removed, rng)}
    db = Lite("rewrite") if engine == "sqlite" else await Pg.open()
    try:
        for shape, how in (
            (Loose(by_entry=True), "delete-by-entry"),
            (Loose(by_entry=False), "delete-by-old-grams"),
            (Loose(by_entry=False), "leave"),
            (Buckets(64), "delete-by-segment"),
            (Buckets(64), "keep-every-version"),
            (Forward(), "upsert"),
            (Signature(1024), "upsert"),
            (Signature(None), "upsert"),
        ):
            out[f"{shape.name} {how}"] = await run_one(db, shape, how, grams, chains_grams)
            print(engine, shape.name, out[f"{shape.name} {how}"], flush=True)
        save(f"rewrite-{engine}", out)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
