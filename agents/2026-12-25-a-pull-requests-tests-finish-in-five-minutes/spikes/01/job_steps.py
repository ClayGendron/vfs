"""Each job's queue wait, length and steps of three seconds and more, over the green jobs since 2026-12-21.

``python job_steps.py <folder of run_history.py>``
"""

import sys
import json, statistics as S, collections as C
from datetime import datetime as D

p = lambda s: D.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else None
runs = {r["id"]: r for r in json.load(open(sys.argv[1] + "/runs.json"))}
jobs = json.load(open(sys.argv[1] + "/jobs.json"))
g = C.defaultdict(list)
st = C.defaultdict(lambda: C.defaultdict(list))
for j in jobs:
    r = runs[j["run_id"]]
    if j["conclusion"] != "success" or j["created_at"] < "2026-12-21":
        continue
    k = (r["name"], j["name"])
    g[k].append((p(j["started_at"]) - p(j["created_at"]), p(j["completed_at"]) - p(j["started_at"])))
    for s in j["steps"]:
        if s["conclusion"] == "success" and s["started_at"]:
            st[k][s["name"]].append(p(s["completed_at"]) - p(s["started_at"]))


def q(v):
    v = sorted(v)
    n = len(v)
    return f"n={n:3} min={v[0]:.0f} med={S.median(v):.0f} p90={v[int(0.9 * (n - 1))]:.0f} max={v[-1]:.0f}"


for k in sorted(g):
    print(k, "QUEUE", q([a for a, b in g[k]]), "| RUN", q([b for a, b in g[k]]))
    for s, v in st[k].items():
        if S.median(v) >= 3:
            print("     ", s[:60], q(v))
