"""Explain the lexical visibility aggregate with and without the sixteen-file scope.

Run after prepare.py in isolation. A concurrent writer would invalidate a
comparison of two plans or aggregate counts.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Any

from fixture import BATCH_CALLER, SCOPE, checked, mount, postgres
from sqlalchemy import event

if TYPE_CHECKING:
    from collections.abc import Iterator


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", required=True, type=Path)
    parser.add_argument("--refresh", action="store_true", help="Settle dirty rows after the stress pilot")
    args = parser.parse_args()
    store = mount("explain")
    try:
        checked(await store.first_touch())
        if args.refresh:
            checked(await store.refresh())
        engine = store._host.engine.sync_engine
        results = []
        aggregate = []

        def before(_conn: Any, _cursor: Any, _sql: Any, _binds: Any, ctx: Any, _many: Any) -> None:
            ctx.started = monotonic()

        def after(_conn: Any, _cursor: Any, sql: str, binds: Any, ctx: Any, _many: Any) -> None:
            if "sum(vfs_lex_docs.dl)" in sql:
                aggregate.append((sql, binds, round(monotonic() - ctx.started, 6)))

        event.listen(engine, "before_cursor_execute", before)
        event.listen(engine, "after_cursor_execute", after)
        for globs in (SCOPE, ()):
            aggregate.clear()
            answer = checked(await store.search(query="lantern", globs=globs, authority=BATCH_CALLER))
            if len(aggregate) != 1:
                raise ValueError(len(aggregate))
            sql, binds, seconds = aggregate[0]
            async with store._host.engine.connect() as conn:
                prefix = "EXPLAIN (ANALYZE, FORMAT JSON, TIMING OFF)" if postgres() else "EXPLAIN QUERY PLAN"
                planned = await conn.exec_driver_sql(prefix + " " + sql, binds)
                if postgres():
                    tree = planned.scalar_one()
                    if isinstance(tree, str):
                        tree = json.loads(tree)
                    plan = list(_walk(tree[0]["Plan"]))
                else:
                    plan = [row[3] for row in planned]
                count, total = (await conn.exec_driver_sql(sql, binds)).one()
            results.append(
                {
                    "scope": globs,
                    "rows": len(answer.rows),
                    "records": [e.kind.value for e in answer.errors],
                    "visible_docs": int(count),
                    "sum_dl": int(total),
                    "aggregate_s": seconds,
                    "plan": plan,
                }
            )
        args.save.write_text(json.dumps(results, indent=2) + "\n")
    finally:
        await store.close()


def _walk(node: Any) -> Iterator[dict]:
    keys = (
        "Node Type",
        "Relation Name",
        "Index Name",
        "CTE Name",
        "Actual Rows",
        "Actual Loops",
        "Rows Removed by Filter",
    )
    yield {key: node[key] for key in keys if key in node}
    for child in node.get("Plans", []):
        yield from _walk(child)


if __name__ == "__main__":

    async def _bounded() -> None:
        async with asyncio.timeout(240):
            await main()

    asyncio.run(_bounded())
