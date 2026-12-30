"""Build the whole design's tables over a made corpus, or add a day's or a night's changes to them.

    at_scale.py VERSION MADE_SCHEMA NEW_SCHEMA            the rebuild alone
    at_scale.py VERSION NEW_SCHEMA changes FILES PASSES RANGES_A_PASS     (FILES 0 takes every change away)
"""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE.parent))
from common import connect
version = int(sys.argv[1]); conn = connect(version); t = time.time()
conn.execute("set max_parallel_workers_per_gather = 0"); conn.execute("set maintenance_work_mem = '512MB'"); conn.execute("set work_mem = '256MB'"); conn.execute("select setseed(0.5)")
if sys.argv[3] == "changes":
    schema = sys.argv[2]; conn.execute(f"set search_path = {schema}, public")
    for name, value in zip(("files", "passes", "ranges_a_pass"), sys.argv[4:]): conn.execute(f"select set_config('probe.{name}', %s, false)", (value,))
    conn.execute("delete from ranges using segments where segment > 0 and range_no between first_range and last_range; delete from heavy using segments where segment > 0 and range_no between first_range and last_range")
    conn.execute("delete from files where not base; truncate dead; delete from segments where segment > 0")
    if sys.argv[4] != "0": conn.execute((HERE / "changes.sql").read_text())
else:
    schema = sys.argv[3]
    conn.execute(f"drop schema if exists {schema} cascade; create schema {schema}; set search_path = {schema}, public")
    conn.execute((HERE.parent / "07-the-whole-design" / "tables.sql").read_text()); conn.execute((HERE / "at_scale.sql").read_text().replace("made.", sys.argv[2] + "."))
    conn.execute((HERE.parent / "07-the-whole-design" / "rank_words.sql").read_text())
for table in ("segments", "ranges", "dead", "heavy", "light", "files"): conn.execute(f"vacuum analyze {table}")
sizes = {x: dict(zip(("rows", "mb"), conn.execute(f"select count(*), round(pg_total_relation_size('{x}') / 1e6, 1)::float8 from {x}").fetchone())) for x in ("segments", "ranges", "dead", "heavy", "light", "files")}
print(json.dumps({"pg": version, "schema": schema, "seconds": round(time.time() - t), **sizes}))
