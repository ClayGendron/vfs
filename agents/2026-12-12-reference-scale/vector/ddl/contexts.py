"""Sample the server's own HNSW scan allocation as an ordered cursor advances."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import LiteralString

import psycopg
from ddl.settings import combinations
from psycopg import sql
from recall import DEPTH, capture, pg_sql, queries, report

ALLOCATIONS = """
SELECT total_bytes,used_bytes FROM pg_backend_memory_contexts
WHERE name='Hnsw scan temporary context'"""


def sample(root: Path, schema: str, share: int, mode: str, mb: int, settings: list[LiteralString]) -> None:
    statement = capture("pg")
    q = queries(8 if schema == "vec1m" else 256, root)[0]
    command = pg_sql(statement, share, q, "probe")
    with psycopg.connect() as pg:
        pg.execute(sql.SQL("SET search_path TO {},public").format(sql.Identifier(schema)))
        for setting in [*statement["prelude"], *settings]:
            pg.execute(setting)
        ordinary = pg.execute(command).fetchall()
        assert pg.execute(ALLOCATIONS).fetchall() == []
        plan = pg.execute("EXPLAIN DECLARE probe NO SCROLL CURSOR FOR " + command).fetchall()
        assert any("ix_vfs_chunks_embedding" in node[0] for node in plan)
        pg.execute("DECLARE measured NO SCROLL CURSOR FOR " + command)
        rows = []
        samples = []
        for _ in range(DEPTH + 1):
            row = pg.execute("FETCH FORWARD 1 FROM measured").fetchone()
            allocated = pg.execute(ALLOCATIONS).fetchall()
            assert len(allocated) == 1
            samples.append(allocated[0])
            if row is None:
                break
            rows.append(row)
        assert len(samples) == len(rows) + 1 and rows == ordinary
        pg.execute("CLOSE measured")
        assert pg.execute(ALLOCATIONS).fetchall() == []
        limit = mb * 1024 * 1024 + 256
        report(
            {
                "schema": schema,
                "share": share,
                "mode": mode,
                "rows": len(rows),
                "high_allocated": max(s[0] for s in samples),
                "high_used": max(s[1] for s in samples),
                "last_allocated": samples[-1][0],
                "last_used": samples[-1][1],
                "first_fetch_over": next((n for n, s in enumerate(samples, 1) if s[0] > limit), None),
                "threshold": limit,
                "samples": len(samples),
            }
        )


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    for name, memory, options in combinations():
        for graph, ratio in (("vec1m", 1), ("model", 1), ("model", 100)):
            sample(directory, graph, ratio, name, memory, options)
