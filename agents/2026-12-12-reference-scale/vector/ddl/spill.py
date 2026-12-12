"""Compare graph construction on the same warm 100k vectors under two memory settings."""

from __future__ import annotations

import json
import sys
from time import perf_counter
from typing import LiteralString, cast
from uuid import uuid4

import psycopg

ROWS = 100_000
REPORT = """
SELECT shared_blks_hit,shared_blks_read,shared_blks_dirtied,shared_blks_written,
       temp_blks_written,wal_bytes::bigint
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname=current_database()) AND query=%s
"""


def main(rows: int = ROWS) -> None:
    schema = "spill_" + uuid4().hex
    # DDL substitutions here are generated UUID identifiers and integers only.
    messages = []
    with psycopg.connect() as pg, pg.transaction(force_rollback=True):
        pg.add_notice_handler(lambda m: messages.append(m.message_primary))
        pg.execute(cast("LiteralString", f"CREATE SCHEMA {schema}"))
        pg.execute(cast("LiteralString", f"SET LOCAL search_path TO {schema},public"))
        pg.execute("SET LOCAL max_parallel_maintenance_workers TO 0")
        pg.execute(
            cast(
                "LiteralString",
                f"CREATE UNLOGGED TABLE sample AS SELECT * FROM vec1m.chunks WHERE id<{rows} ORDER BY id",
            )
        )
        for i, mb in enumerate((128, 16, 16, 128)):
            name = f"graph_{schema}_{i}"
            with pg.transaction(force_rollback=True):
                assert pg.execute("SELECT count(embedding) FROM sample").fetchone() == (rows,)
                pg.execute(cast("LiteralString", f"SET LOCAL maintenance_work_mem='{mb}MB'"))
                cmd = f"CREATE INDEX {name} ON sample USING hnsw (embedding vector_cosine_ops)"
                messages.clear()
                start = perf_counter()
                pg.execute(cast("LiteralString", cmd))
                ms = round(1000 * (perf_counter() - start), 2)
                report = pg.execute(REPORT, (cmd,)).fetchone()
                assert report is not None
                size_row = pg.execute("SELECT pg_relation_size(%s::regclass)", (name,)).fetchone()
                assert size_row is not None
                size = size_row[0]
                spill = any("graph no longer fits" in msg for msg in messages)
                if rows == ROWS:
                    assert spill == (mb == 16)
                record = {
                    "n": rows,
                    "mb": mb,
                    "ms": ms,
                    "bytes": size,
                    "messages": messages,
                    "hits": report[0],
                    "reads": report[1],
                    "dirtied": report[2],
                    "writes": report[3],
                    "temp_written": report[4],
                    "wal": report[5],
                }
                sys.stdout.write(json.dumps(record) + "\n")
                sys.stdout.flush()


if __name__ == "__main__":
    main()
