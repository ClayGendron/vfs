"""Whether the planner has a second way, what the statement locks, whether a writer holds it up, and whether it stops when told.

    plans_locks_and_time.py VERSION SCHEMA BIG_SCHEMA
"""
import json, random, sys, time
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE.parent))
import psycopg
from common import connect, counts, plan
version, schema, big = int(sys.argv[1]), sys.argv[2], sys.argv[3]
conn = connect(version, schema, work_mem="4MB"); conn.execute((HERE / "rank_words.sql").read_text())
folders = conn.execute("select count(*) / 10 from files where base").fetchone()[0]; rng = random.Random(7)
grants = sorted(rng.sample(range(folders), 1000)); lo, hi = [f"/d{d:07d}/" for d in grants], [f"/d{d:07d}0" for d in grants]
CASES = {"whole, three common": (["common_a", "common_b", "common_c"], 1000, None, None), "whole, one rare": (["fixed"], 1000, None, None), "1,000 grants, three common": (["common_a", "common_b", "common_c"], 1000, lo, hi)}
Q = "select * from rank_words(%s, %s, %s, %s)"
def measure() -> dict[str, tuple[int, float, int]]:
    out = {}
    for name, args in CASES.items():
        fresh = connect(version, schema, work_mem="4MB")      # a new session, so no plan is carried over
        rows = fresh.execute(Q, args).fetchall(); p = counts(plan(fresh, Q, args)); out[name] = (p["pages"], p["temp_mb"], hash(str([r[:2] for r in rows]))); fresh.close()
    return out
conn.execute(f"delete from pg_statistic where starelid in (select oid from pg_class where relnamespace = '{schema}'::regnamespace)")
conn.execute(f"update pg_class set reltuples = -1, relpages = 0 where relnamespace = '{schema}'::regnamespace and relkind = 'r'")
before = measure(); conn.execute("analyze"); after = measure()
for name in CASES: print(json.dumps({"pg": version, "schema": schema, "case": name, "pages_without_statistics": before[name][0], "pages_after_analyze": after[name][0], "same_answer": before[name][2] == after[name][2]}), flush=True)

# A writer holds changed, uncommitted rows in every table while a search runs; the search's own locks are read inside its transaction.
writer = connect(version, schema); writer.autocommit = False
writer.execute("update ranges set n = n where range_no < 100; update heavy set df = df where range_no < 100; update light set df = df; update files set words = words where base and path < '/d0000100'; insert into dead select range_no, 0, 0, '{1:1}/16000' from ranges where range_no < 5 on conflict (range_no) do update set n = dead.n")
reader = connect(version, schema); reader.autocommit = False; reader.execute("set local lock_timeout = '1ms'")
rows = reader.execute(Q, CASES["whole, three common"]).fetchall()
modes = reader.execute("select mode, count(*) from pg_locks where pid = pg_backend_pid() and relation is not null and relation::regclass::text !~ '^pg_' group by mode").fetchall()
print(json.dumps({"pg": version, "beside_an_open_writer": "answered", "same_answer": hash(str([r[:2] for r in rows])) == after["whole, three common"][2], "locks_held_by_the_search": dict(modes)}))
reader.rollback(); writer.rollback()

# A deadline and a cancel, in the middle of the longest search there is.
slow = connect(version, big, work_mem="4MB"); slow.execute("set statement_timeout = 500"); t = time.time()
try: slow.execute(Q, CASES["whole, three common"]).fetchall(); print("the search ended before its deadline")
except psycopg.errors.QueryCanceled as e: print(json.dumps({"pg": version, "schema": big, "statement_timeout_ms": 500, "stopped_after_ms": round((time.time() - t) * 1000), "sqlstate": e.sqlstate}))
