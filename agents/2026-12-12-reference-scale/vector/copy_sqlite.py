"""Stream the pgvector bytes into a new SQLite scratch database."""

from __future__ import annotations

import sqlite3
import sys
from array import array
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
from psycopg import sql

if TYPE_CHECKING:
    from collections.abc import Iterator


def vectors(pg: psycopg.Connection) -> Iterator[tuple[int, int, bytes]]:
    statement = "COPY (SELECT id, entry_id, embedding FROM chunks) TO STDOUT (FORMAT binary)"
    with pg.cursor().copy(statement) as rows:
        for key, owner, embedding in rows.rows():
            values = array("f")
            values.frombytes(embedding[4:])
            values.byteswap()
            yield int.from_bytes(key), int.from_bytes(owner), values.tobytes()


def main(schema: str, target: str) -> None:
    with psycopg.connect() as pg, sqlite3.connect(target) as db:
        pg.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        db.execute("PRAGMA cache_size=-32000")
        db.execute("CREATE TABLE entries(entry_id integer PRIMARY KEY, bucket int, chunked bool, kind text)")
        with pg.cursor(name="entries") as cur:
            cur.execute("SELECT entry_id, bucket, chunked, kind FROM entries")
            db.executemany("INSERT INTO entries VALUES(?,?,?,?)", cur)
        db.execute("CREATE INDEX entry_rights ON entries(bucket, entry_id)")
        db.execute("CREATE TABLE chunks(id integer PRIMARY KEY, entry_id int, embedding blob)")
        db.executemany("INSERT INTO chunks VALUES(?,?,?)", vectors(pg))
        db.execute("CREATE INDEX chunk_owner ON chunks(entry_id)")
        rights = (Path(__file__).with_name("ddl") / "rights.sql").read_text()
        db.executescript(rights.replace('COLLATE "C"', "COLLATE BINARY"))
        db.execute("ANALYZE")
        summary = db.execute("SELECT count(*), min(id), max(id), min(length(embedding)) FROM chunks").fetchone()
        sys.stdout.write(f"{schema} {summary}\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
