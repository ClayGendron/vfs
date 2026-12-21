"""What a destroy leaves in the lexical and gram tables, and what the next rebuilds do with it.

An in-memory SQLite store holds two text files. One is indexed, deleted and destroyed at its trash path;
the rows of the index tables that still name it are counted at each step. Nothing in the tree is edited.
"""

import asyncio

from sqlalchemy import func, select

from vfs import AsyncVirtualFileSystem
from vfs.storage.backends.memory import InMemoryStorage

TERM = "quokkazebra"


async def counts(storage, entry_id):
    """The rows that name the file or its one unique term, and each index table's rows by epoch."""
    # The store has one connection; a write's background statistics pass is let finish before it is borrowed.
    await asyncio.sleep(0.3)
    tables = storage._host.tables
    docs, postings, df = tables.lex_docs, tables.lex_postings, tables.lex_df
    async with storage._host.engine.connect() as conn:
        named = {
            "lex_docs(entry_id)": select(func.count()).select_from(docs).where(docs.c.entry_id == entry_id),
            "lex_postings(term)": select(func.count()).select_from(postings).where(postings.c.term == TERM),
            "lex_df(term)": select(func.count()).select_from(df).where(df.c.term == TERM),
            "chunks(entry_id)": select(func.count())
            .select_from(tables.chunks)
            .where(tables.chunks.c.entry_id == entry_id),
            "entries(entry_id)": select(func.count())
            .select_from(tables.entry)
            .where(tables.entry.c.entry_id == entry_id),
        }
        out = {label: (await conn.execute(stmt)).scalar_one() for label, stmt in named.items()}
        by_epoch = {}
        for label, table in (
            ("lex_docs", docs),
            ("lex_postings", postings),
            ("lex_df", df),
            ("grams", tables.posting_list),
        ):
            stmt = select(table.c.epoch, func.count()).group_by(table.c.epoch).order_by(table.c.epoch)
            by_epoch[label] = [tuple(row) for row in (await conn.execute(stmt)).all()]
        stats = [
            tuple(row)
            for row in (await conn.execute(select(tables.lex_stats.c.epoch, tables.lex_stats.c.n_docs))).all()
        ]
        state = [dict(row) for row in (await conn.execute(select(tables.index_state))).mappings().all()]
    return out, by_epoch, stats, state


async def step(label, storage, entry_id):
    out, by_epoch, stats, state = await counts(storage, entry_id)
    print(f"== {label}")
    print(f"   rows naming the file or its term: {out}")
    print(f"   rows by (epoch, count): {by_epoch}")
    print(f"   lex_stats (epoch, n_docs): {stats}")
    print(f"   index_state: {state}")


def brief(result):
    errors = [(str(e.kind), e.message) for e in result.errors]
    return f"success={result.success} rows={[str(r.path) for r in getattr(result, 'rows', [])]} errors={errors}"


async def main():
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.write(path="/a.md", content=f"{TERM} wombat\n")
    await fs.write(path="/keep.md", content="persistent heron\n")
    entry = storage._host.tables.entry
    await asyncio.sleep(0.3)
    async with storage._host.engine.connect() as conn:
        entry_id = (await conn.execute(select(entry.c.entry_id).where(entry.c.path == "/a.md"))).scalar_one()
    await step("1. two files written, no rebuild yet", storage, entry_id)
    print("   rebuild:", (await storage.rebuild()).success)
    await step("2. after rebuild()", storage, entry_id)
    print("   search live:", brief(await fs.search(TERM)))
    print("   delete:", brief(await fs.delete("/a.md")))
    await step("3. after delete('/a.md')", storage, entry_id)
    print("   rebuild:", (await storage.rebuild()).success)
    await step("4. after rebuild(), the file in the trash", storage, entry_id)
    print("   search trash:", brief(await fs.search(TERM, paths=["/.vfs/trash/a.md"])))
    print("   destroy:", brief(await fs.destroy("/.vfs/trash/a.md")))
    await step("5. after destroy('/.vfs/trash/a.md')", storage, entry_id)
    print("   search trash:", brief(await fs.search(TERM, paths=["/.vfs/trash/a.md"])))
    print("   search all:", brief(await fs.search(TERM)))
    print("   rebuild:", (await storage.rebuild()).success)
    await step("6. after one more rebuild()", storage, entry_id)
    print("   rebuild:", (await storage.rebuild()).success)
    await step("7. after a second rebuild()", storage, entry_id)
    await fs.write(path="/other.md", content="unrelated ibis\n")
    print("   rebuild:", (await storage.rebuild()).success)
    await step("8. after an unrelated write and rebuild()", storage, entry_id)
    print("   search all:", brief(await fs.search(TERM)))


asyncio.run(main())
