"""Compare parity outputs: compare.py base.json new.json"""

import json
import sys

base = json.load(open(sys.argv[1]))["cold"]
new = json.load(open(sys.argv[2]))
print("states", new.get("states"))
for phase in ("cold", "warm"):
    diffs = 0
    for key, want in base.items():
        got = new[phase].get(key)
        if got != want:
            diffs += 1
            if diffs <= 6:
                ws = {tuple(x) for x in want[1]}
                gs = {tuple(x) for x in got[1]}
                print(f"[{phase}] {key}: ok {want[0]}->{got[0]} err {want[2]}->{got[2]}")
                print("   missing:", sorted(ws - gs)[:5], " extra:", sorted(gs - ws)[:5],
                      " order-only" if ws == gs else "")
    print(phase, "queries", len(base), "diffs", diffs)
