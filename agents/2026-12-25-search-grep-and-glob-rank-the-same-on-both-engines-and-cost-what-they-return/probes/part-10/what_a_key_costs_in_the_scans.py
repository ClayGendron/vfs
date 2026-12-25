"""What a page's key costs in the two scans of a `grep`, by its spelling, on SQLite and Postgres 16.

The first scan reads the rows that wait for the index. The second, under `allow_scan` for a pattern with no literal,
reads every row of the scope. The probe adds the key to each statement as the product builds it, through the
`index_bounds` argument of `entries_for_scan`, in three spellings: sought (`path > key`), tested (`path || '' > key`,
ordered by the same expression) and clipped (no term; the key takes the place of the root's own low bound). Five files
wait for the index, beside 112 rows of vfs's own. The indexed files after the key grow.
A scan beneath a root carries the root's range, as part 6 will send it. SQLite: the plan and the virtual-machine steps in
hundreds. Postgres: the entry scans with the rows each read, and the buffers hit.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import re
import sqlite3
import tempfile
import uuid
from typing import Any
from unittest.mock import patch

from sqlalchemy import event, literal_column, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, SQLiteStorage
from vfs.storage.backends.database import grep as grep_module

SYSTEM = Authority.system()
SIZES = (500, 5_000)
KEYS = {None: "/d/000/", "/d/001": "/d/001/f00190.md", "/d/003": "/d/000/"}
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SCAN = grep_module.entries_for_scan


async def fill(fs: Any, storage: Any, files: int) -> None:
    batch = [Entry(path=f"/d/{n // 100:03}/f{n:05}.md", content=f"marks {n}\n") for n in range(files)]
    assert (await fs.write(entries=batch, parents=True, authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    late = [Entry(path=f"/d/{n:03}/late.md", content="marks late\n") for n in range(5)]
    assert (await fs.write(entries=late, parents=True, authority=SYSTEM)).success


async def scans(fs: Any, pattern: str, spelling: str, root: str | None) -> tuple[str, Any]:
    """The scan statement and its binds, as the driver was sent them, with the key in *spelling*."""
    sent: list[tuple[str, Any]] = []
    inside = [False]

    def note(_conn: Any, _cursor: Any, statement: str, parameters: Any, *_rest: Any) -> None:
        if inside[0] and "vfs_entries" in statement and "ORDER BY" in statement:
            sent.append((statement, parameters))

    async def keyed(session: Any, tables: Any, *args: Any, **named: Any) -> Any:
        path = tables.entry.c.path
        column = path if spelling == "path" else path + literal_column("''")
        bounds = [] if spelling in ("none", "clipped") else [column > KEYS[root]]
        if root is not None:
            # The span of the root, which part 6 puts beside its LIKE; clipped, its low bound is the key.
            bounds += [path > (max(KEYS[root], f"{root}/") if spelling == "clipped" else f"{root}/"), path < f"{root}0"]
        inside[0] = True
        try:
            return await SCAN(session, tables, *args, index_bounds=bounds, **named)
        finally:
            inside[0] = False

    event.listen(Engine, "before_cursor_execute", note)
    try:
        with patch.object(grep_module, "entries_for_scan", keyed):
            paths = None if root is None else (root,)
            found = await fs.grep(pattern, paths=paths, allow_scan=True, authority=SYSTEM)
            assert found.success, found.errors
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    statement, parameters = sent[0]
    if spelling == "path || ''":
        statement = re.sub(r"ORDER BY (\S*\bpath)\b", r"ORDER BY \1 || ''", statement)
    return statement, parameters


# A pattern the index looks up reads the pending rows; one it cannot reads every row.
CASES = [
    (pattern, spelling, root)
    for pattern in ("marks", "[mn]a")
    for root in (None, "/d/001", "/d/003")
    for spelling in ("none", "path", "path || ''", *(() if root is None else ("clipped",)))
]


def named(pattern: str, spelling: str, root: str | None, files: int) -> str:
    scan = "pending rows" if pattern == "marks" else "every row"
    return f"{scan}, {files:,} indexed, {'no root' if root is None else f'root {root}'}, key {KEYS[root]} `{spelling}`"


async def sqlite(files: int) -> None:
    where = tempfile.mkdtemp() + "/v.db"
    storage = SQLiteStorage(path=where)
    fs = AsyncVirtualFileSystem(storage=storage)
    await fill(fs, storage, files)
    taken = [(named(*case, files), *await scans(fs, *case)) for case in CASES]
    await fs.close()
    conn = sqlite3.connect(where)
    conn.execute("ANALYZE")
    ticks = [0]

    def tick() -> int:
        ticks[0] += 1
        return 0

    # The signature test is a function of the product's connection; here it admits every row it is asked about.
    for name in sorted(set(re.findall(r"\b(vfs_\w+)\(", " ".join(one[1] for one in taken)))):
        conn.create_function(name, -1, lambda *_: 1)
    conn.set_progress_handler(tick, 100)
    for name, statement, parameters in taken:
        plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + statement, parameters)]
        plan = [one for one in plan if "vfs_entries" in one and "auto" not in one.lower().split("using")[0]]
        ticks[0] = 0
        rows = len(conn.execute(statement, parameters).fetchall())
        print(f"- {name}: {rows} rows, {ticks[0]} hundred steps; {'; '.join(plan)}")
    conn.close()


async def postgres(files: int) -> None:
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        storage = PostgresStorage(url=URL, schema=schema)
        fs = AsyncVirtualFileSystem(storage=storage)
        await fill(fs, storage, files)
        async with engine.begin() as conn:
            await conn.execute(text(f"ANALYZE {schema}.vfs_entries"))
        taken = [(named(*case, files), *await scans(fs, *case)) for case in CASES]
        await fs.close()
        async with engine.begin() as conn:
            for mode in ("force_custom_plan", "force_generic_plan"):
                await conn.execute(text(f"SET LOCAL plan_cache_mode = {mode}"))
                for name, statement, parameters in taken:
                    told = await conn.exec_driver_sql(
                        "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) " + statement, tuple(parameters)
                    )
                    lines = [str(one[0]) for one in told]
                    nodes = [re.sub(r"\(cost.*?\) ", "", one.strip(" ->")) for one in lines if "vfs_entries" in one]
                    nodes = [re.sub(rf"{schema}\.", "", node)[:120] for node in nodes if "actual" in node]
                    dropped = sum(int(n) for one in lines for n in re.findall(r"Removed by Filter: (\d+)", one))
                    hit = next(one.strip() for one in lines if "Buffers" in one)
                    print(f"- {mode}, {name}: {' < '.join(nodes)}; {dropped} rows dropped by a filter; {hit}")
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


async def main() -> None:
    print("# What a key costs in the scans of a grep\n\nFive files wait for the index, beside 112 rows of vfs's own.\n\n## SQLite\n")
    for files in SIZES:
        await sqlite(files)
    print("\n## Postgres 16\n")
    for files in SIZES:
        await postgres(files)


asyncio.run(main())
