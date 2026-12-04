"""Probe: how often the hybrid pin differs on Postgres, and under which vector-leg setting.

Each run loads the golden corpus into a fresh schema, so the HNSW graph is
built anew, then answers every golden query through the ``search`` verb,
first before and then after ``ANALYZE``, on one handle per mode: the
planner as built, an exact scan (index scans off), and the HNSW index
forced under each ``hnsw.iterative_scan`` value. It prints one JSON line
per run naming the queries that differ from ``top10_hybrid.json`` under
each, and the vector statement's access path as built. Run from the
repository root with the server's URL in ``VFS_TEST_POSTGRES_URL``::

    PYTHONPATH=. uv run python agents/<this directory>/probe.py 50
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import event
from tests.ranking.corpora import vfs_native
from tests.ranking.driver import Loaded, load_corpus
from tests.ranking.pins import TOP10_HYBRID, ordered_top10_via_search
from tests.support.server_schemas import server_storage, sibling

import vfs.storage.backends.database.backend as backend_module
from vfs.embedding import HashEmbeddingProvider

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

URL_VAR: Final = "VFS_TEST_POSTGRES_URL"
RELAXED: Final = "SET LOCAL hnsw.iterative_scan = relaxed_order"

# mode -> (server settings on every connection, the vector leg's prelude)
MODES: Final[dict[str, tuple[dict[str, str], str]]] = {
    "as_built": ({}, RELAXED),
    "exact": ({"enable_indexscan": "off"}, RELAXED),
    "hnsw_relaxed": ({"enable_seqscan": "off"}, RELAXED),
    "hnsw_strict": ({"enable_seqscan": "off"}, "SET LOCAL hnsw.iterative_scan = strict_order"),
    "hnsw_no_iteration": ({"enable_seqscan": "off"}, "SET LOCAL hnsw.iterative_scan = off"),
}


def differing(actual: dict[str, list[str]], expected: dict[str, list[str]]) -> list[str]:
    return sorted(qid for qid in expected if actual.get(qid) != expected[qid])


async def answer(handle: DatabaseStorage, loaded: Loaded, prelude: str) -> dict[str, list[str]]:
    backend_module.PGVECTOR_ITERATIVE_SCAN = prelude
    try:
        return await ordered_top10_via_search(loaded._replace(storage=handle))
    finally:
        backend_module.PGVECTOR_ITERATIVE_SCAN = RELAXED


async def vector_path(handle: DatabaseStorage, loaded: Loaded) -> str:
    """The scan nodes of the vector statement's plan as the handle's planner builds it."""
    captured: list[tuple[str, Any]] = []

    def capture(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
        if "<=>" in statement and not captured:
            captured.append((statement, parameters))

    sync = handle._host.engine.sync_engine
    event.listen(sync, "before_cursor_execute", capture)
    await handle.search(query=next(iter(loaded.corpus.queries.values())), limit=10)
    event.remove(sync, "before_cursor_execute", capture)
    statement, parameters = captured[0]
    async with handle._host.engine.begin() as conn:
        await conn.exec_driver_sql(RELAXED)
        rows = (await conn.exec_driver_sql("EXPLAIN " + statement, parameters)).all()
    return "; ".join(row[0].strip().removeprefix("->  ").split("  (")[0] for row in rows if "Scan" in row[0])


async def one_run(expected: dict[str, list[str]]) -> dict[str, Any]:
    async with server_storage(URL_VAR, embedder=HashEmbeddingProvider()) as storage:
        loaded = await load_corpus(storage, vfs_native())
        handles = {
            mode: sibling(
                URL_VAR,
                storage,
                embedder=HashEmbeddingProvider(),
                engine_arguments={"connect_args": {"server_settings": settings}},
            )
            for mode, (settings, _) in MODES.items()
        }
        report: dict[str, Any] = {}
        try:
            for phase in ("unanalyzed", "analyzed"):
                if phase == "analyzed":
                    async with storage._host.engine.begin() as conn:
                        await conn.exec_driver_sql("ANALYZE")
                report[f"{phase}:path"] = await vector_path(handles["as_built"], loaded)
                for mode, (_, prelude) in MODES.items():
                    report[f"{phase}:{mode}"] = differing(await answer(handles[mode], loaded, prelude), expected)
        finally:
            for handle in handles.values():
                await handle.close()
        return report


async def main(runs: int) -> None:
    expected = json.loads(TOP10_HYBRID.read_text(encoding="utf-8"))
    for run in range(runs):
        sys.stdout.write(json.dumps({"run": run, **await one_run(expected)}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1))
