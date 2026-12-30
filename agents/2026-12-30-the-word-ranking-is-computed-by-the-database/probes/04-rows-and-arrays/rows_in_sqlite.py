"""The row shape on SQLite: one row a posting, grouped and summed by the engine, one fresh process a search.

    rows_in_sqlite.py SCHEMA          copies the three common words' rows of a made corpus from Postgres 19, then asks
"""
import json, os, resource, sqlite3, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH, connect
schema = sys.argv[1]; f = SCRATCH / "q" / f"rows_{schema}.db"
Q = "select chunk, sum(cast(2.3 * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * dl / 240.0)) * 4294967296 + 0.5 as integer)) from rows group by chunk order by 2 desc, 1 limit 1000"
if len(sys.argv) > 2:
    os.environ["SQLITE_TMPDIR"] = str(SCRATCH / "q"); db = sqlite3.connect(f); most = lambda: round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024); before = most(); t = time.time()
    db.execute("pragma temp_store = file"); rows = db.execute(Q).fetchall(); ms = (time.time() - t) * 1000; peak = most(); n = db.execute("select count(*) from rows").fetchone()[0]
    print(json.dumps({"engine": "sqlite " + sqlite3.sqlite_version, "schema": schema, "rows_visited": n, "ms": round(ms), "process_mb_before": before, "process_mb_peak": peak, "bytes_a_posting": round(f.stat().st_size / n, 1), "plan": " < ".join(r[3] for r in db.execute("explain query plan " + Q))})); sys.exit()
f.unlink(missing_ok=True); db = sqlite3.connect(f); db.execute("create table rows (term int, chunk int, tf int, dl int, primary key (term, chunk)) without rowid")
common = "(select term_id from rows group by 1 order by count(*) desc limit 3)"
with connect(19, schema).cursor() as c, c.copy(f"copy (select term_id, chunk, tf, dl from rows where term_id in {common} order by 1, 2) to stdout") as out:
    db.executemany("insert into rows values (?, ?, ?, ?)", (tuple(map(int, r)) for r in out.rows()))
db.commit(); db.close(); print(subprocess.run([sys.executable, __file__, schema, "ask"], capture_output=True, text=True, check=True).stdout, end=""); f.unlink()
