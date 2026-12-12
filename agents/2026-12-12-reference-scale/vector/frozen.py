"""Hold the authorized paths and chunks fixed while adding 900,000 hidden files."""

from __future__ import annotations

import ctypes
import hashlib
import json
import sqlite3
import struct
import sys
from array import array
from pathlib import Path
from time import perf_counter
from typing import Any, LiteralString, cast
from uuid import uuid4

import psycopg
import sqlite_vec
from eligible import eligible
from psycopg import sql
from recall import SHARES, K, N, binds, capture, explain, pg_sql, queries, ranked, report, summarize

FILES = 100_000
HIDE = """
SELECT entry_id, CASE WHEN entry_id < 100000 THEN bucket ELSE 999 END AS bucket, chunked, kind
FROM {table}
"""
PATHS = "SELECT entry_id,path FROM vfs_entries WHERE path>%s AND path<%s ORDER BY entry_id"


def prefix(pg: psycopg.Connection, db: sqlite3.Connection) -> str:
    # Compare every component of every vector in the original million, with its keys.
    source = "COPY (SELECT id,entry_id,embedding FROM chunks WHERE id<1000000 ORDER BY id) TO STDOUT (FORMAT binary)"
    digest = hashlib.sha256()
    seen = 0
    with pg.cursor().copy(source) as stream:
        lite = db.execute("SELECT id,entry_id,embedding FROM chunks WHERE id<1000000 ORDER BY id")
        for (key, owner, embedding), (cid, entry, blob) in zip(stream.rows(), lite, strict=True):
            v = array("f")
            v.frombytes(embedding[4:])
            v.byteswap()
            assert seen == cid == int.from_bytes(key)
            assert seen // 10 == entry == int.from_bytes(owner)
            assert v.tobytes() == blob
            digest.update(blob)
            seen += 1
    assert seen == FILES * 10
    return digest.hexdigest()


def project(pg: psycopg.Connection, db: sqlite3.Connection) -> None:
    rights = (Path(__file__).with_name("ddl") / "rights.sql").read_text()
    name = sql.Identifier("freeze_" + uuid4().hex)
    pg.execute(sql.SQL("CREATE SCHEMA {}").format(name))
    pg.execute(sql.SQL("SET LOCAL search_path TO {},vecmem,vec10m,public").format(name))
    pg.execute(sql.SQL("CREATE UNLOGGED TABLE entries AS " + HIDE).format(table=sql.Identifier("vec10m", "entries")))
    pg.execute(cast("LiteralString", rights))

    db.execute("PRAGMA temp_store=FILE")
    db.execute("CREATE TEMP TABLE entries AS " + HIDE.format(table="main.entries"))
    script = (
        rights.replace('COLLATE "C"', "COLLATE BINARY")
        .replace("CREATE TABLE vfs_entries", "CREATE TEMP TABLE vfs_entries")
        .replace("INDEX entry_", "INDEX temp.entry_")
        .replace("CREATE VIEW vfs_chunks AS SELECT * FROM chunks;", "")
        .replace("ANALYZE vfs_entries", "ANALYZE temp.vfs_entries")
    )
    db.executescript(script)


def measure(
    pg: psycopg.Connection, db: sqlite3.Connection, engine: str, mode: str, share: int, root: Path
) -> dict[str, Any]:
    source = capture(engine)
    truth = json.loads((root / f"vec1m-{share}.json").read_text())
    status = ctypes.CDLL("libsqlite3.so.0")
    status.bench_visits.restype = status.bench_statements.restype = ctypes.c_int64
    elapsed, found = [], []
    plan = None
    visits = set()
    for v in queries(8, root):
        if engine == "pg":
            if mode == "current":
                statement = pg_sql(source, share, v, mode)
            else:
                query = sql.Literal(json.dumps(v)).as_string() + "::vector"
                statement = cast("LiteralString", eligible(engine, SHARES[share], query))
            if plan is None:
                plan = explain(pg, statement)
                if mode == "eligible":
                    assert not plan["graph"]
                visits.add(sum(scan["out"] + scan["removed"] for scan in plan["scans"]))
            start = perf_counter()
            rows = pg.execute(statement).fetchall()
            elapsed.append(perf_counter() - start)
        else:
            blob = struct.pack("<8f", *v)
            args = binds(source, share, blob) if mode == "current" else [blob]
            command = source["sql"] if mode == "current" else eligible(engine, SHARES[share], "?")
            if plan is None:
                plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + command, args)]
            status.bench_visits()
            status.bench_statements()
            start = perf_counter()
            rows = db.execute(command, args).fetchall()
            elapsed.append(perf_counter() - start)
            visits.add(status.bench_visits())
            assert status.bench_statements() == 1
        order = ranked(rows, share)
        assert all(cid < FILES * 10 for cid in order)
        found.append(order)
    assert len(visits) == 1
    result = summarize(elapsed, found, truth)
    if mode == "eligible" or engine == "lite":
        assert result["entry"] == result["chunk"] == N * K
    digest = hashlib.sha256(json.dumps([x[:K] for x in found]).encode()).hexdigest()
    return {
        "engine": engine,
        "mode": mode,
        "share": share,
        "plan": plan,
        "visits": visits.pop(),
        "ordered_top10": digest,
        **result,
    }


def run(root: Path, large: bool) -> dict[int, tuple[str, str]]:
    scale = "vec10m" if large else "vec1m"
    visible = {}
    with (
        psycopg.connect() as pg,
        pg.transaction(force_rollback=True),
        sqlite3.connect(f"file:{root / scale}.sqlite?mode=ro", uri=True) as db,
    ):
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        pg.execute("SET LOCAL search_path TO vec1m,public")
        if large:
            project(pg, db)
        for command in capture("pg")["prelude"]:
            pg.execute(command)
        vectors = prefix(pg, db)
        for share, folder in SHARES.items():
            bounds = (folder + "/", folder + "0")
            paths = pg.execute(PATHS, bounds).fetchall()
            assert [r[0] for r in paths] == [i for i in range(FILES) if i % 1000 < share]
            assert paths == db.execute(PATHS.replace("%s", "?"), bounds).fetchall()
            names = hashlib.sha256(json.dumps(paths).encode()).hexdigest()
            visible[share] = (vectors, names)
            for engine in ("pg", "lite"):
                for mode in ("current", "eligible"):
                    result = measure(pg, db, engine, mode, share, root)
                    report({"files": FILES * (10 if large else 1), "vectors": vectors, "paths": names, **result})
    return visible


if __name__ == "__main__":
    output = Path(sys.argv[1])
    smaller = run(output, False)
    larger = run(output, True)
    assert smaller == larger
