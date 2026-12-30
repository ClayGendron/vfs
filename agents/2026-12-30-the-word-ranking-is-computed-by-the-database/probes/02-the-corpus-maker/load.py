"""Load one made corpus into a schema of its own: every stored shape, with the bytes each takes.

    load.py VERSION CORPUS_DIR SCHEMA [shapes]
"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH, connect

version, corpus, schema = int(sys.argv[1]), SCRATCH / "c" / sys.argv[2], sys.argv[3]
shapes = (sys.argv[4] if len(sys.argv) > 4 else "blocks,df,rows,arrays,heavy,ranges").split(",")
DDL = {
    "blocks": 'epoch int, term varchar(64) collate "C", block_no int, doc_count int, doc_ids bytea, tfs bytea, dls bytea, primary key (epoch, term, block_no)',
    "df": 'term varchar(64) collate "C" primary key, df int, idf float8, blocks bytea',
    "rows": "term_id int, chunk int, tf int2, dl int2",
    "arrays": "term_id int, block_no int, first int, last int, chunks int[], tfs int2[], dls int2[], primary key (term_id, block_no)",
    "heavy": "term_id int, range_no int, df int, top real, held sparsevec(16000), primary key (term_id, range_no)",
    "ranges": "range_no int primary key, n int, total_dl bigint, dls vector(16000)",
}
conn = connect(version)
conn.execute(f"create schema if not exists {schema}")
conn.execute(f"set search_path = {schema}, public")
conn.execute("set maintenance_work_mem = '1GB'")
out = {}
for shape in shapes:
    t = time.time()
    conn.execute(f"drop table if exists {shape}")
    conn.execute(f"create unlogged table {shape} ({DDL[shape]})")
    with conn.cursor().copy(f"copy {shape} from stdin (format binary)") as copy, open(corpus / f"{shape}.copy", "rb") as f:
        while data := f.read(1 << 20):
            copy.write(data)
    if shape == "rows":
        conn.execute("create unique index rows_key on rows (term_id, chunk) include (tf, dl)")
    conn.execute(f"vacuum analyze {shape}")
    heap, whole = conn.execute(f"select pg_table_size('{shape}'), pg_total_relation_size('{shape}')").fetchone()
    out[shape] = {"rows": conn.execute(f"select count(*) from {shape}").fetchone()[0], "table_mb": round(heap / 1e6, 1), "with_indexes_mb": round(whole / 1e6, 1), "load_s": round(time.time() - t, 1)}
print(json.dumps({"version": version, "schema": schema, **out}))
