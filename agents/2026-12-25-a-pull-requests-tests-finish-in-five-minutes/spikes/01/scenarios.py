"""The five-minute arithmetic: what a run costs in jobs, minutes and money under each plan.

``python scenarios.py <folder of phase_recorder's .tsv files>``. The constants are read from the study: measured
job overheads, the runner's worker-seconds, and the test-side savings measured on three files.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pack import packed, read, units

SAVED = {
    "tests/shell/test_programs.py": 80.06 / 167.55,
    "tests/mcp/test_reply.py": 28.21 / 50.79,
    "tests/shell/test_host.py": 44.02 / 46.71,
}
"""What is left of three files' time once their worlds are seeded in batches: whole-file runs before and after."""
LOCAL = 4517.0
RUNNER = {"3.13 with coverage, median": 3770.0, "slowest leg, median": 4130.0, "slowest leg, p90": 5340.0}
"""Worker-seconds of one suite on the hosted runner with two workers: the Tests step less its 45 s start, twice."""
FIXED = 55.0
"""Seconds of a shard outside its tests: job start, checkout, uv, sync, the extension, the programs, collection."""


# Three shards of twelve run for real took 1.15 times the packing, on average.
def main(folder: str) -> None:
    whole = read(Path(folder))
    saved = {n: t * SAVED.get(n.split("::", maxsplit=1)[0], 1.0) for n, t in whole.items()}
    capped = {n: min(t, 5.0) for n, t in saved.items()}
    print(
        "sum of every test over 5 s:",
        round(sum(t for t in whole.values() if t > 5)),
        "in",
        sum(t > 5 for t in whole.values()),
    )
    for label, tests in (("as it is", whole), ("three files batched", saved), ("and no test over 5 s", capped)):
        total = sum(tests.values())
        print(f"{label}: {total:.0f} local worker-seconds ({total / LOCAL:.0%})")
        for name, seconds in RUNNER.items():
            line = []
            for jobs in (6, 8, 10, 12, 14, 16, 20):
                shards = packed(units(tests, total / 20), jobs)
                fullest = 1.15 * max(max(load / 2, longest) for load, longest in shards) * seconds / LOCAL
                line.append(f"{jobs}: {(FIXED + fullest) / 60:.1f}")
            print(f"   {name:<28} minutes a shard by jobs  " + "  ".join(line))


if __name__ == "__main__":
    main(*sys.argv[1:])
