"""Probe: the vector statement as built against two inner-by-distance shapes, per Postgres version.

One store of *files* synthetic one-chunk files, one in ten a ``.md``,
written, rebuilt and analyzed. For *queries* random queries, a plain
search and one scoped to ``ext=("md",)`` (a filter above the index walk
that removes nine rows in ten) are run through the ``search`` verb; each
vector statement is captured and re-run three ways under the leg's
prelude: as built (``ORDER BY distance, id LIMIT k``); ``ties``, the
statement ordered by distance alone with ``FETCH FIRST k ROWS WITH
TIES`` inside an outer ``ORDER BY distance, chunk_id LIMIT k``; and
``limit``, the same with a plain inner ``LIMIT k``. Per shape it prints
how many statements each variant planned through the HNSW index, the
rows its chunk scans read summed, and how many statements returned
exactly the rows and order of the statement as built. Run from the
repository root with the server's URL in ``VFS_TEST_POSTGRES_URL``::

    PYTHONPATH=. uv run python agents/<this directory>/probe-02-the-inner-shape-against-today.py 20000 50
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import sys
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import event
from tests.support.partial_callers import SYSTEM
from tests.support.server_schemas import server_storage

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.dialects import chunked

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

URL_VAR: Final = "VFS_TEST_POSTGRES_URL"
INDEX: Final = "ix_vfs_chunks_embedding"
WORDS: Final = [f"w{n:03d}" for n in range(600)]
SHAPES: Final[dict[str, dict[str, Any]]] = {"plain": {}, "ext_md": {"ext": ("md",)}}
TAIL: Final = re.compile(r"ORDER BY distance, (\S+)\s+LIMIT (\$\d+)::INTEGER\s*$")


def variants(statement: str) -> dict[str, str]:
    found = TAIL.search(statement)
    assert found is not None, statement[-200:]
    head, limit = statement[: found.start()], found.group(2)
    outer = f") AS nearest ORDER BY distance, chunk_id LIMIT {limit}"
    return {
        "as_built": statement,
        "ties": f"SELECT * FROM ({head}ORDER BY distance FETCH FIRST {limit} ROWS WITH TIES{outer}",
        "limit": f"SELECT * FROM ({head}ORDER BY distance LIMIT {limit}{outer}",
    }


def chunk_rows(node: dict[str, Any]) -> float:
    own = 0.0
    if node.get("Relation Name") == "vfs_chunks" or node.get("Index Name") == INDEX:
        own = node["Actual Rows"] * node["Actual Loops"] + node.get("Rows Removed by Filter", 0)
    return own + sum(chunk_rows(child) for child in node.get("Plans", ()))


async def run(storage: DatabaseStorage, settings: list[str], statement: str, parameters: Any) -> tuple[bool, float, list]:
    async with storage._host.engine.begin() as conn:
        for setting in settings:
            await conn.exec_driver_sql(setting)
        raw = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + statement, parameters)).scalar_one()
        rows = [tuple(row[:2]) for row in (await conn.exec_driver_sql(statement, parameters)).all()]
    plan = (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
    return INDEX in json.dumps(plan), chunk_rows(plan), rows


async def main(files: int, queries: int) -> None:
    rng = random.Random(7)
    async with server_storage(URL_VAR, embedder=HashEmbeddingProvider()) as storage:
        entries = [
            Entry(
                path=Path(f"/d{n % 100:02d}/f{n}.{'md' if n % 10 == 0 else 'txt'}"),
                content=" ".join(rng.choices(WORDS, k=12)) + "\n",
            )
            for n in range(files)
        ]
        for batch in chunked(entries, 5000):
            assert (await storage.write(entries=list(batch), parents=True, authority=SYSTEM)).success is True
        assert (await storage.rebuild()).success is True
        async with storage._host.engine.begin() as conn:
            await conn.exec_driver_sql("ANALYZE")
            version = (await conn.exec_driver_sql("SHOW server_version")).scalar_one()
        asked = random.Random(11)
        for name, options in SHAPES.items():
            tally = {key: {"hnsw": 0, "chunk_rows_read": 0.0, "same_as_built": 0} for key in ("as_built", "ties", "limit")}
            statements = 0
            for _ in range(queries):
                captured: list[tuple[str, Any]] = []
                settings: list[str] = []

                def capture(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
                    if "<=>" in statement:
                        captured.append((statement, parameters))
                    elif statement.startswith("SET LOCAL") and statement not in settings:
                        settings.append(statement)

                sync = storage._host.engine.sync_engine
                event.listen(sync, "before_cursor_execute", capture)
                await storage.search(query=" ".join(asked.choices(WORDS, k=4)), limit=10, **options)
                event.remove(sync, "before_cursor_execute", capture)
                for statement, parameters in captured:
                    statements += 1
                    built: list | None = None
                    for key, variant in variants(statement).items():
                        hnsw, read, rows = await run(storage, settings, variant, parameters)
                        built = rows if built is None else built
                        tally[key]["hnsw"] += hnsw
                        tally[key]["chunk_rows_read"] += read
                        tally[key]["same_as_built"] += rows == built
            out = {"server": version.split()[0], "files": files, "shape": name, "statements": statements, **tally}
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 20000, int(sys.argv[2]) if len(sys.argv) > 2 else 50))
