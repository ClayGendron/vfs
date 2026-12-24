"""Where the signature test runs: in SQL, in a compiled kernel over fetched bits, or split. Nomination alone, no bodies.

    uv run --no-sync python run_where.py sqlite|postgres
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

from data import RESULTS
from kit import FACTS, FORM, Tier, engines, make_fresh, narrowed, postgres_test, timed
from signature import Plan, sqlite_test, tag, wanted

from vfs.models.code_grams import gram_query
from vfs.pattern_matching import compile_verifier
from vfs.storage.backends.database.grep import _plan_groups

SIZES = (100, 1_000, 2_500, 10_000, 25_000)


def cases(tier: Tier) -> dict[str, list[list[int]]]:
    """Plans from one trigram to the widest a pattern may fork into."""
    by = {}
    for p in tier.patterns:
        by.setdefault((p["class"], len(p["groups"])), p["groups"])
    ids = [p["pattern"] for p in tier.patterns if p["class"] in ("identifier", "absent")]
    wide = compile_verifier("|".join(ids[:64]), fixed_strings=False, word_regexp=False, case_mode="sensitive")
    twelve = compile_verifier(r"(begin|commit|abort)_[a-d]\w+\(", fixed_strings=False, word_regexp=False, case_mode="sensitive")
    plan = lambda v: [list(g) for g in _plan_groups(gram_query(v.gram_plan()))]  # noqa: E731
    return {
        "1 trigram": by["short3", 1], "identifier": by["identifier", 1], "phrase": by["phrase", 1], "5 arms": by["regex", 5],
        "12 arms": plan(twelve), "64 arms": plan(wide),
    }  # fmt: skip


def constant_text(tests: list[list[int]]) -> tuple[str, tuple]:
    """The test with the plan bound as two arrays, so the statement's text never changes."""
    sql = (
        "EXISTS (SELECT FROM unnest($1::bigint[], $2::int[]) AS t(h, g) GROUP BY g"
        " HAVING bool_and(get_bit(s.bits, ((h * octet_length(s.bits)) >> 29)::int) = 1))"
    )
    return sql, ([h for g in tests for h in g], [i for i, g in enumerate(tests) for _ in g])


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("sqlite", "postgres"))
    engine = parser.parse_args().engine
    tier, mark = Tier(), tag()
    db = engines.Lite("where") if engine == "sqlite" else await engines.Pg.open()
    out: dict[str, Any] = {}
    try:
        await tier.make(db)
        await make_fresh(db, "fresh")
        held = 0
        for size in SIZES:
            await tier.grow(db, held, size)
            await db.insert("fresh", ("entry", "stamp", "tag", "bits", "words"), [(i, 1, mark, b, tier.words[i]) for i, b in zip(range(held, size), tier.bits(held, size), strict=True)])  # fmt: skip
            held = size
            await db.run("ANALYZE")
            for name, groups in cases(tier).items():
                here = out.setdefault(name, {"arms": len(groups), "trigrams": [len(g) for g in groups][:12]}).setdefault(size, {})
                ways: dict[str, Any] = {}
                full = wanted(groups, FORM.k)
                ways["sql, 16 a group"] = full
                if len(groups) > 5:
                    ways["sql, 1024 terms"] = wanted(groups, FORM.k, terms=1_024)
                    ways["sql, 384 terms"] = wanted(groups, FORM.k, terms=384)
                ways["sql, first hash 16 a group"] = [[h for h in g[: len(g) // FORM.k]] for g in full]
                exact = None
                for way, tests in ways.items():
                    make = postgres_test if engine == "postgres" else sqlite_test
                    sql = narrowed("fresh", make(tests), mark)
                    ms, rows = await timed(5, lambda sql=sql: db.fetch(sql))
                    here[way] = {"ms": ms, "pass": len(rows), "terms": sum(map(len, tests)), "text": len(sql)}
                    exact = {r[0] for r in rows} if exact is None else exact
                plan = Plan(full)
                if engine == "postgres":
                    test, args = constant_text(full)
                    ms, rows = await timed(3, lambda: db.fetch(narrowed("fresh", test, mark), args))
                    here["sql, arrays bound"] = {"ms": ms, "pass": len(rows)}
                    assert {r[0] for r in rows} == exact
                else:
                

                    def slow(bits: bytes) -> bool:
                        n = len(bits)
                        return any(all(bits[(at := (h * n) >> 29) >> 3] >> (at & 7) & 1 for h in g) for g in full)

                    for label, function in (("function, Python", slow), ("function, compiled", plan.admits)):
                        db.db.create_function("signature_admits", 1, function, deterministic=True)
                        ms, rows = await timed(5, lambda: db.fetch(narrowed("fresh", "signature_admits(s.bits)", mark)))
                        here[label] = {"ms": ms, "pass": len(rows)}
                        assert {r[0] for r in rows} == exact
                every = f"SELECT {FACTS}, s.bits FROM entries e LEFT JOIN fresh s ON s.entry = e.id AND s.stamp = e.version AND s.tag = {mark} WHERE NOT e.encoded"

                async def fetched() -> list[tuple]:
                    rows = [tuple(r) for r in await db.db.fetch(every)] if engine == "postgres" else db.db.execute(every).fetchall()
                    passed = plan.scan([r[-1] for r in rows])
                    return sorted((r[:-1] for r, ok in zip(rows, passed, strict=True) if ok), key=lambda r: r[1])

                ms, rows = await timed(5, fetched)
                here["fetched, compiled"] = {"ms": ms, "pass": len(rows)}
                assert {r[0] for r in rows} == exact
                print(engine, size, name, {k: (v["ms"], v["pass"]) for k, v in here.items()}, flush=True)
        RESULTS.joinpath(f"where-{engine}.json").write_text(json.dumps(out, indent=1) + "\n")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
