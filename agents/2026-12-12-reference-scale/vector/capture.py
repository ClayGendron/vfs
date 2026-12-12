"""Capture the vector statement made for one subtree grant through the public verb."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from contextlib import AsyncExitStack
from typing import Any

from sqlalchemy import event
from tests.support.partial_callers import BOB, SYSTEM
from tests.support.server_schemas import server_storage

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage


async def capture(engine: str) -> dict[str, Any]:
    provider = HashEmbeddingProvider(dimension=8)
    async with AsyncExitStack() as stack:
        if engine == "pg":
            storage = await stack.enter_async_context(server_storage("VFS_TEST_POSTGRES_URL", embedder=provider))
        else:
            storage = InMemoryStorage(embedder=provider)
            stack.push_async_callback(storage.close)
        entries = [Entry(path=Path(f"/{name}/file.txt"), content="index stress test\n") for name in ("pub", "hidden")]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        assert (await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success
        statements = []
        prelude = []

        def observe(_conn: Any, _cursor: Any, sql: str, params: Any, _ctx: Any, _many: Any) -> None:
            if "<=>" in sql or "vec_distance_cosine" in sql:
                sql = re.sub(r"vfs_t_[a-f0-9]+\.", "", sql)
                statements.append((sql, [repr(bytes(v)) if isinstance(v, (bytes, memoryview)) else v for v in params]))
            elif sql.startswith("SET LOCAL"):
                prelude.append(sql)

        sync = storage._host.engine.sync_engine
        event.listen(sync, "before_cursor_execute", observe)
        try:
            result = await storage.search(query="index stress", limit=10, authority=BOB)
            assert result.success and len(result.rows) == 1, result
        finally:
            event.remove(sync, "before_cursor_execute", observe)
        assert len(statements) == 1
        sql, binds = statements[0]
        return {"engine": engine, "prelude": prelude, "sql": sql, "binds": binds}


async def main() -> None:
    for engine in ("pg", "lite"):
        sys.stdout.write(json.dumps(await capture(engine), default=str) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
