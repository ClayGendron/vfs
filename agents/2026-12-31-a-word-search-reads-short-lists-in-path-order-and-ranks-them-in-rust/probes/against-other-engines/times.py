"""How long each engine takes, by how many words a search has.

    times.py DIR K RUN,...     from the files engines.py and LuceneBench left in DIR/times: middle and 95th of 100, in ms
"""
import json, sys
from pathlib import Path
at, k, runs = Path(sys.argv[1]), sys.argv[2], sys.argv[3].split(","); words = {a["id"]: len(a["words"]) for a in map(json.loads, open(at / "queries.jsonl"))}
for run in runs:
    ms = {i: float(t) for i, t, *_ in (l.split("\t", 2) for l in open(at / "times" / f"{run}.{k}"))}; line = {"engine": run, "k": int(k), "searches": len(ms)}
    for name, a, b in (("1 to 3", 1, 3), ("4 to 7", 4, 7), ("8 to 14", 8, 14), ("15 to 24", 15, 24), ("25 or more", 25, 10**9), ("all", 0, 10**9)):
        some = sorted(t for i, t in ms.items() if a <= words[i] <= b)
        if some: line[name] = [len(some), round(some[len(some) // 2], 2), round(some[int(len(some) * .95)], 2)]
    print(json.dumps(line))
