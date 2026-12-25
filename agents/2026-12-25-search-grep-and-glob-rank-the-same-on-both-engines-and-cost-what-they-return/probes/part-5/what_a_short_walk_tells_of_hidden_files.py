"""What a partial caller can read off a walk that its row cap ends, by the first draft's leg and by the amended one.

Two stores on Postgres hold the same 1,000 readable files, one in twenty of them ``.md``. One hides 3,200 files and the
other 7,000, so both are over 4,096 chunks and under 8,192. ``_vector_leg`` is replaced in memory. The row cap is planted at 2,000 so
that a small store meets it. The draft asks for the whole window and answers what came. The amended leg asks for
``rows * readable // (4 * store)`` at most, and reads exactly where the walk came back short. Counts only.
"""

from __future__ import annotations

import asyncio
import random
import secrets
from typing import Any

from sqlalchemy import literal_column, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import search as module
from vfs.storage.backends.database.distance import cosine_distance, nearest
from vfs.storage.backends.database.reads import kind_membership
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
ROWS = 2_000
READABLE = 1_000
BEFORE = (
    "SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), set_config('hnsw.ef_search', '{ef}', true), "
    f"set_config('hnsw.max_scan_tuples', '{ROWS}', true), set_config('hnsw.scan_mem_multiplier', '16', true), "
    "set_config('jit', 'off', true), set_config('enable_sort', 'off', true)"
)
NOTES: dict[str, Any] = {}
STATE: dict[str, Any] = {}


async def leg(session, tables, dialect_name, vector, depth, allow, limit, fetched, scope, profile, budget, executor,
              deadline, view=None):  # fmt: skip
    chunks, entry = tables.chunks, tables.entry
    plain = cosine_distance(dialect_name, chunks.c.embedding, vector.query)
    wanted = sorted((fetched | module.FETCH_RIDE | {"entry_id"}) - {"content", "vid"})

    def base(distance):
        return (
            select(chunks.c.id.label("chunk_id"), distance, *(entry.c[field] for field in wanted))
            .select_from(chunks.join(entry, entry.c.entry_id == chunks.c.entry_id))
            .where(chunks.c.embedding.isnot(None), entry.c.chunked, kind_membership(entry).predicate,
                   *scope.pushdown.terms, view.row_predicate()[0])
        )  # fmt: skip

    window = depth
    if STATE["amended"]:
        window = min(depth, ROWS * READABLE // (4 * (1 << (STATE["store"] - 1).bit_length())))
    await session.execute(text(BEFORE.format(ef=min(1_000, 4 * window))))
    distance = plain.label("distance")
    ranked = list(
        (await session.execute(nearest(base(distance), distance, chunks.c.id, window, approximate=True))).mappings()
    )
    await session.execute(text("SET LOCAL enable_sort TO DEFAULT"))
    NOTES.update(walked=len(ranked), exact=None)
    if STATE["exact"] or (STATE["amended"] and len(ranked) < window):
        order = (plain + literal_column("0")).label("distance")
        ranked = list(
            (await session.execute(nearest(base(order), order, chunks.c.id, window, approximate=False))).mappings()
        )
        NOTES["exact"] = len(ranked)
    NOTES.update(
        window=window, cut=(window < depth and len(ranked) == window) if STATE["amended"] else len(ranked) < window
    )
    verdicts, completed = await scope.judge(executor, ranked, deadline)
    hits: dict[str, Any] = {}
    rows: dict[str, Any] = {}
    for mapping in ranked:
        held = mapping["entry_id"]
        if scope.admits(mapping, verdicts[held]) and view.holds(mapping, view.need):
            rows.setdefault(held, mapping)
            part = module.ChunkPart(module.PartKind.indexed, mapping["chunk_id"])
            similarity = 1.0 - float(mapping["distance"])
            hits.setdefault(held, module._Hit(similarity, [])).chunks.append((part, similarity))
    return hits, rows, completed


async def store(schema: str, hidden: int) -> PostgresStorage:
    storage = PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider(64))
    words = [f"w{n:03d}" for n in range(600)]
    draw = random.Random(7)
    entries = [
        Entry(
            path=Path(f"/{'mine' if n < READABLE else 'theirs'}/{n:05d}.{'md' if n % 20 == 0 else 'txt'}"),
            content=" ".join(draw.sample(words, 8)),
        )
        for n in range(READABLE + hidden)
    ]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await storage.grant(path=Path("/mine"), principal="ada", level="read", authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    return storage


async def main() -> None:
    schemas = [f"vfs_p_{secrets.token_hex(4)}" for _ in range(2)]
    stores: dict[int, PostgresStorage] = {}
    module._vector_leg = leg
    ada = Authority.of(Principal("ada"))
    queries = [f"w{n * 10:03d} w{n * 70 % 600:03d} w{n * 130 % 600:03d}" for n in range(1, 9)]
    try:
        for schema, hidden in zip(schemas, (3_200, 7_000), strict=True):
            stores[hidden] = await store(schema, hidden)
        for label, asked in (("no scope", {}), ("ext=('md',), 50 readable chunks", {"ext": ("md",)})):
            for name in ("the first draft", "amended"):
                answers: dict[int, list[Any]] = {}
                print(f"\n## {label}, a limit of 100, {name}\n")
                for hidden, storage in stores.items():
                    STATE.update(store=READABLE + hidden, amended=name == "amended", exact=False)
                    got, notes = [], []
                    for query in queries:
                        answer = await storage.search(query=query, limit=100, authority=ada, **asked)
                        assert answer.success, answer.errors
                        seen = (answer.legs["vector"]["hits"], NOTES["cut"])
                        notes.append(dict(NOTES))
                        got.append((seen, [str(row.path) for row in answer.rows]))
                    answers[hidden] = got
                    print(
                        f"- {hidden} hidden: window {notes[0]['window']}, rows the walk found {[n['walked'] for n in notes]}, "
                        f"rows an exact read then gave {[n['exact'] for n in notes]}, vector hits {[g[0][0] for g in got]}, "
                        f"cut {sorted({g[0][1] for g in got})}"
                    )
                first, second = answers.values()
                print(f"- hits and cut equal in both stores: {sum(a[0] == b[0] for a, b in zip(first, second, strict=True))} of 8")
                print(f"- rows and order equal in both stores: {sum(a[1] == b[1] for a, b in zip(first, second, strict=True))} of 8")
    finally:
        for storage in stores.values():
            await storage.close()
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            for schema in schemas:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
