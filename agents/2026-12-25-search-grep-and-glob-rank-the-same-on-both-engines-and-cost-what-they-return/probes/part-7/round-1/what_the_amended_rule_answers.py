"""What part 7's rule answers after the review, for the cases the review named. SQLite, and Postgres 16 with `pg`."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path as DiskPath
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(__file__))
import the_amended_rule_in_memory as rule

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, Principal, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import search as sm

SYSTEM, ANON, BOB = Authority.system(), Authority.anonymous(), Authority.of(Principal("bob"))
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
COUNTS = rule.install(rule)
logging.disable(logging.WARNING)


async def store(home: str, files: dict[str, str], opened: list[str], who: str, width: int = 64) -> tuple[Any, Any, str]:
    embedder, schema = HashEmbeddingProvider(width), ""
    if "pg" in sys.argv:
        schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
        engine = create_async_engine(PG)
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        await engine.dispose()
        storage: Any = PostgresStorage(url=PG, schema=schema, embedder=embedder, search_wall_seconds=600)
    else:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db", embedder=embedder, search_wall_seconds=600)
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(storage=storage, path="/m", authority=SYSTEM)
    entries = [Entry(path=f"/m{path}", content=body) for path, body in files.items()]
    for at in range(0, len(entries), 2_500):
        done = await fs.write(entries[at : at + 2_500], parents=True, authority=SYSTEM)
        assert done.success, done.errors
    # The caller with grants is given folders under a closed root; the one with no name has an open root with closed folders.
    assert (await fs.set_posture("/m", "none" if who == "bob" else "read", authority=SYSTEM)).success
    for folder in opened if who == "bob" else sorted({p.rsplit("/", 1)[0] for p in files if "/shut/" in p}):
        if who == "bob":
            assert (await fs.grant(f"/m{folder}", "bob", "read", authority=SYSTEM)).success
        else:
            assert (await fs.set_posture(f"/m{folder}", "none", authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    return fs, storage, schema


async def drop(fs: Any, schema: str) -> None:
    await fs.close()
    if schema:
        engine = create_async_engine(PG)
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


def answer(result: Any) -> tuple[Any, ...]:
    kept = [e.message[:40] for e in result.errors if str(e.severity) != "info"]
    return [(r.path, r.score, r.region_count) for r in result.rows], str(result.legs), str(result.lexical_stats), kept


def said(result: Any) -> str:
    return (
        f"{COUNTS.rung}, {COUNTS.ids} statements for the ids, depths {COUNTS.depths}, windows {COUNTS.windows}, "
        f"{len(result.rows)} rows, records {answer(result)[3]}"
    )


WORDS = [f"refund {'refund ' * (i % 7)}{'pad ' * (i % 11)}item {i}\n" for i in range(50)]


async def beside(home: str) -> None:
    print("\n## 20 readable files in one folder, hidden files beside them, a ceiling of 100\n")
    for name, who in (("a caller with no name", ANON), ("a caller with grants", BOB)):
        seen = []
        for hidden in (0, 60, 160):
            files = {f"/x/a/open/r{i}.txt": WORDS[i] for i in range(20)}
            files |= {f"/x/a/shut/h{i}.txt": "refund quietly kept\n" for i in range(hidden)}
            files |= {f"/x/b/z{i}.txt": "refund refund refund\n" for i in range(1_200)}
            with tempfile.TemporaryDirectory(dir=home) as inner:
                fs, _, schema = await store(inner, files, ["/x/a/open", "/x/b"], "bob" if who is BOB else "")
                rule.FLOOR, rule.Scope.folders, rule.Scope.joins = 100, ["/x/a"], []
                COUNTS.reset()
                result = await fs.search("refund item", paths=["/m/x/a"], authority=who)
                seen.append(answer(result))
                print(f"- {name}, {hidden} hidden: {said(result)}")
                await drop(fs, schema)
        print(f"- {name}: rows, scores, region counts, legs, statistics and records equal: {seen[0] == seen[1] == seen[2]}")


async def folders(home: str) -> None:
    print("\n## 201 folders with one readable file in each, 1,200 readable files elsewhere, a ceiling of 500\n")
    for name, who in (("a caller with no name", ANON), ("a caller with grants", BOB)):
        seen = []
        for hidden in (0, 400):
            files = {f"/s/d{i}/open/r.txt": WORDS[i % 50] for i in range(201)}
            files |= {f"/s/d{i % 201}/shut/h{i}.txt": "refund quietly kept\n" for i in range(hidden)}
            files |= {f"/x/b/z{i}.txt": "refund refund refund\n" for i in range(1_200)}
            opened = ["/x/b", *(f"/s/d{i}/open" for i in range(201))]
            with tempfile.TemporaryDirectory(dir=home) as inner:
                fs, _, schema = await store(inner, files, opened, "bob" if who is BOB else "")
                named = [f"/s/d{i}" for i in range(201)]
                rule.FLOOR, rule.Scope.folders, rule.Scope.joins = 500, named, []
                COUNTS.reset()
                result = await fs.search("refund item", paths=[f"/m{f}" for f in named], limit=20, authority=who)
                seen.append(answer(result))
                print(f"- {name}, {hidden} hidden: {said(result)}")
                await drop(fs, schema)
        print(f"- {name}: the two answers are equal: {seen[0] == seen[1]}")


async def deep_joins(home: str) -> None:
    print("\n## A glob of five folder names, which of them is rarest set by hidden files, a ceiling of 30\n")
    seen = []
    for common in ("e", "a"):
        files = {f"/g/a/b/c/d/e/r{i}.txt": WORDS[i] for i in range(20)}
        files |= {f"/g/a/b/c/d/q/r{i}.txt": "refund\n" for i in range(30)}
        files |= {f"/k/{common}/h{i}.txt": "refund quietly kept\n" for i in range(200)}
        with tempfile.TemporaryDirectory(dir=home) as inner:
            fs, _, schema = await store(inner, files, ["/g"], "bob")
            rule.FLOOR, rule.Scope.folders, rule.Scope.joins = 30, [], [("/g", ("a", "b", "c", "d", "e"))]
            COUNTS.reset()
            result = await fs.search("refund item", paths=["/m/g"], globs=["**/a/**/b/**/c/**/d/**/e/**"], limit=30, authority=BOB)
            seen.append(answer(result))
            print(f"- 200 hidden files beneath a folder named {common!r}: {said(result)}")
            await drop(fs, schema)
    print(f"- the two answers are equal: {seen[0] == seen[1]}")


async def ends(home: str) -> None:
    print("\n## Where a deeper probe is stopped, and a query of zeros\n")
    files = {f"/low/f{i}.txt": f"filler refund words number {i} that go on and on here" for i in range(60)}
    files |= {f"/top/f{i}.txt": "refund refund refund refund" for i in range(500)}
    fs, storage, schema = await store(home, files, [], "", 16)
    late = await fs.write([Entry(path="/m/low/late.txt", content="refund written late\n")], authority=SYSTEM)
    assert late.success
    rule.FLOOR, rule.Scope.folders, rule.Scope.joins = 10, ["/low"], []
    sm.FUSION_K, rule.PER_CHUNK, sm.VECTOR_DEPTH_FLOOR, sm.VECTOR_DEPTH_FACTOR = 100, 100, 10, 1
    for left in (None, 0, 2, 5):
        rule.Planted.left = left
        COUNTS.reset()
        result = await fs.search("refund", paths=["/m/low"], limit=10, authority=SYSTEM)
        chunks = Counter((r.path, g.start, g.end) for r in result.rows for g in r.regions)
        print(
            f"- second deadline passes after {left} readings: {said(result)}; {len(COUNTS.resolved)} statements for ranks; "
            f"the pending file answers: {'/m/low/late.txt' in [r.path for r in result.rows]}; "
            f"a chunk twice: {max(chunks.values(), default=0) > 1}"
        )
    print("\nThe vector leg on the exact rung, 20 ids to a statement, an exclusion that refuses 50 of the 61 files:\n")
    rule.FLOOR, rule.PER_IDS = 100, 20
    for left in (None, 0, 1, 2):
        rule.Planted.left = left
        COUNTS.reset()
        result = await fs.search("words", paths=["/m/low"], globs_not=["f[1-5]?.txt"], limit=20, authority=SYSTEM)
        print(f"- second deadline passes after {left} readings: {said(result)}; vector hits {result.legs['vector']['hits']}")
    rule.Planted.left, rule.Scope.folders, rule.PER_IDS = None, [], None

    async def zeros(_query: str) -> list[float]:
        return [0.0] * 16

    storage._host.embedder.embed_query = zeros
    COUNTS.reset()
    result = await fs.search("filler", paths=["/m/low", "/m/top"], limit=10, authority=SYSTEM)
    print(f"- a query of zeros: {said(result)}")
    await drop(fs, schema)


async def main() -> None:
    print(f"\n# {'Postgres 16' if 'pg' in sys.argv else 'SQLite'}")
    with tempfile.TemporaryDirectory() as home:
        await beside(home)
        await folders(home)
        await deep_joins(home)
        await ends(home)


asyncio.run(main())
