"""What a search on Postgres answers before and after ANALYZE on ``dev``, and what a walk vfs decides would answer.

The first half runs the product as it is on the golden corpus. The second replaces ``_vector_leg`` in memory by a
prototype of the walk: one statement, the rights test of ``Visibility.row_predicate`` inside it, the settings sent
before it and the sort setting given back after. Counts only.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import event, literal_column, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.ranking.corpora import vfs_native
from tests.ranking.driver import load_corpus, search_ranking, search_run
from tests.ranking.metrics import evaluate
from tests.ranking.pins import TOP10_HYBRID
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
FILES = 3_000
SHIPPED = module._vector_leg
SET = {"ef": 400}
"""What the prototype sends as ``ef_search``."""
BEFORE = (
    "SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), set_config('hnsw.ef_search', '{ef}', true), "
    "set_config('hnsw.max_scan_tuples', '{rows}', true), set_config('hnsw.scan_mem_multiplier', "
    "least(1000, greatest(1, ceil({memory}::numeric / pg_size_bytes(current_setting('work_mem')))))::text, true), "
    "set_config('jit', 'off', true), set_config('enable_sort', 'off', true)"
)
AFTER = "SET LOCAL enable_sort TO DEFAULT"


async def prototype(session, tables, dialect_name, vector, depth, allow, limit, fetched, scope, profile, budget,
                    executor, deadline, view=None):  # fmt: skip
    chunks, entry = tables.chunks, tables.entry
    distance = cosine_distance(dialect_name, chunks.c.embedding, vector.query).label("distance")
    wanted = sorted((fetched | module.FETCH_RIDE | {"entry_id"}) - {"content", "vid"})
    base = (
        select(chunks.c.id.label("chunk_id"), distance, *(entry.c[field] for field in wanted))
        .select_from(chunks.join(entry, entry.c.entry_id == chunks.c.entry_id))
        .where(chunks.c.embedding.isnot(None), entry.c.chunked, kind_membership(entry).predicate, *scope.pushdown.terms)
    )
    allowed = None if view is None else view.row_predicate()
    if allowed is not None:
        base = base.where(allowed[0])
    await session.execute(text(BEFORE.format(ef=SET["ef"], rows=40_000, memory=40_000 * 512).replace(":", "\\:")))
    ranked = list((await session.execute(nearest(base, distance, chunks.c.id, depth, approximate=True))).mappings())
    await session.execute(text(AFTER))
    verdicts, completed = await scope.judge(executor, ranked, deadline)
    hits: dict[str, Any] = {}
    rows: dict[str, Any] = {}
    for mapping in ranked:
        held = mapping["entry_id"]
        if scope.admits(mapping, verdicts[held]) and (view is None or view.holds(mapping, view.need)):
            rows.setdefault(held, mapping)
            part = module.ChunkPart(module.PartKind.indexed, mapping["chunk_id"])
            similarity = 1.0 - float(mapping["distance"])
            hits.setdefault(held, module._Hit(similarity, [])).chunks.append((part, similarity))
    return hits, rows, completed


def unserved(dialect_name, column, query):
    """The distance plus zero: an order that no index holds."""
    return cosine_distance(dialect_name, column, query) + literal_column("0")


@contextmanager
def exact(storage: PostgresStorage) -> Iterator[None]:
    """The shipped leg read as an exact tier, by an order no index serves."""
    leg_for = storage._vector_leg_for

    async def as_exact(query: str, *, scoped: bool):
        leg, records = await leg_for(query, scoped=scoped)
        return leg._replace(tier="native_exact", prelude=None), records

    storage._vector_leg_for, module.cosine_distance = as_exact, unserved
    try:
        yield
    finally:
        storage._vector_leg_for, module.cosine_distance = leg_for, cosine_distance


async def traced(storage: PostgresStorage, **options: Any) -> tuple[list[str], list[tuple[str, Any]], int]:
    """One search's paths, its vector statements and how many statements it sent in all."""
    vectors, sent = [], []

    def on_exec(_conn, _cursor, statement, parameters, _context, _many) -> None:
        sent.append(statement)
        if "<=>" in statement:
            vectors.append((statement, parameters))

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
    try:
        answer = await storage.search(limit=10, **options)
    finally:
        event.remove(storage._host.engine.sync_engine, "before_cursor_execute", on_exec)
    assert answer.success is True, answer.errors
    return [str(row.path) for row in answer.rows], vectors, len(sent)


async def plan(storage: PostgresStorage, statement: str, parameters: Any, *, walks: bool) -> tuple[str, int]:
    """Which node read the chunk table under this statement, and the pages the statement touched."""
    async with storage._host.engine.connect() as conn, conn.begin():
        await conn.exec_driver_sql("SELECT set_config('plan_cache_mode', 'force_custom_plan', true)")
        if walks:
            await conn.exec_driver_sql(BEFORE.format(ef=400, rows=40_000, memory=40_000 * 512))
        else:
            await conn.exec_driver_sql("SET LOCAL hnsw.iterative_scan = relaxed_order")
        raw = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, parameters)).scalar()
    root = (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
    stack, names = [root], []
    while stack:
        node = stack.pop()
        if node.get("Relation Name") == "vfs_chunks":
            names.append(f"{node['Node Type']} {node.get('Index Name', '')}".strip())
        stack += node.get("Plans", [])
    return ", ".join(names), root["Shared Hit Blocks"] + root["Shared Read Blocks"]


async def analyze(storage: PostgresStorage) -> None:
    tables = storage._host.tables
    async with storage._host.engine.begin() as conn:
        await conn.exec_driver_sql(f"ANALYZE {tables.entry.fullname}, {tables.chunks.fullname}, {tables.grants.fullname}")


async def golden(schema: str) -> None:
    storage = PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider())
    try:
        loaded = await load_corpus(storage, vfs_native())
        queries = loaded.corpus.queries
        tens: dict[str, dict[str, list[str]]] = {}
        for state in ("before ANALYZE", "after ANALYZE"):
            if state.startswith("after"):
                await analyze(storage)
            tens[state] = {qid: [p for p, _ in await search_ranking(loaded, q, 10)] for qid, q in queries.items()}
            fresh = {}
            for qid, query in queries.items():
                await storage._host.engine.dispose()
                fresh[qid] = [p for p, _ in await search_ranking(loaded, query, 10)]
            tens[f"{state}, a new connection for each query"] = fresh
            _, vectors, _ = await traced(storage, query=next(iter(queries.values())))
            print(f"- {state}: chunks read by {(await plan(storage, *vectors[0], walks=False))[0]}")
            with exact(storage):
                tens[f"exact, {state}"] = {q: [p for p, _ in await search_ranking(loaded, t, 10)] for q, t in queries.items()}
                _, vectors, _ = await traced(storage, query=next(iter(queries.values())))
            print(f"- {state}, by the distance plus zero: {(await plan(storage, *vectors[0], walks=False))[0]}")
        pinned = json.loads(TOP10_HYBRID.read_text(encoding="utf-8"))
        for state, found in tens.items():
            print(f"- {state}: {sum(found[qid] != pinned[qid] for qid in queries)} of {len(queries)} differ from the recorded pin")
        first, second = tens["before ANALYZE"], tens["after ANALYZE"]
        moved = [qid for qid in queries if first[qid] != second[qid]]
        print(f"- the ANALYZE moved the ordered top ten of {len(moved)} of {len(queries)} on `dev` {moved}")
        for ef in (40, 100, 200, 400, 1_000):
            SET["ef"] = ef
            module._vector_leg = prototype
            walked = {qid: [p for p, _ in await search_ranking(loaded, q, 10)] for qid, q in queries.items()}
            scored = evaluate(loaded.corpus.qrels, await search_run(loaded))["ndcg@10"]
            module._vector_leg = SHIPPED
            moved = [qid for qid in queries if pinned[qid] != walked[qid]]
            print(f"- the walk at ef_search {ef} against the recorded pin: {len(moved)} moved {moved}, nDCG@10 {scored:.4f}")
        SET["ef"] = 400
    finally:
        await storage.close()


async def partial(schema: str) -> None:
    storage = PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider())
    words = [f"w{n:03d}" for n in range(600)]
    paths = [f"/d{n % 100:02d}/f{n}.txt" for n in range(FILES)]
    entries = [
        Entry(path=Path(p), content=" ".join(words[(n * k) % 600] for k in (1, 7, 13, 31))) for n, p in enumerate(paths)
    ]
    callers = {
        "half": [f"/d{n:02d}" for n in range(0, 100, 2)],
        "one": ["/d02"],
        "many": paths[::2],
    }
    try:
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        now = datetime.now(UTC)
        for name, held in callers.items():
            rows = [
                {"principal_id": name, "path_prefix": p, "level": "read", "granted_by": "system", "granted_at": now,
                 "revision": 1} for p in held[:-1]
            ]  # fmt: skip
            if rows:
                async with storage._host.session_factory() as session, session.begin():
                    await session.execute(storage._host.tables.grants.insert(), rows)
            granted = await storage.grant(path=Path(held[-1]), principal=name, level="read", authority=SYSTEM)
            assert granted.success is True, granted.errors
        assert (await storage.rebuild()).success is True
        for state in ("before ANALYZE", "after ANALYZE"):
            if state.startswith("after"):
                await analyze(storage)
            for name, held in callers.items():
                asked = {"query": "w010 w070 w130", "authority": Authority.of(Principal(name))}
                module._vector_leg = SHIPPED
                today, fan, _ = await traced(storage, **asked)
                nodes = [await plan(storage, *one, walks=False) for one in fan]
                module._vector_leg = prototype
                now_ten, walk, _ = await traced(storage, **asked)
                module._vector_leg = SHIPPED
                with exact(storage):
                    plain_ten, plain, _ = await traced(storage, **asked)
                sort = [await plan(storage, *one, walks=False) for one in plain]
                new = [await plan(storage, *one, walks=True) for one in walk]
                print(
                    f"- {state}, {len(held)} grants ({name}): today {len(fan)} statements, "
                    f"{sum(n[1] for n in nodes)} pages, by {sorted({n[0] for n in nodes})}; the walk {len(walk)}, "
                    f"{sum(n[1] for n in new)} pages, by {sorted({n[0] for n in new})}; same top ten: {today == now_ten}; "
                    f"plus zero {len(plain)}, {sum(n[1] for n in sort)} pages, same top ten: {today == plain_ten}"
                )
        narrow = {"query": "w010 w070 w130", "globs": tuple(f"/d{n:02d}/**" for n in range(10, 22)), "authority": SYSTEM}
        with exact(storage):
            _, plain, _ = await traced(storage, **narrow)
        print(f"- a narrow scope, by the distance plus zero: {(await plan(storage, *plain[0], walks=False))[0]}")
        module._vector_leg = prototype
        for _ in range(8):
            await traced(storage, query="w010 w070 w130", authority=SYSTEM)
        async with storage._host.engine.connect() as conn, conn.begin():
            await conn.exec_driver_sql(BEFORE.format(ef=400, rows=40_000, memory=40_000 * 512))
            shown = [(await conn.exec_driver_sql(f"SHOW {n}")).scalar() for n in ("enable_sort", "hnsw.scan_mem_multiplier")]
            await conn.exec_driver_sql(AFTER)
            shown.append((await conn.exec_driver_sql("SHOW enable_sort")).scalar())
            print(f"- enable_sort and the memory multiple while a walk runs, then enable_sort after it: {shown}")
    finally:
        module._vector_leg = SHIPPED
        await storage.close()


async def main() -> None:
    for half in (golden, partial):
        schema = f"vfs_p_{secrets.token_hex(4)}"
        print(f"\n## {half.__name__}\n")
        try:
            await half(schema)
        finally:
            engine = create_async_engine(URL)
            async with engine.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await engine.dispose()


asyncio.run(main())
