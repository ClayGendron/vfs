"""How the size of a request falls and rises within a pass, as decided: requests, lost requests and canaries.

The pages are embedded with no store, because only requests are counted. A double raises `TimeoutError`
where a case says so, so no clock decides a count, but for the last section, which uses real threads.
"""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from langchain_core.embeddings import Embeddings

from vfs.embedding import Embedded, LangChainEmbeddingProvider, estimate_tokens
from vfs.storage.backends.database import embed as em
from vfs.storage.backends.database.dialects import chunked

VECTOR = [1.0, 0.0]


@dataclass
class Pace:
    slots: asyncio.Semaphore
    cap: int
    raise_after: int = 64
    halvings: int = 0
    steady: int = 0
    failed: Counter[int] = field(default_factory=Counter)
    turn: asyncio.Lock = field(default_factory=asyncio.Lock)
    ended: BaseException | None = None
    raises: int = 0

    @property
    def inputs(self) -> int:
        return max(1, self.cap >> self.halvings)

    def answered(self, size: int) -> None:
        if not self.inputs // 2 < size <= self.inputs:
            return
        self.steady += 1
        if self.halvings and self.steady >= self.raise_after << self.failed[self.halvings - 1]:
            self.halvings, self.steady, self.raises = self.halvings - 1, 0, self.raises + 1

    def lower(self, size: int) -> None:
        if not self.steady:
            self.failed[self.halvings] += 1
        while self.inputs > max(1, size // 2):
            self.halvings += 1
        self.steady = 0


async def embed(page, provider, pace, timeout):
    async def slower(size, exc):
        async with pace.turn:
            if pace.ended is None and size <= pace.inputs:
                pace.lower(size)
                try:
                    if size == 1:
                        raise exc
                    await em._embed_with_retry(provider, [em.EMBED_CANARY], timeout)
                except Exception:
                    pace.ended = exc

    async def fits(size):
        async with pace.turn:
            return pace.ended is None and size <= pace.inputs

    async def sent(batch):
        """The answer, or `None` where the batch must be cut or the pass has ended."""
        for again in (False, True):
            if not await fits(len(batch)):
                return None
            try:
                return await asyncio.wait_for(provider.embed_documents(batch), timeout)
            except Exception as exc:
                delay = None if again else em._retry_after_seconds(exc)
                if delay is None:
                    raise
                await em.sleep(min(delay, em.RETRY_AFTER_CAP_SECONDS))

    async def one(batch):
        async with pace.slots:
            try:
                answer = await sent(batch)
            except TimeoutError as exc:
                await slower(len(batch), exc)
                answer = None
            if answer is not None:
                vectors = [em.unit_vector(v) for _, v in zip(batch, answer.vectors, strict=True)]
                pace.answered(len(batch))
                return len(vectors), None
        if pace.ended is not None:
            return 0, pace.ended
        return await joined(chunked(batch, pace.inputs))

    async def joined(batches):
        landed, failure = 0, None
        for outcome in await asyncio.gather(*(one(b) for b in batches), return_exceptions=True):
            count, fault = (0, outcome) if isinstance(outcome, BaseException) else outcome
            landed, failure = landed + count, failure or fault
        return landed, failure

    return await joined(chunked(page, min(pace.cap, pace.inputs)))


class Double:
    """Answers at most `most` texts, times out on the requests numbered in `passing`, and may do so on a share."""

    def __init__(self, most, cap=256, *, passing=(), every=0, script=None):
        self.most, self.max_batch_inputs, self.passing, self.every = most, cap, set(passing), every
        self.script = script or {}
        self.sent, self.lost, self.canaries, self.log = Counter(), 0, 0, []

    async def embed_documents(self, texts):
        await asyncio.sleep(0)
        if list(texts) == [em.EMBED_CANARY]:
            self.canaries += 1
            if self.most == 0:
                raise TimeoutError
            return Embedded([VECTOR], 1)
        self.log.append(len(texts))
        self.sent[len(texts)] += 1
        number = sum(self.sent.values())
        act = self.script.get(number)
        if act is not None:
            return await act(texts)
        if len(texts) > self.most or number in self.passing or (self.every and number % self.every == 0):
            self.lost += 1
            raise TimeoutError
        return Embedded([VECTOR] * len(texts), len(texts))


async def run(title, provider, chunks, page, at_once=4, raise_after=64, timeout=60.0):
    pace = Pace(asyncio.Semaphore(at_once), provider.max_batch_inputs, raise_after)
    done, failure = 0, None
    for rows in chunked([str(n) for n in range(chunks)], page):
        landed, failure = await embed(rows, provider, pace, timeout)
        done += landed
        if failure is not None:
            break
    print(
        f"- {title}: {done} of {chunks} embedded, ended by {type(failure).__name__ if failure else 'nothing'};"
        f" {sum(provider.sent.values())} requests, {provider.lost} lost, {provider.canaries} canaries,"
        f" {pace.raises} raises, ceiling at the end {pace.inputs}; sizes {dict(sorted(provider.sent.items(), reverse=True))}"
    )
    return pace


class Told(Exception):
    def __init__(self) -> None:
        super().__init__("wait")
        self.response = type("R", (), {"headers": {"retry-after": "0"}, "status_code": 429})()


class Threads(Embeddings):
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    def embed_documents(self, texts):
        for _ in texts:
            time.sleep(self.seconds)
        return [VECTOR for _ in texts]

    def embed_query(self, text):
        return VECTOR


async def main() -> None:
    print("\n## A healthy provider with a cap of 256")
    await run("no timeout, 1,036 chunks in pages of 259", Double(256), 1036, 259)
    await run("one timeout, on the last batch of 3 of the first page", Double(256, passing=[2]), 1036, 259)
    await run("the same over 102,400 chunks in pages of 4,099", Double(256, passing=[17]), 102_400, 4_099)
    await run("no timeout, 102,400 chunks in pages of 4,096", Double(256), 102_400, 4_096)
    await run("eight timeouts in 102,400 chunks", Double(256, passing=range(10, 400, 50)), 102_400, 4_096)
    for every in (400, 200, 100, 50):
        await run(f"one request in {every} times out, whatever its size, 409,600 chunks", Double(256, every=every), 409_600, 4_096)

    print("\n## A provider held at 32 for good, cap 256")
    pace = await run("102,400 chunks in pages of 4,096", Double(32), 102_400, 4_096)
    print(f"  rungs lowered with nothing answered at them: {dict(pace.failed)}")
    pace = await run("409,600 chunks in pages of 4,096", Double(32), 409_600, 4_096)
    print(f"  rungs lowered with nothing answered at them: {dict(pace.failed)}")

    print("\n## The cases of the first prototype, again")
    await run("answers 32, one at a time, 1,024 chunks in pages of 512", Double(32), 1024, 512, 1)
    await run("answers 50, four at once, 1,024 chunks in pages of 512", Double(50), 1024, 512)
    await run("answers one text, cap 8", Double(1, 8), 40, 20, 1)
    await run("answers nothing, 4,096 chunks", Double(0), 4096, 4096)
    await run("a cap of 1 that times out", Double(0, 1), 40, 20, 1)

    print("\n## The two tests, with a wait of 4 requests")
    double = Double(256, passing=[2])
    await run("one timeout on a short batch", double, 259 * 12, 259, 1, 4)
    print(f"  sizes sent, the last six: {double.log[-6:]}")
    double = Double(2, 4)
    await run("answers 2 of a cap of 4", double, 200, 10, 1, 4)
    gaps = [n for n, size in enumerate(double.log) if size == 4]
    print(f"  requests answered between the requests of 4: {[b - a - 1 for a, b in zip(gaps, gaps[1:], strict=False)]}")

    print("\n## A batch told to wait while another lowers the ceiling, and a malformed piece")
    lowered = asyncio.Event()

    async def told(texts):
        raise Told

    async def slow(texts):
        lowered.set()
        raise TimeoutError

    async def waits(seconds):
        await lowered.wait()
        for _ in range(10):
            await asyncio.sleep(0)

    em.sleep, kept = waits, em.sleep
    double = Double(256, script={1: told, 2: slow})
    await run("two batches of 256, the first told to wait", double, 512, 512, 2)
    print(f"  sizes in order: {double.log}")
    em.sleep = kept

    async def malformed(texts):
        return Embedded([VECTOR], 1)

    double = Double(128, script={2: malformed})
    await run("one batch of 256 is halved and the first half answers one vector", double, 256, 256, 1)

    print("\n## A LangChain object that computes on the loop's own pool of 8 threads, 4,096 chunks, 4 at once")
    pool = ThreadPoolExecutor(8)
    asyncio.get_running_loop().set_default_executor(pool)
    for inputs in (1000, 32):
        inner = LangChainEmbeddingProvider(Threads(0.01), model_id="probe/threads", dimension=2)
        inner.max_batch_inputs = inputs

        class Counted(Double):
            async def embed_documents(self, texts):
                if list(texts) != [em.EMBED_CANARY]:
                    self.sent[len(texts)] += 1
                else:
                    self.canaries += 1
                try:
                    return await inner.embed_documents(texts)
                except asyncio.CancelledError:
                    self.lost += list(texts) != [em.EMBED_CANARY]
                    raise

        await run(f"a batch of {inputs}", Counted(256, inputs), 4096, 4096, timeout=2.0)


asyncio.run(main())
