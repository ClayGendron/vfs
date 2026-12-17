"""Capture glob/grep statements as a caller, then EXPLAIN ANALYZE each entries SELECT. Usage: probe.py <url> <who> <pattern|grep:...> [explain]."""

import asyncio
import json
import os
import sys
import time

from sqlalchemy import event, text

if os.environ.get("DISABLE_PR137"):
    from vfs.storage.backends.database import reads as _reads
    from vfs.storage.backends.database import rights as _rights

    _rights.Visibility.row_predicate = lambda self, *, include_directories=False: None
    _reads._direct_child_parent = lambda glob, *, fold, trashed: None

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage


def size(v):
    if isinstance(v, (list, tuple)):
        return sum(size(x) for x in v)
    if isinstance(v, dict):
        return sum(size(x) for x in v.values())
    if isinstance(v, str):
        return len(v.encode())
    return 8


async def main(url, who, what, explain):
    s = DatabaseStorage(url=url)
    rec = []

    def record(conn, cursor, statement, parameters, context, executemany):
        rec.append((statement, parameters))

    try:
        auth = Authority.of(Principal(who))
        # warm: first touch, grants resolution caches
        await (s.grep(pattern="lantern", output_mode="files", authority=auth) if what.startswith("grep:") else s.glob(patterns=(what,), authority=auth))
        await s._host.settle_statistics()
        event.listen(s._host.engine.sync_engine, "before_cursor_execute", record)
        t = time.time()
        if what.startswith("grep:"):
            res = await s.grep(pattern=what[5:], output_mode="files", authority=auth)
        elif what.startswith("paged:"):
            res = await s.glob(patterns=(what[6:],), limit=50, authority=auth)
        else:
            res = await s.glob(patterns=(what,), authority=auth)
        el = time.time() - t
        event.remove(s._host.engine.sync_engine, "before_cursor_execute", record)
        print(f"{who} {what}: success={res.success} rows={len(res.rows)} statements={len(rec)} param_bytes={sum(size(p) for _, p in rec)} max_stmt_bytes={max(size(p) + len(st) for st, p in rec)} elapsed~{el:.2f}s")
        if not res.success:
            print(res.errors)
        if explain:
            for st, p in rec:
                if "vfs_entries" not in st or not st.lstrip().upper().startswith(("SELECT", "WITH")):
                    continue
                async with s._host.engine.connect() as c:
                    prefix = "EXPLAIN (ANALYZE, BUFFERS) " if "postgres" in url else "EXPLAIN QUERY PLAN "
                    if "postgres" in url:
                        await c.exec_driver_sql("SET jit = off")
                        await c.exec_driver_sql("SET plan_cache_mode = force_custom_plan")
                    out = await c.exec_driver_sql(prefix + st, p)
                    lines = [" | ".join(str(x) for x in r) for r in out]
                    print("----", st[:300].replace("\n", " "), "...")
                    print("\n".join(lines[:60]))
    finally:
        await s.close()


asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3], len(sys.argv) > 4))
