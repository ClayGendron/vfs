"""The rounds of a paged `grep`, as decision 3 and decision 4 state them, run as a model over random stores.

No product code runs. A side is a sorted list of paths, and a read of it answers the first rows after a place. Part 1
drains random stores page by page and compares the pages with the whole answer: nothing is lost or repeated, no key
names a file that its caller may not see, and no side is read again before the place it had reached. Part 2 counts,
for one page and for a drain, the reads of each side, the candidate ids looked up and the rows sent.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import random
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

BUDGET, CEILING, FLOOR = 25_000, 10_000, 1_000


@dataclass
class Side:
    """One side of the store and where a call stands in it. The index side pays a lookup for each id, each time."""

    name: str
    paths: list[str]
    step: int
    edge: str | None
    ended: bool = False
    held: list[str] = field(default_factory=list)

    def read(self, count: Counter[str], ceiling: int) -> None:
        start = 0 if self.edge is None else bisect_right(self.paths, self.edge)
        got = self.paths[start : start + self.step + 1]
        count[f"{self.name} reads"] += 1
        count["rows sent"] += len(got)
        if self.name == "index":
            count["ids looked up"] += len(self.paths)
        self.ended = len(got) <= self.step
        got = got[: self.step]
        self.held += got
        self.edge = got[-1] if got else self.edge
        self.step = min(2 * self.step, max(self.step, ceiling))


def page(
    store: dict[str, list[str]],
    match: Callable[[str], bool],
    hidden: Callable[[str], bool],
    after: str | None,
    limit: int,
    count: Counter[str],
    *,
    budget: int = BUDGET,
    ceiling: int = CEILING,
    floor: int = FLOOR,
) -> tuple[list[str], str | None]:
    first = min(max(floor, 2 * limit), budget)
    sides = [Side(name, paths, first, after) for name, paths in store.items()]
    rows: list[str] = []
    taken, last_seen = 0, None
    due = sides
    while True:
        count["rounds"] += 1
        for side in due:
            side.read(count, ceiling)
        open_edges = [side.edge or "" for side in sides if not side.ended]
        frontier = min(open_edges) if open_edges else None
        ready = sorted(path for side in sides for path in side.held if frontier is None or path <= frontier)
        for side in sides:
            side.held = [path for path in side.held if frontier is not None and path > frontier]
        for at, path in enumerate(ready):
            if hidden(path):
                continue
            taken += 1
            last_seen = path
            if match(path):
                rows.append(path)
            more = frontier is not None or at + 1 < len(ready)
            if (len(rows) == limit or taken == budget) and more:
                return rows, path
        if frontier is None:
            return rows, None
        due = [side for side in sides if not side.ended and side.edge == frontier]
        assert last_seen is None or last_seen <= frontier


def drained(store, match, hidden, limits, count, **sizes) -> tuple[list[str], int, int]:  # noqa: ANN001, ANN003
    found: list[str] = []
    after, pages, named = None, 0, 0
    while True:
        rows, key = page(store, match, hidden, after, limits[min(pages, len(limits) - 1)], count, **sizes)
        pages += 1
        found += rows
        if key is None:
            return found, pages, named
        assert after is None or key > after, "a key did not advance"
        named += hidden(key)
        after = key


def random_stores() -> None:
    random.seed(10)
    wrong = named = pages = 0
    for _ in range(3_000):
        names = [f"/{n:03}" for n in random.sample(range(400), random.randint(0, 60))]
        store: dict[str, list[str]] = {"index": [], "pending": [], "kept out": []}
        for name in sorted(names):
            store[random.choice(list(store))].append(name)
        hits = {name for name in names if random.random() < random.choice((0.1, 0.6, 1.0))}
        shut = {name for name in names if random.random() < 0.3}
        limits = [random.randint(1, 5)]
        sizes = {"budget": random.randint(3, 20), "ceiling": random.randint(1, 8), "floor": random.randint(1, 3)}
        found, turns, seen = drained(store, hits.__contains__, shut.__contains__, limits, Counter(), **sizes)
        wrong += found != sorted(hits - shut)
        named += seen
        pages += turns
    print(f"- 3,000 stores, {pages:,} pages: {wrong} drains unlike the whole answer, {named} keys that name a hidden file")


def counts() -> None:
    index = [f"/d/{n:05}" for n in range(BUDGET)]
    pending = [f"/d/{n:05}p" for n in range(0, BUDGET, 5)]
    shapes: list[tuple[str, dict[str, list[str]], Callable[[str], bool]]] = [
        ("25,000 indexed, each matches", {"index": index}, lambda _: True),
        ("25,000 indexed, none matches", {"index": index}, lambda _: False),
        ("25,000 indexed, one in 100 matches", {"index": index}, lambda path: path.endswith("00")),
        (
            "20,000 indexed and 5,000 pending, none matches",
            {"index": index[:20_000], "pending": pending},
            lambda _: False,
        ),
    ]
    for name, store, match in shapes:
        one: Counter[str] = Counter()
        rows, _ = page(store, match, lambda _: False, None, 100, one)
        whole: Counter[str] = Counter()
        found, pages, _ = drained(store, match, lambda _: False, [100, 5_000], whole)
        print(f"- {name}. First page of 100: {len(rows)} files, {dict(one)}")
        print(f"  Drained by 100 and then 5,000: {len(found):,} files, {pages} pages, {dict(whole)}")


print("# How many rounds a page takes\n\n## 1. Random stores\n")
random_stores()
print("\n## 2. Counts\n")
counts()
