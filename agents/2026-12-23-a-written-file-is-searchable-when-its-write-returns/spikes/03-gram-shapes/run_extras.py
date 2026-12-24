"""Two side questions: a literal tested by the engine in place of the client, and the tier past the scan budget.

    uv run python run_extras.py sqlite|postgres

First, over 25,000 pending bodies, `instr` or `strpos` run by the engine against today's fetch and match.
Second, the scaled signature alone at 100,000 rows, with no bodies loaded, for its nomination cost.
"""

from __future__ import annotations

import argparse
import asyncio
import time
from typing import Any

from common import PATTERNS, base_counts, make_common, ms, plan_of, save, scan_side, verifier_of
from engines import Lite, Pg
from run_shapes import Feed, grow_common, store
from shapes import Signature


async def pushed(db: Any, name: str) -> dict[str, Any]:
    call, mark = ("instr", "?") if db.name == "sqlite" else ("strpos", "$1")
    sql = f"SELECT e.id FROM entries e JOIN content c ON c.id = e.id WHERE NOT e.encoded AND {call}(c.content, {mark}) > 0"
    runs = []
    for _ in range(3):
        start = time.perf_counter()
        rows = await db.fetch(sql, (PATTERNS[name][0],))
        runs.append(ms(time.perf_counter() - start))
    return {"hits": len(rows), "ms": sorted(runs)[1]}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    feed = Feed()
    df = base_counts(feed.grams)
    db = Lite("extras") if engine == "sqlite" else await Pg.open()
    out: dict[str, Any] = {"pushed": {}, "signature_100k": {}}
    try:
        await make_common(db)
        await grow_common(db, feed, {"common": 0}, 25_000)
        for name in ("rare", "short", "common"):
            client = sorted([(await scan_side(db, verifier_of(name)))["ms"] for _ in range(3)])[1]
            out["pushed"][name] = {**await pushed(db, name), "client_ms": client}
        shape = Signature(None)
        for sql in shape.ddl(engine):
            await db.run(sql)
        for first in range(1, 100_001, 1000):
            await db.begin()
            await store(db, shape.encode(feed.write(first, 1000)[0], first))
            await db.commit()
        out["signature_100k"]["bytes"] = await db.size(shape.tables)
        for name in PATTERNS:
            groups = plan_of(verifier_of(name))
            if groups is None:
                continue
            runs = []
            for _ in range(3):
                start = time.perf_counter()
                found = await shape.nominate(db, groups, df)
                runs.append(ms(time.perf_counter() - start))
            out["signature_100k"][name] = {"candidates": len(found), "nominate_ms": sorted(runs)[1]}
        print(engine, out)
        save(f"extras-{engine}", out)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
