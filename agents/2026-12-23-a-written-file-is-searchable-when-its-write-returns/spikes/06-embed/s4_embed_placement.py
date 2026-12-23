"""Three places for the embedding of a written file, each with a provider that sleeps, fails or hangs.

    uv run python s4_embed_placement.py sqlite|postgres

``before``: embed, then one transaction lands the file, its chunks and their vectors.
``after``: one transaction lands the file and its chunks, then the vectors land in a second, the caller waiting to a deadline.
``later``: as ``after``, but the caller never waits: a task of the process lands the vectors.
``shared``: as ``after``, through one filler task that joins the chunks of concurrent writes in one request.
"""

from __future__ import annotations

import asyncio
import random
import sys
import time

from common import ChunkOnWrite, body_of, entries_of, save, storage_on, summary
from sqlalchemy import bindparam, func, select, update

from vfs.embedding import Embedded, HashEmbeddingProvider
from vfs.storage.backends.database.embed import read_identity

DIMENSION = 256
DEADLINE = 2.0


class Remote(HashEmbeddingProvider):
    """The hashing provider behind a network: every request sleeps, some fail, and the caps are a hosted API's."""

    max_batch_inputs = 2_048
    max_batch_tokens = 300_000

    def __init__(self, seconds: float, *, failing: float = 0.0) -> None:
        super().__init__(dimension=DIMENSION)
        self.seconds, self.failing = seconds, failing
        self.requests = self.inputs = self.running = self.most = 0
        self.rng = random.Random(6)

    async def embed_documents(self, texts) -> Embedded:
        self.requests += 1
        self.inputs += len(texts)
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            await asyncio.sleep(self.seconds)
            if self.rng.random() < self.failing:
                raise RuntimeError("503 from the fake provider")
            return Embedded(self.embed_batch(texts), sum(map(self.estimate_tokens, texts)))
        finally:
            self.running -= 1


async def land(storage, pairs) -> None:
    """The vectors by ``(entry, body hash)``: a chunk a rival replaced is a miss, and one with the same text is right."""
    chunks, identity = storage._host.tables.chunks, (storage.embedder.model_id, storage.embedder.dimension)
    meta = storage._host.tables.meta

    async def run(session):
        # Held shared to the commit, so no migration of the stored space passes between this check and the landing.
        await session.execute(select(meta.c.id).where(meta.c.id == 1).with_for_update(read=True))
        held = await read_identity(session, storage._host.tables)
        if held is None:
            row = update(meta).where(meta.c.id == 1, meta.c.embedding_model.is_(None))
            await session.execute(row.values(embedding_model=identity[0], embedding_dimension=identity[1]))
        elif held != identity:
            return
        stmt = update(chunks).where(
            chunks.c.entry_id == bindparam("b_entry"), chunks.c.content_hash == bindparam("b_hash"), chunks.c.embedding.is_(None)
        )
        await session.execute(
            stmt.values(embedding=bindparam("b_vec")), [{"b_entry": e, "b_hash": h, "b_vec": v} for e, h, v in sorted(pairs, key=lambda p: p[:2])]
        )

    async with storage._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await run(session)
        await session.commit()


class Filler:
    """One task that embeds what waits, a request at a time, and lands each answer in one short transaction."""

    def __init__(self, storage) -> None:
        self.storage, self.queue, self.wake = storage, [], asyncio.Event()
        self.task = asyncio.create_task(self._run())

    def submit(self, rows) -> asyncio.Future:
        done = asyncio.get_running_loop().create_future()
        self.queue.append((rows, done))
        self.wake.set()
        return done

    async def _run(self) -> None:
        while True:
            await self.wake.wait()
            self.wake.clear()
            taken, self.queue = self.queue, []
            if not taken:
                continue
            rows = [row for group, _ in taken for row in group]
            try:
                answer = await self.storage.embedder.embed_documents([text for _, _, text in rows])
                await land(self.storage, [(e, h, v) for (e, h, _), v in zip(rows, answer.vectors, strict=True)])
                for _, done in taken:
                    done.done() or done.set_result(None)
            except Exception as exc:
                for _, done in taken:
                    done.done() or done.set_exception(exc)
            if self.queue:
                self.wake.set()


async def entry_ids(storage, paths) -> dict[str, str]:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        found = await session.execute(select(entry.c.path, entry.c.entry_id).where(entry.c.path.in_(paths)))
        return {row.path: row.entry_id for row in found}


async def one(storage, guard, place, i, tasks, filler, deadline=DEADLINE) -> tuple[float, bool]:
    path = f"/w/{place}-{i}.md"
    entries = entries_of([(path, f"token{place}{i}\n" + body_of(4096, ".md", i * 3))])
    async with guard.lock:  # the prototype holds one write's split at a time
        pass
    began = time.perf_counter()
    prepared = ChunkOnWrite(storage, links=False)
    prepared.prepare(entries)
    rows = prepared.work[path][1]
    texts = [row["content"] for row in rows]
    guard.work |= prepared.work
    if place == "before":
        vectors = None
        try:
            vectors = (await asyncio.wait_for(storage.embedder.embed_documents(texts), deadline)).vectors
        except Exception:
            pass
        guard.vectors[path] = vectors
        answer = await storage.write(entries=entries)
        assert answer.success, answer.errors
        return time.perf_counter() - began, vectors is not None
    answer = await storage.write(entries=entries)
    assert answer.success, answer.errors
    entry_id = (await entry_ids(storage, [path]))[path]
    items = [(entry_id, row["content_hash"], row["content"]) for row in rows]

    async def fill() -> None:
        got = await storage.embedder.embed_documents(texts)
        await land(storage, [(e, h, v) for (e, h, _), v in zip(items, got.vectors, strict=True)])

    waiting = filler.submit(items) if place == "shared" else asyncio.create_task(fill())
    tasks.append(waiting)
    if place == "later":
        return time.perf_counter() - began, False
    try:
        await asyncio.wait_for(asyncio.shield(waiting), deadline)
        landed = True
    except Exception:
        landed = False
    return time.perf_counter() - began, landed


class Guard(ChunkOnWrite):
    """The prototype, landing the vectors a ``before`` write holds in the file's own transaction."""

    def __init__(self, storage) -> None:
        super().__init__(storage, links=False)
        self.vectors: dict[str, list | None] = {}
        self.lock = asyncio.Lock()

    async def land(self, session, tables, profile, budget, plan) -> None:
        await super().land(session, tables, profile, budget, plan)
        chunks = tables.chunks
        for staged in plan.staged.values():
            vectors = self.vectors.pop(str(staged.path), None)
            if vectors:
                rows = self.work[str(staged.path)][1]
                stmt = update(chunks).where(chunks.c.entry_id == bindparam("b_e"), chunks.c.content_hash == bindparam("b_h"))
                await session.execute(
                    stmt.values(embedding=bindparam("b_v")),
                    [{"b_e": staged.entry_id, "b_h": r["content_hash"], "b_v": v} for r, v in zip(rows, vectors, strict=True)],
                )


async def pending(storage) -> int:
    chunks = storage._host.tables.chunks
    async with storage._host.session_factory() as session:
        return (await session.execute(select(func.count()).select_from(chunks).where(chunks.c.embedding.is_(None)))).scalar_one()


async def scenario(engine, place, seconds, failing, *, writes, together, deadline=DEADLINE) -> dict:
    remote = Remote(seconds, failing=failing)
    async with storage_on(engine, embedder=remote) as storage:
        with Guard(storage) as guard:
            await storage.write(entries=entries_of([("/w/seed.md", "a seed\n")]), parents=True)
            filler = Filler(storage) if place == "shared" else None
            tasks: list = []
            times, landed = [], 0
            for start in range(0, writes, together):
                got = await asyncio.gather(
                    *(one(storage, guard, place, i, tasks, filler, deadline) for i in range(start, start + together))
                )
                times += [t for t, _ in got]
                landed += sum(ok for _, ok in got)
            at_return = await pending(storage)
            last = f"token{place}{writes - 1}"
            grep_hit = len(await storage.grep(pattern=last))
            ranked = await storage.search(query=last)
            out = summary(times) | {
                "landed_at_return": f"{landed}/{writes}",
                "null_vectors_at_return": at_return,
                "requests": remote.requests,
                "inputs": remote.inputs,
                "most_at_once": remote.most,
                "grep_finds_the_last": grep_hit,
                "search_finds_the_last": last in "".join(str(r.path) + str(r.regions) for r in ranked.rows),
                "vector_leg_hits": (ranked.legs["vector"] or {}).get("hits"),
            }
            await asyncio.gather(*tasks, return_exceptions=True)
            out["null_vectors_when_settled"] = await pending(storage)
            if filler:
                filler.task.cancel()
    return out


async def main() -> None:
    engine = sys.argv[1]
    out: dict = {"deadline_s": DEADLINE}
    for place in ("before", "after", "later", "shared"):
        for seconds, failing, writes, together in ((0.05, 0, 12, 1), (0.2, 0, 12, 1), (0.2, 0.3, 12, 1), (0.2, 0, 40, 20)):
            key = f"{place} {int(seconds * 1000)}ms fail={failing} together={together}"
            out[key] = await scenario(engine, place, seconds, failing, writes=writes, together=together)
            print(key, out[key], flush=True)
    for place in ("before", "after"):
        out[f"{place} hangs 5 s, deadline 1 s"] = await scenario(engine, place, 5, 0, writes=2, together=2, deadline=1.0)
    save(f"s4_embed_placement_{engine}", out)


if __name__ == "__main__":
    asyncio.run(main())
