"""Load a made corpus into another engine as documents and build its BM25 index, with the time and the bytes.

    load_documents.py ENGINE CORPUS SCHEMA      a ParadeDB schema that ends in _by_folder has its index partitioned by folder
"""
import json, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from engines import BY_FOLDER, COLUMNS, DOC_TEXT, DOC_VECTOR, INDEX, opened
from common import SCRATCH
engine, corpus, schema = sys.argv[1:4]; conn = opened(engine)
conn.execute(f"drop schema if exists {schema} cascade; create schema {schema}"); conn = opened(engine, schema)
conn.execute(f"create {"" if engine == "newest" else "unlogged "}table docs (chunk int not null, folder int not null, {'body bm25vector' if engine == 'vectorchord' else COLUMNS}) {'with (autovacuum_enabled = off)' if engine == 'newest' else ''}")
if engine != "vectorchord": conn.execute(DOC_VECTOR if engine == "newest" else DOC_TEXT)
t = time.time(); made = subprocess.Popen([str(SCRATCH / "cargo2/release/as-documents"), str(SCRATCH / "c" / corpus), "counts" if engine == "vectorchord" else "columns"], stdout=subprocess.PIPE)
with conn.cursor().copy("copy docs from stdin") as copy:
    while data := made.stdout.read(1 << 20): copy.write(data)
if engine != "paradedb": conn.execute("create unique index docs_key on docs (chunk)"); conn.execute("create index docs_folder on docs (folder)")  # ParadeDB holds both in its own index
conn.execute("vacuum analyze docs"); loaded = time.time() - t
t = time.time(); conn.execute(BY_FOLDER if schema.endswith("_by_folder") else INDEX[engine]); built = time.time() - t; engine == "newest" or conn.execute("vacuum analyze docs")  # vacuum_and_lengths.py says why
size = lambda x: round(conn.execute(f"select pg_relation_size('{x}')").fetchone()[0] / 1e6, 1)
print(json.dumps({"engine": engine + (", by folder" if schema.endswith("_by_folder") else ""), "corpus": corpus, "chunks": conn.execute("select count(*) from docs").fetchone()[0], "load_s": round(loaded, 1), "build_s": round(built, 1), "table_mb": size("docs"), "index_mb": size("docs_bm25")}), flush=True)
