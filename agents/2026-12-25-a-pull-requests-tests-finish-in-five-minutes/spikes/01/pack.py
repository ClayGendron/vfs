"""Pack a recorded run into N jobs and print the predicted time of the fullest job.

``python pack.py <folder of phase_recorder's .tsv files> [scale] [jobs shard]``

With a number of jobs and a shard's index it prints what that shard runs, one pytest argument a line.

A unit is a file, split by class and then by test function while it is larger than a twentieth of the suite.
Units go to the emptiest job, largest first. Inside a job the workers steal work from one another, so a job
takes its load over its workers, or its longest test. ``scale`` turns the recording machine's seconds into
the runner's.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path


def read(folder: Path) -> dict[str, float]:
    tests: dict[str, float] = defaultdict(float)
    for path in folder.glob("gw*.tsv"):
        for line in path.read_text().splitlines():
            kind, name, _step, _start, wall, *_ = line.split("\t")
            if kind == "phase":
                tests[name] += float(wall)
    return tests


def units(tests: dict[str, float], cap: float) -> list[tuple[float, float, str]]:
    def grouped(names: list[str], depth: int) -> list[tuple[float, float, str]]:
        groups: dict[str, list[str]] = defaultdict(list)
        for name in names:
            head = name.split("[", maxsplit=1)[0].split("::")
            groups["::".join(head[:depth])].append(name)
        out: list[tuple[float, float, str]] = []
        for key, members in groups.items():
            load = sum(tests[m] for m in members)
            deeper = any(len(m.split("[", maxsplit=1)[0].split("::")) > depth for m in members)
            if load > cap and deeper and depth < 3:
                out += grouped(members, depth + 1)
            else:
                out.append((load, max(tests[m] for m in members), key))
        return out

    return grouped(list(tests), 1)


def assigned(parts: list[tuple[float, float, str]], jobs: int) -> list[list[tuple[float, float, str]]]:
    shards: list[list[tuple[float, float, str]]] = [[] for _ in range(jobs)]
    for part in sorted(parts, reverse=True):
        min(shards, key=lambda shard: sum(load for load, _, _ in shard)).append(part)
    return shards


def packed(parts: list[tuple[float, float, str]], jobs: int) -> list[tuple[float, float]]:
    return [
        (sum(load for load, _, _ in shard), max((longest for _, longest, _ in shard), default=0.0))
        for shard in assigned(parts, jobs)
    ]


def main(folder: str, scale: str = "1", jobs_wanted: str = "", shard: str = "") -> None:
    tests = {name: seconds * float(scale) for name, seconds in read(Path(folder)).items()}
    if jobs_wanted:
        for _, _, name in assigned(units(tests, sum(tests.values()) / 20), int(jobs_wanted))[int(shard)]:
            print(name)
        return
    total = sum(tests.values())
    print(f"worker-seconds {total:.0f}, longest test {max(tests.values()):.1f} s")
    print("one machine:", *(f"{w} workers {max(total / w, max(tests.values())):.0f} s;" for w in (2, 4, 8, 16, 32, 64)))
    for jobs in (1, 2, 4, 6, 8, 10, 12, 16, 20):
        parts = units(tests, total / 20)
        fullest = {
            workers: max(max(load / workers, longest) for load, longest in packed(parts, jobs)) for workers in (2, 4)
        }
        lightest = min(load for load, _ in packed(parts, jobs)) / 2
        print(
            f"{jobs:3} jobs: 2 workers each {fullest[2]:5.0f} s (lightest {lightest:.0f}); 4 workers {fullest[4]:5.0f} s"
        )


if __name__ == "__main__":
    main(*sys.argv[1:])
