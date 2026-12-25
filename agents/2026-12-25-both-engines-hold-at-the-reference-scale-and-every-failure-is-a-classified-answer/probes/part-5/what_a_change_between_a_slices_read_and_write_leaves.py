"""What a slice of the chunk pass holds while it splits, and what a change in between leaves, today and in three steps.

    timeout 280 uv run python what_a_change_between_a_slices_read_and_write_leaves.py

``today`` is the tree at 0b0dbfda. ``three`` is the model in three_steps.py. The slice is held between its read and its split, and a
second storage on the same database makes one change. On SQLite today the change cannot be made there: the slice holds the
writer. Then what the pass left for the changed file is read, before and after one more pass. Prints rows and counts.
"""

from __future__ import annotations

import asyncio
import sys

import three_steps
from places import place
from sqlalchemy import event, func, select

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import indexing, maintenance, seams
from vfs.storage.protocol import ResolvedPair

TODAY = maintenance._chunk_slices
FORMS = {"today": TODAY, "three": three_steps.slices}
P = Path


async def edit(s):
    return await s.write(entries=[Entry(path=P("/d/a.md"), content="NEW [n](/new.md)\n")])


async def delete(s):
    return await s.delete(path=P("/d/a.md"))


async def purge(s):
    assert (await s.delete(path=P("/d/a.md"))).success
    return await s.destroy(path=P("/.vfs/trash/d/a.md"))


async def move_above(s):
    return await s.move(operations=[ResolvedPair(P("/d"), P("/e"))])


CHANGES = {"edit": edit, "delete": delete, "purge": purge, "its folder moved": move_above}


async def left(s, entry_id):
    """The chunk rows and out-edges the database holds for *entry_id*, and whether its row stands and is chunked."""
    t = s._host.tables
    async with s.engine.connect() as c:
        row = (await c.execute(select(t.entry.c.path, t.entry.c.chunked, t.entry.c.deleted_at)
                               .where(t.entry.c.entry_id == entry_id))).first()
        texts = (await c.execute(select(t.chunks.c.content).where(t.chunks.c.entry_id == entry_id))).scalars().all()
        paths = (await c.execute(select(t.entry.c.path).select_from(t.edges.join(t.entry, t.entry.c.entry_id ==
                 t.edges.c.target_id)).where(t.edges.c.source_id == entry_id, t.edges.c.edge_type == "links"))).scalars()
        state = "no row" if row is None else f"{'deleted' if row.deleted_at else 'live'} chunked={bool(row.chunked)}"
        return f"[{state}; chunks={[x.strip() for x in texts]}; links={sorted(paths)}]"


async def race(engine, form, name):
    maintenance._chunk_slices = FORMS[form]
    async with place(engine) as make:
        s, rival = make(), make()
        body = "OLD [r](rel.md)\n"
        files = {"/d/a.md": body, "/d/rel.md": "x\n", "/new.md": "x\n", "/e2/rel.md": "x\n"}
        for path, content in files.items():
            answer = await s.write(entries=[Entry(path=P(path), content=content)], parents=True)
            assert answer.success, answer.errors
        t = s._host.tables
        async with s.engine.connect() as c:
            entry_id = (await c.execute(select(t.entry.c.entry_id).where(t.entry.c.path == "/d/a.md"))).scalar_one()
        returned = None

        async def change():
            nonlocal returned
            seams.clear("rebuild:before-chunk-split")
            task = asyncio.ensure_future(CHANGES[name](rival))
            done, _ = await asyncio.wait({task}, timeout=2)
            returned = bool(done)
            if done:
                assert task.result().success, task.result().errors
            change.task = task

        seams.install("rebuild:before-chunk-split", change)
        first = await s.rebuild()
        await asyncio.wait({change.task})
        if not returned:
            print(f"  {form:5} {name}: the change waited for the slice")
        else:
            print(f"  {form:5} {name}: pass={first.success} left", await left(s, entry_id), end=" ")
            again = await s.rebuild()
            print(f"after one more pass={again.success}", await left(s, entry_id))
        await rival.close()
        await s.close()


async def waits(engine, form):
    """Ten slices, a write begun in the first: the slice whose split had begun when the write was answered."""
    maintenance._chunk_slices = FORMS[form]
    async with place(engine) as make:
        s, rival = make(), make()
        size = indexing.CHUNK_SLICE_ENTRIES
        entries = [Entry(path=P(f"/f{n:05}.txt"), content=f"body {n}\n" * 60) for n in range(size * 10)]
        assert (await s.write(entries=entries)).success
        begun, landed, transactions, statements = 0, None, 0, 0

        async def write():
            nonlocal landed
            answer = await rival.write(entries=[Entry(path=P("/other.txt"), content="w")])
            landed = (begun, answer.success)

        async def at_split():
            nonlocal begun, writing
            begun += 1
            if begun == 1:
                writing = asyncio.ensure_future(write())

        def sent(_c, _cur, sql, *_):
            nonlocal transactions, statements
            if 1 <= begun < 9:
                statements += not sql.startswith("BEGIN")
                transactions += sql.startswith("BEGIN")

        writing = None
        event.listen(s.engine.sync_engine, "before_cursor_execute", sent)
        with seams.installed("rebuild:before-chunk-split", at_split):
            await s.rebuild()
        await writing
        print(f"  {form:5} slices={begun} a write begun in slice 1 was answered with (slice, success)={landed};",
              f"statements from slice 1 to slice 9: {statements}, BEGINs seen: {transactions}")
        await rival.close()
        await s.close()


async def main():
    for engine in sys.argv[1:] or ("sqlite", "asyncpg", "psycopg"):
        print(f"## {engine}")
        for form in FORMS:
            for name in CHANGES:
                await race(engine, form, name)
        for form in FORMS:
            await waits(engine, form)


asyncio.run(main())
