"""Count the statements a 10,000-file write and overwrite issue on the entries table, and the bind budgets.

Run from a checkout with its environment built:

    uv run python agents/2026-11-22-a-file-carries-its-executable-bit/probes/batch_statements.py

It prints the parameter budget of each supported driver's dialect, then, on an
in-memory SQLite storage, the number of statements that touch ``vfs_entries``
for a create of 10,000 files and for an overwrite of the same files with new
bodies, with the rows and binds of each insert.
"""

from __future__ import annotations

import asyncio
from collections import Counter

from sqlalchemy import event
from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
from sqlalchemy.dialects.sqlite.aiosqlite import SQLiteDialect_aiosqlite

from vfs import AsyncVirtualFileSystem, Entry
from vfs.storage.backends.memory import InMemoryStorage

FILES = 10_000


async def main() -> None:
    print("sqlite parameter budget", SQLiteDialect_aiosqlite().insertmanyvalues_max_parameters)
    print("asyncpg parameter budget", PGDialect_asyncpg().insertmanyvalues_max_parameters)
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    seen: Counter[str] = Counter()
    widths: list[tuple[str, int]] = []

    def count(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001, ARG001
        head = statement.lstrip().split("\n", 1)[0][:60]
        if "vfs_entries" in statement:
            verb = head.split(" ", 1)[0]
            seen[verb + " vfs_entries"] += 1
            if verb in {"INSERT", "UPDATE"}:
                binds = len(parameters) if isinstance(parameters, (tuple, list)) else 0
                widths.append((verb, binds))

    await fs.mkdir("/d")
    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", count)
    entries = [Entry(path=f"/d/f{i:05}.sh", content=f"echo {i}\n") for i in range(FILES)]
    created = await fs.write(entries)
    print("create succeeded", created.success, dict(seen), "binds per statement:", widths)
    seen.clear()
    widths.clear()
    again = [Entry(path=f"/d/f{i:05}.sh", content=f"echo {i} again\n") for i in range(FILES)]
    replaced = await fs.write(again)
    print("overwrite succeeded", replaced.success, dict(seen), "binds per statement:", widths)
    await fs.close()


asyncio.run(main())
