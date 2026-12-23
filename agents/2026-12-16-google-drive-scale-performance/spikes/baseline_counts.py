"""Print the counts of the base and of the stored-rows head side by side, for the workloads a pattern names.

usage: baseline_counts.py <postgres|sqlite> <workload pattern> <count> [count ...]
"""

from __future__ import annotations

import fnmatch
import json
import sys
from pathlib import Path

R = str(Path(__file__).resolve().parent.parent / "results") + "/"
engine, pattern, *fields = sys.argv[1:]
heads = ["7e3d8c75", "6ba232be"]
data = {}
for h in heads:
    doc = json.load(open(f"{R}{h}_{engine}_small.json"))
    data[h] = {w["name"]: w for w in doc["workloads"]}
names = [n for n in data[heads[0]] if fnmatch.fnmatch(n, pattern)]
for n in names:
    cells = []
    for f in fields:
        vals = []
        for h in heads:
            w = data[h].get(n)
            vals.append(str(w["counts"].get(f, "-")) if w else "x")
        cells.append(f"{f}=" + "/".join(vals))
    print(f"{n:48s} " + "  ".join(cells))
