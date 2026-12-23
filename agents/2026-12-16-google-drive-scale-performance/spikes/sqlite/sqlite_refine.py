"""SQLite refinements: one probe site for the filter, and the visible set of a caller whose grants do not nest.

The filter of `sqlite_spikes.py` names the caller's grant set three times, and SQLite builds the transient index
once per site. Here the walk yields the path itself, each ancestor below the start, and the root, so one site
serves all three. The enumerate direction is measured without the collapse, which is exact only when no granted
prefix equals or lies under another; the resolver knows that in the statement's own snapshot.

usage: sqlite_refine.py <database without statistics> <database with statistics>
"""

from __future__ import annotations

import sqlite3
import sys

from sqlite_spikes import ENUMERATE, LEVELS, MINE, MINE_SCOPED, PAGES, PRINCIPALS, Counter, enumerate_statements, filter_statements, report

# Every prefix of `{path}` longer than `{start}` bytes that ends before a slash, then the path, then the root when unscoped.
ONE_SITE = """EXISTS (WITH RECURSIVE anc(pos) AS (
        SELECT length({path})
        UNION ALL SELECT {start} + instr(substr({path}, {start} + 2), '/') WHERE instr(substr({path}, {start} + 2), '/') > 0
        UNION ALL SELECT pos + instr(substr({path}, pos + 2), '/') FROM anc WHERE pos < length({path}) AND instr(substr({path}, pos + 2), '/') > 0)
    SELECT 1 FROM anc WHERE {probe} IN {mine})"""
FLAT = f"""WITH visible AS MATERIALIZED (
    SELECT e.entry_id FROM vfs_entries e WHERE e.everyone_level >= 2
    UNION ALL SELECT e.entry_id FROM vfs_entries e WHERE e.owner_id = :c AND e.everyone_level < 2
    UNION ALL SELECT e.entry_id FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id CROSS JOIN vfs_entries e ON e.path = g.path_prefix
        WHERE g.level IN {LEVELS} AND e.everyone_level < 2 AND e.owner_id IS NOT :c
    UNION ALL SELECT e.entry_id FROM {PRINCIPALS} pr CROSS JOIN vfs_grants g ON g.principal_id = pr.id
        CROSS JOIN vfs_entries e ON e.path > rtrim(g.path_prefix, '/') || '/' AND e.path < rtrim(g.path_prefix, '/') || '0'
        WHERE g.level IN {LEVELS} AND e.everyone_level < 2 AND e.owner_id IS NOT :c)
SELECT count(*), sum(d.dl) FROM visible CROSS JOIN vfs_lex_docs d INDEXED BY ix_vfs_lex_docs_entry ON d.entry_id = visible.entry_id WHERE d.epoch = 1"""


def one_site(conn: sqlite3.Connection, caller: str, page: str) -> dict[str, tuple[str, dict[str, object]]]:
    lo, hi, scope = PAGES[page]
    head = f"SELECT count(*) FROM vfs_entries e INDEXED BY ix_vfs_entries_live_path WHERE e.path > '{lo}' AND e.path < '{hi}' AND e.kind = 'file' AND e.deleted_at IS NULL AND "
    own = "(e.everyone_level >= 2 OR e.owner_id IS :c OR "
    whole = ONE_SITE.format(path="e.path", start="0", probe="CASE WHEN anc.pos = 0 THEN '/' ELSE substr(e.path, 1, anc.pos) END", mine=MINE)
    whole = whole.replace("SELECT length(e.path)\n", "SELECT length(e.path) UNION ALL SELECT 0\n")
    scoped = ONE_SITE.format(path="e.path", start="length(:scope)", probe="substr(e.path, 1, anc.pos)", mine=MINE_SCOPED)
    known = filter_statements(conn, caller, page)
    return {"base": known["base"], "three sites": known["set_scoped"], "one site": (head + own + scoped + ")", {"c": caller, "scope": scope}),
            "one site, all grants": (head + own + whole + ")", {"c": caller})}


def main() -> None:
    blind, seen = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
    counters = (Counter(blind), Counter(seen))
    for page in PAGES:
        for caller in ["c1", "c10", "c1000", "c10000", "m5_10", "m200_10", "m200_10000", "nest"]:
            report(f"filter {page} {caller}", blind, seen, counters, one_site(blind, caller, page))
    for caller in ["c1", "c10", "c100", "c1000", "c10000", "m5_10", "m30_1000", "m200_10", "m200_10000", "u0012"]:
        known = enumerate_statements(blind, caller)
        report(f"enumerate {caller}", blind, seen, counters, {"base": known["base"], "collapse": (ENUMERATE, {"c": caller}), "no collapse": (FLAT, {"c": caller})})


if __name__ == "__main__":
    main()
