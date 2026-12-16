"""What ``search``'s vector leg costs ben as his single-file grants grow, on a world that carries embeddings.

Run from the repository root after ``build_the_corpus.py ... --embed`` has built the world:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_vector_leg_costs_a_caller_with_n_grants.py sqlite many_grants_vec_100k 100000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_vector_leg_costs_a_caller_with_n_grants.py postgres many_grants_vec_100k 100000

The vector leg filters by the caller's compiled clauses (``view.clauses()``), a literal OR of every
piece, and runs its nearest-neighbour statement once per clause; a partial caller never takes the
approximate index there. The storage is opened with the hashing embedder the world was built with, ben's
grants are brought to each N through the public ``grant`` verb, and ``search "needle"`` runs as ben and,
for scale, as the system actor. Statements whose text holds the cosine distance are counted apart.
Medians of three; the script carries its own deadline.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import sys
import time
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.embedding.hashing import HashEmbeddingProvider

DEADLINE_SECONDS = 2 * 3600
NS = tuple(int(n) for n in os.environ.get("PROBE_NS", "0,100,1000,5000,10000").split(","))
RUNS = 3


async def main(engine: str, name: str, total: int) -> None:
    url = world.pg_url(name) if engine == "postgres" else world.sqlite_url(name)
    fs, storage = world.open_fs(url, embedder=HashEmbeddingProvider())
    counter = world.Counter()
    counter.attach(storage)
    order = world.shared_order(total)
    print(f"# The vector leg of search, {engine}, {name}\n")
    print("| caller | N | ms (median) | statements | distance statements | binds | SQL bytes | rows | slowest statement ms |")
    print("|---|---|---|---|---|---|---|---|---|")
    try:
        await fs.stat(path="/home", authority=world.SYSTEM)
        for n in NS:
            async with storage.engine.connect() as conn:
                have = (await conn.execute(text(
                    "SELECT count(*) FROM vfs_grants WHERE principal_id = 'ben' AND path_prefix != '/home/ben'"))).scalar_one()
            for path in order[have:n]:
                assert (await fs.grant(path, "ben", "read", authority=world.SYSTEM)).success
            for who, label in ((world.BEN, "ben"), (world.SYSTEM, "system")):
                if label == "system" and n != NS[0]:
                    continue
                await fs.search("needle", authority=who)
                samples = []
                for _ in range(RUNS):
                    counter.reset()
                    counter.armed = True
                    started = time.perf_counter()
                    answer = await fs.search("needle", authority=who)
                    samples.append(time.perf_counter() - started)
                    counter.armed = False
                work = counter.work()
                distance = [s for s in work if "distance" in s[0].lower() or "vec_distance" in s[0].lower() or "<=>" in s[0]]
                summary = counter.summary()
                slowest = counter.heaviest(1)[0][0] if work else 0
                print(f"| {label} | {n} | {statistics.median(samples) * 1000:.1f} | {summary['statements']} | {len(distance)} | "
                      f"{summary['binds']} | {summary['sql_bytes']} | {len(answer)} | {slowest} |", flush=True)
                legs = getattr(answer, "legs", None)
                if legs:
                    print(f"  legs: {legs}")
                if answer.errors:
                    print(f"  errors: {[str(e)[:120] for e in answer.errors[:2]]}")
    finally:
        await fs.close()


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg), DEADLINE_SECONDS))
