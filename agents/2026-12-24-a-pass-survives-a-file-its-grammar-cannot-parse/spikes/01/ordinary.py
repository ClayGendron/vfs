"""Read ``probe many`` output and print each counter per KB of body, by grammar: median, p99, max. ``ordinary.py JSONL``."""

from __future__ import annotations

import json
import sys
from collections import defaultdict

COUNTERS = ("calls", "reads", "state")


def rows(path: str) -> list[dict]:
    """Every row with its path, and with each counter scaled by the body's KB."""
    out = []
    for line in open(path, encoding="utf-8"):
        text, name = line.rstrip("\n").split("\t", 1)
        row = json.loads(text) | {"path": name}
        kb = row["bytes"] / 1024
        out.append(
            row | {f"{key}_kb": row[key] / kb for key in COUNTERS} | {"mem_kb": (row["peak_kb"] - row["base_kb"]) / kb}
        )
    return out


def at(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


if __name__ == "__main__":
    by_grammar = defaultdict(list)
    for row in rows(sys.argv[1]):
        by_grammar[row["grammar"]].append(row)
    keys = (*(f"{key}_kb" for key in COUNTERS), "mem_kb", "parse_s")
    print("grammar files largest | " + " | ".join(f"{key} p50 p99 max" for key in keys))
    everything = [row for group in by_grammar.values() for row in group]
    for grammar, group in [*sorted(by_grammar.items()), ("ALL", everything)]:
        cells = [[row[key] for row in group] for key in keys]
        shown = " | ".join(f"{at(v, 0.5):.2f} {at(v, 0.99):.2f} {max(v):.2f}" for v in cells)
        print(f"{grammar} {len(group)} {max(row['bytes'] for row in group)} | {shown}")
    for key in keys:
        print(f"-- highest {key}")
        for row in sorted(everything, key=lambda row: -row[key])[:8]:
            print(
                f"   {row[key]:.2f} {row['grammar']} {row['bytes']} errored={row['errored']} {row['parse_s']}s {row['path']}"
            )
