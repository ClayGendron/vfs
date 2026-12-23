"""Page through a glob as a caller; report pages, statements, rows shipped, a digest. Usage: pages.py <url> <who> <pattern> <limit> [explain-first-page]."""

import asyncio
import hashlib
import os
import sys
import time

from sqlalchemy import event

if os.environ.get("DISABLE_PR137"):
    from vfs.storage.backends.database import reads as _reads

    _reads._direct_child_parent = lambda glob, *, fold, trashed: None

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage


async def main(url, who, pattern, limit, explain):
    s = DatabaseStorage(url=url)
    rec = []

    def record(conn, cursor, statement, parameters, context, executemany):
        rec.append((statement, parameters))

    auth = Authority.system() if who == "system" else Authority.of(Principal(who))
    try:
        await s.glob(patterns=("/nothing/*",), authority=auth)
        event.listen(s._host.engine.sync_engine, "before_cursor_execute", record)
        after, allp, pages = None, [], 0
        t = time.time()
        while True:
            r = await s.glob(patterns=(pattern,), after=after, limit=limit, authority=auth)
            assert r.success, r.errors
            got = [str(x.path) for x in r.rows]
            allp += got
            pages += 1
            if len(got) < limit:
                break
            after = Path(got[-1])
        el = time.time() - t
        event.remove(s._host.engine.sync_engine, "before_cursor_execute", record)
        print(f"{who} {pattern} limit={limit}: pages={pages} rows={len(allp)} sorted={allp == sorted(allp)} statements={len(rec)} digest={hashlib.md5(chr(10).join(allp).encode()).hexdigest()[:10]} elapsed~{el:.1f}s")
        if explain:
            sel = [(st, p) for st, p in rec if "vfs_entries" in st and st.lstrip().upper().startswith(("SELECT", "WITH"))]
            st, p = sel[min(len(sel) - 1, 2)]
            async with s._host.engine.connect() as c:
                pre = "EXPLAIN (ANALYZE, BUFFERS) " if "postgres" in url else "EXPLAIN QUERY PLAN "
                out = await c.exec_driver_sql(pre + st, p)
                print("\n".join(" | ".join(str(x) for x in row)[:220] for row in out))
    finally:
        await s.close()


asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), len(sys.argv) > 5))
