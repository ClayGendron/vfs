"""Print a recording's phases, its costliest fixtures and its thirty longest tests: ``tables.py <folder>``.

The folder is one ``phase_recorder`` wrote. A test's set-up holds its function fixtures and those it is first to ask for.
"""

from __future__ import annotations

import collections
import pathlib
import sys


def main() -> None:
    phases: collections.Counter[str] = collections.Counter()
    fixtures: collections.Counter[str] = collections.Counter()
    tests: collections.Counter[str] = collections.Counter()
    for path in sorted(pathlib.Path(sys.argv[1]).glob("*.tsv")):
        for line in path.read_text().splitlines():
            row = line.split("\t")
            if row[0] == "session":
                phases[row[2]] += float(row[4])
            elif row[0] == "fixture":
                fixtures[f"{row[1].split('::')[-1]} ({row[2]})"] += float(row[4])
            elif row[0] == "phase" and len(row) > 6:
                phases[row[2]] += float(row[4])
                tests[row[1]] += float(row[4])
    spent = sorted(tests.values(), reverse=True)
    print("phase\tseconds, all workers")
    for name in ("import", "collect", "setup", "call", "teardown"):
        print(f"{name}\t{phases[name]:.0f}")
    print(f"sum\t{sum(phases.values()):.0f}")
    print(f"\n{len(spent)} tests, median {spent[len(spent) // 2]:.3f} s, slowest 1% {sum(spent[: len(spent) // 100]):.0f} s")
    print("\nfixture (scope)\tseconds")
    for name, seconds in fixtures.most_common(12):
        print(f"{name}\t{seconds:.1f}")
    print("\ntest\tseconds")
    for name, seconds in tests.most_common(30):
        print(f"{name}\t{seconds:.1f}")


if __name__ == "__main__":
    main()
