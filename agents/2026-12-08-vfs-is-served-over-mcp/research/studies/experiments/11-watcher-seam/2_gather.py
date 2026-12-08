"""The gathering rule as a sketch, driven by ticks and counted: no clock is read.

    uv run --no-project python 2_gather.py

A path waits in two generations. A tick moves what was not named again since the last
tick on to the ready set, so a path is handed on one to two ticks after its last event.
A path named at every tick is handed on after MAX_WAIT_TICKS anyway. A call to the pass
takes at most MAX_PATHS. Past PENDING_CAP the set is dropped for one whole pass.
"""

from __future__ import annotations

from typing import NamedTuple

QUIET_TICK_SECONDS = 0.1
MAX_WAIT_TICKS = 20
MAX_PATHS = 10_000
PENDING_CAP = 100_000


class Hint(NamedTuple):
    paths: frozenset[str] = frozenset()
    subtrees: frozenset[str] = frozenset()
    lost: bool = False


class Gatherer:
    def __init__(self) -> None:
        self._fresh: dict[str, int] = {}
        self._aging: dict[str, int] = {}
        self._ready: dict[str, None] = {}
        self._subtrees: set[str] = set()
        self._lost = False
        self._tick = 0

    @property
    def pending(self) -> int:
        return len(self._fresh) + len(self._aging) + len(self._ready)

    @property
    def waiting(self) -> bool:
        """Whether a tick still has work: something is in a generation."""
        return bool(self._fresh or self._aging)

    def add(self, hint: Hint) -> None:
        if hint.lost:
            self._drop()
            return
        if self._lost:
            return
        self._subtrees.update(hint.subtrees)
        for path in (*hint.paths, *hint.subtrees):
            if path in self._fresh:
                continue
            first = self._aging.pop(path, None)
            if first is None and path in self._ready:
                del self._ready[path]
            self._fresh[path] = self._tick if first is None else first
        if self.pending > PENDING_CAP:
            self._drop()

    def tick(self) -> None:
        self._tick += 1
        self._ready.update(dict.fromkeys(self._aging))
        aging: dict[str, int] = {}
        for path, first in self._fresh.items():
            if self._tick - first >= MAX_WAIT_TICKS:
                self._ready[path] = None
            else:
                aging[path] = first
        self._aging, self._fresh = aging, {}

    def take(self) -> Hint | None:
        if self._lost:
            self._lost = False
            return Hint(lost=True)
        if not self._ready:
            return None
        taken = list(self._ready)[:MAX_PATHS]
        for path in taken:
            del self._ready[path]
        subtrees = frozenset(path for path in taken if path in self._subtrees)
        self._subtrees -= subtrees
        return Hint(paths=frozenset(taken) - subtrees, subtrees=subtrees)

    def _drop(self) -> None:
        self._fresh.clear()
        self._aging.clear()
        self._ready.clear()
        self._subtrees.clear()
        self._lost = True


def drain(gatherer: Gatherer) -> list[Hint]:
    calls = []
    while (hint := gatherer.take()) is not None:
        calls.append(hint)
    return calls


def show(label: str, calls: list[Hint]) -> None:
    shape = [("whole" if c.lost else f"{len(c.paths)} paths, {len(c.subtrees)} subtrees") for c in calls]
    print(f"{label}: {len(calls)} call(s) to the pass: {shape}")


def main() -> None:
    g = Gatherer()
    g.add(Hint(paths=frozenset({"/a.txt"})))
    show("one path, no tick", drain(g))
    g.tick()
    show("one path, one tick", drain(g))
    g.tick()
    show("one path, two ticks", drain(g))

    g = Gatherer()
    for _ in range(1_000):
        g.add(Hint(paths=frozenset({"/a.txt"})))
    g.tick(), g.tick()
    show("one path named 1,000 times, two ticks", drain(g))

    g = Gatherer()
    ticks = 0
    calls: list[Hint] = []
    while not calls:
        g.add(Hint(paths=frozenset({"/log.txt"})))
        g.tick()
        ticks += 1
        calls = drain(g)
    show(f"one path named before every tick is handed on at tick {ticks}", calls)

    g = Gatherer()
    g.add(Hint(paths=frozenset({"/log.txt", "/a.txt"})))
    g.tick()
    g.add(Hint(paths=frozenset({"/log.txt"})))
    g.tick()
    show("a quiet path beside one still being named, two ticks", drain(g))

    for count in (10_000, 25_000, 100_000):
        g = Gatherer()
        g.add(Hint(paths=frozenset(f"/f{i}" for i in range(count))))
        g.tick(), g.tick()
        show(f"{count:,} paths, two ticks", drain(g))

    g = Gatherer()
    g.add(Hint(paths=frozenset(f"/f{i}" for i in range(100_001))))
    print(f"100,001 paths: pending after the add = {g.pending}")
    g.add(Hint(paths=frozenset({"/after.txt"})))
    show("100,001 paths, then one more before the pass is taken", drain(g))
    g.add(Hint(paths=frozenset({"/later.txt"})))
    g.tick(), g.tick()
    show("one path named after the whole pass was taken, two ticks", drain(g))

    g = Gatherer()
    g.add(Hint(paths=frozenset({"/a.txt", "/b.txt"}), subtrees=frozenset({"/new-dir"})))
    g.add(Hint(lost=True))
    g.tick(), g.tick()
    show("three pending, then a lost flag", drain(g))
    print(f"pending after it = {g.pending}")

    g = Gatherer()
    g.add(Hint(paths=frozenset({"/a.txt"}), subtrees=frozenset({"/new-dir"})))
    g.tick(), g.tick()
    show("a path and a new directory, two ticks", drain(g))

    g = Gatherer()
    g.add(Hint(paths=frozenset({"/a.txt"})))
    g.tick(), g.tick()
    g.add(Hint(paths=frozenset({"/a.txt"})))
    show("a path that is ready and is named again before it is taken", drain(g))
    g.tick(), g.tick()
    show("the same path, two ticks later", drain(g))


if __name__ == "__main__":
    main()
