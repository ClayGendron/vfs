"""What part 7's rule, patched in memory, answers for the cases `dev` gets wrong. SQLite, and Postgres 16 with `pg`."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import uuid
from pathlib import Path as DiskPath

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(__file__))
import the_rule_in_memory as rule

from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, Principal, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import search as sm

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
rule = sys.modules.setdefault("the_rule_in_memory", rule)
COUNTS = rule.install()


def said(result: object) -> str:
    kept = [e.message[:60] for e in result.errors if str(e.severity) != "info"]
    return (
        f"{len(result.rows)} rows, records {kept}; {COUNTS.rung}, depths {COUNTS.depths}, ranks resolved {COUNTS.ranks}, "
        f"chunk ids {COUNTS.chunk_ids}, windows {COUNTS.windows}"
    )


async def store(home: str, files: dict[str, str], open_: list[str], embedder: object = None) -> tuple:
    if "pg" in sys.argv:
        schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
        engine = create_async_engine(PG)
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        await engine.dispose()
        storage = PostgresStorage(url=PG, schema=schema, embedder=embedder)
    else:
        schema, storage = "", SQLiteStorage(path=DiskPath(home) / "a.db", embedder=embedder)
    fs = AsyncVirtualFileSystem(storage=storage)
    entries = [Entry(path=path, content=body) for path, body in files.items()]
    for at in range(0, len(entries), 2_500):
        done = await fs.write(entries[at : at + 2_500], parents=True, authority=SYSTEM)
        assert done.success, done.errors
    await fs.set_posture("/", "none", authority=SYSTEM)
    for folder in open_:
        assert (await fs.grant(folder, "bob", "read", authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    return fs, storage, schema


async def drop(fs: object, schema: str) -> None:
    await fs.close()
    if schema:
        engine = create_async_engine(PG)
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


async def ask(fs: object, query: str, folders: list[str], who: object, **rest: object) -> object:
    COUNTS.reset()
    rule.Scope.folders, rule.Scope.files = folders, []
    return await fs.search(query, paths=folders, authority=who, **rest)


async def main() -> None:
    print(f"\n# {'Postgres 16' if 'pg' in sys.argv else 'SQLite'}\n\n## A folder past the ceiling, better files outside it\n")
    files = {f"/pub/low/f{i}.txt": f"filler refund words number {i} that go on and on here" for i in range(600)}
    files |= {f"/pub/top/f{i}.txt": "refund refund refund refund" for i in range(4_500)}
    files |= {"/one/f.txt": "one long line that says refund once and then goes on and on", "/one/g.txt": "other"}
    files |= {f"/one/n{i}.txt": "nothing here" for i in range(30)}
    with tempfile.TemporaryDirectory() as home:
        fs, _, schema = await store(home, files, ["/pub", "/one"])
        for folder in ("/pub/low", "/one"):
            answers = {}
            for floor in (10_000, 20):
                rule.FLOOR = floor
                for name, who in (("whole", SYSTEM), ("partial", BOB)):
                    result = await ask(fs, "refund", [folder], who)
                    answers[floor, name] = [r.path for r in result.rows]
                    print(f"- {folder}, ceiling {floor}, {name}: {said(result)}")
            print(f"- {folder}: one order on every rung and for both callers: {len({tuple(a) for a in answers.values()}) == 1}")
        await drop(fs, schema)
    print("\n## A list of twelve files, one of which fills the vector window\n")
    sections = "".join(f"## Section {i}\n\n{'lantern section prose ' * 90}\n\n" for i in range(300))
    files = {"/l/big.md": sections} | {f"/l/s{i}.md": f"river stone {i} lamp\n" for i in range(11)}
    with tempfile.TemporaryDirectory() as home:
        fs, _, schema = await store(home, files, ["/l"], HashEmbeddingProvider(64))
        rule.FLOOR = 10_000
        result = await ask(fs, "lantern section prose", ["/l"], SYSTEM)
        print(f"- the folder, limit 10: {said(result)}")
        COUNTS.reset()
        rule.Scope.folders, rule.Scope.files = [], ["/l/big.md"]
        print(f"- the one file: {said(await fs.search('lantern section prose', paths=['/l/big.md'], authority=SYSTEM))}")
        await drop(fs, schema)
    print("\n## One folder, 20 readable files, hidden files added beside them (ceiling 100)\n")
    words = [f"refund {'refund ' * (i % 7)}{'pad ' * (i % 11)}item {i}\n" for i in range(20)]
    seen = []
    for extra in (0, 60, 160):
        files = {f"/x/a/open/r{i}.txt": words[i] for i in range(20)}
        files |= {f"/x/a/shut/h{i}.txt": "refund quietly kept\n" for i in range(extra)}
        files |= {f"/x/b/z{i}.txt": "refund refund refund\n" for i in range(1_200)}
        with tempfile.TemporaryDirectory() as home:
            fs, _, schema = await store(home, files, ["/x/a/open", "/x/b"], HashEmbeddingProvider(64))
            rule.FLOOR = 100
            result = await ask(fs, "refund item", ["/x/a"], BOB)
            seen.append(([(r.path, r.score, r.region_count) for r in result.rows], str(result.legs)))
            print(f"- {extra} hidden: {said(result)}; hits {result.legs['lexical']['hits']} and {result.legs['vector']['hits']}")
            await drop(fs, schema)
    print(f"- rows, scores, region counts and legs equal in all three: {seen[0] == seen[1] == seen[2]}")


asyncio.run(main())
