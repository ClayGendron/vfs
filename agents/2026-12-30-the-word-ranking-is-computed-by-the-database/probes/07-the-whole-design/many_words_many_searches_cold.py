"""Searches of many common words, several searches at once, and a search on a server whose caches are empty.

    many_words_many_searches_cold.py VERSION SCHEMA words MOST       adds MOST - 3 common words, copies of the made ones moved along by 611 ranges each
    many_words_many_searches_cold.py VERSION SCHEMA together
    many_words_many_searches_cold.py VERSION SCHEMA cold             Postgres 18 or later, and root on the host
"""
import json, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE.parent))
from common import ASK as Q, Peak, asked, connect, counts, plan
version, schema, what = int(sys.argv[1]), sys.argv[2], sys.argv[3]
conn = connect(version, schema, work_mem="4MB"); THREE = ["common_a", "common_b", "common_c"]
if what == "words":
    most = int(sys.argv[4]); ranges = conn.execute("select max(range_no) + 1 from ranges").fetchone()[0]
    for i in range(most - 3): conn.execute(f"insert into heavy select 'extra_{i}', (range_no + {611 * (i + 1)}) % {ranges}, df, top, held from heavy where term = '{THREE[i % 3]}'")
    conn.execute("analyze heavy")
    for n in (3, 5, 10, 20):
        if n > most: continue
        for k in (10, 1000):
            args = asked(THREE + [f"extra_{i}" for i in range(n - 3)], k)
            with Peak(version, conn) as peak: rows = conn.execute(Q, args).fetchall()
            p = counts(plan(conn, Q, args)); s = rows[0][2]
            print(json.dumps({"pg": version, "schema": schema, "common_words": n, "k": k, "ms": p["ms"], "pages": p["pages"], "temp_mb": p["temp_mb"], "backend_peak_mb": peak.mb, "ranges_visited": s["ranges_visited"], "chunks_scored": s["chunks_scored"]}), flush=True)
    conn.execute("delete from heavy where term like 'extra%%'"); conn.execute("vacuum heavy")
elif what == "together":
    def one(c) -> float: t = time.time(); c.execute(Q, asked(THREE, 1000)).fetchall(); return time.time() - t
    for n in (1, 2, 4):
        lines = [connect(version, schema, work_mem="4MB") for _ in range(n)]; [c.execute(Q, asked(["fixed"], 10)).fetchall() for c in lines]
        with ThreadPoolExecutor(n) as pool: spent = list(pool.map(one, lines))
        print(json.dumps({"pg": version, "schema": schema, "searches_at_once": n, "seconds_each": [round(x, 2) for x in spent]}), flush=True)
else:
    conn.execute("create extension if not exists pg_buffercache")
    for words, k in ((["fixed"], 10), (["common_a"], 1000), (THREE, 1000)):
        plan(conn, Q, asked(words, k)); warm = plan(conn, Q, asked(words, k))
        conn.execute("checkpoint"); conn.execute("select pg_buffercache_evict_all()"); subprocess.run(["sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"], check=True)
        cold = plan(conn, Q, asked(words, k)); p = cold["Plan"]
        print(json.dumps({"pg": version, "schema": schema, "words": words, "k": k, "warm_ms": counts(warm)["ms"], "cold_ms": counts(cold)["ms"], "pages_from_disk": p["Shared Read Blocks"], "mb_from_disk": round(p["Shared Read Blocks"] * 8192 / 1e6), "pages": counts(cold)["pages"]}), flush=True)
