"""The recommended shape end to end: the scan side's one statement, narrowed by the scaled signature.

    uv run python run_joined.py sqlite|postgres

Pending entries are left-joined to their signature row. A row passes when its signature passes, when it has
none, or when the signature is of another version, so no match rests on the write having stored one. One
pending file in fifty has no signature here and one in fifty a stale one. Hits must equal today's scan side.
"""

from __future__ import annotations

import argparse
import asyncio
import time
from typing import Any

from common import PATTERNS, base_counts, make_common, median_run, ms, plan_of, save, scan_side, verifier_of, verify
from engines import Lite, Pg
from run_shapes import Feed, grow_common
from shapes import SIGNATURE_GRAMS, Signature, gram_hash, rarest

SIZES = (100, 500, 1000, 2500, 10_000, 25_000)


def hashes_of(groups: list[list[int]], df: dict[int, int]) -> list[list[int]]:
    return [[gram_hash(g) for g in group] for group in rarest(groups, df, SIGNATURE_GRAMS)]


def passes_sql(db: Any, hashes: list[list[int]]) -> str:
    """The signature test as SQL: `get_bit` on Postgres, a registered function on SQLite."""
    if db.name == "postgres":
        groups = [" AND ".join(f"get_bit(s.bits, ({h}::bigint >> (32 - s.lg))::int) = 1" for h in g) for g in hashes]
        return "(" + " OR ".join(f"({g})" for g in groups) + ")"
    tests: dict[int, list[list[tuple[int, int]]]] = {}

    def passes(lg: int, bits: bytes) -> bool:
        test = tests.get(lg)
        if test is None:
            at = [[h >> (32 - lg) for h in g] for g in hashes]
            test = tests[lg] = [[(a >> 3, 1 << (a & 7)) for a in g] for g in at]
        return any(all(bits[byte] & mask for byte, mask in g) for g in test)

    db.db.create_function("signature_passes", 2, passes, deterministic=True)
    return "signature_passes(s.lg, s.bits)"


async def joined(db: Any, verifier: Any, test: str) -> dict[str, Any]:
    db.stats.clear()
    start = time.perf_counter()
    facts = await db.fetch(
        "SELECT e.id, e.path, e.name, e.ext, e.size_bytes, e.version FROM entries e"
        " LEFT JOIN signature s ON s.entry = e.id AND s.version = e.version"
        f" WHERE NOT e.encoded AND (s.entry IS NULL OR {test}) ORDER BY e.path LIMIT 25001"
    )
    nominated = time.perf_counter() - start
    hits, _ = await verify(db, verifier, facts)
    took = time.perf_counter() - start
    return {"candidates": len(facts), "hits": hits, "ms": ms(took), "nominate_ms": ms(nominated), **db.stats}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    feed = Feed()
    df = base_counts(feed.grams)
    db = Lite("joined") if engine == "sqlite" else await Pg.open()
    out: dict[str, Any] = {}
    try:
        await make_common(db)
        shape, held, state = Signature(None), 0, {"common": 0}
        (ddl,) = shape.ddl(engine)
        await db.run(ddl.replace("lg SMALLINT", "version INTEGER NOT NULL, lg SMALLINT"))
        for size in SIZES:
            await grow_common(db, feed, state, size)
            _, rows = shape.encode(feed.write(held + 1, size - held)[0], 0)["signature"]
            await db.begin()
            await db.insert(
                "signature", ("entry", "version", "lg", "bits"), [(e, int(e % 50 != 1), lg, b) for e, lg, b in rows if e % 50]
            )
            await db.commit()
            held = size
            if engine == "postgres":
                await db.run("ANALYZE")
            at = out[str(size)] = {}
            for name in PATTERNS:
                verifier = verifier_of(name)
                groups = plan_of(verifier)
                scan = median_run([await scan_side(db, verifier) for _ in range(5)])
                if groups is None:
                    at[name] = {"scan": scan}
                    continue
                test = passes_sql(db, hashes_of(groups, df))
                narrowed = median_run([await joined(db, verifier, test) for _ in range(5)])
                assert narrowed["hits"] == scan["hits"], (size, name, narrowed, scan)
                at[name] = {"scan": scan, "signature": narrowed}
            print(engine, size, {n: (v["scan"]["ms"], v.get("signature", {}).get("ms")) for n, v in at.items()}, flush=True)
        save(f"joined-{engine}", out)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
