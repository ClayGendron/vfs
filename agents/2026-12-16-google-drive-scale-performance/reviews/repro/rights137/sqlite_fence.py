"""SQLite: visible_span_entries (PR 137) joined for one point, 200k entries, 90% open posture, 1,000-grant caller."""

from __future__ import annotations

import asyncio
import os
import random
import sqlite3
import time

from sqlalchemy import select
from sqlalchemy.dialects import sqlite as sqlite_dialect

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.ranges import row_visible, visible_span_entries
from vfs.storage.grants import LEVEL_RANK, GrantRow, resolve_rungs

D = "/tmp/claude-0/s/369549116152/scratchpad/agents/rights137/sq"
DB = f"{D}/db.sqlite"


async def main() -> None:
    fresh = not os.path.exists(DB)
    os.makedirs(D, exist_ok=True)
    s = DatabaseStorage(url=f"sqlite+aiosqlite:///{DB}")
    if fresh:
        assert (await s.write(entries=[Entry(path=Path("/seed/f.txt"), content="x")], parents=True, authority=Authority.system())).success
    tables, profile = s._host.tables, s._host.profile
    await s.close()
    con = sqlite3.connect(DB)
    if fresh:
        cols = [r[1] for r in con.execute("PRAGMA table_info(vfs_entries)")]
        tmpl = dict(zip(cols, con.execute("SELECT * FROM vfs_entries WHERE path='/seed/f.txt'").fetchone(), strict=True))
        rows = []
        for i in range(200_000):
            r = dict(tmpl)
            r["id"] = None
            r["entry_id"] = os.urandom(16)
            r["parent_id"] = None
            r["path"] = f"/team{i % 100:03d}/d{(i // 100) % 20}/e{(i // 2000) % 10}/file-{i}.txt"
            r["name"] = f"file-{i}.txt"
            r["everyone_level"] = 0 if i % 10 == 0 else 5
            r["owner_id"] = f"user{i % 2500}"
            rows.append(tuple(r[c] for c in cols))
        con.executemany(f"INSERT INTO vfs_entries ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)
        con.commit()
        con.execute("ANALYZE")
    random.seed(3)
    files = [r[0] for r in con.execute("SELECT path FROM vfs_entries ORDER BY random() LIMIT 800")]
    grants = [GrantRow("ann", p, "read") for p in files] + [GrantRow("ann", f"/team{t:03d}/d{d}", "read") for t in range(100) for d in range(2)]
    rights = resolve_rungs({"ann": frozenset()}, grants, owner_floor=True)["read"]
    entry = tables.entry
    need = LEVEL_RANK["read"]
    vis = visible_span_entries(entry, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), need, profile)
    stmts = {
        "visible_span_entries join, one point": select(entry.c.path).select_from(entry.join(vis, vis.c.entry_id == entry.c.entry_id)).where(entry.c.path == files[0]),
        "row_visible, subtree scan": select(entry.c.path).where(entry.c.path > "/team050/", entry.c.path < "/team0500", row_visible(entry, rights.span_pieces(), rights.owner_road_pieces(), rights.hole_pieces(), need, profile)[0]),
    }
    for name, stmt in stmts.items():
        c = stmt.compile(dialect=sqlite_dialect.dialect(), compile_kwargs={"literal_binds": True})
        sql = str(c)
        plan = con.execute("EXPLAIN QUERY PLAN " + sql).fetchall()
        steps = [0]

        def tick() -> int:
            steps[0] += 1
            return 0

        con.set_progress_handler(tick, 1000)
        t0 = time.perf_counter()
        n = len(con.execute(sql).fetchall())
        dt = time.perf_counter() - t0
        con.set_progress_handler(None, 0)
        print(f"== {name}: rows={n} vm_steps~{steps[0] * 1000:,} {dt * 1000:.0f}ms text={len(sql)}")
        for p in plan[:14]:
            print("   ", p[3])


asyncio.run(main())
