"""Replay the captured vector SQL and compare against an independent exact scan."""

from __future__ import annotations

import argparse
import ctypes
import json
import random
import re
import sqlite3
import struct
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any, LiteralString, cast

import psycopg
import sqlite_vec
from psycopg import sql

ROOT = Path(__file__).parent
N = 32
DEPTH = 100
K = 10
SHARES = {1: "/v/v/v/v", 10: "/v/v/v", 100: "/v/v", 500: "/v"}
EXACT = """
SELECT id, (embedding <=> {vector}) + 0 AS distance FROM chunks
WHERE embedding IS NOT NULL AND entry_id % 1000 < {share}
ORDER BY distance, id LIMIT 100"""
WALK = """
SELECT id, embedding <=> {vector} AS distance FROM chunks
WHERE embedding IS NOT NULL AND entry_id % 1000 < {share}
ORDER BY distance LIMIT 100"""
SETTINGS: dict[str, list[LiteralString]] = {
    "probe": [],
    "off": ["SET LOCAL hnsw.iterative_scan = off"],
    "larger": [
        "SET LOCAL work_mem = '64MB'",
        "SET LOCAL hnsw.max_scan_tuples = 500000",
        "SET LOCAL hnsw.ef_search = 200",
    ],
}


def queries(dims: int, root: Path) -> list[list[float]]:
    if dims == 256:
        return json.loads((root / "model_queries.json").read_text())
    rng = random.Random(9604)
    return [[rng.uniform(-1, 1) for _ in range(dims)] for _ in range(N)]


def capture(engine: str) -> dict[str, Any]:
    for row in (ROOT / "statements.jsonl").read_text().splitlines():
        statement = json.loads(row)
        if statement["engine"] == engine:
            return statement
    raise ValueError(engine)


def binds(statement: dict[str, Any], share: int, vector: Any) -> list[Any]:
    return [vector, *[x.replace("/pub", SHARES[share]) if isinstance(x, str) else x for x in statement["binds"][1:]]]


def pg_sql(statement: dict[str, Any], share: int, q: list[float], mode: str) -> LiteralString:
    """Trust the captured fixture SQL. Quote every substituted value with psycopg."""
    vector = sql.Literal(json.dumps(q)).as_string() + "::vector"
    if mode == "current":
        args = binds(statement, share, None)
        args = [vector, *[sql.Literal(v).as_string() for v in args[1:]]]
        rendered = re.sub(r"\$(\d+)", lambda m: args[int(m[1]) - 1], statement["sql"])
        return cast("LiteralString", rendered)
    template = EXACT if mode == "exact" else WALK
    return cast("LiteralString", template.format(vector=vector, share=share))


def nodes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [plan, *(n for child in plan.get("Plans", []) for n in nodes(child))]


def explain(pg: psycopg.Connection, command: LiteralString) -> dict[str, Any]:
    row = pg.execute("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + command).fetchone()
    assert row is not None
    raw = row[0][0]["Plan"]
    all_nodes = nodes(raw)
    scans = []
    for node in all_nodes:
        table = node.get("Relation Name")
        if table is not None:
            loops = node["Actual Loops"]
            rows = node["Actual Rows"] * loops
            removed = node.get("Rows Removed by Filter", 0) * loops
            scans.append({"table": table, "out": rows, "removed": removed, "loops": loops})
    return {
        "tree": [t["Node Type"] + " " + t.get("Index Name", "") for t in all_nodes],
        "graph": any(t.get("Index Name") == "ix_vfs_chunks_embedding" for t in all_nodes),
        "scans": scans,
        "blocks": raw["Shared Hit Blocks"] + raw["Shared Read Blocks"],
    }


def ranked(rows: list[Any], share: int) -> list[int]:
    assert len(rows) <= DEPTH
    order = [x[0] for x in sorted(rows, key=lambda x: (x[1], x[0]))]
    assert len(set(order)) == len(order)
    assert all((cid // 10) % 1000 < share for cid in order)
    return order


def scores(order: list[int], gold: list[int]) -> tuple[int, int]:
    entries = list(dict.fromkeys(c // 10 for c in order))[:K]
    truth = list(dict.fromkeys(c // 10 for c in gold))[:K]
    assert len(truth) == K
    return len(set(gold[:K]).intersection(order[:K])), len(set(truth).intersection(entries))


def summarize(elapsed: list[float], found: list[list[int]], truth: list[list[int]]) -> dict[str, Any]:
    sizes = [len(r) for r in found]
    hits = [scores(x, y) for x, y in zip(found, truth, strict=True)]
    entries = [len({c // 10 for c in r}) for r in found]
    return {
        "entries_under_ten": sum(e < K for e in entries),
        "full_but_missed": sum(size == DEPTH and hit[1] < K for size, hit in zip(sizes, hits, strict=True)),
        "n": len(hits),
        "window": [min(sizes), median(sizes), max(sizes)],
        "short_windows": sum(s < DEPTH for s in sizes),
        "under_ten": sum(s < K for s in sizes),
        "ms": round(1000 * median(elapsed), 3),
        "chunk": sum(c for c, e in hits),
        "entry": sum(e for c, e in hits),
        "entry_hist": dict(sorted(Counter(e for c, e in hits).items())),
    }


def report(result: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(result) + "\n")
    sys.stdout.flush()


def postgres(schema: str, mode: str, share: int, goldfile: Path) -> None:
    statement = capture("pg")
    with psycopg.connect() as pg:
        pg.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        for setting in [*statement["prelude"], *SETTINGS.get(mode, [])]:
            pg.execute(cast("LiteralString", setting))
        dimension = pg.execute("SELECT vector_dims(embedding) FROM chunks LIMIT 1").fetchone()
        assert dimension is not None
        dims = dimension[0]
        q = queries(dims, goldfile.parent)
        plan = explain(pg, pg_sql(statement, share, q[0], mode))
        if mode == "exact":
            assert not plan["graph"], plan
        if mode in SETTINGS:
            assert plan["graph"], plan
        elapsed = []
        found = []
        for v in q:
            command = pg_sql(statement, share, v, mode)
            t = perf_counter()
            rows = pg.execute(command).fetchall()
            elapsed.append(perf_counter() - t)
            found.append(ranked(rows, share))
        if mode == "exact":
            assert all(len(r) == DEPTH for r in found)
            goldfile.write_text(json.dumps(found))
        truth = json.loads(goldfile.read_text())
        result = summarize(elapsed, found, truth)
        report({"schema": schema, "mode": mode, "share": share, "plan": plan, **result})


def sqlite(schema: str, share: int, root: Path, goldfile: Path) -> None:
    statement = capture("lite")
    command = statement["sql"]
    lib = ctypes.CDLL("libsqlite3.so.0")
    lib.bench_visits.restype = lib.bench_statements.restype = ctypes.c_int64
    with sqlite3.connect(f"file:{root / schema}.sqlite?mode=ro", uri=True) as db:
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        dims = db.execute("SELECT length(embedding)/4 FROM chunks LIMIT 1").fetchone()[0]
        args = [binds(statement, share, struct.pack(f"<{dims}f", *v)) for v in queries(dims, goldfile.parent)]
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + command, args[0])]
        scored = 0

        def observed(blob: bytes) -> bytes:
            nonlocal scored
            scored += 1
            return blob

        db.create_function("observed", 1, observed)
        measured = command.replace(
            "vec_distance_cosine(vfs_chunks.embedding,", "vec_distance_cosine(observed(vfs_chunks.embedding),"
        )
        checked = ranked(db.execute(measured, args[0]).fetchall(), share)
        elapsed = []
        found = []
        visits = []
        for params in args:
            lib.bench_visits()
            lib.bench_statements()
            t = perf_counter()
            rows = db.execute(command, params).fetchall()
            elapsed.append(perf_counter() - t)
            visits.append(lib.bench_visits())
            assert lib.bench_statements() == 1
            found.append(ranked(rows, share))
        assert found[0] == checked
        assert len(set(visits)) == 1
        assert all(len(r) == DEPTH for r in found)
        truth = json.loads(goldfile.read_text())
        result = summarize(elapsed, found, truth)
        report(
            {
                "schema": schema,
                "mode": "sqlite",
                "share": share,
                "plan": plan,
                "visits": visits[0],
                "cosines": scored,
                **result,
            }
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("schema")
    parser.add_argument("mode", nargs="+", choices=["exact", "current", "sqlite", *SETTINGS])
    args = parser.parse_args()
    for mode in args.mode:
        for share in SHARES:
            goldfile = args.root / f"{args.schema}-{share}.json"
            if mode == "sqlite":
                sqlite(args.schema, share, args.root, goldfile)
            else:
                postgres(args.schema, mode, share, goldfile)


if __name__ == "__main__":
    main()
