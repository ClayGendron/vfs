"""What the new shape costs to store and to write against today's, on the real corpus, in logged tables; and the law it grows by.

    index_cost.py VERSION SCHEMA          SCHEMA was filled by probes/07-the-whole-design/load.py
"""
import json, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import SCRATCH, connect
version, schema = int(sys.argv[1]), sys.argv[2]
conn = connect(version, schema); conn.execute("drop schema if exists cost_logged cascade; create schema cost_logged")
one = lambda q, *a: conn.execute(q, a).fetchone()[0]
postings, chunks = one("select sum(doc_count) from blocks"), one("select sum(n) from ranges")
SHAPES = {
    "today": {"blocks": ('epoch int, term varchar(64) collate "C", block_no int, doc_count int, doc_ids bytea, tfs bytea, dls bytea, primary key (epoch, term, block_no)', f"select * from {schema}.blocks"),
              "df": ('epoch int, term varchar(64) collate "C", df int, idf float8, max_weight float8, blocks bytea, primary key (epoch, term)', f"select 1, term, sum(doc_count), 1.5::float8, 3.5::float8, string_agg('\\x0102030405060708090a'::bytea, ''::bytea) from {schema}.blocks group by term"),
              "docs": ("epoch int, chunk_id bigint, entry_id varchar(26) collate \"C\", dl int, primary key (epoch, chunk_id)", f"select 1, first_chunk + i, 'e' || lpad(first_chunk::text, 25, '0'), 240 from {schema}.files, generate_series(0, last_chunk - first_chunk) i"),
              "docs by file": None},
    "ranges": {"heavy": ('term varchar(64) collate "C", range_no int, df int, top real, held sparsevec(16000), primary key (term, range_no)', f"select * from {schema}.heavy"),
               "light": ('term varchar(64) collate "C", segment int, df int, chunks int[], packed int[], primary key (term, segment)', f"select * from {schema}.light"),
               "ranges": ("range_no int primary key, n int, total_dl bigint, dls halfvec(16000)", f"select * from {schema}.ranges"),
               "files": ('base boolean, path text collate "C", first_chunk int, last_chunk int, words_before bigint, words int, primary key (base, path, first_chunk) include (last_chunk, words_before, words)', f"select * from {schema}.files")}}
for shape, tables in SHAPES.items():
    whole = 0; out = {}; wal0 = one("select pg_current_wal_lsn()"); t = time.time()
    for name, spec in tables.items():
        if spec is None: conn.execute("create index docs_entry on cost_logged.docs (epoch, entry_id)"); continue
        conn.execute(f"create table cost_logged.{name} ({spec[0]})"); conn.execute(f"insert into cost_logged.{name} {spec[1]}")
    spent = time.time() - t; wal = one("select pg_wal_lsn_diff(pg_current_wal_lsn(), %s)::bigint", wal0)
    for name, spec in tables.items():
        if spec is None: continue
        conn.execute(f"vacuum cost_logged.{name}"); b = one(f"select pg_total_relation_size('cost_logged.{name}')"); whole += b
        out[name] = {"rows": one(f"select count(*) from cost_logged.{name}"), "mb": round(b / 1e6, 1)}
    print(json.dumps({"pg": version, "chunks": int(chunks), "postings": int(postings), "shape": shape, **out, "bytes_a_posting": round(whole / int(postings), 2), "wal_mb": round(int(wal) / 1e6), "write_s": round(spent, 1)}), flush=True)
heavy, light = conn.execute("select (select sum(df) from heavy), (select sum(df) from light)").fetchone()
per = {n: one(f"select pg_total_relation_size('cost_logged.{n}')") / int(c) for n, c in (("heavy", heavy), ("light", light))}
print(json.dumps({"bytes_a_posting_heavy": round(per["heavy"], 2), "bytes_a_posting_light": round(per["light"], 2), "heavy_share_of_postings": round(int(heavy) / int(postings), 3), "stored_as_is_of_held": conn.execute("select round(avg(pg_column_size(held)::numeric / (16 + 8 * df)), 3)::float8 from heavy").fetchone()[0]}))
conn.execute("drop schema cost_logged cascade")
