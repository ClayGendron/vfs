"""The recommended mechanism on both engines: eight writers, four readers, and a reader that asks for each upload afterwards.

    uv run python s4_prototype.py sqlite|postgres load      # write latency and time to searchable, per provider law
    uv run python s4_prototype.py sqlite|postgres races     # ten edits in thirty seconds, a fast rewrite race, close, a crash
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import os
import random
import re
import sys
import time
from collections import Counter
from contextvars import ContextVar

import kit
from corpus import document
from settler import Settler
from sqlalchemy import event, func, select

from vfs import AsyncVirtualFileSystem, Entry
from vfs.models.chunk import Chunk
from vfs.paths import Path
from vfs.storage.backends.database import search

BASE, SECONDS, RATE = 2_000, int(os.environ.get("SECONDS_EACH", "45")), 14.0
LEG: ContextVar[dict | None] = ContextVar("study11_leg", default=None)
STATEMENTS = Counter()
_fuse = search._fuse


def seen_fuse(ranker, lexical, vector):
    if (held := LEG.get()) is not None:
        held["lexical"], held["vector"] = set(lexical), set(vector)
    return _fuse(ranker, lexical, vector)


search._fuse = seen_fuse


class Watch:
    """When each write's entries got their last vector: a pass serves what was noted before it began."""

    def __init__(self, storage) -> None:
        self.storage, self.open, self.took = storage, {}, []
        self.landed, self.asked, self.wrote = 0, 0, Counter()

    def noted(self, ids: list[str], began: float) -> None:
        for entry_id in ids:
            self.open.setdefault(entry_id, []).append(began)

    async def settle(self, ids: list[str]):
        started = time.perf_counter()
        done = await kit.settle(self.storage, ids, timeout=10.0)
        self.landed += done.landed
        self.asked += done.asked
        if done.failure is None:
            now = time.perf_counter()
            for entry_id in ids:
                for began in [b for b in self.open.get(entry_id, ()) if b <= started]:
                    self.open[entry_id].remove(began)
                    self.took.append(now - began)
        return done


async def audit(storage) -> dict:
    """Every chunk of every entry against its body, and every vector against its chunk's own text."""
    tables = storage._host.tables
    chunks, entry, content = tables.chunks, tables.entry, tables.content
    out = Counter()
    async with storage.engine.connect() as conn:
        bodies = {r.entry_id: r for r in await conn.execute(
            select(entry.c.entry_id, entry.c.ext, content.c.content).join(content, content.c.entry_id == entry.c.entry_id)
            .where(entry.c.path.like("/w/%"))
        )}  # fmt: skip
        held: dict[str, list] = {}
        for row in await conn.execute(select(chunks).order_by(chunks.c.entry_id, chunks.c.chunk_index)):
            if row.entry_id in bodies:
                held.setdefault(row.entry_id, []).append(row)
    for entry_id, body in bodies.items():
        want = [c.content for c in Chunk.split(file=Path("/x/f"), content=body.content, ext=body.ext)]
        out["files"] += 1
        out["files whose chunks differ from their body"] += want != [r.content for r in held.get(entry_id, [])]
    for rows in held.values():
        for row in rows:
            out["chunks"] += 1
            if row.embedding is None:
                out["chunks with no vector"] += 1
                continue
            true = storage.embedder.embed_batch([row.content])[0]
            out["vectors of another text"] += max(abs(a - b) for a, b in zip(true, row.embedding, strict=True)) > 1e-4
    return {k: out[k] for k in ("files", "files whose chunks differ from their body", "chunks", "chunks with no vector", "vectors of another text")}


async def opened(engine: str, law: str):
    provider = kit.Remote(*kit.SIGMA[law])
    storage = await kit.storage_on(engine, embedder=provider, search_wall_seconds=30)
    fs = AsyncVirtualFileSystem(storage=storage)
    storage.indexing, provider.mu, provider.sigma = False, math.log(0.001), 0.0
    base = [Entry(path=Path(p), content=t) for p, t in (document(i, 0) for i in range(BASE))]
    for at in range(0, BASE, 1_000):
        assert (await fs.write(base[at : at + 1_000], parents=True)).success
    assert (await fs.write(path="/w/seed.md", content="a seed file\n", parents=True)).success
    assert (await storage.rebuild()).success
    storage.indexing = True
    reset(provider, law)
    event.listen(storage.engine.sync_engine, "after_cursor_execute", lambda *_: STATEMENTS.update(all=1))
    return storage, fs, provider


def reset(provider, law: str) -> None:
    p50, p99 = kit.SIGMA[law]
    provider.mu, provider.sigma, provider.mode = math.log(p50), math.log(p99 / p50) / 2.3263, "up"
    provider.requests = provider.inputs = provider.tokens = provider.cancelled = provider.most = 0


async def run(storage, fs, provider, *, law: str, weather: str, settled: bool, turn: int) -> dict:
    reset(provider, law)
    watch = Watch(storage)
    settler = Settler(watch.settle)
    loop = asyncio.get_running_loop()
    begun: ContextVar[float] = ContextVar("begun", default=0.0)
    chunks_made = Counter()

    def pending(ids):
        chunks_made["chunks"] += storage.last.rows["chunks in"] if storage.last else 0
        if settled:
            watch.noted(ids, begun.get())
            settler.note(ids)

    storage.on_pending = pending
    ends = loop.time() + SECONDS
    writes, reads, seen, failed = [], {"grep": [], "search": [], "read": []}, {}, Counter()
    asks: set[asyncio.Task] = set()
    serial = Counter()
    tag = f"{law[0]}{weather[0]}{int(settled)}{turn}"

    async def ask_later(path: str, word: str, passage: str, began: float) -> None:
        for wait in (0.1, 1.0, 5.0):
            await asyncio.sleep(max(0.0, began + wait - time.perf_counter()))
            cell = seen.setdefault(f"{wait:g} s", Counter())
            cell["asked"] += 1
            found = await fs.grep(word, output_mode="files")
            cell["grep"] += path in [str(r.path) for r in found]
            held: dict = {}
            token = LEG.set(held)
            wake = time.perf_counter()
            answer = await fs.search(passage, limit=10)
            LEG.reset(token)
            cell["search, seconds"] += time.perf_counter() - wake
            cell["top ten"] += path in [str(r.path) for r in answer]
            entry_id = await id_of(storage, path)
            cell["BM25 leg"] += entry_id in held.get("lexical", ())
            cell["vector leg"] += entry_id in held.get("vector", ())
            cell["all vectors stored"] += await all_stored(storage, entry_id)
            cell["search failed"] += not answer.success

    async def writer(k: int) -> None:
        rng, mine = random.Random(100 + k), []
        while loop.time() < ends:
            await asyncio.sleep(rng.expovariate(RATE / 8))
            began = time.perf_counter()
            begun.set(began)
            if mine and rng.random() < 0.4:
                path, word = rng.choice(mine)
                serial["edits"] += 1
                answer = await fs.write(path=path, content=f"\nA later line zq{serial['edits']}more by writer {k}.\n", append=True)
            else:
                serial["files"] += 1
                word = f"zq{tag}w{k}n{serial['files']}x"
                body = document(20_000 + serial["files"], seed=5)[1][:27_000]
                path = f"/w/{tag}-{k}-{serial['files']}.md"
                answer = await fs.write(path=path, content=f"The heron {word} stands.\n{body}")
                mine.append((path, word))
                if serial["files"] % 6 == 0:
                    task = asyncio.create_task(ask_later(path, word, " ".join(["heron", word, "stands", *re.findall(r"zq[a-z]{10}", body)[:3]]), began))
                    asks.add(task)
            writes.append(time.perf_counter() - began)
            failed["writes"] += not answer.success

    async def reader(k: int) -> None:
        rng = random.Random(200 + k)
        while loop.time() < ends:
            await asyncio.sleep(rng.expovariate(2.0))
            began, verb = time.perf_counter(), rng.choice(("grep", "search", "read", "read"))
            if verb == "grep":
                answer = await fs.grep("heartbeat", output_mode="files")
            elif verb == "search":
                answer = await fs.search("lease heartbeat clock")
            else:
                answer = await fs.read(document(rng.randrange(BASE), 0)[0])
            reads[verb].append(time.perf_counter() - began)
            failed[verb] += not answer.success

    async def change() -> None:
        if weather != "clear":
            await asyncio.sleep(SECONDS / 4)
            provider.mode = "hang" if weather == "outage" else "limited"
            await asyncio.sleep(SECONDS / 2)
            provider.mode = "up"

    STATEMENTS.clear()
    began = loop.time()
    await asyncio.gather(*(writer(k) for k in range(8)), *(reader(k) for k in range(4)), change())
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(90):
            while settled and not settler.idle:
                await asyncio.sleep(0.05)
    after = loop.time() - began - SECONDS
    await asyncio.gather(*asks)
    closed = await settler.close()
    storage.on_pending = None
    row = {
        "writes": kit.spread(writes), "files": serial["files"], "appends": serial["edits"], "failed": dict(+failed),
        "to vectors": kit.spread(watch.took) if watch.took else None, "idle after the last write, s": round(after, 2),
        "within 1 s": round(sum(t <= 1 for t in watch.took) / max(1, len(watch.took)), 3),
        "within 5 s": round(sum(t <= 5 for t in watch.took) / max(1, len(watch.took)), 3),
        "reads": {k: kit.spread(v) for k, v in reads.items() if v}, "asked after an upload": {k: dict(v) for k, v in seen.items()},
        "requests": provider.requests, "inputs": provider.inputs, "tokens": provider.tokens, "most requests at once": provider.most,
        "chunks made": chunks_made["chunks"], "vectors landed": watch.landed, "passes": settler.passes, "failures": settler.failures,
        "most waiting": settler.most_waiting, "dropped": settler.dropped, "left at close": closed.left,
        "statements": STATEMENTS["all"], "load": os.getloadavg()[0],
    }  # fmt: skip
    print(f"{law} {weather} settled={settled}", row, flush=True)
    return row


async def id_of(storage, path: str) -> str | None:
    entry = storage._host.tables.entry
    async with storage.engine.connect() as conn:
        return (await conn.execute(select(entry.c.entry_id).where(entry.c.path == path))).scalar()


async def all_stored(storage, entry_id: str) -> bool:
    chunks = storage._host.tables.chunks
    async with storage.engine.connect() as conn:
        waiting = select(func.count()).where(chunks.c.entry_id == entry_id, chunks.c.embedding.is_(None))
        return (await conn.execute(waiting)).scalar_one() == 0


async def load(engine: str) -> dict:
    out: dict = {"engine": engine, "seconds each": SECONDS, "runs": {}}
    storage, fs, provider = await opened(engine, "middle")
    for turn, law, weather, settled in (
        (1, "middle", "clear", False), (1, "middle", "clear", True), (2, "middle", "clear", False), (2, "middle", "clear", True),
        (1, "fast", "clear", True), (1, "slow", "clear", True), (1, "middle", "outage", True), (1, "middle", "refused", True),
    ):  # fmt: skip
        assert (await storage.refresh()).success  # each run starts with no file waiting for an index
        out["runs"][f"{law}, {weather}, {'settled' if settled else 'left for refresh'}, turn {turn}"] = await run(
            storage, fs, provider, law=law, weather=weather, settled=settled, turn=turn
        )
        kit.save(f"s4_load_{engine}", out)
    out["audit, two runs left pending on purpose"] = await audit(storage)
    print(out["audit, two runs left pending on purpose"])
    await fs.close()
    kit.save(f"s4_load_{engine}", out)
    return out


# ---------------------------------------------------------------------------
# Races, close and a crash
# ---------------------------------------------------------------------------


async def quiet(settler) -> None:
    async with asyncio.timeout(120):
        while not settler.idle:
            await asyncio.sleep(0.02)


async def races(engine: str) -> dict:
    from common import body_of

    out: dict = {"engine": engine}
    storage, fs, provider = await opened(engine, "middle")
    body = body_of(100_000, ".md")
    lines = body.splitlines(keepends=True)

    # One 100 KB file edited ten times in thirty seconds.
    watch = Watch(storage)
    settler = Settler(watch.settle)
    storage.on_pending = settler.note
    await fs.write(path="/w/ten.md", content=body)
    await quiet(settler)
    out["ten edits"] = {"chunks in the file": storage.last.rows["chunks in"], "inputs for the first write": provider.inputs}
    provider.inputs = provider.requests = 0
    rng, waited, changed = random.Random(5), [], 0
    for i in range(10):
        due = time.perf_counter() + 3.0
        target = next(line for line in (rng.choice(lines).rstrip("\n") for _ in iter(int, 1)) if len(line) > 40 and body.count(line) == 1)
        began = time.perf_counter()
        answer = await fs.edit(path="/w/ten.md", old=target, new=f"Edit {i} changed this line.")
        assert answer.success, answer.errors
        waited.append(time.perf_counter() - began)
        body = body.replace(target, f"Edit {i} changed this line.")
        lines = body.splitlines(keepends=True)
        changed += storage.last.rows["chunks in"]
        await asyncio.sleep(max(0.0, due - time.perf_counter()))
    await quiet(settler)
    out["ten edits"] |= {"chunks replaced": changed, "inputs embedded": provider.inputs, "requests": provider.requests,
                         "edit": kit.spread(waited), "after": await audit(storage)}  # fmt: skip
    print(out["ten edits"], flush=True)

    # One file rewritten every 60 ms between three bodies, with a slow provider: a vector must never outlive its text.
    provider.mu, provider.sigma, provider.inputs, provider.requests = math.log(0.25), 0.5, 0, 0
    made = [document(40_000 + i, 6)[1][:12_000] for i in range(3)]
    landed_before = watch.landed
    direct = []
    for i in range(150):
        assert (await fs.write(path="/w/race.md", content=made[i % 3] + f"tail {i % 7}\n")).success
        if i % 5 == 0:  # and passes that ignore the one-lane-an-entry rule, so only the guard stands between them
            entry_id = await id_of(storage, "/w/race.md")
            direct.append(asyncio.create_task(kit.settle(storage, [entry_id], timeout=30)))
        await asyncio.sleep(0.06)
    passes = await asyncio.gather(*direct)
    await quiet(settler)
    out["rewrite race"] = {"writes": 150, "inputs embedded": provider.inputs, "requests": provider.requests,
                           "landings tried": watch.landed - landed_before + sum(p.landed for p in passes),
                           "after": await audit(storage)}  # fmt: skip
    print(out["rewrite race"], flush=True)

    # Close with the provider hanging, and what the tree's own refresh and rebuild then do.
    provider.mode = "hang"
    for i in range(20):
        await fs.write(path=f"/w/late{i}.md", content=document(41_000 + i, 6)[1][:8_000])
    await asyncio.sleep(0.5)
    closed = await settler.close()
    storage.on_pending = None
    provider.mode = "up"
    left = await kit.null_vectors(storage)
    refreshed = await storage.refresh()
    after_refresh = await kit.null_vectors(storage)
    rebuilt = await storage.rebuild()
    out["close in an outage"] = {
        "close, ms": round(closed.seconds * 1e3, 2), "entries left": closed.left, "chunks with no vector": left,
        "after refresh": after_refresh, "refresh ok": refreshed.success, "after rebuild": await kit.null_vectors(storage), "rebuild ok": rebuilt.success,
    }  # fmt: skip
    print(out["close in an outage"], flush=True)
    await fs.close()

    # A process that dies with its requests in flight.
    child = await asyncio.create_subprocess_exec(sys.executable, __file__, engine, "die", cwd=kit.HERE)
    code = await asyncio.wait_for(child.wait(), 60)
    storage = type(storage)(path=kit.SCRATCH / "s11.db", embedder=provider) if engine == "sqlite" else type(storage)(
        url=f"postgresql+asyncpg://{kit.PG}/spike_11", embedder=provider)  # fmt: skip
    await storage.prepare()
    left = await kit.null_vectors(storage)
    tables = storage._host.tables
    owed = await storage._rows("count", lambda s: _ids(s, select(tables.chunks.c.entry_id).where(tables.chunks.c.embedding.is_(None)).distinct()))
    done = await kit.settle(storage, owed, timeout=30)
    out["killed in flight"] = {"exit code": code, "chunks with no vector": left, "entries": len(owed), "landed after": done.landed,
                               "after": await audit(storage)}  # fmt: skip
    print(out["killed in flight"], flush=True)
    await storage.close()
    kit.save(f"s4_races_{engine}", out)
    return out


async def _ids(session, stmt) -> list[str]:
    return list((await session.execute(stmt)).scalars())


async def die(engine: str) -> None:
    provider = kit.Remote(0.2, 2.0)
    provider.mode = "hang"
    storage = kit.FreshSQLite(path=kit.SCRATCH / "s11.db", embedder=provider) if engine == "sqlite" else kit.FreshPostgres(
        url=f"postgresql+asyncpg://{kit.PG}/spike_11", embedder=provider)  # fmt: skip
    await storage.prepare()
    settler = Settler(lambda ids: kit.settle(storage, ids, timeout=30))
    storage.on_pending = settler.note
    fs = AsyncVirtualFileSystem(storage=storage)
    for i in range(5):
        assert (await fs.write(path=f"/w/dead{i}.md", content=document(42_000 + i, 6)[1][:8_000])).success
    await asyncio.sleep(0.3)
    os._exit(9)


async def main() -> None:
    engine, what = sys.argv[1:3]
    await {"load": load, "races": races, "die": die}[what](engine)
    if what != "die":
        await kit.drop(engine)


if __name__ == "__main__":
    asyncio.run(main())
