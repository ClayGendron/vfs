"""Run two rules of the older pages: a directory that leads to a visible file, and one storage under both faces."""

from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, DatabaseStorage, Principal, VirtualFileSystem

REPO = Path(__file__).resolve().parents[5]
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


async def roads() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/eng/specs/a.md", content="a\n", parents=True, authority=SYSTEM)
    await fs.write(path="/eng/other.md", content="b\n", authority=SYSTEM)
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/eng/specs", "ann", "read", authority=SYSTEM)
    for at in ("/", "/eng"):
        for row in (await fs.ls(at, authority=ANN)).rows:
            if row.path.startswith("/eng"):
                shown = {k: str(v) for k, v in row.model_dump(exclude_none=True).items() if v not in ((), [], False)}
                print(f"- `ls {at}` for ann shows {shown}")
    wrote = await fs.write(path="/eng/new.md", content="x\n", authority=ANN)
    print(f"- a write of `/eng/new.md` by ann answers {[str(e.kind) for e in wrote.errors]}")
    nobody = await fs.ls("/eng", authority=Authority.anonymous())
    print(f"- `ls /eng` with no name answers {[str(e.kind) for e in nobody.errors]}")
    await fs.close()


async def schema(words: str) -> None:
    engine = create_async_engine(URL)
    async with engine.begin() as connection:
        await connection.execute(text(words))
    await engine.dispose()


async def written(storage: DatabaseStorage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    print(f"- one storage on Postgres, written through the asynchronous face: success {(await fs.write(path='/a.md', content='a', authority=SYSTEM)).success}")


def faces() -> None:
    name = f"vfs_p_{uuid.uuid4().hex[:8]}"
    asyncio.run(schema(f"create schema {name}"))
    try:
        storage = DatabaseStorage(url=URL, schema=name)
        with asyncio.Runner() as runner:
            runner.run(written(storage))
            plain = VirtualFileSystem(storage=storage)
            try:
                answer = plain.read("/a.md", authority=SYSTEM)
                print(f"- the same storage, read through the plain face: success {answer.success}, {[str(e.kind) for e in answer.errors]}")
            except Exception as fault:
                print(f"- the same storage, read through the plain face, raises {type(fault).__name__}: {re.sub('<.*>', '...', str(fault))[:90]}")
        own = VirtualFileSystem(storage=DatabaseStorage(url=URL, schema=name))
        print(f"- a storage of its own, read through the plain face: success {own.read('/a.md', authority=SYSTEM).success}")
        own.close()
    finally:
        asyncio.run(schema(f"drop schema {name} cascade"))


def main() -> None:
    pages = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "documentation").rglob("*.md"))
    print(f"- pages of `documentation/` that hold 'directories leading to': {pages.count('directories leading to')}; 'asyncpg' beside 'loop' on one line: {len(re.findall(r'(?m)^.*asyncpg.*loop.*$', pages))}")
    asyncio.run(roads())
    faces()


main()
