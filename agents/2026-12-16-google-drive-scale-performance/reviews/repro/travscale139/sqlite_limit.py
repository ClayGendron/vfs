"""Does the outer LIMIT bound vfs_tr_walk on SQLite? Same recursive term as PR 139, counted two ways."""

import sqlite3
import sys
import time

db = sqlite3.connect(sys.argv[1])
seed_path = sys.argv[2]
seed = db.execute("select entry_id from vfs_entries where path=?", (seed_path,)).fetchone()[0]
WALK = """WITH RECURSIVE w(entry_id, depth) AS (
 SELECT entry_id, 0 FROM vfs_entries WHERE entry_id = :seed
 UNION SELECT e.entry_id, w.depth + 1 FROM w CROSS JOIN vfs_edges ON vfs_edges.source_id = w.entry_id OR vfs_edges.target_id = w.entry_id
 CROSS JOIN vfs_entries e ON e.entry_id = CASE WHEN vfs_edges.source_id = w.entry_id THEN vfs_edges.target_id ELSE vfs_edges.source_id END
 WHERE w.depth < :d AND vfs_edges.edge_type != 'fs' AND e.deleted_at IS NULL),
 b AS (SELECT entry_id, depth FROM w LIMIT :cap)
"""
for d in range(1, 7):
    for label, tail in (
        ("bounded CTE used twice (PR 139 shape)", "SELECT (SELECT count(*) FROM b), (SELECT count(DISTINCT entry_id) FROM b)"),
        ("full walk", "SELECT count(*), count(DISTINCT entry_id) FROM w"),
    ):
        t = time.time()
        row = db.execute(WALK + tail, {"seed": seed, "d": d, "cap": 3612}).fetchone()
        print(f"depth={d} {label:40s} rows={row} {time.time() - t:.2f}s", flush=True)
