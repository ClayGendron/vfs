"""Put the real provider and the fixed-rate foreground on one disposable store. Requires LOAD_URL."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import resource
import struct
import sys
from collections import Counter
from contextlib import ExitStack
from functools import partial
from pathlib import Path as LocalPath
from time import monotonic
from unittest.mock import patch

import fixture as f
import pipeline
import prepare
import traffic
from full import Stages
from meter import Meter
from model2vec import StaticModel
from sqlalchemy import event, select, text

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database.embed import unit_vector

ROOT = f.BULK + "/nb"
ENGINE = "pg" if f.postgres() else "sqlite"


def save(args, **data):
    with args.save.open("a") as file:
        print(json.dumps(dict(engine=ENGINE, **data)), file=file)


async def facts(db):
    result = await f.facts(db)
    async with db._host.engine.connect() as con:
        result["missing"] = await con.scalar(text("select count(*) from vfs_chunks where embedding is null"))
        if f.postgres():
            result["bytes"] = await con.scalar(text("select pg_database_size(current_database())"))
            result["graph"] = int(await con.scalar(text("select to_regclass('ix_vfs_chunks_embedding') is not null")))
        else:
            result["bytes"] = await con.scalar(
                text("select page_size*page_count from pragma_page_size,pragma_page_count")
            )
    assert not result.get("graph")
    return result


async def seed(args):
    db = f.mount("seed")
    hooks = Counter()

    def vector_copy(conn, cursor, sql, params, context, many):
        if sql.startswith("INSERT INTO vfs_chunks (entry_id,chunk_index"):
            hooks["groups"] += 1
            sql = sql.replace("encoded,content)", "encoded,content,embedding)").replace(
                "v.encoded,v.content", "v.encoded,v.content,v.embedding"
            )
        return sql, params

    try:
        f.checked(await db.first_touch())
        assert (await f.facts(db))["entries"] <= 1
        async with db._host.engine.execution_options(vfs_writer=True).begin() as c:
            if f.postgres():
                await c.exec_driver_sql("drop index ix_vfs_chunks_embedding")
            await c.exec_driver_sql("create index pending_vector on vfs_chunks(id) where embedding is null")
        with pipeline.instrument(args, asyncio.Event(), Counter()):
            await f._base(db, args.groups)
            for i in range(args.groups):
                event.listen(db._host.engine.sync_engine, "before_cursor_execute", vector_copy, retval=True)
                try:
                    await f._seed(db, i)
                finally:
                    event.remove(db._host.engine.sync_engine, "before_cursor_execute", vector_copy)
                f.checked(await db.refresh())
                f.emit("seeded", i + 1)
            await prepare._finish(db)
        assert hooks["groups"] == args.groups
        async with db._host.engine.execution_options(vfs_writer=True).begin() as c:
            await c.exec_driver_sql("analyze")
        state = await facts(db)
        assert state["files"] == args.groups * 50000 + 10017 + prepare.OVERWRITES
        assert state["dirty"] == state["missing"] == 0
        save(args, kind="seed", state=state)
    finally:
        await db.close()


async def background(args):
    producer = Meter("batch")
    consumer = Meter("refresh")
    begin = args.start
    fifo = asyncio.Queue()

    async def write():
        for i in (1, 2):
            rev = i + 2 if args.full else i
            await traffic._at(begin + args.base + (i - 1) * args.window)
            producer.clear()
            start = monotonic() - begin
            entries = [
                Entry(path=Path(f"{ROOT}{i:05}.ipynb"), content=pipeline.notebook(i, rev)) for i in range(args.files)
            ]
            result = await producer.store.write(entries=entries, authority=f.BATCH_CALLER)
            f.checked(result, args.files, "created" if rev == 1 else "updated")
            save(
                args,
                kind="write",
                revision=rev,
                start=start,
                end=monotonic() - begin,
                files=args.files,
                locks=producer.report(),
            )
            fifo.put_nowait(rev)

    async def refresh():
        for rev in (3,) if args.full else (1, 2):
            assert await fifo.get() == rev
            consumer.clear()
            stats = Counter()
            start = monotonic() - begin
            with pipeline.instrument(args, asyncio.Event(), stats):
                result = f.checked(await consumer.store.refresh())
            assert result.embedding
            save(
                args,
                kind="pass",
                revision=rev,
                start=start,
                end=monotonic() - begin,
                stages=stats,
                locks=consumer.report(),
                vectors=result.embedding.model_dump(exclude={"model"}),
                records=[str(e.kind) for e in result.errors],
            )

    try:
        for m in (producer, consumer):
            f.checked(await m.store.first_touch())
        async with asyncio.TaskGroup() as tg:
            tg.create_task(write())
            tg.create_task(refresh())
    finally:
        await producer.store.close()
        await consumer.store.close()


async def detailed(db):
    result = await facts(db)
    async with db._host.engine.connect() as con:
        for key, query in [
            ("epochs", "select count(*) from vfs_gram_epochs"),
            ("docs", "select count(*) from vfs_lex_docs"),
            ("index_docs", "select sum(n_docs) from vfs_lex_stats"),
            ("pending_notebooks", f"select count(*) from vfs_entries where path like '{ROOT}%' and not encoded"),
        ]:
            result[key] = await con.scalar(text(query))
    return result


async def rebuild(args):
    m = Meter("rebuild")
    try:
        f.checked(await m.store.first_touch())
        await traffic._at(args.start + args.rebuild_at)
        m.clear()
        embedding = Counter()
        with ExitStack() as hooks, pipeline.instrument(args, asyncio.Event(), embedding):
            stages = Stages(m, hooks, args.start)
            begin = monotonic() - args.start
            answer = await m.store.rebuild()
            end = monotonic() - args.start
        save(
            args,
            kind="rebuild",
            start=begin,
            end=end,
            peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            calls=stages.counts,
            stages=stages.rows,
            locks=m.report(),
            embedding=embedding,
            vectors=answer.embedding.model_dump(exclude={"model"}) if answer.embedding else {},
            success=answer.success,
            records=[str(e.kind) for e in answer.errors],
        )
    finally:
        await m.store.close()


async def verify(db, model, files, revision=2):
    # Compare every expected final cell text and every stored float outside the workload clock.
    entry, chunk = db._host.tables.entry, db._host.tables.chunks
    q = (
        select(entry.c.path, chunk.c.content, chunk.c.embedding, entry.c.chunked, entry.c.encoded)
        .select_from(entry.join(chunk, entry.c.entry_id == chunk.c.entry_id))
        .where(entry.c.path >= ROOT, entry.c.path < ROOT + "9")
        .order_by(entry.c.path, chunk.c.chunk_index)
    )
    checksum = hashlib.sha256()
    count = 0
    async with db._host.engine.connect() as con, con.stream(q.execution_options(yield_per=500)) as stream:
        async for group in stream.partitions(500):
            vectors = model.embed_batch([r.content for r in group])
            cells = []
            for r, v in zip(group, vectors, strict=True):
                i, j = divmod(count, 10)
                if j == 0:
                    cells = json.loads(pipeline.notebook(i, revision))["cells"]
                assert r.path == f"{ROOT}{i:05}.ipynb" and r.content == cells[j]["source"] and r.encoded and r.chunked
                raw = struct.pack("<256f", *r.embedding)
                assert raw == struct.pack("<256f", *unit_vector(v))
                checksum.update(raw)
                count += 1
    assert count == 10 * files
    return checksum.hexdigest()


async def live(args, model):
    reader = Meter("read")
    writer = Meter("write")
    job = extra = None
    try:
        for m in (reader, writer):
            f.checked(await m.store.first_touch())
        callers = [Authority.of(Principal(f"person-{i}")) for i in range(1000)]
        for i, verb in enumerate(traffic.CYCLE):
            if verb != "write":
                assert (await traffic._one(i, monotonic(), callers[i], reader, writer, 0)).ok
        before = await facts(reader.store)
        assert before["dirty"] == before["missing"] == 0
        if args.full:
            save(args, kind="seed", state=await detailed(reader.store))
        reader.clear()
        writer.clear()
        start = monotonic() + 8
        job = await asyncio.create_subprocess_exec(
            sys.executable, __file__, "worker", "--start", str(start), *sys.argv[2:]
        )
        if args.full:
            extra = await asyncio.create_subprocess_exec(
                sys.executable, __file__, "rebuild", "--start", str(start), *sys.argv[2:]
            )
        pending = []
        stop = 2 * (args.base + args.window)
        for i in range(traffic.RATE * stop):
            await traffic._at(start + i / traffic.RATE)
            person = 0 if i % traffic.RATE in (6, 9, 13) else 1 + (i * 97) % 999
            pending.append(
                asyncio.create_task(traffic._one(i, start, callers[person], reader, writer, 2 if args.full else 0))
            )
        rows = await asyncio.gather(*pending)
        assert await asyncio.wait_for(job.wait(), 600) == 0
        if extra:
            assert await asyncio.wait_for(extra.wait(), 900) == 0
        phases = {}
        limits = (0, args.base, args.base + args.window, args.base + 2 * args.window, stop)
        for name, a, b in zip(("before", "first", "second", "after"), limits[:-1], limits[1:], strict=True):
            group = [r for r in rows if a <= r.offset < b]
            phases[name] = traffic._summarize(group)
            phases[name]["left_at_boundary"] = sum(r.end > b for r in group)
        save(
            args,
            kind="foreground",
            calls=len(rows),
            phases=phases,
            locks=dict(read=reader.report(), write=writer.report()),
            state=await detailed(reader.store) if args.full else await facts(reader.store),
        )
        # In the full test the second batch deliberately crosses a pass, so verify it after draining.
        if not args.full:
            digest = await verify(reader.store, model, args.files)
        drain_started = monotonic()
        with pipeline.instrument(args, asyncio.Event(), Counter()):
            answer = f.checked(await writer.store.refresh())
        assert answer.embedding
        drain_duration = monotonic() - drain_started
        state = await detailed(reader.store) if args.full else await facts(reader.store)
        if args.full:
            digest = await verify(reader.store, model, args.files, 4)
        assert state["dirty"] == state["missing"] == 0
        save(
            args,
            kind="checked",
            state=state,
            digest=digest,
            notebook_vectors=10 * args.files,
            drain=answer.embedding.model_dump(exclude={"model"}),
            **({"drain_s": drain_duration} if args.full else {}),
        )
    finally:
        if job and job.returncode is None:
            job.terminate()
            await asyncio.wait_for(job.wait(), 15)
        if extra and extra.returncode is None:
            extra.terminate()
            await asyncio.wait_for(extra.wait(), 15)
        await writer.store.close()
        await reader.store.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["seed", "live", "worker", "rebuild"])
    p.add_argument("--full", action="store_true")
    p.add_argument("--rebuild-at", type=int, default=165)
    p.add_argument("--groups", type=int, default=20)
    p.add_argument("--base", type=int, default=30)
    p.add_argument("--window", type=int, default=200)
    p.add_argument("--files", type=int, default=10000)
    p.add_argument("--start", type=float)
    p.add_argument("--model", type=LocalPath, required=True)
    p.add_argument("--save", type=LocalPath, required=True)
    p.set_defaults(pending=True)
    args = p.parse_args()
    model = pipeline.Meter(StaticModel.from_pretrained(args.model))
    with patch.object(f, "DatabaseStorage", partial(f.DatabaseStorage, embedder=model)):
        if args.stage == "seed":
            asyncio.run(seed(args))
        elif args.stage == "rebuild":
            asyncio.run(rebuild(args))
        elif args.stage == "live":
            asyncio.run(live(args, model))
        else:
            asyncio.run(background(args))
