"""Two pure functions over posture rows, checked on every path of a small tree.

`posture_difference(stored, named)` is the rows to write so that the stored
postures give every path the level the file gives it. `posture_floor(stored,
named)` is the rows to write first when a pass must run between: after it every
path holds the lower of the level it held and the level the file gives it.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import random

from vfs.storage.grants import LEVEL_RANK, level_at

LEVELS = tuple(LEVEL_RANK)
KEYS = ("/", "/a", "/a/b", "/a/b/c", "/a/d", "/e", "/e/f")
PATHS = (*KEYS, "/a/b/c/x", "/a/x", "/e/f/x", "/g", "/a/bb", "/a/b-c")


def lower(one: str, other: str) -> str:
    return one if LEVEL_RANK[one] <= LEVEL_RANK[other] else other


def posture_difference(stored: dict[str, str], named: dict[str, str]) -> dict[str, str]:
    wanted = {path: level_at(named, path) for path in sorted({*stored, *named})}
    return {path: level for path, level in wanted.items() if stored.get(path) != level}


def posture_floor(stored: dict[str, str], named: dict[str, str]) -> dict[str, str]:
    floor = {path: lower(level_at(stored, path), level_at(named, path)) for path in sorted({*stored, *named})}
    return {path: level for path, level in floor.items() if stored.get(path) != level}


def a_map(rng: random.Random) -> dict[str, str]:
    keys = [key for key in KEYS[1:] if rng.random() < 0.5]
    return {"/": rng.choice(LEVELS), **{key: rng.choice(LEVELS) for key in keys}}


def main() -> None:
    rng = random.Random(7)
    cases = dips = floor_rows = whole_rows = extra = 0
    for _ in range(200_000):
        stored, named = a_map(rng), a_map(rng)
        cases += 1
        # One transaction: the whole difference.
        whole = posture_difference(stored, named)
        after = {**stored, **whole}
        assert all(level_at(after, path) == level_at(named, path) for path in PATHS)
        assert posture_difference(after, named) == {}
        assert set(after) == {*stored, *named}
        # Two transactions with a pass between: the floor, then the difference again.
        first = posture_floor(stored, named)
        between = {**stored, **first}
        for path in PATHS:
            held, want = level_at(stored, path), level_at(named, path)
            assert level_at(between, path) == lower(held, want), (stored, named, path)
        rest = posture_difference(between, named)
        end = {**between, **rest}
        assert all(level_at(end, path) == level_at(named, path) for path in PATHS)
        assert end == after
        assert all(LEVEL_RANK[level] > LEVEL_RANK[between[path]] for path, level in rest.items())
        floor_rows += len(first)
        whole_rows += len(whole)
        extra += len(first) + len(rest) - len(whole)
        # The split without the floor's holding rows: only what does not widen is written first.
        naive = {
            path: level
            for path, level in whole.items()
            if LEVEL_RANK[level] <= LEVEL_RANK[level_at(stored, path)]
        }
        naive_between = {**stored, **naive}
        if any(
            LEVEL_RANK[level_at(naive_between, path)]
            < LEVEL_RANK[lower(level_at(stored, path), level_at(named, path))]
            for path in PATHS
        ):
            dips += 1
    print(f"cases: {cases}")
    print("one transaction: every path holds the file's level afterwards; a second difference is empty: True")
    print("floor then difference: between the two, every path holds the lower of its old and new level: True")
    print("floor then difference: the second step only raises levels, and the end equals the one-transaction end: True")
    print(f"rows written, mean a case: one transaction {whole_rows / cases:.2f}; floor {floor_rows / cases:.2f}; "
          f"the two steps write {extra / cases:.2f} more rows than the one")
    print(f"cases where writing only the entries that do not widen leaves some path below both files: {dips} "
          f"({100 * dips / cases:.1f}%)")
    worked = ({"/": "read"}, {"/": "none", "/pub": "read_write"})
    stored, named = worked
    print(f"worked example: stored {stored}, file {named}")
    print(f"  floor: {posture_floor(stored, named)}")
    between = {**stored, **posture_floor(stored, named)}
    print(f"  difference after the floor: {posture_difference(between, named)}")
    print(f"  one transaction: {posture_difference(stored, named)}")
    tutorial = ({"/": "read_write"}, {"/": "read", "/runbooks": "read_write"})
    print(f"the tutorial: floor {posture_floor(*tutorial)}; one transaction {posture_difference(*tutorial)}")


if __name__ == "__main__":
    main()
