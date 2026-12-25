"""Print the joined ledger of every worker in a folder ``cost_ledger.py`` filled: ``python ledger.py <folder>``."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

total: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
own = children = 0.0
for path in sorted(Path(sys.argv[1]).glob("*.json")):
    held = json.loads(path.read_text())
    own += held["whole"]["own"]
    children += held["whole"]["children"]
    for name, spent in held["ledger"].items():
        for place, value in enumerate(spent):
            total[name][place] += value
print(f"processor, own {own:.0f} s, child processes {children:.0f} s")
print("bucket\ttimes\twall_s\tthread_processor_s\tms_each")
for name, (times, wall, processor) in sorted(total.items(), key=lambda pair: -pair[1][1]):
    print(f"{name}\t{times:.0f}\t{wall:.2f}\t{processor:.2f}\t{wall / times * 1000:.2f}")
