"""Exact, visible-first alternative for this fixture's single-grant shape."""

from __future__ import annotations

import ctypes
import json
import sqlite3
import struct
import sys
from pathlib import Path
from time import perf_counter
from typing import LiteralString, cast

import psycopg
import sqlite_vec
from psycopg import sql
from recall import SHARES, explain, queries, ranked, scores


def eligible(engine: str, root: str, vector: str) -> str:
    # Single-grant specialization. No pending relabel, one member, one owner arm.
    scope = f"(path='{root}' OR (path>'{root}/' AND path<'{root}0'))"
    pieces = [
        ("entry_level", "everyone_level>=2"),
        ("entry_path", f"everyone_level<2 AND path='{root}'"),
        ("entry_path", f"everyone_level<2 AND path>'{root}/' AND path<'{root}0'"),
        ("entry_owner", f"everyone_level<2 AND owner_id='bob' AND NOT {scope}"),
    ]
    arms = []
    for index, term in pieces:
        hint = f" INDEXED BY {index}" if engine == "lite" else ""
        arms.append(f"""
            SELECT entry_id FROM vfs_entries{hint} WHERE ({term})
            AND chunked AND deleted_at IS NULL AND kind IN ('file','chunk','version')
            AND path!='/.vfs' AND NOT (path>'/.vfs/' AND path<'/.vfs0')
        """)
    visible = "WITH visible AS MATERIALIZED (" + " UNION ALL ".join(arms) + ")"
    if engine == "lite":
        return (
            visible
            + """
            SELECT c.id,vec_distance_cosine(c.embedding,?) AS distance
            FROM visible CROSS JOIN chunks c ON c.entry_id=visible.entry_id
            WHERE c.embedding IS NOT NULL ORDER BY distance,c.id LIMIT 100"""
        )
    return (
        visible
        + f"""
        SELECT c.id,(c.embedding <=> {vector}) + 0 AS distance FROM visible
        CROSS JOIN LATERAL (
          SELECT id,embedding FROM chunks WHERE entry_id=visible.entry_id AND embedding IS NOT NULL OFFSET 0
        ) c ORDER BY distance,c.id LIMIT 100"""
    )


def replay(schema: str, root: Path, share: int) -> None:
    lib = ctypes.CDLL("libsqlite3.so.0")
    lib.bench_visits.restype = lib.bench_statements.restype = ctypes.c_int64
    gold = json.loads((root / f"{schema}-{share}.json").read_text())[0]
    with psycopg.connect() as pg, sqlite3.connect(f"file:{root / schema}.sqlite?mode=ro", uri=True) as db:
        pg.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        dimension = pg.execute("SELECT vector_dims(embedding) FROM chunks LIMIT 1").fetchone()
        assert dimension is not None
        dims = dimension[0]
        q = queries(dims, root)[0]
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        for engine in ("lite", "pg"):
            command = cast(
                "LiteralString", eligible(engine, SHARES[share], sql.Literal(json.dumps(q)).as_string() + "::vector")
            )
            if engine == "lite":
                args = (struct.pack(f"<{dims}f", *q),)
                plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + command, args)]
                lib.bench_visits()
                lib.bench_statements()
                start = perf_counter()
                rows = db.execute(command, args).fetchall()
                ms = (perf_counter() - start) * 1000
                visits = lib.bench_visits()
                assert lib.bench_statements() == 1
            else:
                plan = explain(pg, command)
                assert not plan["graph"]
                visits = sum(s["out"] + s["removed"] for s in plan["scans"])
                start = perf_counter()
                rows = pg.execute(command).fetchall()
                ms = (perf_counter() - start) * 1000
            result = ranked(rows, share)
            if dims == 8:
                assert result == gold
            chunk, entry = scores(result, gold)
            record = {
                "schema": schema,
                "engine": engine,
                "share": share,
                "plan": plan,
                "visits": visits,
                "n": 1,
                "ms": round(ms, 3),
                "chunk": chunk,
                "entry": entry,
            }
            sys.stdout.write(json.dumps(record) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    for part in SHARES:
        replay(sys.argv[2], Path(sys.argv[1]), part)
