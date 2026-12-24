"""What compiling, holding and changing the rights of a caller with N single-file grants costs, in Python alone.

Run from the repository root (no database; about two minutes):

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/measure_what_the_compile_and_the_cache_cost.py

The grant rows are the ones the measured world gives ben: ``read_write`` on ``/home/ben`` and ``read``
on the first N files of the fixed shuffle of a 1,000,000-file corpus. Measured, per N: the shipped
``Resolution.compile``, its pieces (``Rights.ranges``) and the cache's ``weight``, each timed and
counted; the bytes ``tracemalloc`` sees allocated by one compile; one ``Rights.admits``; and three
prototypes beside the shipped code, none of which touches ``src/``:

- *incremental add*: one more grant folded into the compiled spans (``union`` with its ``cover``) and
  the pieces recomputed, instead of a recompile from every row;
- *exact files*: a grant on a file compiled as the exact path only, without the empty subtree range;
- *owner arm without the complement*: the single subject's owner floor carried as ``owner_id`` alone,
  so its pieces are not the complement of the spans.

Then the cache: how many such callers the shipped budget holds, and the hit rate of 1,000 callers
replayed through the shipped ``RightsCache`` with a skewed arrival (the top 1% of identities issue
about 15% of calls). And coalescing: how many of the N shared files are adjacent, in path order, to
another shared file with no unshared file between, which bounds what merging sibling points could save.
"""

from __future__ import annotations

import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.storage.backends.database.rights import (
    RIGHTS_CACHE,
    RIGHTS_CACHE_BYTES,
    Resolution,
    RightsCache,
    RightsKey,
    weight,
)
from vfs.storage.grants import FULL, GrantRow, Rights, cover, normalise, pieces, subtract, union

TOTAL = 1_000_000
NS = (10, 100, 1_000, 5_000, 10_000, 50_000)
CALLERS = 1_000
CALLS = 200_000


def rows_for(order: list[str], n: int) -> list[GrantRow]:
    return [GrantRow("ben", "/home/ben", "read_write"), *(GrantRow("ben", p, "read") for p in order[:n])]


def timed(fn, repeats: int = 5) -> tuple[float, object]:
    samples, value = [], None
    for _ in range(repeats):
        started = time.perf_counter()
        value = fn()
        samples.append(time.perf_counter() - started)
    return statistics.median(samples) * 1000, value


def compile_whole(rows: list[GrantRow]) -> Resolution:
    resolution = Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=())
    for rights in resolution.compiled():
        rights.ranges()
    return resolution


def main() -> None:
    order = world.shared_order(TOTAL)
    every = sorted(world.corpus_paths(TOTAL))
    position = {p: i for i, p in enumerate(every)}
    weights: dict[int, int] = {}
    print("## The shipped compile, per N\n")
    print("| N | compile ms | pieces ms | weight ms | weight bytes | tracemalloc bytes | span points | span opens | owner points | owner opens | admits µs |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for n in NS:
        rows = rows_for(order, n)
        compile_ms, _ = timed(lambda: Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=()))
        resolution = Resolution.compile({"ben": frozenset()}, rows, owner_floor=True, pending=())
        read = resolution.at("read")
        pieces_ms, _ = timed(lambda: Rights(read.level, read.spans, read.owner_arms, read.roots, read.holes).ranges())
        whole = compile_whole(rows)
        weight_ms, held = timed(lambda: weight(whole), repeats=3)
        weights[n] = held
        tracemalloc.start()
        kept = compile_whole(rows)
        size, _ = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        ranges = kept.at("read").ranges()
        owner_points = sum(len(p.points) for _, p in ranges.owners)
        owner_opens = sum(len(p.opens) for _, p in ranges.owners)
        probe = order[n // 2] if n else "/home/u001/p1/s1/f1.md"
        samples = []
        for _ in range(2_000):
            started = time.perf_counter()
            kept.at("read").admits(probe, None, 0)
            samples.append(time.perf_counter() - started)
        admit_us = statistics.median(samples) * 1e6
        print(f"| {n} | {compile_ms:.2f} | {pieces_ms:.2f} | {weight_ms:.2f} | {held} | {size} | "
              f"{len(ranges.arms.points)} | {len(ranges.arms.opens)} | {owner_points} | {owner_opens} | {admit_us:.2f} |")

    print("\n## Prototypes beside the shipped compile, per N (ms, median of 5)\n")
    print("| N | full recompile + pieces | incremental add + pieces | exact-file pieces count | exact-file compile + pieces | owner arm pieces, shipped | owner arm pieces, without complement |")
    print("|---|---|---|---|---|---|---|")
    for n in NS:
        rows = rows_for(order, n)
        full_ms, resolution = timed(lambda: compile_whole(rows))
        read = resolution.at("read")
        extra = order[n]

        def incremental() -> Rights:
            spans = union(read.spans, cover(extra))
            twin = Rights(read.level, spans, read.owner_arms, read.roots, read.holes)
            twin.ranges()
            return twin

        inc_ms, twin = timed(incremental)
        check = Resolution.compile({"ben": frozenset()}, [*rows, GrantRow("ben", extra, "read")], owner_floor=True, pending=())
        assert twin.spans == check.at("read").spans, "the incremental spans differ from a recompile"

        def exact_files() -> tuple[int, int]:
            spans = normalise([*cover("/home/ben"), *((p, p + "\x00") for p in order[:n])])
            found = pieces(spans)
            owned = pieces(subtract(FULL, spans))
            return len(found.points) + len(found.opens), len(owned.points) + len(owned.opens)

        exact_ms, (exact_count, _) = timed(exact_files)
        shipped_owner = sum(len(p.points) + len(p.opens) for _, p in read.ranges().owners)
        print(f"| {n} | {full_ms:.2f} | {inc_ms:.2f} | {exact_count} (shipped {len(read.ranges().arms.points) + len(read.ranges().arms.opens)}) "
              f"| {exact_ms:.2f} | {shipped_owner} | 0 (one owner_id term) |")

    print("\n## The cache: how many callers the shipped budget holds\n")
    print(f"- entry ceiling {RIGHTS_CACHE}, byte budget {RIGHTS_CACHE_BYTES} bytes")
    for n, held in weights.items():
        fits = max(1, min(RIGHTS_CACHE, RIGHTS_CACHE_BYTES // held))
        print(f"- N={n}: one caller weighs {held} bytes; the budget holds {fits} such callers; "
              f"1,000 such callers would weigh {held * CALLERS / 2**20:.0f} MiB")

    print(f"\n## Hit rate of {CALLERS} callers through the shipped RightsCache, {CALLS} calls, top 1% issue ~15%\n")
    rng = random.Random(7)
    heavy = list(range(CALLERS // 100))
    for n, held in weights.items():
        cache = RightsCache()
        stand_in = compile_whole(rows_for(order, 0))
        hits = 0
        for _ in range(CALLS):
            caller = rng.choice(heavy) if rng.random() < 0.15 else rng.randrange(CALLERS)
            key = RightsKey((f"user{caller}",), 0, ())
            if cache.get(key) is not None:
                hits += 1
                continue
            cache.put(key, [f"user{caller}"], stand_in)
            entry = cache._cached[key.subjects]
            cache._held += held - entry.weight
            cache._cached[key.subjects] = entry._replace(weight=held)
            while len(cache._cached) > 1 and cache._held > cache._budget:
                cache._drop(next(iter(cache._cached)))
        print(f"- every caller at N={n} ({held} bytes): hit rate {hits / CALLS:.1%}, entries held at the end {len(cache._cached)}")

    print("\n## Coalescing: shared files with a shared neighbour in path order and no unshared file between\n")
    for n in NS:
        chosen = sorted(position[p] for p in order[:n])
        adjacent = sum(1 for a, b in zip(chosen, chosen[1:], strict=False) if b == a + 1)
        dirs = {p.rsplit("/", 1)[0] for p in order[:n]}
        print(f"- N={n}: {adjacent} adjacent pairs ({adjacent / max(n, 1):.1%} of the points could merge); "
              f"the shares sit in {len(dirs)} distinct directories")


if __name__ == "__main__":
    main()
