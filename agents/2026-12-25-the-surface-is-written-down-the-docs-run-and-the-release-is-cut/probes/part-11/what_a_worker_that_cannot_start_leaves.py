"""What an index pass answers for a small file, a file of many chunks and a file with a link, when every grammar worker works, dies at its start, or cannot be found.

    uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path as DiskPath
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, PostgresStorage, SQLiteStorage, grammar
from vfs.embedding import HashEmbeddingProvider

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
SMALL = "import json\n\n\ndef count_owls(tree):\n    return json.dumps(tree)\n"
BIG = "def f(x):\n    return x + 1\n\n\n" * 100 + "count_owls = 1\n"
LINK = "count owls, see [the other](other.md)\n"


async def one(name: str, make) -> None:
    for label, files in {
        "a .py of one function": {"/owls.py": SMALL},
        "a .py of 100 functions": {"/owls.py": BIG},
        "a .md that links a file": {"/a.md": LINK, "/other.md": "text\n"},
        "the short set's files, the linked one left out": {"/a.md": LINK, "/owls.py": BIG},
        "the short set's files": {"/a.md": LINK, "/owls.py": BIG, "/other.md": "text\n"},
    }.items():
        storage = make()
        fs = AsyncVirtualFileSystem(storage=storage)
        for path, content in files.items():
            assert (await fs.write(path=path, content=content, authority=SYSTEM)).success
        done = await storage.rebuild()
        found = await fs.search("count owls", authority=SYSTEM)
        first = next(iter(files))
        near = await fs.traverse("outbound", first, authority=SYSTEM)
        legs = [e.data for e in done.errors if (e.data or {}).get("leg") == "grammar"]
        hit = first in map(str, found.paths)
        print(f"{name}, {label}: rebuild {done.success}, search finds it {hit}, walked {near.success} to {sorted(set(map(str, near.paths)) - {first})}, records {legs}")
        for path in files:
            assert (await fs.delete(path, authority=SYSTEM)).success
        await fs.close()


async def main() -> None:
    whole, find = grammar.worker_command, grammar.interpreter
    engine = create_async_engine(URL)
    ways = {
        "works": (whole, find),
        "dies at its start": (lambda python, bounds: [python, "-c", "raise SystemExit(3)"], find),
        "has no Python to run on": (whole, lambda: None),
    }
    for way, (command, interpreter) in ways.items():
        grammar.worker_command, grammar.interpreter = command, interpreter
        with tempfile.TemporaryDirectory() as folder:
            await one(f"sqlite, worker {way}", lambda: SQLiteStorage(path=DiskPath(folder) / f"{uuid4().hex}.db", embedder=HashEmbeddingProvider()))
        schema = f"vfs_p_{uuid4().hex[:8]}"
        try:
            await one(f"postgres, worker {way}", lambda: PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider()))
        finally:
            async with engine.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
    await engine.dispose()


print(sys.version.split()[0])
asyncio.run(main())
