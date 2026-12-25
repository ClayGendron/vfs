"""What an HNSW walk recalls and reads beside an exact sort, by store size, ``ef_search`` and readable share.

Counts only. Each store is an entry table and a chunk table shaped as vfs's are (a chunk row holds its text and a
64-number vector of the hashing embedder), filled with passages cut from the golden corpus. Run as

    uv run python what_a_walk_costs_and_recalls.py 2500 10000 40000 100000
"""

from __future__ import annotations

import asyncio
import json
import random
import secrets
import sys
from statistics import mean

import asyncpg

from tests.ranking.corpora import vfs_native
from vfs.embedding import HashEmbeddingProvider

URL = "postgresql://vfs:vfs@localhost:15416/vfs"
QUERIES = 20
WINDOW = 100


def spell(vector: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vector) + "]"


def passages(count: int) -> list[tuple[int, str]]:
    """*count* passages, each ninety words of one document and thirty of another, with the first one's number."""
    draw = random.Random(11)
    docs = [text.split() for text in vfs_native().docs.values()]
    docs = [words for words in docs if len(words) > 150]
    out = []
    for _ in range(count):
        a, b = draw.randrange(len(docs)), draw.randrange(len(docs))
        i, j = draw.randrange(len(docs[a]) - 90), draw.randrange(len(docs[b]) - 30)
        out.append((a, " ".join(docs[a][i : i + 90] + docs[b][j : j + 30])))
    return out


def walk(schema: str, where: str, window: int) -> str:
    inner = (
        f"SELECT c.id, c.embedding <=> $1::text::vector AS d FROM {schema}.chunks c "
        f"JOIN {schema}.entries e ON e.entry_id = c.entry_id "
        f"WHERE c.embedding IS NOT NULL AND e.chunked AND {where} ORDER BY d FETCH FIRST {window} ROWS WITH TIES"
    )
    return f"SELECT id, d FROM ({inner}) n ORDER BY d, id LIMIT {window}"


def exact(schema: str, where: str, window: int) -> str:
    return (
        f"SELECT c.id, (c.embedding <=> $1::text::vector) + 0 AS d FROM {schema}.chunks c "
        f"JOIN {schema}.entries e ON e.entry_id = c.entry_id "
        f"WHERE c.embedding IS NOT NULL AND e.chunked AND {where} ORDER BY d NULLS LAST, id LIMIT {window}"
    )


async def settings(conn: asyncpg.Connection, ef: int, tuples: int, mem_kb: int) -> None:
    await conn.execute(
        "SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), "
        f"set_config('hnsw.ef_search', '{ef}', true), set_config('hnsw.max_scan_tuples', '{tuples}', true), "
        f"set_config('hnsw.scan_mem_multiplier', '{max(1, mem_kb // 4096)}', true), "
        "set_config('enable_sort', 'off', true), set_config('jit', 'off', true)"
    )


async def run(conn: asyncpg.Connection, sql: str, query: str) -> tuple[list[int], int, int, str]:
    """The ids, the buffers touched, the rows the index handed up, and the node that read the chunks."""
    ids = [row["id"] for row in await conn.fetch(sql, query)]
    raw = await conn.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, query)
    root = json.loads(raw)[0]["Plan"]
    buffers = root["Shared Hit Blocks"] + root["Shared Read Blocks"]
    stack, seen, name = [root], 0, "?"
    while stack:
        node = stack.pop()
        if node.get("Alias") == "c":
            seen = int(node["Actual Rows"] * node["Actual Loops"])
            name = node.get("Index Name", node["Node Type"])
        stack += node.get("Plans", [])
    return ids, buffers, seen, name


async def store(conn: asyncpg.Connection, schema: str, rows: list[tuple[int, str]], vectors: list[str]) -> None:
    await conn.execute(f"CREATE SCHEMA {schema}")
    await conn.execute(
        f"CREATE TABLE {schema}.entries (entry_id text PRIMARY KEY, chunked bool, doc int, r float8);"
        f"CREATE TABLE {schema}.chunks (id int PRIMARY KEY, entry_id text, content text, embedding vector(64))"
    )
    draw = random.Random(3)
    entries = [(f"e{i:09d}", True, doc, draw.random()) for i, (doc, _) in enumerate(rows)]
    await conn.copy_records_to_table("entries", schema_name=schema, records=entries)
    await conn.execute(f"CREATE TEMP TABLE staged (id int, entry_id text, content text, v text)")
    staged = [(i, f"e{i:09d}", text, vectors[i]) for i, (_, text) in enumerate(rows)]
    await conn.copy_records_to_table("staged", records=staged)
    await conn.execute(f"INSERT INTO {schema}.chunks SELECT id, entry_id, content, v::vector FROM staged ORDER BY id")
    await conn.execute("DROP TABLE staged")
    await conn.execute("SET maintenance_work_mem = '512MB'")
    await conn.execute(f"CREATE INDEX hnsw ON {schema}.chunks USING hnsw (embedding vector_cosine_ops)")
    await conn.execute(f"CREATE INDEX by_entry ON {schema}.chunks (entry_id)")


async def main(sizes: list[int]) -> None:
    provider = HashEmbeddingProvider(64)
    rows = passages(max(sizes))
    vectors: list[str] = []
    for start in range(0, len(rows), 2_000):
        found = (await provider.embed_documents([text for _, text in rows[start : start + 2_000]])).vectors
        vectors += [spell(vector) for vector in found]
    texts = list(vfs_native().queries.values())[:QUERIES]
    queries = [spell(await provider.embed_query(text)) for text in texts]
    conn = await asyncpg.connect(URL)
    print(f"- PostgreSQL {conn.get_server_version().major}, {QUERIES} golden queries, a window of {WINDOW} chunks")
    try:
        for size in sizes:
            schema = f"vfs_p_{secrets.token_hex(4)}"
            try:
                await store(conn, schema, rows[:size], vectors[:size])
                for state in ("before ANALYZE", "after ANALYZE"):
                    if state.startswith("after"):
                        await conn.execute(f"ANALYZE {schema}.entries, {schema}.chunks")
                    truth = [await run(conn, exact(schema, "true", WINDOW), q) for q in queries]
                    print(
                        f"\n## {size} chunks, {state}\n\n- exact: {mean(t[1] for t in truth):.0f} pages a query, "
                        f"chunks read by {sorted({t[3] for t in truth})}"
                    )
                    for ef in (40, 100, 200, 400) if state.startswith("after") else (200,):
                        async with conn.transaction():
                            await settings(conn, ef, 200_000, 65_536)
                            got = [await run(conn, walk(schema, "true", WINDOW), q) for q in queries]
                        ten = sum(len(set(g[0][:10]) & set(t[0][:10])) for g, t in zip(got, truth, strict=True))
                        hundred = sum(len(set(g[0]) & set(t[0])) for g, t in zip(got, truth, strict=True))
                        same = sum(g[0][:10] == t[0][:10] for g, t in zip(got, truth, strict=True))
                        print(
                            f"- walk, ef_search {ef}: {mean(g[1] for g in got):.0f} pages a query, by "
                            f"{sorted({g[3] for g in got})}; of the exact top ten {ten} of {10 * QUERIES}, of the "
                            f"window {hundred} of {WINDOW * QUERIES}, the ordered ten equal on {same} of {QUERIES}"
                        )
                if size < 10_000:
                    continue
                print("\nThe rows a walk visits under a filter, ef_search 200, 200,000 rows and 64 MB allowed:\n")
                for label, where in (
                    ("a random half", "e.r < 0.5"),
                    ("a random tenth", "e.r < 0.1"),
                    ("a random hundredth", "e.r < 0.01"),
                    ("a random thousandth", "e.r < 0.001"),
                    ("the passages of two documents, about a hundredth", "e.doc IN (3, 4)"),
                    ("the passages of twenty documents, about a tenth", "e.doc < 20"),
                ):
                    holds = await conn.fetchval(f"SELECT count(*) FROM {schema}.entries e WHERE {where}")
                    truth = [await run(conn, exact(schema, where, WINDOW), q) for q in queries]
                    async with conn.transaction():
                        await settings(conn, 200, 200_000, 65_536)
                        got = [await run(conn, walk(schema, where, WINDOW), q) for q in queries]
                    ten = sum(len(set(g[0][:10]) & set(t[0][:10])) for g, t in zip(got, truth, strict=True))
                    print(
                        f"- {label} ({holds}): mean {mean(g[2] for g in got):.0f} rows, most {max(g[2] for g in got)}, "
                        f"fewest answered {min(len(g[0]) for g in got)}; {mean(g[1] for g in got):.0f} pages against "
                        f"{mean(t[1] for t in truth):.0f} exact; {ten} of {sum(min(10, len(t[0])) for t in truth)}"
                    )
                print("\nWhere the memory stops a walk that nothing satisfies, 1,000,000 rows allowed:\n")
                for mem in (4_096, 8_192, 16_384):
                    async with conn.transaction():
                        await settings(conn, 200, 1_000_000, mem)
                        got = [await run(conn, walk(schema, "e.r < 0", WINDOW), q) for q in queries[:3]]
                    print(f"- {mem // 1024} MB: {[g[2] for g in got]} rows visited of {size}")
            finally:
                await conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    finally:
        await conn.close()


asyncio.run(main([int(size) for size in sys.argv[1:]]))
