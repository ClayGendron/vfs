"""Where a recorded run's time went: by phase, file, test and fixture, and what was waited rather than worked.

``python durations.py <folder of phase_recorder's .tsv files> <folder for the result tables>``
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path


def rows(folder: Path) -> list[list[str]]:
    return [line.split("\t") for path in sorted(folder.glob("gw*.tsv")) for line in path.read_text().splitlines()]


def main(source: str, target: str) -> None:
    data, out = rows(Path(source)), Path(target)
    out.mkdir(parents=True, exist_ok=True)
    phase: Counter[str] = Counter()
    work: Counter[str] = Counter()
    tests: dict[str, list[float]] = defaultdict(lambda: [0.0] * 5)
    fixtures: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
    for kind, name, step, _start, wall, own, children in data:
        w, c = float(wall), float(own) + float(children)
        if kind == "phase":
            phase[step] += w
            work[step] += c
            row = tests[name]
            row[{"setup": 0, "call": 1, "teardown": 2}[step]] += w
            row[3] += c
            row[4] += float(children)
        elif kind == "fixture":
            got = fixtures[f"{name} ({step})"]
            got[0] += 1
            got[1] += w
            got[2] += c
        else:
            print(f"worker {name:<10} {step:<8} wall {w:7.1f} s  processor {c:7.1f} s")
    total = sum(phase.values())
    print(f"tests {len(tests)}  wall in tests {total:.0f} s  processor in tests {sum(work.values()):.0f} s")
    for step in phase:
        print(f"  {step:<9} wall {phase[step]:7.0f} s ({phase[step] / total:.0%})  processor {work[step]:7.0f} s")
    order = sorted(tests.items(), key=lambda item: -sum(item[1][:3]))
    walls = [sum(row[:3]) for _, row in order]
    for share in (0.001, 0.01, 0.05, 0.10, 0.25, 0.50):
        count = max(1, round(share * len(walls)))
        print(f"  top {share:.1%} ({count} tests): {sum(walls[:count]) / total:.0%} of the time")
    print(f"  median test {walls[len(walls) // 2] * 1000:.0f} ms, longest {walls[0]:.1f} s")
    print(f"  waited (wall over processor, by test) {sum(max(0.0, sum(r[:3]) - r[3]) for r in tests.values()):.0f} s")
    files: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for name, row in tests.items():
        got = files[name.split("::", maxsplit=1)[0]]
        got[0] += 1
        got[1] += sum(row[:3])
        got[2] += row[3]
        got[3] = max(got[3], sum(row[:3]))
    with (out / "files.tsv").open("w") as sheet:
        sheet.write("file\ttests\twall_s\tprocessor_s\tlongest_test_s\n")
        for name, (count, wall, cpu, longest) in sorted(files.items(), key=lambda item: -item[1][1]):
            sheet.write(f"{name}\t{count}\t{wall:.2f}\t{cpu:.2f}\t{longest:.2f}\n")
    with (out / "top-tests.tsv").open("w") as sheet:
        sheet.write("test\tsetup_s\tcall_s\tteardown_s\tprocessor_s\tchild_processes_s\n")
        for name, row in order[:50]:
            sheet.write(name + "".join(f"\t{value:.2f}" for value in row) + "\n")
    with (out / "fixtures.tsv").open("w") as sheet:
        sheet.write("fixture\tset_ups\twall_s\tprocessor_s\n")
        for name, (count, wall, cpu) in sorted(fixtures.items(), key=lambda item: -item[1][1])[:40]:
            sheet.write(f"{name}\t{count}\t{wall:.2f}\t{cpu:.2f}\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
