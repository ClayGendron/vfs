"""Every grammar against every hostile body, one child a cell, one at a time. ``census.py PROBE OUT MINUTES [options]``.

The 32 KB cells run first, then 2 KB, then 256 KB for the cells that survived 32 KB: a cell that already failed at
32 KB is written as ``inferred`` at 256 KB and is not run. The census stops starting cells at its own deadline.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time

from child import parse
from hostile import KINDS, SIZES, body

FAILED = {"abort", "memory", "deadline"}

if __name__ == "__main__":
    probe, out, minutes, *options = sys.argv[1:]
    names = subprocess.run([probe, "names"], capture_output=True, text=True, timeout=10, check=True).stdout.split()
    stop = time.monotonic() + float(minutes) * 60
    failed_at_32k: set[tuple[str, str]] = set()
    cut = 0
    with open(out, "w", encoding="utf-8") as sink:
        for size in ("32k", "2k", "256k"):
            for kind in KINDS:
                hostile = body(kind, SIZES[size])
                for grammar in names:
                    if time.monotonic() > stop:
                        cut += 1
                        continue
                    if size == "256k" and (grammar, kind) in failed_at_32k:
                        row = {"grammar": grammar, "bytes": len(hostile), "outcome": "inferred"}
                    else:
                        row = parse(probe, grammar, hostile, *options)
                    if size == "32k" and row["outcome"] in FAILED:
                        failed_at_32k.add((grammar, kind))
                    sink.write(json.dumps(row | {"kind": kind, "size": size}) + "\n")
                    sink.flush()
    print(f"cells cut by the deadline: {cut}")
