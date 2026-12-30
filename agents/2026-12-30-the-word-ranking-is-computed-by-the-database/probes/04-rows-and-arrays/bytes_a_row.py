"""What one row a posting and one array row a block weigh in Postgres, table and index apart.

    bytes_a_row.py VERSION SCHEMA
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import connect
version, schema = int(sys.argv[1]), sys.argv[2]; conn = connect(version, schema)
for table, count in (("rows", "count(*)"), ("arrays", "sum(cardinality(chunks))")):
    if conn.execute("select to_regclass(%s)", (f"{schema}.{table}",)).fetchone()[0] is None: print(json.dumps({"schema": schema, "missing": table})); continue
    cols = [(c, t) for c, t in conn.execute("select attname, format_type(atttypid, atttypmod) from pg_attribute where attrelid = %s::regclass and attnum > 0 and not attisdropped order by attnum", (f"{schema}.{table}",)).fetchall()]
    postings = int(conn.execute(f"select {count} from {schema}.{table}").fetchone()[0]); heap, whole = conn.execute("select pg_relation_size(%s), pg_total_relation_size(%s)", (f"{schema}.{table}",) * 2).fetchone()
    print(json.dumps({"pg": version, "schema": schema, "table": table, "columns": cols, "postings": postings, "heap_bytes_a_posting": round(heap / postings, 1), "bytes_a_posting_with_index": round(whole / postings, 1)}), flush=True)
