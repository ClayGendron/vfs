"""Count a single write of many files as cursor calls and as executions at the engine."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path as LocalPath
from typing import Any

from cost import Commands, transport
from fixture import NAMED, emit, ensure, fixture, run, write
from sqlalchemy import event

from vfs.models import Entry
from vfs.paths import Path


async def measure(engine: str, size: int, variant: str) -> dict[str, Any]:
    async with fixture(engine, log=True) as (store, _, schema):
        monitor = Commands(schema)
        sync = store.engine.sync_engine
        event.listen(sync, "before_cursor_execute", monitor.before)
        ensure(await write(store, "/e/warm", authority=NAMED))
        records = {}
        for action, word in [("create", "alpha"), ("overwrite", "beta")]:
            emit(engine, variant, action)
            await store._host.settle_statistics()
            before = ensure(await store.stat(path=Path("/d"))).rows[0].version
            batch = [Entry(path=Path(f"/d/p{i:05d}"), content=word) for i in range(size)]
            cursor_calls = []

            def count(_conn: Any, _cursor: Any, statement: str, *_: Any, calls: list[str] = cursor_calls) -> None:
                calls.append(statement.split()[0])

            event.listen(sync, "after_cursor_execute", count)
            try:
                with transport(variant):
                    counted = await monitor.measure(store, store.write(entries=batch, authority=NAMED))
            finally:
                event.remove(sync, "after_cursor_execute", count)
            after = ensure(await store.stat(path=Path("/d"))).rows[0].version
            rows = ensure(await store.ls(path=Path("/d"), authority=NAMED)).rows
            record = {
                "n": size,
                "listed": len(rows),
                "parent_increment": after - before,
                "cursor_calls": len(cursor_calls),
                "native": counted["calls"],
                "commands": dict(sorted(Counter(counted["sequence"]).items())),
            }
            emit(record)
            records[action] = record
    return records


async def main(target: LocalPath, size: int) -> None:
    results = {}
    for engine in ("postgres", "sqlite"):
        results[engine] = await measure(engine, size, "current")
        results[engine]["guarded"] = await measure(engine, size, "guarded")
    (target / "batches.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    run(main(LocalPath(sys.argv[1]), int(sys.argv[2])), seconds=360)
