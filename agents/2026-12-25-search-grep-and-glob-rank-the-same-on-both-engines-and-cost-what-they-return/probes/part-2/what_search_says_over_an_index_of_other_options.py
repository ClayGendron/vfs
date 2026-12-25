"""What search answers over an index built by another tokenizer, or by another splitter; and what its statements count.

The prototype splits the search half into sixteen digits of lexical options and sixteen of the chunk generation.
Run with one argument, sqlite or postgres.
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
import tempfile
from uuid import uuid4

from sqlalchemy import and_, case, event, func, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import Entry, PostgresStorage, SQLiteStorage
from vfs.models import chunking, lexical
from vfs.storage.backends.database import indexing, search

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


def quarter(facts: str) -> str:
    return hashlib.sha256(facts.encode()).hexdigest()[:16]


def said(result) -> str:  # noqa: ANN001
    return f"{len(result.rows)} rows, errors {[(e.kind.value, e.message[:40]) for e in result.errors]}"


async def probe(storage) -> None:  # noqa: ANN001
    sent: list[str] = []
    files = [Entry(path=f"/f{i}.md", content=f"getUserName call {i}\n") for i in range(5)]
    assert (await storage.write(entries=files)).success
    # The kernel's tokenizer is compiled, so an older rule is stood in for: its term is renamed, its hash replaced.
    real = lexical.TOKENIZER_VERSION
    t = storage._host.tables
    assert (await storage.rebuild()).success
    print(f"- search 'user' over the index of the running code: {said(await storage.search(query='user'))}")
    engine = storage._host.engine
    async with engine.begin() as conn:
        for table in (t.lex_df, t.lex_postings):
            await conn.execute(update(table).where(table.c.term == "user").values(term="usr0"))
        await conn.execute(
            update(t.gram_epochs).values(
                options_hash=func.substr(t.gram_epochs.c.options_hash, 1, 32) + "0" * 32
            )
        )
    print(f"- search 'user' over an index of another tokenizer: {said(await storage.search(query='user'))}")
    grepped = await storage.grep(pattern="user", case_mode="insensitive")
    print(f"- grep 'user' over the same index: {said(grepped)}")
    print(f"- refresh over the same index: {[(e.kind.value, e.message) for e in (await storage.refresh()).errors]}")
    assert (await storage.rebuild()).success
    print(f"- search 'user' after one rebuild: {said(await storage.search(query='user'))}")
    assert lexical.TOKENIZER_VERSION == real

    event.listen(engine.sync_engine, "before_cursor_execute", lambda *a: sent.append(a[2]))
    await storage.search(query="user")
    before = len(sent)

    async def flagged(session, tables, pointer):  # noqa: ANN001, ANN202
        if pointer is None:
            return ()
        epochs = tables.gram_epochs
        lexical_digits = func.substr(epochs.c.options_hash, 33, 16)
        fresh = and_(
            epochs.c.format_version == indexing.INDEX_FORMAT_VERSION,
            lexical_digits == quarter(lexical.options_fingerprint()),
        )
        stmt = select(epochs.c.epoch, case((fresh, 1), else_=0)).where(indexing.is_live(tables, pointer))
        rows = (await session.execute(stmt.order_by(epochs.c.epoch))).all()
        flags.append([flag for _, flag in rows])
        return tuple(epoch for epoch, _ in rows)

    flags: list[list[int]] = []
    halves = (indexing.search_options_digest, search.live_set)
    split = lambda: quarter(lexical.options_fingerprint()) + quarter(indexing.chunk_generation())  # noqa: E731
    indexing.search_options_digest, search.live_set = split, flagged
    try:
        assert (await storage.rebuild()).success
        sent.clear()
        found = await storage.search(query="user")
        print(f"- statements of one search: {before} today, {len(sent)} with the flag in the live set's statement")
        print(f"- prototype, index of the running code: {len(found.rows)} rows, current flags {flags[-1]}")
        generation = indexing.chunk_generation
        indexing.chunk_generation = lambda: chunking.chunk_generation() + "-bumped"
        found = await storage.search(query="user")
        print(f"- prototype, the splitter's generation bumped: {len(found.rows)} rows, current flags {flags[-1]}")
        indexing.chunk_generation = generation
        lexical.TOKENIZER_VERSION = real + 1
        found = await storage.search(query="user")
        print(f"- prototype, the tokenizer's version bumped: {len(found.rows)} rows, current flags {flags[-1]}")
        lexical.TOKENIZER_VERSION = real
    finally:
        indexing.search_options_digest, search.live_set = halves


async def main(engine_name: str) -> None:
    print(f"\n## {engine_name}\n")
    if engine_name == "sqlite":
        with tempfile.TemporaryDirectory() as folder:
            storage = SQLiteStorage(path=f"{folder}/a.db")
            await probe(storage)
            await storage.close()
        return
    schema = f"vfs_p_{uuid4().hex[:8]}"
    admin = create_async_engine(URL)
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    try:
        await probe(storage)
    finally:
        await storage.close()
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


asyncio.run(main(sys.argv[1]))
