"""What a keyless edge write with a weight or distance that is not finite answers, stores, and sends over JSON.

Run from a checkout that holds the same tree: ``uv run python <this file>``. It writes one SQLite file in a
temporary directory that it removes. Each call is keyless, on a ``SQLiteStorage``; Postgres is not run.
"""

from __future__ import annotations

import asyncio
import math
import sqlite3
import tempfile
from pathlib import Path as FilePath

import vfs.models.edge as edge_module
from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import Result
from vfs.storage.backends.sqlite import SQLiteStorage

CASES = [("inf", math.inf, -math.inf), ("nan", math.nan, None), ("finite", 0.5, 2.0)]


async def main(folder: str) -> None:
    database = FilePath(folder) / "edges.db"
    storage = SQLiteStorage(path=database)
    system = Authority.system()
    await storage.write(entries=[Entry(path=Path("/a.txt"), content="a\n"), Entry(path=Path("/b.txt"), content="b\n")], authority=system)
    for kind, weight, distance in CASES:
        edge = Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type=kind, weight=weight, distance=distance)
        made = await storage.mkedge(edges=[edge], authority=system)
        answered = [(o.edge_weight, o.edge_distance) for o in made.observations]
        over_json = [(o.edge_weight, o.edge_distance) for o in Result.model_validate_json(made.model_dump_json()).observations]
        print(f"{kind:6} mkedge success={made.success} answered={answered} after_json={over_json}")
    await storage.close()
    with sqlite3.connect(database) as connection:
        for kind, *_ in CASES:
            rows = connection.execute("SELECT weight, distance FROM vfs_edges WHERE edge_type = ?", (kind,)).fetchall()
            print(f"{kind:6} stored={rows}")
    storage = SQLiteStorage(path=database)
    for kind, weight, distance in CASES:
        edge = Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type=kind, weight=weight, distance=distance)
        removed = await storage.rmedge(edges=[edge], authority=system)
        echoed = [(o.edge_weight, o.edge_distance) for o in removed.observations]
        print(f"{kind:6} rmedge success={removed.success} echoed={echoed} records={[str(e.kind) for e in removed.errors]}")
    await storage.close()
    print(f"Edge(weight=inf).weight = {Edge(source=Path('/a.txt'), target=Path('/b.txt'), edge_type='x', weight=math.inf).weight}")
    print(f"a finiteness check in vfs/models/edge.py: {'isfinite' in FilePath(edge_module.__file__).read_text()}")


with tempfile.TemporaryDirectory() as scratch:
    asyncio.run(main(scratch))
