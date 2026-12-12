"""Check how the captured SQL behaves when the server reuses prepared plans."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from time import perf_counter
from typing import Any, LiteralString, cast

import psycopg
from psycopg import sql
from recall import SHARES, binds, capture, explain, queries, ranked, report, summarize

CONTROLS: dict[str, LiteralString] = {
    "auto": "SET LOCAL plan_cache_mode=auto",
    "custom": "SET LOCAL plan_cache_mode=force_custom_plan",
    "generic": "SET LOCAL plan_cache_mode=force_generic_plan",
}


def execute(statement: dict[str, Any], share: int, query: list[float]) -> LiteralString:
    values = binds(statement, share, json.dumps(query))
    args = ",".join(sql.Literal(v).as_string() for v in values)
    return cast("LiteralString", f"EXECUTE vfs_rank ({args})")


def trial(root: Path, schema: str, cache: str, share: int) -> None:
    statement = capture("pg")
    vectors = queries(8, root)
    if cache != "auto":
        vectors = vectors[:1]
    commands = [execute(statement, share, q) for q in vectors]
    reference = json.loads((root / f"{schema}-{share}.json").read_text())[: len(commands)]
    with psycopg.connect() as pg:
        pg.execute(sql.SQL("SET search_path TO {},public").format(sql.Identifier(schema)))
        for setting in statement["prelude"]:
            pg.execute(setting)
        pg.execute(CONTROLS[cache])
        pg.execute(cast("LiteralString", "PREPARE vfs_rank AS " + statement["sql"]))
        elapsed = []
        found = []
        for command in commands:
            start = perf_counter()
            rows = pg.execute(command, prepare=False).fetchall()
            elapsed.append(perf_counter() - start)
            found.append(ranked(rows, share))
        counts = pg.execute(
            "SELECT custom_plans,generic_plans FROM pg_prepared_statements WHERE name='vfs_rank'"
        ).fetchone()
        assert counts is not None
        custom, generic = counts
        assert custom + generic == len(commands)
        if cache == "generic":
            assert generic == 1
        if cache == "custom":
            assert custom == 1
        plan = explain(pg, commands[0])
        result = summarize(elapsed, found, reference)
        report(
            {
                "schema": schema,
                "cache": cache,
                "share": share,
                "custom": custom,
                "generic": generic,
                "plan": plan,
                **result,
            }
        )


if __name__ == "__main__":
    for graph in ("vec1m", "vecmem"):
        for setting in CONTROLS:
            for bucket in SHARES:
                trial(Path(sys.argv[1]), graph, setting, bucket)
