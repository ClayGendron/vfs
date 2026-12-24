"""One file rewritten many times between refreshes, and what a checkpoint adds to a write's WAL.

    uv run python churn.py sqlite|postgres

The tier holds 2,500 files written one by one. **Rewrites:** 100 files are each rewritten ten times (a fifth of the
lines swapped), once leaving the superseded blocks in place and dropping only the ``docs`` rows, once also deleting
the blocks by keys derived from the superseded chunk text. **Checkpoint** (Postgres): after the server's own next
checkpoint, 500 one-file calls per shape are measured, so each touched page's first full image is counted.
**Resolve:** 1,000 ranked chunk ids are named to their entries through a compact ``docs`` table and through the chunk
rows themselves, whose absence is the same liveness answer.
"""

from __future__ import annotations

import asyncio
import json
import random
import statistics
import sys
import time

from common import corpus, counted, rewritten, save, split
from kit import opened, wal_of
from shapes import SHAPES, Written, as_blocks, fetch, rows_for, scored, store
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from ulid import ULID


ENGINE = sys.argv[1]
TIER, EDITED, ROUNDS, PROBE = 2_500, 100, 10, 500


async def main() -> None:
    files = corpus(TIER + PROBE + 1_000)
    next_id = 0
    numbered: list[Written] = []

    def made(number: int, entry_id: str, file, pieces) -> Written:
        nonlocal next_id
        held = []
        for piece in pieces:
            next_id += 1
            held.append((next_id, counted(piece)))
        return Written(number, entry_id, file, held)

    for number, (file, pieces) in enumerate(zip(files, split(files), strict=True), 1):
        numbered.append(made(number, str(ULID()), file, pieces))
    rng = random.Random(4)
    editable = [w for w in numbered[:TIER] if 1_000 <= len(w.file.body) <= 20_000][:EDITED]
    script = []
    for _ in range(ROUNDS):
        nxt = [rewritten(w.file, numbered[TIER + PROBE + rng.randrange(1_000)].file, rng, whole=0.0) for w in editable]
        editable = [made(w.number, w.entry_id, f, p) for w, f, p in zip(editable, nxt, split(nxt), strict=True)]
        script.append(editable)
    first = [w for w in numbered[:TIER] if w.number in {e.number for e in editable}]
    out: dict[str, object] = {"rewrites": {}}
    for way in ("left", "deleted"):
        engine = await opened(ENGINE, ("docs", "block"))
        async with AsyncSession(engine) as session:
            for shape in ("docs", "block"):
                await store(session, shape, [r for w in numbered[:TIER] for r in rows_for(shape, [w])])
            await session.commit()
            if ENGINE == "postgres":
                await session.execute(text("analyze"))
                await session.commit()
            terms = [t for t, _ in sorted(first[0].docs[0][1].tfs.items(), key=lambda kv: -kv[1])[:3]]
            _n, rows = await fetch(session, "block", terms, {})
            before_rows = len(rows)
            await session.commit()
            count = await counted_rows(session)
            before = await wal_of(ENGINE, session)
            took = []
            current = first
            for version in script:
                for old, new in zip(current, version, strict=True):
                    begun = time.perf_counter()
                    await session.execute(delete(SHAPES["docs"]).where(SHAPES["docs"].c.entry_id == old.entry_id))
                    if way == "deleted" and old.docs:
                        gone = sorted({t for _id, d in old.docs for t in d.tfs})
                        await session.execute(
                            REMOVE[ENGINE],
                            {"terms": gone if ENGINE == "postgres" else json.dumps(gone), "seq": old.docs[0][0]},
                        )
                    for shape in ("docs", "block"):
                        await store(session, shape, rows_for(shape, [new]))
                    await session.commit()
                    took.append((time.perf_counter() - begun) * 1e3)
                current = version
            after = await wal_of(ENGINE, session)
            _n, rows = await fetch(session, "block", terms, {})
            begun = time.perf_counter()
            blocks, _c = as_blocks("block", rows, terms)
            scored(blocks, len(terms))
            out["rewrites"][way] = {
                "rewrites": EDITED * ROUNDS,
                "block_rows_before": count,
                "block_rows_after": await counted_rows(session),
                "query_rows_before": before_rows,
                "query_rows_after": len(rows),
                "wal_bytes_per_rewrite": round((after["wal_bytes"] - before["wal_bytes"]) / (EDITED * ROUNDS)),
                "ms_per_rewrite_median": round(statistics.median(took), 2),
            }
            await session.commit()
        await engine.dispose()
        print(ENGINE, way, out["rewrites"][way], flush=True)
    out["resolve"] = await resolved([w for w in numbered[:TIER]], rng)
    print(ENGINE, "resolve", out["resolve"], flush=True)
    if ENGINE == "postgres":
        shapes = ("block", "loose", "forward", "docs", "chunks")
        engine = await opened(ENGINE, shapes)
        async with AsyncSession(engine) as session:
            for shape in shapes:
                await store(session, shape, [r for w in numbered[:TIER] for r in rows_for(shape, [w])])
                await session.commit()
            redo = text("select redo_lsn::text from pg_control_checkpoint()")
            began, start = (await session.execute(redo)).scalar_one(), time.monotonic()
            await session.commit()
            while (await session.execute(redo)).scalar_one() == began and time.monotonic() - start < 700:
                await session.commit()
                await asyncio.sleep(5)
            await session.commit()
            out["waited_for_checkpoint_s"] = round(time.monotonic() - start)
            out["after_checkpoint"] = {}
            for shape in shapes:
                before = await wal_of(ENGINE, session)
                for w in numbered[TIER : TIER + PROBE]:
                    await store(session, shape, rows_for(shape, [w]))
                    await session.commit()
                after = await wal_of(ENGINE, session)
                out["after_checkpoint"][shape] = {k: round((after[k] - before[k]) / PROBE, 1) for k in after}
                print(shape, out["after_checkpoint"][shape], flush=True)
        await engine.dispose()
    save(f"churn_{ENGINE}.json", out)


async def resolved(tier: list[Written], rng: random.Random) -> dict[str, object]:
    ids = rng.sample([i for w in tier for i, _d in w.docs], 1_000)
    engine, out = await opened(ENGINE, ("docs", "chunks")), {}
    async with AsyncSession(engine) as session:
        for shape in ("docs", "chunks"):
            await store(session, shape, [r for w in tier for r in rows_for(shape, [w])])
        await session.commit()
        if ENGINE == "postgres":
            await session.execute(text("analyze"))
            await session.commit()
        for shape, key in (("docs", "chunk_id"), ("chunks", "id")):
            table, took = SHAPES[shape], []
            stmt = select(table.c[key], table.c.entry_id).where(table.c[key].in_(ids))
            for _ in range(5):
                begun = time.perf_counter()
                found = (await session.execute(stmt)).all()
                took.append((time.perf_counter() - begun) * 1e3)
            out[shape] = {"rows": len(found), "ms_median": round(statistics.median(took), 2)}
            if ENGINE == "postgres":
                listed = ",".join(map(str, ids))
                sql = f"explain (analyze, buffers) select {key}, entry_id from {shape} where {key} in ({listed})"
                plan = (await session.execute(text(sql))).scalars().all()
                out[shape]["buffers"] = next(line.strip() for line in plan if "Buffers" in line)
    await engine.dispose()
    return out


async def counted_rows(session) -> int:
    found = (await session.execute(text("select count(*) from block"))).scalar_one()
    await session.commit()
    return found


REMOVE = {
    "postgres": text("delete from block where term = any(cast(:terms as varchar[])) and seq = :seq"),
    "sqlite": text("delete from block where seq = :seq and term in (select value from json_each(:terms))"),
}
asyncio.run(main())
