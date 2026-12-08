"""The spacing of a path that keeps changing, as amended, driven as the watcher drives it.

    uv run --no-project python 5_spacing.py

The gatherer: a path waits in two generations and is ready one to two ticks after its last
event. A path taken is remembered with the tick it was taken at and a spacing. Added again
inside its spacing, it is held until that spacing has passed, and the take that ends the
hold doubles the spacing, up to SPACING_CEILING_TICKS. A remembered path not added again
inside its spacing is forgotten at the tick its spacing ends.

The watcher: `waiting` is true while a path waits or is remembered. The watcher asks the
clock for a tick QUIET_SECONDS after the previous one while `waiting` is true, and for none
otherwise; an arrival when no tick is asked for asks for one. Time is counted in units of
1/20 s so that a write never lands on the same instant as a tick. No clock is read.
"""

from __future__ import annotations

import heapq

UNITS_PER_SECOND = 20
TICK_UNITS = 2  # QUIET_SECONDS = 0.1
MAX_WAIT_TICKS = 20
SPACING_CEILING_TICKS = 1_200


class Gatherer:
    def __init__(self) -> None:
        self.tick_number = 0
        self.fresh: dict[str, int] = {}
        self.aging: dict[str, int] = {}
        self.ready: dict[str, None] = {}
        self.remembered: dict[str, tuple[int, int]] = {}  # path -> (taken at, spacing)
        self.held: dict[str, int] = {}  # path -> the tick before which it is not taken
        self.expiry: list[tuple[int, str]] = []

    @property
    def waiting(self) -> bool:
        return bool(self.fresh or self.aging or self.ready or self.remembered)

    def add(self, path: str) -> None:
        memory = self.remembered.get(path)
        if memory is not None and self.tick_number - memory[0] < memory[1]:
            self.held[path] = memory[0] + memory[1]
        if path in self.fresh:
            return
        first = self.aging.pop(path, None)
        self.ready.pop(path, None)
        self.fresh[path] = self.tick_number if first is None else first

    def tick(self) -> None:
        self.tick_number += 1
        self.ready.update(dict.fromkeys(self.aging))
        aging: dict[str, int] = {}
        for path, first in self.fresh.items():
            if self.tick_number - first >= MAX_WAIT_TICKS:
                self.ready[path] = None
            else:
                aging[path] = first
        self.aging, self.fresh = aging, {}
        while self.expiry and self.expiry[0][0] <= self.tick_number:
            due, path = heapq.heappop(self.expiry)
            memory = self.remembered.get(path)
            if memory is None or memory[0] + memory[1] != due:
                continue
            if path in self.held or path in self.fresh or path in self.aging or path in self.ready:
                continue
            del self.remembered[path]

    def take(self) -> list[str]:
        taken = [p for p in self.ready if self.held.get(p, 0) <= self.tick_number]
        for path in taken:
            del self.ready[path]
            memory = self.remembered.get(path)
            was_held = self.held.pop(path, None) is not None
            spacing = min(memory[1] * 2, SPACING_CEILING_TICKS) if (memory and was_held) else MAX_WAIT_TICKS
            self.remembered[path] = (self.tick_number, spacing)
            heapq.heappush(self.expiry, (self.tick_number + spacing, path))
        return taken


def drive(writes: list[int], horizon: int) -> dict[str, object]:
    """Writes of one path at the given times (in units); answers takes, lags and ticks."""
    gatherer = Gatherer()
    next_tick: int | None = None
    takes: list[int] = []
    lags: list[float] = []
    last_write: int | None = None
    ticks = 0
    last_tick_at: int | None = None
    events = iter(sorted(writes))
    pending_write = next(events, None)
    now = 0
    while now <= horizon:
        if pending_write is not None and (next_tick is None or pending_write < next_tick):
            now = pending_write
            if now > horizon:
                break
            gatherer.add("/log.txt")
            last_write = now
            if next_tick is None:
                next_tick = now + TICK_UNITS
            pending_write = next(events, None)
            continue
        if next_tick is None:
            break
        now = next_tick
        if now > horizon:
            break
        gatherer.tick()
        ticks += 1
        last_tick_at = now
        for _ in gatherer.take():
            takes.append(now)
            assert last_write is not None
            lags.append((now - last_write) / UNITS_PER_SECOND)
        next_tick = now + TICK_UNITS if gatherer.waiting else None
    return {
        "takes": takes,
        "lags": lags,
        "ticks": ticks,
        "last_tick_at": last_tick_at,
        "remembered_at_end": len(gatherer.remembered),
        "waiting_at_end": gatherer.waiting,
    }


def seconds(units: int) -> float:
    return units / UNITS_PER_SECOND


def main() -> None:
    hour, day = 3_600 * UNITS_PER_SECOND, 86_400 * UNITS_PER_SECOND

    writes = [1 + 10 * UNITS_PER_SECOND * i for i in range(60)]
    r = drive(writes, 11 * 60 * UNITS_PER_SECOND)
    lags = r["lags"]
    print("1. a save every ten seconds for ten minutes:")
    print(f"   {len(r['takes'])} takes for {len(writes)} saves; lag after each save, min {min(lags)} s, max {max(lags)} s")
    print(f"   ticks taken {r['ticks']}; last tick {seconds(r['last_tick_at']) - seconds(writes[-1]):.2f} s after the last save; remembered at the end {r['remembered_at_end']}, waiting {r['waiting_at_end']}")

    writes = [1 + UNITS_PER_SECOND * i for i in range(86_400)]
    r = drive(writes, day + hour)
    takes = r["takes"]
    first = [round(seconds(t - writes[0]), 2) for t in takes[:9]]
    in_day = sum(1 for t in takes if t <= day)
    print("2. a write once a second for a day, then nothing for an hour:")
    print(f"   takes in the day {in_day} (one read and at most one version row each); unspaced it would be {len(writes)}")
    print(f"   first takes, seconds after the first write: {first}")
    gaps = sorted({round(seconds(b - a), 2) for a, b in zip(takes[8:], takes[9:])})
    print(f"   distinct spacing between later takes, seconds: {gaps}")
    print(f"   last take {seconds(takes[-1]) - seconds(writes[-1]):.2f} s after the last write; last tick {seconds(r['last_tick_at']) - seconds(writes[-1]):.2f} s after it")
    print(f"   ticks taken {r['ticks']:,} ({r['ticks'] / 86_400:.1f} a second over the day); remembered at the end {r['remembered_at_end']}, waiting {r['waiting_at_end']}")

    r = drive([1], day)
    print("3. one save, then a day with nothing:")
    print(f"   takes {len(r['takes'])}, lag {r['lags'][0]} s; ticks taken {r['ticks']}; last tick {seconds(r['last_tick_at']) - seconds(1):.2f} s after the save; remembered at the end {r['remembered_at_end']}, waiting {r['waiting_at_end']}")

    r = drive([], day)
    print("4. no change for a day:")
    print(f"   takes {len(r['takes'])}; ticks taken {r['ticks']}; waiting {r['waiting_at_end']}")


if __name__ == "__main__":
    main()
