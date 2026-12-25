"""What `search` on `dev` answers in a scope it does not read whole, for a whole and a partial caller.

SQLite. Three cases: the wide rung for each caller, a narrow list whose vector window one file fills, and one
folder whose readable files stay the same while hidden files are added beside them. Counts and states only.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as DiskPath

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import search as search_module

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


def said(result: object) -> str:
    kept = [f"{e.message[:62]} {e.data or ''}" for e in result.errors if str(e.severity) != "info"]
    return f"{len(result.rows)} rows, vector tier {((result.legs or {}).get('vector') or {}).get('tier')}, records {kept}"


async def made(home: str, files: dict[str, str], embedder: object = None) -> tuple[AsyncVirtualFileSystem, SQLiteStorage]:
    storage = SQLiteStorage(path=DiskPath(home) / "a.db", embedder=embedder)
    fs = AsyncVirtualFileSystem(storage=storage)
    entries = [Entry(path=path, content=body) for path, body in files.items()]
    for at in range(0, len(entries), 5_000):
        assert (await fs.write(entries[at : at + 5_000], parents=True, authority=SYSTEM)).success
    return fs, storage


async def wide() -> None:
    print("\n## A folder past the budget, better files outside it\n")
    files = {f"/pub/low/f{i}.txt": f"filler refund words number {i} that go on and on here" for i in range(600)}
    files |= {f"/pub/top/f{i}.txt": "refund refund refund refund" for i in range(4_500)}
    files |= {"/hid/x.txt": "nothing"}
    with tempfile.TemporaryDirectory() as home:
        fs, storage = await made(home, files)
        await fs.set_posture("/", "none", authority=SYSTEM)
        await fs.grant("/pub", "bob", "read", authority=SYSTEM)
        await storage.rebuild()
        search_module.SCOPE_ID_BUDGET = 500
        for name, who in (("whole caller", SYSTEM), ("partial caller", BOB)):
            print(f"- {name}, /pub/low: {said(await fs.search('refund', paths=['/pub/low'], authority=who))}")
        search_module.SCOPE_ID_BUDGET = 5_000
        for name, who in (("whole caller", SYSTEM), ("partial caller", BOB)):
            print(f"- {name}, /pub/low scored exactly: {said(await fs.search('refund', paths=['/pub/low'], authority=who))}")
        await fs.close()


async def window() -> None:
    print("\n## A list of twelve files, one of which fills the vector window\n")
    sections = "".join(f"## Section {i}\n\n{'lantern section prose ' * 90}\n\n" for i in range(300))
    files = {"/l/big.md": sections} | {f"/l/s{i}.md": f"river stone {i} lamp\n" for i in range(11)}
    with tempfile.TemporaryDirectory() as home:
        fs, storage = await made(home, files, HashEmbeddingProvider(64))
        await storage.rebuild()
        for limit in (3, 10):
            result = await fs.search("lantern section prose", paths=list(files), limit=limit, authority=SYSTEM)
            hits = result.legs["vector"]["hits"]
            print(f"- limit {limit}: {said(result)}; files the vector leg found: {hits} of 12")
        await fs.close()


async def hidden() -> None:
    print("\n## One folder, 20 readable files, hidden files added beside them (budget 100)\n")
    words = [f"refund {'refund ' * (i % 7)}{'pad ' * (i % 11)}item {i}\n" for i in range(20)]
    for extra in (0, 60, 160):
        files = {f"/x/a/open/r{i}.txt": words[i] for i in range(20)}
        files |= {f"/x/a/shut/h{i}.txt": "refund quietly kept\n" for i in range(extra)}
        files |= {f"/x/b/z{i}.txt": "refund refund refund\n" for i in range(1_200)}
        with tempfile.TemporaryDirectory() as home:
            fs, storage = await made(home, files, HashEmbeddingProvider(64))
            await fs.set_posture("/", "none", authority=SYSTEM)
            for folder in ("/x/a/open", "/x/b"):
                await fs.grant(folder, "bob", "read", authority=SYSTEM)
            await storage.rebuild()
            search_module.SCOPE_ID_BUDGET = 100
            result = await fs.search("refund item", paths=["/x/a"], limit=10, authority=BOB)
            rows = [(r.path, round(r.score, 4)) for r in result.rows]
            print(f"- {extra} hidden: {said(result)}")
            print(f"  legs lexical {result.legs['lexical']['hits']}, vector {result.legs['vector']['hits']}; first {rows[:3]}, last {rows[-1:]}")
            await fs.close()


async def main() -> None:
    print("# What `search` answers in a scope it does not read whole")
    await wide()
    await window()
    await hidden()


asyncio.run(main())
