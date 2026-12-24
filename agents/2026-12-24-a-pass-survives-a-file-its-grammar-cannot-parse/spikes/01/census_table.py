"""The two censuses as one table, a row a grammar. ``census_table.py BARE.jsonl LIMITED.jsonl``."""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict

from hostile import KINDS

ORDER = ("2k", "32k", "256k")
BAD = ("abort", "memory", "deadline", "inferred")


def load(path: str) -> dict[tuple[str, str, str], dict]:
    rows = (json.loads(line) for line in open(path, encoding="utf-8"))
    return {(row["grammar"], row["kind"], row["size"]): row for row in rows}


def slowest(rows: list[dict]) -> str:
    ran = [row for row in rows if "total_s" in row]
    worst = max(ran, key=lambda row: row["total_s"])
    return f"{worst['total_s']:.2f} s ({worst['kind']} {worst['size']})"


if __name__ == "__main__":
    bare, limited = load(sys.argv[1]), load(sys.argv[2])
    print("bare", Counter(row["outcome"] for row in bare.values()))
    print(
        "limited",
        Counter(row["outcome"] for row in limited.values()),
        Counter(row.get("stopped_by") for row in limited.values()),
    )
    groups = defaultdict(list)
    for key, row in bare.items():
        groups[key[0]].append(row)
    after = defaultdict(list)
    for key, row in limited.items():
        after[key[0]].append(row)
    print(
        "| Grammar | Bare: abort | Bare: over 2 GB | Bare: over 10 s | Slowest finished | With limits: stopped | Slowest with limits | Peak MB with limits |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for grammar, rows in sorted(groups.items()):
        cells = []
        for outcome in ("abort", "memory", "deadline"):
            smallest: dict[str, str] = {}
            for size in ORDER:
                for kind in KINDS:
                    if bare[grammar, kind, size]["outcome"] == outcome:
                        smallest.setdefault(kind, size)
            cells.append(", ".join(f"{kind} {size}" for kind, size in smallest.items()) or "-")
        mine = after[grammar]
        stops = Counter(row["stopped_by"] for row in mine if row["outcome"] == "stopped")
        stops.update("length" for row in mine if row["outcome"] == "overflow")
        failed = [f"{row['kind']} {row['size']} {row['outcome']}" for row in mine if row["outcome"] in BAD]
        said = ", ".join([f"{n} by {name}" for name, n in stops.items()] + failed) or "none"
        peak = max(row["peak_kb"] for row in mine if "peak_kb" in row) / 1024
        print(f"| {grammar} | {' | '.join(cells)} | {slowest(rows)} | {said} | {slowest(mine)} | {peak:.0f} |")
