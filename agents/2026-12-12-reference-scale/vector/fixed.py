"""Hold 10,000 visible vectors fixed, vary only the hidden tail and graph."""

from __future__ import annotations

import ctypes
import hashlib
import json
import sqlite3
import struct
import sys
from pathlib import Path
from typing import LiteralString, cast

import psycopg
import sqlite_vec
from psycopg import sql
from recall import explain, queries, scores

FILES = 1000


def experiment(root: Path, schema: str) -> dict[str, list[list[int]]]:
    lib = ctypes.CDLL("libsqlite3.so.0")
    lib.bench_visits.restype = ctypes.c_int64
    source = "vec10m" if schema == "vecmem" else schema
    with psycopg.connect() as pg, sqlite3.connect(f"file:{root / source}.sqlite?mode=ro", uri=True) as db:
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        pg.execute(sql.SQL("SET search_path TO {},public").format(sql.Identifier(schema)))
        pg.execute("SET LOCAL hnsw.iterative_scan=relaxed_order")
        digest_row = pg.execute(
            "SELECT md5(string_agg(md5(vector_send(embedding)),'' ORDER BY id)) FROM chunks WHERE entry_id<1000"
        ).fetchone()
        assert digest_row is not None and digest_row[0] is not None
        digest = digest_row[0]
        result = {"pg": [], "lite": [], "walk": []}
        plans = {}
        for v in queries(8, root):
            literal = sql.Literal(json.dumps(v)).as_string() + "::vector"
            statements = {
                "pg": f"SELECT id,(embedding <=> {literal})+0 AS d FROM chunks "
                "WHERE entry_id<1000 ORDER BY d,id LIMIT 100",
                "lite": "SELECT id,vec_distance_cosine(embedding,?) AS d FROM chunks "
                "WHERE entry_id<1000 ORDER BY d,id LIMIT 100",
                "walk": f"SELECT id,embedding <=> {literal} AS d FROM chunks "
                "WHERE entry_id+0<1000 ORDER BY d LIMIT 100",
            }
            for name, command in statements.items():
                if name == "lite":
                    lib.bench_visits()
                    rows = db.execute(command, (struct.pack("<8f", *v),)).fetchall()
                    visits = lib.bench_visits()
                    assert visits == FILES * 10
                    plans[name] = {"visits": visits}
                else:
                    statement = cast("LiteralString", command)
                    if name not in plans:
                        plans[name] = explain(pg, statement)
                        assert plans[name]["graph"] == (name == "walk")
                    rows = pg.execute(statement).fetchall()
                order = [r[0] for r in sorted(rows, key=lambda x: (x[1], x[0]))]
                assert all(cid < FILES * 10 for cid in order)
                result[name].append(order)
        for name, orders in result.items():
            hits = [scores(x, y) for x, y in zip(orders, result["pg"], strict=True)]
            summary = {
                "schema": schema,
                "mode": name,
                "plan": plans[name],
                "vector_digest": digest,
                "n": len(orders),
                "entry": sum(e for _, e in hits),
                "chunk": sum(c for c, _ in hits),
                "ordered_top10": hashlib.sha256(json.dumps([o[:10] for o in orders]).encode()).hexdigest(),
            }
            sys.stdout.write(json.dumps(summary) + "\n")
        return result


def main(root: Path) -> None:
    smaller = experiment(root, "vec1m")
    larger = experiment(root, "vec10m")
    rebuilt = experiment(root, "vecmem")
    for label, a, b in (("hidden_tail", smaller, larger), ("same_inputs", larger, rebuilt)):
        for mode in a:
            diffs = sum(x[:10] != y[:10] for x, y in zip(a[mode], b[mode], strict=True))
            if mode != "walk":
                assert diffs == 0
            sys.stdout.write(json.dumps({"mode": mode, "contrast": label, "different_top10": diffs}) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
