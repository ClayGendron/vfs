"""Which ordinary files the final limits stop, and the most any file spent of each. ``margins.py ORDINARY.jsonl``."""

from __future__ import annotations

import json
import sys

from final import COUNTS, OWN_READS, share

if __name__ == "__main__":
    most: dict[str, tuple] = {}
    files = 0
    for line in open(sys.argv[1], encoding="utf-8"):
        text, path = line.rstrip("\n").split("\t", 1)
        row = json.loads(text)
        files += 1
        for name in COUNTS:
            spent = share(row, name)
            if spent > 1:
                print("stops", name, row["grammar"], row["bytes"], path)
                continue
            own = row["grammar"] in OWN_READS
            wide = own and row["grammar"] not in ("markdown", "rst")
            key = f"reads, {'wide' if wide else row['grammar']}" if name == "reads" and own else name
            most[key] = max(most.get(key, (0.0,)), (spent, row["grammar"], row["bytes"], row[COUNTS[name]]))
    print("files", files)
    for key, (spent, grammar, size, count) in sorted(most.items()):
        print(f"{key}: {count} spent by {grammar} of {size} bytes, margin {1 / spent:.1f}")
