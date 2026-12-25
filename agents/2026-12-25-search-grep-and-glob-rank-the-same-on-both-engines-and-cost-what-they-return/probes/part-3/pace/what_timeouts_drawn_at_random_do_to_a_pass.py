"""What a pass does when requests time out at random and not at a fixed period, under the pace as decided.

The pace and the page come from the prototype in the folder above. Only the double differs: each request times out
with a fixed chance, drawn from a seeded generator. Counts only, and no store.
"""

from __future__ import annotations

import asyncio
import random
from pathlib import Path

from vfs.embedding import Embedded
from vfs.storage.backends.database import embed as em

PROTOTYPE = Path(__file__).parents[1] / "what_a_pass_does_when_its_provider_recovers.py"
prototype: dict[str, object] = {"__name__": __name__}
exec(compile(PROTOTYPE.read_text().removesuffix("asyncio.run(main())\n"), str(PROTOTYPE), "exec"), prototype)

PAGE, RUNS = 4_096, 8


class AtRandom:
    max_batch_inputs = 256

    def __init__(self, one_in: int, seed: int, *, canary_drawn: bool) -> None:
        self.one_in, self.draw, self.canary_drawn = one_in, random.Random(seed), canary_drawn
        self.requests = self.lost = self.failed_canaries = 0
        self.last_lost = 0

    async def embed_documents(self, texts):
        await asyncio.sleep(0)
        canary = list(texts) == [em.EMBED_CANARY]
        late = (self.canary_drawn or not canary) and self.draw.random() * self.one_in < 1
        if canary:
            self.failed_canaries += late
        else:
            self.requests += 1
            self.lost += late
            self.last_lost = len(texts) if late else self.last_lost
        if late:
            raise TimeoutError
        return Embedded([[1.0, 0.0]] * len(texts), len(texts))


async def one_pass(one_in: int, seed: int, chunks: int, *, canary_drawn: bool):
    provider = AtRandom(one_in, seed, canary_drawn=canary_drawn)
    pace = prototype["Pace"](asyncio.Semaphore(4), provider.max_batch_inputs)
    done = 0
    for start in range(0, chunks, PAGE):
        rows = [str(n) for n in range(start, min(chunks, start + PAGE))]
        landed, failure = await prototype["embed"](rows, provider, pace, 60.0)
        done += landed
        if failure is not None:
            return done, provider, pace, True
    return done, provider, pace, False


async def table(chunks: int, rates: tuple[int, ...], *, canary_drawn: bool) -> None:
    drawn = "drawn as any request is" if canary_drawn else "always answered"
    print(f"\n## {chunks:,} chunks, cap 256, four at once, pages of 4,096, {RUNS} seeds; the canary is {drawn}\n")
    print("| One request in | Runs ended early | Ended by a single text | Ended by the canary | Chunks embedded, each run |")
    print("|---|---|---|---|---|")
    for one_in in rates:
        runs = [await one_pass(one_in, seed, chunks, canary_drawn=canary_drawn) for seed in range(RUNS)]
        early = [run for run in runs if run[3]]
        canary = sum(run[1].failed_canaries > 0 for run in early)
        counts = ", ".join(f"{run[0]:,}" for run in sorted(runs, key=lambda run: run[0]))
        print(f"| {one_in:,} | {len(early)} of {RUNS} | {len(early) - canary} | {canary} | {counts} |", flush=True)


async def main() -> None:
    for canary_drawn in (True, False):
        await table(409_600, (100, 200, 400, 1_000), canary_drawn=canary_drawn)
    await table(4_096_000, (400, 1_000), canary_drawn=False)


asyncio.run(main())
