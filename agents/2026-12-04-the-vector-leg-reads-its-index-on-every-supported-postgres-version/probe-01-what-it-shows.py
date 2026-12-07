"""Probe: which plan each of the vector leg's own statements gets, per Postgres version.

One store of *files* synthetic one-chunk files under 100 directories,
written, rebuilt (HNSW index built), then analyzed. Each shape the
vector leg has is run through the ``search`` verb with a statement
listener on the engine; every statement that carries the ``<=>``
operator is captured with its parameters and re-run under
``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`` in a transaction that first
issues the leg's prelude and the partial caller's settings. Shapes: a
plain search, a narrow scope (one directory, the per-id-chunk path), a
wide scope (an unprunable glob, the fetch-then-filter path), each by the
system actor and by ``bob``, who reads half the directories under
posture ``none`` (one statement per visibility clause). A reference
statement, ``ORDER BY distance LIMIT 10`` on the chunk table alone,
shows whether the planner prefers the index at this size at all. Rows
and buffers are counted; no clock is read. Run from the repository root
with the server's URL in ``VFS_TEST_POSTGRES_URL``::

    PYTHONPATH=. uv run python agents/<this directory>/probe-01-what-it-shows.py 20000
"""

from __future__ import annotations

import asyncio
import json
import random
import sys
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import event
from tests.support.partial_callers import BOB, SYSTEM
from tests.support.server_schemas import server_storage

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.dialects import chunked

if TYPE_CHECKING:
    from vfs.authority import Authority
    from vfs.storage.backends.database import DatabaseStorage

URL_VAR: Final = "VFS_TEST_POSTGRES_URL"
INDEX: Final = "ix_vfs_chunks_embedding"
DIRECTORIES: Final = 100
WORDS: Final = [f"w{n:03d}" for n in range(600)]
QUERY: Final = "w010 w020 w030 w040"
SHAPES: Final[dict[str, dict[str, Any]]] = {
    "plain": {},
    "narrow": {"globs": ("/d08/**",)},
    "wide": {"ext": ("txt",)},
}
CALLERS: Final[dict[str, Authority]] = {"system": SYSTEM, "bob": BOB}


async def fill(storage: DatabaseStorage, files: int) -> None:
    """*files* one-chunk files, bob granted read on the even directories under posture ``none``."""
    rng = random.Random(7)
    entries = [
        Entry(path=Path(f"/d{n % DIRECTORIES:02d}/f{n}.txt"), content=" ".join(rng.choices(WORDS, k=12)) + "\n")
        for n in range(files)
    ]
    for batch in chunked(entries, 5000):
        assert (await storage.write(entries=list(batch), parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for n in range(0, DIRECTORIES, 2):
        granted = await storage.grant(path=Path(f"/d{n:02d}"), principal="bob", level="read", authority=SYSTEM)
        assert granted.success is True, granted.errors
    assert (await storage.rebuild()).success is True
    async with storage._host.engine.begin() as conn:
        await conn.exec_driver_sql("ANALYZE")


def walk(node: dict[str, Any]) -> list[dict[str, Any]]:
    return [node, *(found for child in node.get("Plans", ()) for found in walk(child))]


def collapsed(names: list[str]) -> list[str]:
    """*names* with each run of one name written once, with its count."""
    runs: list[list[Any]] = []
    for name in names:
        if runs and runs[-1][0] == name:
            runs[-1][1] += 1
        else:
            runs.append([name, 1])
    return [name if count == 1 else f"{name} x{count}" for name, count in runs]


def summary(plan: dict[str, Any]) -> dict[str, Any]:
    """What the plan read: its node chain, the chunk table's access, rows removed, sorts and buffers."""
    root = plan["Plan"]
    nodes = walk(root)
    chunk_scans = [node for node in nodes if node.get("Relation Name") == "vfs_chunks" or node.get("Index Name") == INDEX]
    return {
        "nodes": collapsed([node["Node Type"] + (f"({node['Index Name']})" if "Index Name" in node else "") for node in nodes]),
        "hnsw": any(node.get("Index Name") == INDEX for node in nodes),
        "chunk_rows_read": sum(
            node["Actual Rows"] * node["Actual Loops"] + node.get("Rows Removed by Filter", 0) for node in chunk_scans
        ),
        "rows_removed_by_filter": sum(node.get("Rows Removed by Filter", 0) for node in nodes),
        "rows_removed_by_join_filter": sum(node.get("Rows Removed by Join Filter", 0) for node in nodes),
        "sorts": [
            f"{node['Node Type']}:{node.get('Sort Method', node.get('Full-sort Groups', {}).get('Sort Methods Used'))}"
            + (" presorted=distance" if "Presorted Key" in node else "")
            for node in nodes
            if "Sort" in node["Node Type"]
        ],
        "rows_returned": root["Actual Rows"],
        "shared_buffers": root.get("Shared Hit Blocks", 0) + root.get("Shared Read Blocks", 0),
    }


async def explain(storage: DatabaseStorage, settings: list[str], statement: str, parameters: Any) -> dict[str, Any]:
    async with storage._host.engine.begin() as conn:
        for setting in settings:
            await conn.exec_driver_sql(setting)
        found = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters)).all()
    raw = found[0][0]
    return summary((json.loads(raw) if isinstance(raw, str) else raw)[0])


async def shape(storage: DatabaseStorage, caller: Authority, options: dict[str, Any]) -> list[dict[str, Any]]:
    captured: list[tuple[str, Any]] = []
    settings: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
        if "<=>" in statement:
            captured.append((statement, parameters))
        elif statement.startswith("SET LOCAL") and statement not in settings:
            settings.append(statement)

    sync = storage._host.engine.sync_engine
    event.listen(sync, "before_cursor_execute", capture)
    try:
        result = await storage.search(query=QUERY, limit=10, authority=caller, **options)
    finally:
        event.remove(sync, "before_cursor_execute", capture)
    assert result.success is True, result.errors
    report = []
    for statement, parameters in captured:
        planned = await explain(storage, settings, statement, parameters)
        planned["id_list"] = "vfs_entries.id IN" in statement
        planned["hits"] = len(result.observations)
        report.append(planned)
    return report


async def reference(storage: DatabaseStorage) -> dict[str, Any]:
    """The chunk table alone, one sort key: whether the planner prefers the index at this size."""
    chunks = storage._host.tables.chunks.fullname
    vector = str((await HashEmbeddingProvider().embed_query(QUERY)))
    statement = f"SELECT id FROM {chunks} WHERE embedding IS NOT NULL ORDER BY embedding <=> $1::vector LIMIT 10"
    return await explain(storage, [], statement, (vector,))


async def main(files: int) -> None:
    async with server_storage(URL_VAR, embedder=HashEmbeddingProvider()) as storage:
        await fill(storage, files)
        async with storage._host.engine.connect() as conn:
            version = (await conn.exec_driver_sql("SHOW server_version")).scalar_one()
        out = sys.stdout
        out.write(json.dumps({"server": version, "files": files, "reference": await reference(storage)}) + "\n")
        for caller_name, caller in CALLERS.items():
            for name, options in SHAPES.items():
                for index, planned in enumerate(await shape(storage, caller, options)):
                    out.write(json.dumps({"shape": name, "caller": caller_name, "statement": index, **planned}) + "\n")
        out.flush()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 20000))
