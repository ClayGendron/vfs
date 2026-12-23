"""PR139: recursive statement vs forced iterative walk at each fallback boundary, same storage, same process.

usage: uv run --no-sync python boundary.py sqlite|pg CASES
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import sys
from collections import Counter
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(__file__))
import fuzz  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage.backends.database import traverse as tm  # noqa: E402
from vfs.storage.backends.memory import InMemoryStorage  # noqa: E402

REAL_CAN = tm._can_use_recursive_cte
REAL_VF = tm._cte_view_filter
MAT = Counter()


def counting_vf(site, view):
    MAT["materialized" if (view is not None and view.materialized is not None) else ("none" if view is None else "plain")] += 1
    return REAL_VF(site, view)


tm._cte_view_filter = counting_vf
PATHS = Counter()


def counting_can(*a, **k):
    ok = REAL_CAN(*a, **k)
    PATHS["cte" if ok else "iter"] += 1
    return ok


async def answer(storage, kw, *, force_iter: bool, row_cap: int | None):
    tm._can_use_recursive_cte = (lambda *a, **k: False) if force_iter else counting_can
    old_cap = tm._CTE_ROW_CAP
    if row_cap is not None:
        tm._CTE_ROW_CAP = row_cap
    try:
        r = await storage.traverse(**kw)
        return fuzz.summarize(r)
    except Exception as exc:  # noqa: BLE001
        return {"exception": f"{type(exc).__name__}: {exc}"[:400]}
    finally:
        tm._CTE_ROW_CAP = old_cap
        tm._can_use_recursive_cte = REAL_CAN


async def main():
    engine, cases = sys.argv[1], int(sys.argv[2])
    diffs = []
    total = 0
    for seed in range(1000, 1000 + cases):
        case = fuzz.gen_case(seed, "dense")
        rng = random.Random(seed)
        schema = None
        if engine == "pg":
            storage, schema = await fuzz.pg_storage()
        else:
            storage = InMemoryStorage()
        try:
            await fuzz.build(storage, case)
            nodes = case["dirs"] + case["files"]
            for q in case["queries"]:
                variants = []
                base = dict(
                    method=q["method"],
                    paths=[Path(s) for s in q["seeds"]],
                    limit=q["limit"],
                    edge_types=tuple(q["types"]),
                    edge_types_not=tuple(q["not"]),
                    minimal=q["minimal"],
                    authority=fuzz.authority(q["caller"]),
                )
                for depth in (1, 2, 5, 6, 7):
                    variants.append(({**base, "depth": depth}, None))
                for cap in (3, 8, 20):
                    variants.append(({**base, "depth": rng.choice([2, 3, 4])}, cap))
                if rng.random() < 0.1:
                    k = rng.choice([8, 9]) if q["method"] == "meet" else rng.choice([64, 65])
                    seeds = [Path(p) for p in rng.sample(nodes, min(k, len(nodes)))]
                    variants.append(({**base, "paths": seeds, "depth": 3}, None))
                for kw, cap in variants:
                    total += 1
                    a = await answer(storage, kw, force_iter=False, row_cap=cap)
                    b = await answer(storage, kw, force_iter=True, row_cap=None)
                    if a != b:
                        diffs.append({"seed": seed, "q": {**q, "depth": kw["depth"], "nseeds": len(kw["paths"])}, "cap": cap, "cte": a, "iter": b})
        finally:
            await storage.close()
            if schema:
                await fuzz.drop_schema(schema)
    print("compared", total, "paths", dict(PATHS), "views", dict(MAT), "diffs", len(diffs))
    for d in diffs[:6]:
        print(json.dumps(d)[:3000])


asyncio.run(main())
