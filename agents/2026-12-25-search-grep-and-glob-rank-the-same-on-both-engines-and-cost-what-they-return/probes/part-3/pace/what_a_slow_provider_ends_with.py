"""What a pass ends with when a provider is too slow for its batches: today, and under the shape decided.

A provider that raises `TimeoutError` for a batch over its bound stands for a slow one, and one that always
raises it for a dead one, so no clock decides a count. The last section uses a real worker thread.
"""

from __future__ import annotations

import asyncio
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field

from vfs import Entry, SQLiteStorage
from vfs.embedding import Embedded, LocalEmbeddingProvider, estimate_tokens, hash_embedding
from vfs.storage.backends.database import embed as em
from vfs.storage.backends.database import maintenance as ma
from vfs.storage.backends.database.dialects import chunked

TODAY = em.embed_page


@dataclass
class Pace:
    inputs: int
    ended: BaseException | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


PACE: dict[int, Pace] = {}


def timed_out(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError)


async def decided(page, provider, known, report, semaphore, *, timeout=120.0):
    """Only the path of a timeout is modelled: these providers refuse nothing and share no text."""
    pace = PACE.setdefault(id(report), Pace(provider.max_batch_inputs))
    async def one(batch):
        async with semaphore:
            async with pace.lock:
                if pace.ended is not None:
                    return em.Embedding([], pace.ended)
                fits = len(batch) <= pace.inputs
            if fits:
                try:
                    answer = await asyncio.wait_for(provider.embed_documents([r.content for r in batch]), timeout)
                except Exception as exc:
                    if not timed_out(exc):
                        return em.Embedding([], exc)
                    if not await slower(len(batch), exc):
                        return em.Embedding([], exc)
                else:
                    report.requests += 1
                    report.embedded += len(batch)
                    pairs = [(r.id, em.unit_vector(v)) for r, v in zip(batch, answer.vectors, strict=True)]
                    return em.Embedding(pairs, None)
        pieces = await asyncio.gather(*(one(piece) for piece in chunked(batch, pace.inputs)))
        failure = next((p.failure for p in pieces if p.failure is not None), None)
        return em.Embedding([pair for p in pieces for pair in p.vectors], failure)

    async def slower(size, exc):
        """Lower the bound under a batch that timed out, and ask the canary once at each bound."""
        async with pace.lock:
            if pace.ended is None and size <= pace.inputs:
                pace.inputs = max(1, size // 2)
                try:
                    if size == 1:
                        raise exc
                    await asyncio.wait_for(provider.embed_documents([em.EMBED_CANARY]), timeout)
                except Exception:
                    pace.ended = exc
            return pace.ended is None

    batches = list(chunked(list(page), min(provider.max_batch_inputs, pace.inputs)))
    outcomes = await asyncio.gather(*(one(b) for b in batches))
    failure = next((o.failure for o in outcomes if o.failure is not None), None)
    return em.Embedding([pair for o in outcomes for pair in o.vectors], failure)


class Slow:
    model_id = "probe/slow@8"
    dimension = 8
    max_input_tokens = None
    max_batch_tokens = None

    def __init__(self, most: int, cap: int) -> None:
        self.most, self.max_batch_inputs = most, cap
        self.sent: list[int] = []
        self.canaries = 0

    def estimate_tokens(self, text: str) -> int:
        return estimate_tokens(text)

    async def embed_query(self, text: str) -> list[float]:
        return hash_embedding(text, 8)

    async def embed_documents(self, texts):
        await asyncio.sleep(0)
        if list(texts) == [em.EMBED_CANARY]:
            self.canaries += 1
        else:
            self.sent.append(len(texts))
        await asyncio.sleep(0)
        if len(texts) > self.most:
            raise TimeoutError
        return Embedded([hash_embedding(t, 8) for t in texts], len(texts))


async def run(rule, provider, files: int, page: int, concurrency: int) -> None:
    ma.embed_page = {"today": TODAY, "decided": decided}[rule]
    ma.EMBED_PAGE_ROWS = page
    PACE.clear()
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=f"{folder}/a.db", embedder=provider, embed_concurrency=concurrency)
        await storage.write(entries=[Entry(path=f"/f{n:04}.md", content=f"file number {n}") for n in range(files)])
        built = await storage.rebuild()
        report = built.embedding
        print(
            f"- {rule}, answers at most {provider.most} of a cap of {provider.max_batch_inputs}, {files} chunks in"
            f" pages of {page}, {concurrency} at once: embedded {report.embedded}, left {report.unembedded},"
            f" records {[str(e.kind) for e in built.errors]}; requests by size"
            f" {dict(sorted(Counter(provider.sent).items(), reverse=True))}, canaries {provider.canaries}"
        )
        await storage.close()


class Kernel(LocalEmbeddingProvider):
    model_id = "probe/kernel@8"
    dimension = 8
    hop: int | None = None

    def __init__(self) -> None:
        super().__init__()
        self.begun: list[int] = []

    def embed_batch(self, texts):
        self.begun.append(len(texts))
        for _ in texts:
            time.sleep(0.002)
        return [hash_embedding(t, 8) for t in texts]

    async def embed_documents(self, texts):
        if self.hop is None:
            return await super().embed_documents(texts)
        vectors = []
        for piece in chunked(list(texts), self.hop):
            vectors += (await super().embed_documents(piece)).vectors
        return Embedded(vectors, len(texts))


async def worker() -> None:
    print("\n## What a worker goes on computing once its request has timed out, 256 texts, cut after a few")
    for hop in (None, 32):
        kernel = Kernel()
        kernel.hop = hop
        try:
            await asyncio.wait_for(kernel.embed_documents([str(n) for n in range(256)]), 0.02)
        except TimeoutError:
            begun = len(kernel.begun)
        await asyncio.sleep(0.8)
        after = len(kernel.begun) - begun
        print(
            f"- texts a hop {hop or 'all'}: hops begun before the wall {begun}, after it {after};"
            f" texts the worker went through {sum(kernel.begun)} of 256"
        )


async def lent() -> None:
    print("\n## Vectors held in memory to be lent, at each page of 100 chunks, 400 chunks")
    held: list[int] = []

    async def spied(page, provider, known, report, semaphore, *, timeout=120.0):
        held.append(len(known))
        return await TODAY(page, provider, known, report, semaphore, timeout=timeout)

    ma.embed_page, ma.EMBED_PAGE_ROWS = spied, 100
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=f"{folder}/a.db", embedder=Slow(256, 256))
        await storage.write(entries=[Entry(path=f"/f{n:04}.md", content=f"file number {n}") for n in range(400)])
        await storage.rebuild()
        print(f"- held as each page begins: {held}")
        await storage.close()


async def main() -> None:
    print("\n## A slow provider")
    for rule in ("today", "decided"):
        for most, cap, files, page, at_once in (
            (32, 256, 1024, 512, 1),
            (50, 256, 1024, 512, 4),
            (100, 2048, 4096, 4096, 4),
            (1, 8, 40, 20, 1),
            (0, 1, 40, 20, 1),
        ):
            await run(rule, Slow(most, cap), files, page, at_once)
    print("\n## A provider that answers nothing, the canary included")
    for rule in ("today", "decided"):
        for at_once in (1, 4):
            await run(rule, Slow(0, 256), 4096, 4096, at_once)
    await worker()
    await lent()


asyncio.run(main())
