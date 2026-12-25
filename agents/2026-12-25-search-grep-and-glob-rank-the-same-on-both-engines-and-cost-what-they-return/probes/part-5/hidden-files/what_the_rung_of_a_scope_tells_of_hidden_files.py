"""What a partial caller can read off the rung of its scope: with the tier following the rung, and with it held back.

SQLite, with the narrow rung planted at 40 ids. Each pair of stores holds the same 20 readable files under
``/docs/mine``, beside 14 hidden ones under ``/docs/theirs`` in one and 40 in the other. ``/docs/**/*.txt`` is on the
narrow rung in the first alone. ``_vector_leg`` is replaced in memory by a prototype whose walk is an exact read of the
same window, as the staged tests have it. The fourth case runs the product's own leg, unchanged. Counts and states only.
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
from vfs.storage.backends.database.distance import cosine_distance, nearest
from vfs.storage.backends.database.reads import kind_membership

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
READABLE, ROWS, ROOM = 20, 64, 4
GLOBS = ("/docs/**/*.txt",)
PRODUCT = module._vector_leg
STATE: dict[str, Any] = {}
NOTES: dict[str, Any] = {}


async def leg(session, tables, dialect_name, vector, depth, allow, limit, fetched, scope, profile, budget, executor,
              deadline, view=None):  # fmt: skip
    chunks, entry = tables.chunks, tables.entry
    distance = cosine_distance(dialect_name, chunks.c.embedding, vector.query).label("distance")
    wanted_columns = sorted((fetched | module.FETCH_RIDE | {"entry_id"}) - {"content", "vid"})
    narrow = allow is not None and len(allow) <= module.SCOPE_ID_BUDGET
    base = (
        module.select(chunks.c.id.label("chunk_id"), distance, *(entry.c[field] for field in wanted_columns))
        .select_from(chunks.join(entry, entry.c.entry_id == chunks.c.entry_id))
        .where(chunks.c.embedding.isnot(None), entry.c.chunked, kind_membership(entry).predicate,
               *scope.pushdown.terms, view.row_predicate()[0])
    )  # fmt: skip
    if narrow:
        base = base.where(entry.c.id.in_(list(allow)))
    widest = ROWS * READABLE // (ROOM * (1 << (STATE["store"] - 1).bit_length()))
    if not STATE["served"]:
        widest = module.SQL_INT_MAX
    follows = STATE["follows"] and narrow
    wanted, reads, cut, finished = depth, [], False, True
    while True:
        window = wanted if follows else min(wanted, widest)
        ranked = list((await session.execute(nearest(base, distance, chunks.c.id, window, approximate=False))).mappings())
        reads.append(window)
        full = len(ranked) == window
        verdicts, completed = await scope.judge(executor, ranked, deadline)
        finished = finished and completed
        admitted = {m["entry_id"] for m in ranked if scope.admits(m, verdicts[m["entry_id"]])}
        cut = full and window < wanted
        if follows or not full or len(admitted) >= limit or len(reads) == 2:
            break
        if window == widest:
            cut = True
            break
        wanted *= module.PROBE_DEEPEN
    NOTES.update(narrow=narrow, reads=reads, tier="native_ann" if STATE["served"] and not follows else "native_exact", cut=cut)
    hits: dict[str, Any] = {}
    rows: dict[str, Any] = {}
    for mapping in ranked:
        held = mapping["entry_id"]
        if held in admitted and view.holds(mapping, view.need):
            rows.setdefault(held, mapping)
            similarity = 1.0 - float(mapping["distance"])
            part = module.ChunkPart(module.PartKind.indexed, mapping["chunk_id"])
            hits.setdefault(held, module._Hit(similarity, [])).chunks.append((part, similarity))
    return hits, rows, finished


async def store(home: str, hidden: int) -> SQLiteStorage:
    storage = SQLiteStorage(path=f"{home}/{hidden}.db", embedder=HashEmbeddingProvider(64))
    files = [Entry(path=Path(f"/docs/mine/{n:02d}.txt"), content=f"alpha number {n}") for n in range(READABLE)]
    files += [Entry(path=Path(f"/docs/theirs/{n:02d}.txt"), content=f"bravo number {n}") for n in range(hidden)]
    assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await storage.grant(path=Path("/docs/mine"), principal="ada", level="read", authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    return storage


async def main() -> None:
    module.SCOPE_ID_BUDGET = 40
    with tempfile.TemporaryDirectory() as home:
        stores = {hidden: await store(home, hidden) for hidden in (14, 40)}

        async def pair(title: str, **asked: Any) -> None:
            print(f"\n## {title}\n")
            answers = []
            for hidden, storage in stores.items():
                STATE.update(store=READABLE + hidden)
                NOTES.clear()
                answer = await storage.search(query="alpha number", authority=ADA, globs=GLOBS, **asked)
                assert answer.success, answer.errors
                hits = answer.legs["vector"]["hits"]
                answers.append(([str(r.path) for r in answer.rows], hits, NOTES.get("tier"), NOTES.get("cut")))
                print(f"- {hidden} hidden: {NOTES or 'the product, no notes'}, vector hits {hits}, rows {len(answer.rows)}")
            first, second = answers
            print(f"- hits, tier and cut equal: {first[1:] == second[1:]}; rows and order equal: {first[0] == second[0]}")

        try:
            module._vector_leg = leg
            STATE.update(follows=True, served=True)
            await pair("The rung chooses the tier and the window, a limit of 50", limit=50)
            STATE.update(follows=False)
            await pair("The rung chooses only how the rows are found, a limit of 50", limit=50)
            module.VECTOR_DEPTH_FLOOR, module.VECTOR_DEPTH_FACTOR = 5, 1
            # The gate refuses files 00 to 09, so a window of 5 leaves fewer than 5 entries.
            await pair("The same, where the first window is already the widest", limit=5, globs_not=("/docs/mine/0*",))
            module._vector_leg = PRODUCT
            await pair("The product's own exact leg, the same search", limit=5, globs_not=("/docs/mine/0*",))
            module._vector_leg = leg
            STATE.update(served=False)
            await pair("An exact read with both probes on either rung, the same search", limit=5, globs_not=("/docs/mine/0*",))
        finally:
            for storage in stores.values():
                await storage.close()


asyncio.run(main())
