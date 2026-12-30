"""What average chunk length the newest VectorChord holds after a build, a `VACUUM`, a delete and a rebuild, worked out from one score.

    vacuum_and_lengths.py [ROWS]
"""
import json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from engines import VECTOR, opened, query, settle
rows = int(sys.argv[1]) if len(sys.argv) > 1 else 200000; conn = opened("newest", "d1m"); conn.execute("set max_parallel_workers_per_gather = 0")
conn.execute("drop schema if exists small cascade; create schema small; set search_path = small, d1m, public"); conn.execute(f"create table small.docs as select * from d1m.docs where chunk <= {rows}"); conn.execute("alter table small.docs set (autovacuum_enabled = off)")
conn.execute(f"create index docs_bm25 on small.docs using bm25 (({VECTOR}) bm25_ops)")
first: list[int] = []
def held(after: str) -> None:
    n, df, true = conn.execute("select count(*), count(*) filter (where a > 0), avg(a + b + c + m + s + r + f + rest) from small.docs").fetchone()
    s, tf, dl = conn.execute(f"select -({VECTOR} <&> to_bm25query(to_tsvector('simple', 'commona'), 'small.docs_bm25')), a, a + b + c + m + s + r + f + rest from small.docs where a > 0 order by chunk limit 1").fetchone()
    k = tf * (2.2 * math.log((n + 1) / (df + 0.5)) / s - 1); settle(conn, "newest", 1000)
    ids = [r[0] for r in conn.execute(query("newest", "small", ["common_a", "common_b", "common_c"], 1000)).fetchall()]; first[:] = first or ids
    print(json.dumps({"after": after, "chunks": n, "average_length": round(float(true), 1), "average_length_the_index_holds": round(0.75 * dl / (k / 1.2 - 0.25), 1), "of_the_first_1000_after_the_build": len(set(ids) & set(first)), "first_5": ids[:5]}), flush=True)
held("build"); conn.execute("analyze small.docs"); held("analyze"); conn.execute("reindex index small.docs_bm25"); held("rebuild"); conn.execute("vacuum small.docs"); held("vacuum with nothing to do"); conn.execute("vacuum (index_cleanup on) small.docs"); held("vacuum with index cleanup")
conn.execute("reindex index small.docs_bm25"); held("rebuild"); conn.execute("drop schema small cascade")
