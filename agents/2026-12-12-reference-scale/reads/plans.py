"""Replan representative fixture statements, separately from operation counting."""

from __future__ import annotations

import argparse
import asyncio
from typing import Any

from fixture import Population
from matrix import VERBS
from seeks import scoped
from sqlalchemy import event
from stores import TARGET, emit, must, store

from vfs.authority import Authority, Principal
from vfs.paths import Path


def nodes(plan: dict) -> list[dict]:
    out = []
    if "Relation Name" in plan or "Index Name" in plan:
        out.append(
            {
                key: plan[key]
                for key in (
                    "Node Type",
                    "Relation Name",
                    "Index Name",
                    "Actual Rows",
                    "Actual Loops",
                    "Rows Removed by Filter",
                )
                if key in plan
            }
        )
    for child in plan.get("Plans", []):
        out.extend(nodes(child))
    return out


async def run(engine: str) -> None:
    async with store(engine) as storage:
        data = Population(storage)
        await data.seed()
        await data.grow(10_000, 1_000)
        caller = Authority.of(Principal("v100"))
        await must(storage.read(path=Path(TARGET), authority=caller))
        prefix = "EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " if engine == "postgres" else "EXPLAIN QUERY PLAN "
        reported = set()
        label = ""

        def capture(conn: Any, cursor: Any, sql: str, params: Any, *args: Any) -> None:
            if sql.startswith("EXPLAIN") or "vfs_entries" not in sql:
                return
            if "vfs_lex_docs" in sql:
                category = "aggregate" if "sum(" in sql else "lexical join"
            elif "vfs_segments" in sql:
                category = "scope"
            elif "UNION ALL" in sql:
                category = "clipped"
            elif "vfs_entries.kind" in sql and "vfs_entries.owner_id" in sql:
                category = "entry read"
            else:
                return
            if (label, category) in reported:
                return
            reported.add((label, category))
            result = conn.exec_driver_sql(prefix + sql, params).all()
            plan = nodes(result[0][0][0]["Plan"]) if engine == "postgres" else [r[3] for r in result]
            emit({"engine": engine, "op": label, "statement": category, "plan": plan})

        event.listen(storage._host.engine.sync_engine, "after_cursor_execute", capture)
        for label in ("glob", "grep", "search"):
            await must(getattr(storage, label)(**VERBS[label], authority=caller))
        for pin in (False, True) if engine == "sqlite" else (False,):
            label = "pin" if pin else "free"
            with scoped(storage, "glob", pin):
                await must(storage.glob(**VERBS["glob"], authority=caller))
        assert {("grep", "scope"), ("search", "aggregate"), ("free", "clipped")} <= reported


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["sqlite", "postgres"])
    asyncio.run(run(parser.parse_args().engine))
