"""Keep one mount and compare every field before and after hiding close neighbours."""

from __future__ import annotations

import asyncio
import json
import random
import re
import sys
import tempfile
from contextlib import AsyncExitStack
from typing import TYPE_CHECKING, Any, Literal, TypedDict

from sqlalchemy import event
from tests.support.partial_callers import BOB, SYSTEM
from tests.support.server_schemas import server_storage

from vfs.embedding.provider import LocalEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Sequence

BATCH = 5_000
NEEDLE = "orbital"


class Cluster(LocalEmbeddingProvider):
    """The query has no lexical hits, hidden documents are its closest neighbours."""

    model_id = "local/cluster@8"
    dimension = 8

    def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.vector(text) for text in texts]

    def vector(self, text: str) -> list[float]:
        if text == NEEDLE:
            return [1.0] + [0.0] * 7
        scale = 0.02 if text.startswith("hidden") else 1.0
        rng = random.Random(text)
        return [1.0] + [scale * rng.uniform(0.1, 1.0) for _ in range(7)]


class Options(TypedDict):
    embedder: Cluster
    posture: Literal["none"]
    search_wall_seconds: int


async def compare(engine: str, visible: int, hidden: int) -> None:
    opts: Options = {"embedder": Cluster(), "posture": "none", "search_wall_seconds": 300}
    async with AsyncExitStack() as stack:
        if engine == "pg":
            storage = await stack.enter_async_context(server_storage("VFS_TEST_POSTGRES_URL", **opts))
        else:
            folder = stack.enter_context(tempfile.TemporaryDirectory())
            storage = SQLiteStorage(path=f"{folder}/pair.db", **opts)
            stack.push_async_callback(storage.close)
        captured = []

        def observe(_conn: Any, _cursor: Any, sql: str, params: Any, _ctx: Any, _many: Any) -> tuple[str, Any]:
            if "<=>" in sql and not sql.startswith("EXPLAIN"):
                if exact:
                    sql, n = re.subn(r"([.\w]+\.embedding <=> \$\d+) AS distance", r"(\1) + 0 AS distance", sql)
                    assert n == 1
                captured.append((sql, params))
            return sql, params

        sync = storage._host.engine.sync_engine
        event.listen(sync, "before_cursor_execute", observe, retval=True)
        modes = ("current", "exact") if engine == "pg" else ("current",)
        answers = {mode: [] for mode in modes}
        plans = {mode: [] for mode in modes}
        exact = False
        for label, count in (("visible", visible), ("hidden", hidden)):
            for start in range(0, count, BATCH):
                items = [
                    Entry(path=Path(f"/{label}/f{n}.txt"), content=f"{label} document {n}\n")
                    for n in range(start, min(count, start + BATCH))
                ]
                written = await storage.write(entries=items, parents=True, authority=SYSTEM)
                assert written.success, written.errors
            if label == "visible":
                grant = await storage.grant(path=Path("/visible"), principal="bob", level="read", authority=SYSTEM)
                assert grant.success
            built = await storage.rebuild()
            assert built.success, built.errors
            async with storage._host.engine.begin() as conn:
                for table in (storage._host.tables.chunks, storage._host.tables.entry):
                    await conn.exec_driver_sql("ANALYZE " + table.fullname)
            for mode in modes:
                exact = mode == "exact"
                captured.clear()
                found = await storage.search(query=NEEDLE, limit=10, authority=BOB)
                assert found.success, found.errors
                assert all(str(row.path).startswith("/visible/") for row in found.rows)
                answers[mode].append(found.model_dump())
                if engine == "pg":
                    assert len(captured) == 1
                    async with storage._host.engine.begin() as conn:
                        await conn.exec_driver_sql("SET LOCAL hnsw.iterative_scan=relaxed_order")
                        sql, params = captured[0]
                        plan = await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) " + sql, params)
                        plans[mode].append(any("ix_vfs_chunks_embedding" in row[0] for row in plan))
        event.remove(sync, "before_cursor_execute", observe)
        for mode, pair in answers.items():
            left, right = pair
            result = {
                "engine": engine,
                "mode": mode,
                "visible": visible,
                "hidden": hidden,
                "different": [k for k in left if left[k] != right[k]],
                "hits": [len(a["rows"]) for a in pair],
                "errors": [len(a["errors"]) for a in pair],
                "graph": plans[mode],
                "legs": [a["legs"] for a in pair],
            }
            assert left.keys() == right.keys()
            assert all(a["legs"]["lexical"]["hits"] == 0 for a in pair)
            if mode == "exact" or engine == "lite":
                assert left == right and not any(plans[mode])
            sys.stdout.write(json.dumps(result, default=str) + "\n")
            sys.stdout.flush()


async def main() -> None:
    for engine in ("pg", "lite"):
        await compare(engine, int(sys.argv[1]), int(sys.argv[2]))


if __name__ == "__main__":
    asyncio.run(main())
