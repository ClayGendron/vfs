"""Six ways to get vectors stored after a write, replayed in virtual time over the same writes and the same provider draws.

    uv run python s3_mechanisms.py

No database and no real waiting: an event loop whose clock jumps to the next timer. ``Settler`` is the prototype's own class.
A write is *served* when each chunk it made has its vector, or was replaced by a later edit. Assumed: a write's own work takes
40 ms, reading or landing takes 10 ms, a write makes 1 to 6 new chunks of 480 tokens, one write in three edits a file written
in the last minute, a refresh runs every 15 minutes, and one verb call in ten is a search.
"""

from __future__ import annotations

import asyncio
import random
import statistics
from collections import Counter

import kit
from settler import Settler

BUDGET, OWN, TOUCH, TOKENS, REFRESH = 0.45, 0.04, 0.01, 480, 900.0
SECONDS = 600


class VirtualLoop(asyncio.SelectorEventLoop):
    """Time moves only when nothing is ready."""

    def __init__(self) -> None:
        super().__init__()
        self._now = 0.0
        real = self._selector.select

        def select(timeout=None):
            if timeout:
                self._now += timeout
            return real(0)

        self._selector.select = select

    def time(self) -> float:
        return self._now


class World:
    def __init__(self, law: str, weather: str) -> None:
        self.provider = kit.Remote(*kit.SIGMA[law])
        self.weather = weather
        self.loop = asyncio.get_running_loop()
        self.files: dict[str, dict[int, float | None]] = {}  # file -> its chunks and when each got its vector
        self.gone: dict[int, float] = {}
        self.landed: dict[int, float] = {}
        self.count, self.spent = 0, Counter()
        self.running = 0

    def mode(self) -> str:
        now = self.loop.time()
        if self.weather == "outage" and 60 <= now < 360:
            return "hang"
        if self.weather == "refused for a minute" and 60 <= now < 120:
            return "limited"
        return "up"

    def write(self, file: str, chunks: int) -> list[int]:
        held = self.files.setdefault(file, {})
        for old in list(held)[:chunks]:
            self.gone[old] = self.loop.time()
            del held[old]
        made = list(range(self.count, self.count + chunks))
        self.count += chunks
        held.update(dict.fromkeys(made))
        return made

    async def settle(self, files: list[str], timeout: float = 10.0) -> None:
        await asyncio.sleep(TOUCH)
        page = [(f, c) for f in files for c, at in self.files[f].items() if at is None]
        if not page:
            return
        self.provider.mode = self.mode()
        self.spent["requests"] += 1
        self.spent["tokens"] += TOKENS * len(page)
        self.running += 1
        self.spent["most at once"] = max(self.spent["most at once"], self.running)
        try:
            await asyncio.wait_for(self.provider._trip(), timeout)
        except BaseException:
            self.spent["tokens wasted"] += TOKENS * len(page) if self.mode() == "up" else 0
            self.spent["requests failed"] += 1
            raise
        finally:
            self.running -= 1
        await asyncio.sleep(TOUCH)
        for file, chunk in page:
            if self.files[file].get(chunk, 0.0) is None:
                self.files[file][chunk] = self.landed[chunk] = self.loop.time()
            else:
                self.spent["tokens wasted"] += TOKENS


async def play(how: str, law: str, weather: str, rate: float) -> dict:
    world = World(law, weather)
    loop, rng = world.loop, random.Random(7)
    settler = Settler(world.settle)
    waits, made, tasks, searches = [], [], set(), []

    def detach(coro):
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(lambda t: (tasks.discard(t), t.cancelled() or t.exception()))
        return task

    async def one(file: str, chunks: int) -> None:
        began = loop.time()
        await asyncio.sleep(OWN)
        fresh = world.write(file, chunks)
        if how == "wait, then cancel":
            await asyncio.wait({task := detach(world.settle([file]))}, timeout=BUDGET - OWN)
            task.cancel()
        elif how == "wait, then leave it running":
            await asyncio.wait({detach(world.settle([file]))}, timeout=BUDGET - OWN)
        elif how == "one task a write":
            detach(world.settle([file]))
        elif how == "one owner, four lanes":
            settler.note([file])
        elif how == "the next write carries it":
            behind = [f for f, held in world.files.items() if f != file and None in held.values()][:32]
            if behind:
                await asyncio.wait({task := detach(world.settle(behind))}, timeout=BUDGET - OWN)
                task.cancel()
        waits.append(loop.time() - began)
        made.append((began, loop.time(), fresh))

    async def search() -> None:
        began = loop.time()
        behind = [f for f, held in world.files.items() if None in held.values()][:32]
        if behind:
            await asyncio.wait({task := detach(world.settle(behind))}, timeout=2.0)
            task.cancel()
        searches.append(loop.time() - began)

    async def refresh() -> None:
        while True:
            await asyncio.sleep(REFRESH - loop.time() % REFRESH)
            for file, held in world.files.items():
                for chunk, at in held.items():
                    if at is None:
                        held[chunk] = world.landed[chunk] = loop.time()
                        world.spent["left to refresh"] += 1

    night = asyncio.create_task(refresh())
    recent: list[tuple[float, str]] = []
    count = 0
    while loop.time() < SECONDS:
        await asyncio.sleep(rng.expovariate(rate))
        recent = [r for r in recent if loop.time() - r[0] < 60]
        if recent and rng.random() < 1 / 3:
            file = rng.choice(recent)[1]
        else:
            file = f"f{count}"
        recent.append((loop.time(), file))
        count += 1
        detach(one(file, rng.randint(1, 6)))
        if how == "a search carries it" and rng.random() < 0.4:  # four calls to a write, one in ten a search
            detach(search())
    await asyncio.sleep(REFRESH - loop.time() % REFRESH + 1)
    night.cancel()
    await settler.close()
    returned, after = Counter(), []
    for began, answered, chunks in made:
        served = max(min(world.landed.get(c, 1e9), world.gone.get(c, 1e9)) for c in chunks)
        after.append(served - began)
        returned["before it returned"] += served <= answered
        returned["within 1 s"] += served - began <= 1
        returned["within 5 s"] += served - began <= 5
        returned["by refresh only"] += served % REFRESH < 1e-6
    n = len(made)
    out = {k: round(v / n, 4) for k, v in returned.items()}
    out |= {"writes": n, "write": kit.spread(waits), "served": kit.spread(after), **world.spent}
    if searches:
        out["search waited"] = kit.spread(searches)
    out["requests a write"] = round(world.spent["requests"] / n, 3)
    out["tokens wasted, share"] = round(world.spent["tokens wasted"] / max(1, world.spent["tokens"]), 3)
    if how == "one owner, four lanes":
        out |= {"most waiting": settler.most_waiting, "dropped": settler.dropped}
    return out


HOWS = ("refresh only", "wait, then cancel", "wait, then leave it running", "one task a write", "one owner, four lanes",
        "the next write carries it", "a search carries it")  # fmt: skip


def main() -> None:
    out = {}
    for rate in (14.0, 1.7):
        for law, weather in (("fast", "up"), ("middle", "up"), ("slow", "up"), ("middle", "outage"), ("middle", "refused for a minute")):
            for how in HOWS:
                loop = VirtualLoop()
                asyncio.set_event_loop(loop)
                key = f"{rate:g}/s | {law}, {weather} | {how}"
                out[key] = loop.run_until_complete(play(how, law, weather, rate))
                loop.close()
                row = out[key]
                print(key, {k: row.get(k) for k in ("before it returned", "within 1 s", "within 5 s", "by refresh only", "requests a write", "tokens wasted, share", "most at once")}, row["write"]["p50"], row["write"]["p99"], flush=True)
    kit.save("s3_mechanisms", out)


if __name__ == "__main__":
    main()
