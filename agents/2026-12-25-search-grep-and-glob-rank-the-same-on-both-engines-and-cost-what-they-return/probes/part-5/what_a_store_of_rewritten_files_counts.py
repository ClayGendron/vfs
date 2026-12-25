"""What the two chunk counts say after files are rewritten and refreshed, and how a walk is staged on SQLite.

Thirty one-chunk files are rewritten five times with a ``refresh`` after each. ``lexical_stats`` is read for the system
and for a caller with one grant. Then the leg is made to walk on SQLite: once by the shape as it stands, and once with
``nearest`` replaced in the ``search`` module by one that records ``approximate`` and builds the exact shape.
"""

from __future__ import annotations

import asyncio
import tempfile
from typing import Any

from vfs import SQLiteStorage
from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import search as module

SYSTEM = Authority.system()
FILES = 30


def entries(turn: int) -> list[Entry]:
    return [Entry(path=Path(f"/kb/{n:02d}.txt"), content=f"lantern turn {turn} file {n}") for n in range(FILES)]


async def main() -> None:
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=f"{home}/kb.db", embedder=HashEmbeddingProvider(64))
        try:
            assert (await storage.write(entries=entries(0), parents=True, authority=SYSTEM)).success
            assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
            granted = await storage.grant(path=Path("/kb"), principal="ada", level="read", authority=SYSTEM)
            assert granted.success, granted.errors
            assert (await storage.rebuild()).success

            async def counts(label: str) -> None:
                whole = await storage.search(query="lantern", limit=50, authority=SYSTEM)
                part = await storage.search(query="lantern", limit=50, authority=Authority.of(Principal("ada")))
                print(
                    f"- {label}: n_docs {whole.lexical_stats['n_docs']} for the system, {part.lexical_stats['n_docs']} "
                    f"for a partial caller; vector hits {whole.legs['vector']['hits']} and {part.legs['vector']['hits']}"
                )

            await counts("after the first rebuild")
            for turn in range(1, 6):
                assert (await storage.write(entries=entries(turn), authority=SYSTEM)).success
                assert (await storage.refresh()).success
            await counts("after five rewrites, each refreshed")
            assert (await storage.rebuild()).success
            await counts("after a second rebuild")

            real_for = storage._vector_leg_for

            async def as_ann(query: str, *, scoped: bool):
                leg, records = await real_for(query, scoped=scoped)
                return leg._replace(tier="native_ann", prelude=None), records

            storage._vector_leg_for = as_ann
            try:
                answer = await storage.search(query="lantern", authority=SYSTEM)
                said = [str(error) for error in answer.errors]
            except Exception as exc:
                said = [f"{type(exc).__name__}: {str(exc).splitlines()[0]}"]
            print(f"- a walk's shape sent to SQLite: {["syntax error" in line for line in said]} say a syntax error: {[line[:260] for line in said]}")
            nearest, seen = module.nearest, []

            def recording(*args: Any, approximate: bool, **kwargs: Any):
                seen.append(approximate)
                return nearest(*args, approximate=False, **kwargs)

            module.nearest = recording
            answer = await storage.search(query="lantern", authority=SYSTEM)
            module.nearest = nearest
            print(f"- with the shape replaced: success {answer.success}, approximate {seen}, rows {len(answer.rows)}")
        finally:
            await storage.close()


asyncio.run(main())
