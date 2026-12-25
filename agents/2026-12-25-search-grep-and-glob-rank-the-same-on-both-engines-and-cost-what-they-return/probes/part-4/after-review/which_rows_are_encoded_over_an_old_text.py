"""Whether a chunk is ever in the postings of two live segments, and whether an entry is ever encoded over an old text.

One: files are written, rewritten, put back to an earlier text, deleted, restored and copied over, with a refresh
after each step; every live posting's chunk is counted by segment. Two: a file beneath /tmp is indexed, the storage
then keeps session folders, and the file is edited and refreshed. SQLite and Postgres 16. Counts and states only.
"""

from __future__ import annotations

import asyncio
import tempfile

from sqlalchemy import select
from what_a_partial_caller_counts_today import SYSTEM, Path, store, write

from tests.support.oracles.postings import decode_postings
from vfs.storage.protocol import ResolvedPair
from vfs.storage.backends.database import indexing


async def held(storage):
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        live = await indexing.live_set(session, tables, await indexing.current_epoch(session, tables))
        rows = (await session.execute(select(tables.lex_postings.c.epoch, tables.lex_postings.c.doc_ids))).all()
    segments = {}
    for epoch, blob in rows:
        if epoch in live:
            for chunk in decode_postings(bytes(blob)):
                segments.setdefault(chunk, set()).add(epoch)
    return len(live), len(segments), sum(len(found) > 1 for found in segments.values())


async def walk(kind, tmp):
    storage, drop = await store(kind, tmp)
    try:
        at = [Path(f"/d/{n}.txt") for n in range(6)]
        await write(storage, {str(p): f"falcon first text {p}\n" for p in at})
        assert (await storage.rebuild()).success
        steps = {
            "rewritten": lambda: write(storage, {str(at[0]): "falcon second text\n", str(at[1]): "other second text\n"}),
            "put back": lambda: write(storage, {str(at[0]): f"falcon first text {at[0]}\n"}),
            "deleted": lambda: storage.delete(path=at[2], authority=SYSTEM),
            "restored": lambda: storage.restore(path=at[2], authority=SYSTEM),
            "copied over": lambda: storage.copy(operations=[ResolvedPair(at[3], at[4])], replace=True, authority=SYSTEM),
        }
        for name, step in steps.items():
            done = await step()
            assert done is None or done.success, (name, done.errors)
            assert (await storage.refresh()).success
            live, chunks, twice = await held(storage)
            print(f"  {name}: live segments {live}, chunks posted {chunks}, chunks in two segments {twice}")
    finally:
        await storage.close()
        await drop()


async def folders(kind, tmp):
    storage, drop = await store(kind, tmp)
    try:
        await write(storage, {"/tmp/note.txt": "falcon old words\n", "/d/a.txt": "falcon here\n"})
        assert (await storage.rebuild()).success
        storage.keep_session_folders()
        entry, docs = storage._host.tables.entry, storage._host.tables.lex_docs
        await write(storage, {"/tmp/note.txt": "new words\n"})
        assert (await storage.refresh()).success
        async with storage._host.session_factory() as session:
            row = (await session.execute(select(entry.c.entry_id, entry.c.encoded, entry.c.indexable).where(entry.c.path == "/tmp/note.txt"))).one()
            left = len((await session.execute(select(docs.c.chunk_id).where(docs.c.entry_id == row.entry_id))).all())
        print(f"  beneath /tmp, edited and refreshed: encoded {bool(row.encoded)}, indexable {bool(row.indexable)}, doc rows of its old text {left}")
    finally:
        await storage.close()
        await drop()


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("sqlite", "postgres"):
            print(kind)
            await walk(kind, tmp)
            await folders(kind, tmp)


asyncio.run(main())
