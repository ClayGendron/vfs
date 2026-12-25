"""The statements each call of the release's benchmark sends, and each step of the short set, on both engines.

A prototype of the two: it prints counts and answers, and no time.

    PYTHONPATH=. uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import random
import tempfile
from collections import Counter
from pathlib import Path as DiskPath
from uuid import uuid4

import asyncpg
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.support.documents import docx_bytes
from vfs import AsyncVirtualFileSystem, Authority, Entry, PostgresStorage, Principal, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
FILES = 2_000
SYSTEM, ADA, BOB = Authority.system(), Authority.of(Principal("ada")), Authority.of(Principal("bob"))
CONTROL = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
WORDS = [f"w{at}" for at in range(5_000)]
copies = [0]
_copy = asyncpg.Connection.copy_records_to_table


async def counted_copy(self, *args, **kwargs):
    copies[0] += 1
    return await _copy(self, *args, **kwargs)


asyncpg.Connection.copy_records_to_table = counted_copy


def corpus() -> list[Entry]:
    made = random.Random(11)
    entries = []
    for at in range(FILES):
        lines = [" ".join(made.choices(WORDS, k=10)) for _ in range(80)]
        if at % 200 == 0:
            lines[40] = "the needle stands here"
        entries.append(Entry(path=f"/work/d{at % 100:02}/f{at:05}.txt", content="\n".join(lines) + "\n"))
    return entries


class Counter_:
    def __init__(self, storage) -> None:
        self.seen: list[str] = []
        event.listen(storage.engine.sync_engine, "before_cursor_execute", self._note)

    def _note(self, conn, cursor, statement, parameters, context, executemany) -> None:
        self.seen.append(" ".join(statement.split()))

    def take(self) -> str:
        seen, self.seen = self.seen, []
        streamed, copies[0] = copies[0], 0
        kinds = Counter(sql.split()[0].upper() for sql in seen if not sql.upper().startswith(CONTROL))
        control = sum(sql.upper().startswith(CONTROL) for sql in seen)
        return f"{sum(kinds.values())} statements {dict(sorted(kinds.items()))}, {control} control, {streamed} COPY"


async def one(name: str, storage, reopened) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    counter = Counter_(storage)
    print(f"\n== {name}")
    assert (await fs.write(path="/a.md", content="hello\n", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    counter.take()
    entries = corpus()
    print("bytes", sum(len(entry.content) for entry in entries))
    done = await fs.write(entries, parents=True, authority=ADA)
    print("one batch", done.success, len(done.rows), counter.take())
    done = await storage.rebuild()
    print("rebuild", done.success, counter.take())
    for label in ("first", "second", "third"):
        got = await fs.read("/work/d07/f00007.txt", authority=ADA)
        print(label, "read", got.success, counter.take())
        got = await fs.grep("needle stands", authority=ADA)
        print(label, "grep", got.success, len(got.paths), counter.take())
        got = await fs.write(path=f"/work/d07/f{label}.txt", content="x" * 4_000, authority=ADA)
        print(label, "write, new", got.success, counter.take())
        got = await fs.write(path="/work/d07/f00007.txt", content=label * 800, authority=ADA)
        print(label, "write, replaced", got.success, counter.take())
    ranked = await fs.search("needle stands", limit=3, authority=ADA)
    print("search", ranked.success, len(ranked.rows))
    run = await fs.cli("cat /a.md | wc -l", authority=ADA)
    print("line", run.exit_code, run.stdout.split())
    refused = await fs.read("/a.md", authority=BOB)
    print("no grant", refused.success, [e.kind.value for e in refused.errors])
    wrote = await fs.write(path="/w.docx", data=docx_bytes(["a quorum of owls"]), authority=ADA)
    found = await fs.grep("quorum", authority=ADA)
    print("document", wrote.success, [str(p) for p in found.paths], [e.kind.value for e in found.errors])
    gone = await fs.delete("/a.md", authority=ADA)
    back = await fs.restore("/a.md", authority=ADA)
    print("restore", gone.success, back.success, [e.message for e in back.errors])
    await fs.close()
    again = AsyncVirtualFileSystem(storage=reopened())
    print("reopened", (await again.read("/a.md", authority=ADA)).one().content)
    await again.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = DiskPath(folder) / "bench.db"
        make = lambda: SQLiteStorage(path=path, embedder=HashEmbeddingProvider())  # noqa: E731
        await one("sqlite", make(), make)
    schema = f"vfs_p_{uuid4().hex[:8]}"
    engine = create_async_engine(URL)
    make = lambda: PostgresStorage(url=URL, schema=schema, embedder=HashEmbeddingProvider())  # noqa: E731
    try:
        await one("postgres 16", make(), make)
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
