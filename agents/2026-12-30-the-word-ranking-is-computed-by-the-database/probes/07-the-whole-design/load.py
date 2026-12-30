"""Load what `from-index` wrote into one schema: the new shape and today's blocks, with the bytes each takes.

    load.py VERSION DIR SCHEMA
"""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from common import SCRATCH, connect

def load(version: int, source: Path, schema: str) -> dict[str, object]:
    conn = connect(version)
    conn.execute(f"drop schema if exists {schema} cascade"); conn.execute(f"create schema {schema}"); conn.execute(f"set search_path = {schema}, public")
    conn.execute((HERE / "tables.sql").read_text())
    conn.execute('create unlogged table blocks (epoch int, term varchar(64) collate "C", block_no int, doc_count int, doc_ids bytea, tfs bytea, dls bytea, primary key (epoch, term, block_no))')
    out: dict[str, object] = {}
    for name in ("segments", "ranges", "dead", "files", "heavy", "light", "blocks"):
        t = time.time()
        with conn.cursor().copy(f"copy {name} from stdin (format binary)") as copy, open(source / f"{name}.copy", "rb") as f:
            while data := f.read(1 << 20): copy.write(data)
        conn.execute(f"vacuum analyze {name}")
        rows = conn.execute(f"select count(*) from {name}").fetchone()[0]
        size, index = conn.execute(f"select pg_table_size('{name}'), pg_indexes_size('{name}')").fetchone()
        out[name] = {"rows": rows, "table_mb": round(size / 1e6, 1), "index_mb": round(index / 1e6, 1), "load_s": round(time.time() - t, 1)}
    conn.execute((HERE / "rank_words.sql").read_text())
    return out

if __name__ == "__main__":
    print(json.dumps({"pg": int(sys.argv[1]), "schema": sys.argv[3], **load(int(sys.argv[1]), SCRATCH / sys.argv[2], sys.argv[3])}))
