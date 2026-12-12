"""Measure the selector used by the repair pass when no work remains."""

from __future__ import annotations

import json
from collections import Counter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator

    from vfs.embedding import EmbeddingProvider
    from vfs.storage.backends.database import DatabaseStorage

from vfs.storage.backends.database.embed import EMBED_PAGE_ROWS, refusal_key, unembedded_page


async def probe(db: DatabaseStorage, meter: EmbeddingProvider) -> dict[str, Any]:
    await db._host.settle_statistics()
    tbl = db._host.tables.chunks
    stmt = unembedded_page(db._host.tables, 0, EMBED_PAGE_ROWS, refusal_key(meter), db._host.profile)
    engine = db._host.engine
    sql = str(stmt.compile(dialect=engine.dialect, compile_kwargs={"literal_binds": True}))
    async with engine.execution_options(vfs_writer=True).begin() as tx:
        await tx.exec_driver_sql(f"ANALYZE {tbl.fullname}")
    async with engine.connect() as con:
        if engine.dialect.name == "postgresql":
            plan = (await con.exec_driver_sql(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")).scalar_one()
            if isinstance(plan, str):
                plan = json.loads(plan)
            root = plan[0]["Plan"]
            assert root["Actual Rows"] == 0
            return {
                "blocks": root["Shared Hit Blocks"] + root["Shared Read Blocks"],
                "chunk_scans": list(_scans(root)),
            }
        link = (await con.get_raw_connection()).driver_connection
        assert link is not None
        explain = (await con.exec_driver_sql(f"EXPLAIN QUERY PLAN {sql}")).all()
        steps = Counter()

        def tick() -> int:
            steps["vm"] += 1
            return 0

        await link.set_progress_handler(tick, 1)
        try:
            assert not (await con.exec_driver_sql(sql)).all()
        finally:
            await link.set_progress_handler(None, 0)
        return {"vm_steps": steps["vm"], "scan": [r[-1] for r in explain if "vfs_chunks" in r[-1]]}


def _scans(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    if node.get("Relation Name") == "vfs_chunks":
        yield {
            "scan": node["Node Type"],
            "index": node.get("Index Name"),
            "loops": node["Actual Loops"],
            "rows": node["Actual Rows"],
            "filtered": node.get("Rows Removed by Filter", 0),
        }
    for child in node.get("Plans", []):
        yield from _scans(child)
