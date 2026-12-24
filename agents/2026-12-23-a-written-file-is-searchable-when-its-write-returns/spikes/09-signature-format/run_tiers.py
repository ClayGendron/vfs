"""The formats end to end on an engine: nominate, fetch the bodies that pass, match them; and what one write logs.

    uv run --no-sync python run_tiers.py sqlite|postgres

Four patterns of each class. Every read's hits are asserted equal to the matcher's truth over every body. The test runs
in SQL on Postgres and in the compiled kernel over fetched bits on SQLite. The last part plants missing, stale and
foreign rows, and checks that a pattern with no trigram has no plan to test.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections import defaultdict
from typing import Any

from data import RESULTS, WEIGHTS
from kit import FACTS, Tier, engines, make_fresh, median, narrowed, postgres_test, verifier_of, verify
from signature import FORMS, Plan, tag, wanted

from vfs.models.code_grams import gram_query
from vfs.pattern_matching import compile_verifier

SIZES = (100, 1_000, 2_500, 10_000, 25_000)
EACH, WRITES = 4, 200
COLUMNS = ("entry", "stamp", "tag", "bits", "words")


async def nominated(db: Any, table: str, tests: list[list[int]], mark: int) -> list[tuple]:
    if db.name == "postgres":
        return await db.fetch(narrowed(table, postgres_test(tests), mark))
    plan = Plan(tests)
    rows = db.db.execute(
        f"SELECT e.id, s.bits FROM entries e LEFT JOIN {table} s ON s.entry = e.id AND s.stamp = e.version AND s.tag = {mark} WHERE NOT e.encoded"
    ).fetchall()
    held = [r for r in rows if r[1] is not None]
    ids = [i for i, bits in rows if bits is None] + [r[0] for r, ok in zip(held, plan.scan([r[1] for r in held]), strict=True) if ok]
    return await db.fetch_in(f"SELECT {FACTS} FROM entries e WHERE e.id", ids) if ids else []


async def write_cost(db: Any, table: str, rows: list[tuple]) -> dict[str, float]:
    marks = ",".join("?" * 5) if db.name == "sqlite" else "$1,$2,$3,$4,$5"
    sql = f"INSERT INTO {table} VALUES ({marks}) ON CONFLICT (entry) DO UPDATE SET " + ",".join(f"{c}=excluded.{c}" for c in COLUMNS[1:])
    took = []
    await db.settle()
    before, images = await db.log_mark()
    for row in rows:
        start = time.perf_counter()
        await db.begin()
        if db.name == "sqlite":
            db.db.execute(sql, row)
        else:
            await db.db.execute(sql, *row)
        await db.commit()
        took.append((time.perf_counter() - start) * 1e3)
    after, images_after = await db.log_mark()
    return {"WAL": round((after - before - (images_after - images)) / len(rows)), "ms": round(statistics.median(took), 3)}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    tier, mark, compared = Tier(), tag(), 0
    chosen: dict[str, list] = defaultdict(list)
    for p in tier.patterns:
        if len(chosen[p["class"]]) < EACH:
            chosen[p["class"]].append(p | {"verifier": verifier_of(p)})
    db = engines.Lite("tiers") if engine == "sqlite" else await engines.Pg.open()
    out: dict[str, Any] = {"tiers": {}, "writes": {}}
    names = {form: f"fresh_{i}" for i, form in enumerate(FORMS)}
    try:
        await tier.make(db)
        for name in names.values():
            await make_fresh(db, name)
        held = 0
        for size in SIZES:
            await tier.grow(db, held, size)
            for form, name in names.items():
                bits = tier.bits(held, size, FORMS[form])
                await db.insert(name, COLUMNS, [(i, 1, mark, b, tier.words[i]) for i, b in zip(range(held, size), bits, strict=True)])
            held = size
            await db.run("ANALYZE")
            ways = {"scan every body": None} | names
            # Every way takes its turn in every round, so a busy neighbour slows them alike.
            kept: dict = {form: {cls: [] for cls in chosen} for form in ways}
            for cls, mine in chosen.items():
                for at, p in enumerate(mine):
                    runs: dict = {form: [] for form in ways}
                    for _ in range(5 if size < 10_000 else 3):
                        for form, table in ways.items():
                            if table is None and (at or (size >= 10_000 and runs[form])):
                                continue
                            tests = wanted(p["groups"], FORMS[form].k) if table else []
                            db.stats.clear()
                            start = time.perf_counter()
                            if table:
                                facts = await nominated(db, table, tests, mark)
                            else:
                                facts = await db.fetch(f"SELECT {FACTS} FROM entries e WHERE NOT e.encoded ORDER BY e.path LIMIT 25001")
                            mid = time.perf_counter()
                            hits = await verify(db, p["verifier"], facts)
                            runs[form].append(((time.perf_counter() - start) * 1e3, (mid - start) * 1e3, len(facts), db.stats["bytes"]))
                            assert hits == tier.truth(p, size), (form, size, p["pattern"], hits)
                            compared += 1
                    for form, some in runs.items():
                        if some:
                            whole, first = [r[0] for r in some], [r[1] for r in some]
                            kept[form][cls].append((median(whole), min(whole), median(first), min(first), *some[0][2:]))
            fields = ("ms", "best_ms", "nominate_ms", "best_nominate_ms", "candidates", "wire_bytes")
            here = out["tiers"][size] = {}
            for form, by in kept.items():
                classes = {c: {f: round(statistics.mean(r[i] for r in rows), 3) for i, f in enumerate(fields)} for c, rows in by.items()}
                here[form] = {"mix": {f: round(sum(WEIGHTS[c] * v[f] for c, v in classes.items()), 2) for f in fields}, "classes": classes}
            print(engine, size, *(f"\n   {f:26}{[*v['mix'].values()]}" for f, v in here.items()), flush=True)
        for form, name in names.items():
            middle = [i for i in range(25_000) if 3_500 <= tier.sizes[i] <= 5_000][:WRITES]
            for kind, some in (("median file", middle), ("any file", list(range(WRITES)))):
                rows = [(1_000_000 + i, 2, mark, b, tier.words[i]) for i in some for b in tier.bits(i, i + 1, FORMS[form])]
                out["writes"].setdefault(form, {})[kind] = await write_cost(db, name, rows)
                await db.run(f"DELETE FROM {name} WHERE entry >= 1000000")
            print(form, out["writes"][form], flush=True)

        # A row is missing, stale or made by another format: the body is read and the answer is the same.
        name = names["6 bits, k3"]
        await db.run(f"DELETE FROM {name} WHERE entry % 50 = 0")
        await db.run(f"UPDATE {name} SET stamp = 0, bits = {'zeroblob(64)' if engine == 'sqlite' else 'decode(repeat(chr(48), 128), chr(104)||chr(101)||chr(120))'} WHERE entry % 50 = 1")  # fmt: skip
        await db.run(f"UPDATE {name} SET tag = 7, bits = {'zeroblob(3)' if engine == 'sqlite' else 'decode(chr(48)||chr(48), chr(104)||chr(101)||chr(120))'} WHERE entry % 50 = 2")  # fmt: skip
        planted = 0
        for mine in chosen.values():
            for p in mine:
                facts = await nominated(db, name, wanted(p["groups"], 3), mark)
                assert await verify(db, p["verifier"], facts) == tier.truth(p, held)
                assert {i for i in range(held) if i % 50 < 3} <= {r[0] for r in facts}
                planted += 1
        gramless = compile_verifier(r"[0-9]+\.[0-9]+", fixed_strings=False, word_regexp=False, case_mode="sensitive")
        assert gram_query(gramless.gram_plan()).is_any()
        out["checks"] = {"reads whose hits equal the truth": compared, "reads over planted rows": planted, "a pattern with no trigram": "names no trigram, so no plan reaches the signature"}  # fmt: skip
        print(out["checks"])
        RESULTS.joinpath(f"tiers-{engine}.json").write_text(json.dumps(out, indent=1) + "\n")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
