"""What one more file costs an engine that keeps its word index with every write, and when a caller sees the change.

    single_writes.py ENGINE SCHEMA [WRITES]

A copy of the 1,000,000-chunk table is written one row a transaction, with the BM25 index and without it, with
`synchronous_commit` off so the disk is not what is measured. Then half the chunks of a word are deleted, and the same
search is asked before and after `vacuum (index_cleanup on)`, to see which statistics the scores use.
"""
import json, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from engines import INDEX, opened, query, settle
engine, schema, writes = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3000
conn = opened(engine, schema); conn.execute("set synchronous_commit = off"); conn.execute("set max_parallel_workers_per_gather = 0"); settle(conn, engine, 10)
rows = conn.execute("select * from docs order by chunk limit %s", (writes,)).fetchall(); columns = len(rows[0]); places = ", ".join(["%s"] * columns)
def write(table: str, base: int) -> float:
    ms = []
    for i, r in enumerate(rows): t = time.perf_counter(); conn.execute(f"insert into {table} values ({places})", (base + i, *r[1:])); ms.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(ms), 2), round(sorted(ms)[-len(ms) // 100], 2)
def search(words, k=10):
    sql = query(engine, schema, words, k); conn.execute(sql).fetchall(); ms = []
    for _ in range(9): t = time.perf_counter(); got = conn.execute(sql).fetchall(); ms.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(ms), 2), got
three = ["common_a", "common_b", "common_c"]; out = {"engine": engine, "chunks": conn.execute("select count(*) from docs").fetchone()[0], "writes": writes, "search_ms_before": search(three)[0]}
conn.execute("drop table if exists bare; create unlogged table bare (like docs); create unique index on bare (chunk)")
out["write_ms_without"], out["slow_write_ms_without"] = write("bare", 10**8); out["write_ms_with"], out["slow_write_ms_with"] = write("docs", 10**8); out["search_ms_after"] = search(three)[0]
_, first = search(["fixed"]); settle(conn, engine, 1000); held = [r[0] for r in conn.execute(query(engine, schema, ["fixed"], 1000)).fetchall() if r[1] < 0]; settle(conn, engine, 10)
gone = conn.execute("delete from docs where chunk = any(%s)", (held[-len(held) // 2:],)).rowcount
_, deleted = search(["fixed"]); conn.execute("vacuum (index_cleanup on) docs"); _, vacuumed = search(["fixed"])
rebuilt = conn.execute("reindex index docs_bm25") and search(["fixed"])[1]
out |= {"chunks_with_the_word": len(held), "of_them_deleted": gone, "best_score": first[0][1], "after_the_delete": deleted[0][1], "after_vacuum": vacuumed[0][1], "after_reindex": rebuilt[0][1]}
print(json.dumps(out), flush=True)
