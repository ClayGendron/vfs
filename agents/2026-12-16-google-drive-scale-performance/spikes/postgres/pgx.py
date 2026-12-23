"""Run one statement under EXPLAIN (ANALYZE, BUFFERS) on the spike database and summarise its plan.

A summary is the blocks the root node touched (shared hit plus read), the temporary blocks written, the
rows returned, the server's execution time, and the plan's node types in order, so two plans compare by shape.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import asyncpg

DSN = os.environ.get("RD138_DSN", "postgresql://vfs:vfs@127.0.0.1:15416/rd138_scale")


def _walk(node: dict[str, Any], out: list[str]) -> None:
    label = node["Node Type"]
    if "Index Name" in node:
        label += f"[{node['Index Name']}]"
    elif "Relation Name" in node:
        label += f"[{node['Relation Name']}]"
    if node.get("Subplan Name"):
        label = f"{node['Subplan Name']}:{label}"
    out.append(label)
    for child in node.get("Plans", ()):
        _walk(child, out)


async def explain(conn: asyncpg.Connection, sql: str, *args: Any, settings: dict[str, str] | None = None) -> dict[str, Any]:
    """The summary of *sql* run once under EXPLAIN ANALYZE inside a transaction that carries *settings*."""
    async with conn.transaction():
        for key, value in (settings or {}).items():
            await conn.execute(f"SET LOCAL {key} = {value}")
        raw = await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *args)
    doc = json.loads(raw)[0]
    plan = doc["Plan"]
    nodes: list[str] = []
    _walk(plan, nodes)
    return {
        "blocks": plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0),
        "temp": plan.get("Temp Written Blocks", 0),
        "rows": plan["Actual Rows"],
        "ms": doc["Execution Time"],
        "plan_ms": doc["Planning Time"],
        "nodes": nodes,
        "doc": doc,
    }


def shape(nodes: list[str]) -> str:
    """The node types of a plan as one line."""
    return " > ".join(nodes)


async def connect() -> asyncpg.Connection:
    conn = await asyncpg.connect(DSN)
    await conn.execute("SET jit = off")
    return conn


def run(main: Any) -> None:
    asyncio.run(main())
