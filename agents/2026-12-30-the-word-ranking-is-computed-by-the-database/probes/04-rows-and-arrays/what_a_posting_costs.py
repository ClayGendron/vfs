"""The shapes that meet one posting at a time: rows visited, temporary bytes, memory and time for three common words.

    what_a_posting_costs.py VERSION SCHEMA [shapes]
"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH, connect, counts, memory, plan
version, schema = int(sys.argv[1]), sys.argv[2]
shapes = (sys.argv[3] if len(sys.argv) > 3 else "rows,arrays,arrays-ranges,decode").split(",")
conn = connect(version, schema, work_mem="4MB", max_parallel_workers_per_gather=0, jit="off")
conn.execute((Path(__file__).parent / "shapes.sql").read_text())
n, total = map(int, conn.execute("select sum(n), sum(total_dl) from ranges").fetchone())
idfs = [conn.execute("select idf from df where term = %s", (w,)).fetchone()[0] for w in ("common_a", "common_b", "common_c")]
W = "trunc(q.idf * tf::float8 * 2.2::float8 / (tf::float8 + 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * dl / %s::float8)) * 4294967296 + 0.5)::bigint"
ROWS = f"select chunk, sum({W})::bigint s from rows join unnest(%s::int[], %s::float8[]) q(term_id, idf) using (term_id) group by chunk order by s desc, chunk limit 1000"
ARRAYS = f"select chunk, sum({W})::bigint s from arrays a join unnest(%s::int[], %s::float8[]) q(term_id, idf) using (term_id), unnest(a.chunks, a.tfs, a.dls) u(chunk, tf, dl) group by chunk order by s desc, chunk limit 1000"
args = (total / n, [1, 2, 3], idfs)
ref = json.loads((SCRATCH / f"ref_{schema}_common_a-common_b-common_c.json").read_text())
def show(shape, extra, p, got):
    c = counts(p) if p else {}
    print(json.dumps({"pg": version, "chunks": n, "shape": shape, **extra, "same_ids": [x for x, _ in got] == [x for x, _ in ref] if got else None, "rows_visited": c.get("rows_visited"), "pages": c.get("pages"), "temp_mb": c.get("temp_mb"), "hash_mb": c.get("hash_mb"), "ms": c.get("ms"), "backend_mb": round(memory(version, conn)["RssAnon"] / 1024, 1), "plan": " < ".join(c.get("nodes", []))[:110]}), flush=True)
for shape in shapes:
    if shape in ("rows", "arrays"):
        for label in ("before statistics", "after ANALYZE"):
            if n > 10**7 and label == "before statistics": continue
            # A table that was never analyzed is what a fresh rebuild leaves: the statistics are deleted, then made again.
            conn.execute(f"delete from pg_statistic where starelid = '{shape}'::regclass" if label[0] == "b" else f"analyze {shape}")
            q = ROWS if shape == "rows" else ARRAYS
            p = plan(conn, q, args); got = conn.execute(q, args).fetchall() if n <= 10**7 else []
            show(shape, {"statistics": label}, p, got)
    elif shape == "arrays-ranges":
        call = "select * from rank_arrays(%s, %s, %s, 1000)"; a = ([1, 2, 3], idfs, total / n)
        got = conn.execute(call, a).fetchall(); show("arrays, 160,000 numbers at a time", {}, plan(conn, call, a), got)
    elif shape == "decode":
        t = time.time(); count, _ = conn.execute("select * from decode_blocks('common_a', 400)").fetchone(); s = time.time() - t
        print(json.dumps({"pg": version, "shape": "today's blocks decoded in PL/pgSQL", "postings": count, "us_a_posting": round(s * 1e6 / count, 2), "inferred_s_for_30,000,000": round(s / count * 3e7)}), flush=True)
