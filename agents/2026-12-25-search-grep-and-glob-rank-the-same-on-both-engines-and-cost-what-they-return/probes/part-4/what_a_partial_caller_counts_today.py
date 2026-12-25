"""What a partial caller's statistics count before a pass, today and with one term added; and the plan of each join.

Runs the product on SQLite, on the generic floor's clause fan (SQLite with no range list), and on Postgres 16.
`with the term` runs the same functions with `entry.c.encoded` added to the joins, edited in memory only.
Prints counts, exports and plans; no clock.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import re
import sys
import tempfile
import uuid
from dataclasses import replace

from sqlalchemy import event, select, text, update
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import lexical as lex
from vfs.storage.backends.database import search as search_module
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SHIPPED = {name: getattr(lex, name) for name in ("_visible_corpus", "_visible_chunks", "chunk_ids_for")}


def with_term():
    corpus = inspect.getsource(SHIPPED["_visible_corpus"])
    corpus = corpus.replace("in_live = membership(docs.c.epoch, epochs, profile)", "in_live = and_(membership(docs.c.epoch, epochs, profile), entry.c.encoded)")
    corpus = corpus.replace(
        "on_visible = pinned_join(visible, docs, docs.c.entry_id == visible.c.entry_id, profile)",
        "held = pinned_join(visible, entry, entry.c.entry_id == visible.c.entry_id, profile)\n            on_visible = pinned_join(held, docs, docs.c.entry_id == entry.c.entry_id, profile)",
    )
    chunks = inspect.getsource(SHIPPED["_visible_chunks"])
    chunks = chunks.replace("membership(docs.c.chunk_id, chunk, profile))", "membership(docs.c.chunk_id, chunk, profile), entry.c.encoded)")
    assert corpus.count("entry.c.encoded") == 1 and corpus.count("pinned_join(") == 2 and chunks.count("entry.c.encoded") == 1
    scoped = inspect.getsource(SHIPPED["chunk_ids_for"])
    scoped = scoped.replace("membership(entry.c.id, chunk, profile))", "membership(entry.c.id, chunk, profile), entry.c.encoded)")
    assert scoped.count("entry.c.encoded") == 1
    exec(corpus, lex.__dict__)
    exec(scoped, lex.__dict__)
    search_module.chunk_ids_for = lex.chunk_ids_for
    exec(chunks, lex.__dict__)


def shipped():
    lex.__dict__.update(SHIPPED)
    search_module.chunk_ids_for = lex.chunk_ids_for


async def store(kind, tmp):
    if kind == "postgres":
        name = f"vfs_p_{uuid.uuid4().hex[:8]}"
        admin = create_async_engine(PG)
        async with admin.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {name}"))

        async def drop():
            async with admin.begin() as conn:
                await conn.execute(text(f"DROP SCHEMA {name} CASCADE"))
            await admin.dispose()

        return PostgresStorage(url=PG, schema=name), drop

    async def nothing():
        return None

    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/{uuid.uuid4().hex}.db")
    if kind == "floor":
        await storage.mkdir(path=Path("/warm"), authority=SYSTEM)
        unjoined = replace(storage._host.profile, range_source=None)
        EngineHost.profile = property(lambda self: unjoined)
    return storage, nothing


async def write(storage, files):
    done = await storage.write(entries=[Entry(path=Path(p), content=c) for p, c in files.items()], parents=True, authority=SYSTEM)
    assert done.success, done.errors


async def share(storage, *folders):
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    for folder in folders:
        assert (await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)).success


async def seen(storage, query, who=BOB):
    r = await storage.search(query=query, authority=who, limit=50)
    assert r.success, r.errors
    x = r.lexical_stats
    return {"n_docs": x["n_docs"], "avg_dl": round(x["avg_dl"], 6), "df": {t: v["df"] for t, v in x["terms"].items()}, "rows": [(str(o.path), o.score) for o in r.rows]}


async def superseded(kind, tmp):
    storage, drop = await store(kind, tmp)
    try:
        await write(storage, {"/pub/plan.txt": "falcon launch plan\n", "/pub/gone.txt": "falcon notes to delete\n", "/pub/other.txt": "other words here\n", "/hid/x.txt": "falcon hidden\n"})
        assert (await storage.rebuild()).success
        await write(storage, {"/pub/plan.txt": "nothing to see in this longer text at all\n"})
        assert (await storage.delete(path=Path("/pub/gone.txt"), authority=SYSTEM)).success
        await share(storage, "/pub")
        old = await storage.read(path=Path("/pub/plan.txt"), version=1, authority=BOB)
        print("  bob, granted after the rewrite, reads version 1:", [r.content for r in old.rows], [e.kind for e in old.errors])
        print("  before a pass:       ", await seen(storage, "falcon other"))
        with_term()
        print("  before, with the term:", await seen(storage, "falcon other"))
        print("  the new text, with it:", await seen(storage, "longer"))
        shipped()
        assert (await storage.refresh()).success
        print("  after a pass:        ", await seen(storage, "falcon other"))
    finally:
        shipped()
        await storage.close()
        await drop()


async def hidden_half(kind, tmp):
    answers = []
    for hidden in (False, True):
        storage, drop = await store(kind, tmp)
        try:
            files = {f"/pub/f{n:03}.txt": "lantern " * (n % 4 + 1) + "harbour " * (n % 3) + f"word{n}\n" for n in range(40)}
            if hidden:
                files |= {f"/hid/h{n:03}.txt": "lantern harbour harbour secret\n" * (n % 5 + 1) for n in range(40)}
            await write(storage, files)
            await share(storage, "/pub")
            assert (await storage.rebuild()).success
            answers.append(await seen(storage, "lantern harbour secret"))
        finally:
            await storage.close()
            await drop()
    print("  hidden half absent and present answer alike:", answers[0] == answers[1], {k: v for k, v in answers[1].items() if k != "rows"})


async def zero_mean(kind, tmp):
    storage, drop = await store(kind, tmp)
    try:
        await write(storage, {"/pub/rule.txt": "- - -\n"})
        assert (await storage.rebuild()).success
        await write(storage, {"/pub/short.txt": "kestrel\n", "/pub/long.txt": "kestrel " + "filler " * 200 + "\n", "/hid/h.txt": "kestrel hidden\n"})
        done = await storage.refresh()
        await share(storage, "/pub")
        got = []
        real = lex.visible_lexicon
        search = search_module

        async def spy(*a):
            got.append(await real(*a))
            return got[-1]

        search.visible_lexicon = spy
        await seen(storage, "kestrel")
        search.visible_lexicon = real
        found = got[0]
        from vfs.models.lexical import score_blocks

        top = score_blocks(found.blocks, found.idfs, found.stats.avg_dl, 10**9, candidates=found.visible)
        print("  refresh on a base of no words:", done.success, " greatest bound", round(max(b.bound for b in found.blocks), 6), " greatest true weight", round(top[0][1], 6))
    finally:
        await storage.close()
        await drop()


async def plans(kind, tmp):
    storage, drop = await store(kind, tmp)
    try:
        files = {f"/d{n % 50}/f{n}.md": f"lantern {n}\n" for n in range(6000)} | {f"/pub/p{n}.md": "lantern\n" for n in range(60)}
        await write(storage, files)
        assert (await storage.rebuild()).success
        await share(storage, "/pub")
        await write(storage, {f"/d{n % 50}/f{n}.md": "changed\n" for n in range(20)} | {"/pub/p0.md": "changed\n"})
        async with storage._host.engine.connect() as conn:
            await conn.execute(text("ANALYZE"))
            await conn.commit()
        await storage.search(query="lantern", authority=BOB)  # the rights are read and kept before anything is counted
        for label, turn in (("today", shipped), ("with the term", with_term)):
            turn()
            sent = []

            def record(conn, cursor, statement, parameters, context, many):
                sent.append((statement, parameters))

            engine = storage._host.engine.sync_engine
            event.listen(engine, "before_cursor_execute", record)
            await storage.search(query="lantern", authority=BOB)
            counted = len(sent)
            await storage.search(query="lantern", globs=("/pub/*.md",), authority=SYSTEM)
            event.remove(engine, "before_cursor_execute", record)
            print(f"  {label}: {counted} statements for the partial caller, {len(sent) - counted} for the scoped whole caller")
            for name, pick in (("corpus", lambda s: "count(*)" in s and "lex_docs" in s), ("chunks", lambda s: "lex_docs" in s and "count(*)" not in s and "kind" not in s and "everyone_level" in s), ("scoped", lambda s: re.match(r"SELECT \S*vfs_lex_docs\.chunk_id\s+FROM", s))):
                for statement, parameters in [x for x in sent if pick(x[0])][:1]:
                    async with storage._host.engine.connect() as conn:
                        if kind == "postgres":
                            rows = await conn.exec_driver_sql("EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY OFF) " + statement, parameters)
                        else:
                            rows = await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + statement, parameters)
                        print(f"    {name}:")
                        for row in rows:
                            print("      ", re.sub(r"\s*\{[^}]*\}|'\[[^\]]*\]'", " ...", str(row[-1]))[:190])
    finally:
        shipped()
        await storage.close()
        await drop()


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("sqlite", "floor", "postgres"):
            print(f"\n{kind}")
            await superseded(kind, tmp)
            await hidden_half(kind, tmp)
            await zero_mean(kind, tmp)
            if "profile" in EngineHost.__dict__:
                del EngineHost.profile
        for kind in ("sqlite", "postgres"):
            print(f"\nplans on {kind}, 6,060 files, bob reads 60, planner statistics gathered")
            await plans(kind, tmp)


if __name__ == "__main__":
    asyncio.run(main())
