"""Check sqlite-vec against a second exact SQLite shape and Rust on the model vectors."""

from __future__ import annotations

import json
import math
import sqlite3
import struct
import sys
from pathlib import Path

import psycopg
import sqlite_vec
from recall import SHARES, binds, capture, queries, ranked, scores

from vfs.models.vector import cosine_topk

ORACLE = """
SELECT id,vec_distance_cosine(embedding,?) AS d FROM chunks
WHERE entry_id%1000<? ORDER BY d,id LIMIT 100"""


def distance(q: bytes, x: bytes) -> float:
    a, b = struct.unpack("<256f", q), struct.unpack("<256f", x)
    return 1 - math.sumprod(a, b) / (math.hypot(*a) * math.hypot(*b))


def compare(root: Path) -> None:
    st = capture("lite")
    with sqlite3.connect(f"file:{root}/model.sqlite?mode=ro", uri=True) as db, psycopg.connect() as pg:
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        for share in SHARES:
            gold = json.loads((root / f"model-{share}.json").read_text())
            visible = list(db.execute("SELECT id,embedding FROM chunks WHERE entry_id%1000<? ORDER BY id", (share,)))
            ids = [r[0] for r in visible]
            vectors = b"".join(r[1] for r in visible)
            blobs = dict(visible)
            differences = []
            rust_hits = []
            for i, v in enumerate(queries(256, root)):
                packed = struct.pack("<256f", *v)
                captured = ranked(db.execute(st["sql"], binds(st, share, packed)).fetchall(), share)
                oracle = ranked(db.execute(ORACLE, (packed, share)).fetchall(), share)
                assert captured == oracle
                rust = [key for key, _ in cosine_topk(v, ids, vectors, 100)]
                rust_hits.append(scores(rust, gold[i]))
                if set(gold[i][:10]) == set(oracle[:10]):
                    continue
                disputed = sorted(set(gold[i][:10]) ^ set(oracle[:10]))
                witness = []
                for key in disputed:
                    lite_d = db.execute("SELECT vec_distance_cosine(?,?)", (blobs[key], packed)).fetchone()[0]
                    pg_dist = pg.execute(
                        "SELECT embedding <=> %s::vector FROM model.chunks WHERE entry_id=%s AND id=%s",
                        (json.dumps(v), key // 10, key),
                    ).fetchone()
                    assert pg_dist is not None
                    pg_d = pg_dist[0]
                    witness.append({"id": key, "lite": lite_d, "pg": pg_d, "double": distance(packed, blobs[key])})
                differences.append({"index": i, "edge": witness})
            result = {
                "share": share,
                "differences": differences,
                "sqlite_exact_checks": len(gold),
                "rust_pg_chunk": sum(c for c, e in rust_hits),
                "rust_pg_entry": sum(e for c, e in rust_hits),
            }
            sys.stdout.write(json.dumps(result) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
