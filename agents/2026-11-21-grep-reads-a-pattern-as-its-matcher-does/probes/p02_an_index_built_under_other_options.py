"""What grep, search and refresh answer over an index whose stored fingerprint is not the running code's. SQLite."""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, DatabaseStorage

DB = sys.argv[1]


async def main() -> None:
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(DB + suffix):
            os.remove(DB + suffix)
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{DB}")
    fs = AsyncVirtualFileSystem(storage=storage)
    seen: list[str] = []

    try:
        for i in range(5):
            r = await fs.write(path=f"/u/f{i}.c", content=f"p{i} = kmalloc({i});\n", parents=True)
            assert r.success, r.errors
        print("rebuild", (await storage.rebuild()).success)

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ARG001
            seen.append(statement)

        async def show(label: str) -> None:
            seen.clear()
            g = await fs.grep("kmalloc", paths=("/u",), output_mode="files")
            grep_statements = [s for s in seen if s.lstrip().upper().startswith(("SELECT", "WITH"))]
            print(f"{label}: grep rows={len(g.observations)} errors={[e.message[:100] for e in g.errors]} "
                  f"statements={len(seen)} selects={len(grep_statements)} over gram_epochs={sum('gram_epochs' in s for s in seen)}")
            seen.clear()
            s = await fs.search("kmalloc", paths=("/u",))
            print(f"{label}: search rows={len(s.observations)} errors={[e.message[:100] for e in s.errors]} statements={len(seen)}")
            seen.clear()
            g2 = await fs.grep("kmalloc", paths=("/u",), output_mode="files", invert_match=True)
            print(f"{label}: inverted grep rows={len(g2.observations)} errors={[e.message[:100] for e in g2.errors]} "
                  f"over gram_epochs={sum('gram_epochs' in s for s in seen)}")

        await show("fresh index")
        raw = sqlite3.connect(DB)
        print("epoch rows", raw.execute("select epoch, base_epoch, format_version, substr(options_hash,1,8) from vfs_gram_epochs").fetchall())
        raw.execute("update vfs_gram_epochs set options_hash = 'other'")
        raw.commit()
        raw.close()
        await show("index built under other options")
        w = await fs.write(path="/u/new.c", content="q = kmalloc(9);\n")
        assert w.success
        rf = await storage.refresh()
        print("refresh", rf.success, [(e.kind.value, e.retryable, e.message) for e in rf.errors])
    finally:
        await fs.close()


asyncio.run(main())
