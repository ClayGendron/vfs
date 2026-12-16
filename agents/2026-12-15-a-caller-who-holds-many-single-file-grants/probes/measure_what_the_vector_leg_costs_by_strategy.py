"""What the vector leg's nearest-chunk read costs a caller with N single-file grants, shipped and two other ways.

Run from the repository root after the vector-leg baseline has run on the embedded world:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_vector_leg_costs_by_strategy.py sqlite many_grants_vec_100k 100000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_vector_leg_costs_by_strategy.py postgres many_grants_vec_100k 100000

The read is the one ``search``'s vector leg makes: the 100 chunks nearest the hashed query ``needle``
among the chunks of entries the caller may read, by the engine's cosine distance, ordered by distance
then chunk id. Variants, each built against the real schema with the shipped helpers:

- ``clause fan``: the shipped shape, one bounded sort per compiled visibility clause
  (``Visibility.clauses``), merged by distance in Python;
- ``visible join``: one bounded sort over the chunks joined to the shipped ``visible_entries``;
- ``nearest, then filter`` (an unfiltered read deepened until enough rows pass ``Rights.admits``): the
  system actor's read, which Postgres serves from its HNSW index, at windows of 100, 1,000 and 10,000,
  with the count of admitted chunks each window yields, so the depth a sparse caller would need is
  visible.

Every exact variant must return the same chunk ids. Medians of three; the script carries its own
deadline.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.embedding.hashing import HashEmbeddingProvider, hash_embedding
from vfs.storage.backends.database.distance import cosine_distance, nearest
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.grants import GrantRow

DEADLINE_SECONDS = 2 * 3600
NS = tuple(int(n) for n in os.environ.get("PROBE_NS", "1000,5000,10000").split(","))
RUNS = 3
DEPTH = 100


async def timed(fn: Any, counter: world.Counter) -> tuple[float, Any, dict[str, int]]:
    samples, value = [], None
    for _ in range(RUNS):
        counter.reset()
        counter.armed = True
        started = time.perf_counter()
        value = await fn()
        samples.append(time.perf_counter() - started)
        counter.armed = False
    return round(statistics.median(samples) * 1000, 1), value, counter.summary()


async def main(engine: str, name: str, total: int) -> None:
    url = world.pg_url(name) if engine == "postgres" else world.sqlite_url(name)
    fs, storage = world.open_fs(url, embedder=HashEmbeddingProvider())
    host = storage._host
    chunks, entry, profile = host.tables.chunks, host.tables.entry, host.profile
    counter = world.Counter()
    counter.attach(storage)
    order = world.shared_order(total)
    query = hash_embedding("needle", 64)
    print(f"# The vector leg by strategy, {engine}, {name}\n")
    try:
        await fs.stat(path="/home", authority=world.SYSTEM)
        async with storage.engine.connect() as conn:
            session = AsyncSession(bind=conn)
            distance = cosine_distance(profile.name, chunks.c.embedding, query).label("distance")
            base = (
                select(chunks.c.id.label("chunk_id"), distance, entry.c.path, entry.c.owner_id, entry.c.everyone_level)
                .select_from(chunks.join(entry, entry.c.entry_id == chunks.c.entry_id))
                .where(chunks.c.embedding.isnot(None), entry.c.deleted_at.is_(None))
            )
            for n in NS:
                rows = [GrantRow("ben", "/home/ben", "read_write"), *(GrantRow("ben", p, "read") for p in order[:n])]
                resolution = Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=())
                rights = resolution.at("read")
                view = Visibility(resolution, "read", host.tables, profile, host.membership_budget,
                                  host.parameter_budget, owner="ben")
                await view.prepare(session)

                def ranked(found: list[Any]) -> list[int]:
                    kept = {m["chunk_id"]: m for m in found if rights.admits(m["path"], m["owner_id"], m["everyone_level"])}
                    return [m["chunk_id"] for m in sorted(kept.values(), key=lambda m: (m["distance"], m["chunk_id"]))[:DEPTH]]

                async def clause_fan() -> list[int]:
                    found: list[Any] = []
                    for clause in view.clauses() or []:
                        stmt = nearest(base.where(clause.predicate), distance, chunks.c.id, DEPTH, approximate=False)
                        found += list((await session.execute(stmt)).mappings())
                    return ranked(found)

                async def visible_join() -> list[int]:
                    found: list[Any] = []
                    for stmt in view.narrow(base):
                        found += list((await session.execute(nearest(stmt, distance, chunks.c.id, DEPTH, approximate=False))).mappings())
                    return ranked(found)

                print(f"\n## N = {n}\n")
                print("| variant | ms | statements | binds | SQL bytes | chunks | agrees |")
                print("|---|---|---|---|---|---|---|")
                reference = None
                for label, fn in (("clause fan", clause_fan), ("visible join", visible_join)):
                    ms, found, summary = await timed(fn, counter)
                    reference = found if reference is None else reference
                    print(f"| {label} | {ms} | {summary['statements']} | {summary['binds']} | {summary['sql_bytes']} | "
                          f"{len(found)} | {found == reference} |")
                for window in (100, 1_000, 10_000):
                    approximate = engine == "postgres"

                    async def unfiltered(window: int = window, approximate: bool = approximate) -> list[Any]:
                        if approximate:
                            await session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
                            await session.execute(text(f"SET LOCAL hnsw.ef_search = {min(window, 1000)}"))
                        stmt = nearest(base, distance, chunks.c.id, window, approximate=approximate)
                        return list((await session.execute(stmt)).mappings())

                    ms, found, summary = await timed(unfiltered, counter)
                    admitted = ranked(found)
                    overlap = len(set(admitted) & set(reference or []))
                    print(f"| nearest {window}, then filter{' (HNSW)' if approximate else ''} | {ms} | {summary['statements']} | "
                          f"{summary['binds']} | {summary['sql_bytes']} | {len(admitted)} admitted | {overlap} of the exact {len(reference or [])} |")
            await session.close()
    finally:
        await fs.close()


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg), DEADLINE_SECONDS))
