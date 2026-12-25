"""Push to last job, queue wait, overtaken runs and jobs at once, from the run history.

``python pushes.py <folder of run_history.py>``
"""

import collections
import json
import statistics
import sys
from datetime import datetime


def at(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def spread(values: list[float]) -> str:
    ordered = sorted(values)
    return f"n {len(ordered)} median {statistics.median(ordered):.0f} p90 {ordered[int(0.9 * len(ordered))]:.0f} max {ordered[-1]:.0f}"


folder = sys.argv[1]
with open(folder + "/runs.json") as f:
    runs = {r["id"]: r for r in json.load(f)}
with open(folder + "/jobs.json") as f:
    jobs = [j for j in json.load(f) if j["conclusion"] != "skipped" and j["started_at"] and j["completed_at"]]

pushes = collections.defaultdict(list)
for j in jobs:
    r = runs[j["run_id"]]
    if r["event"] == "pull_request" or (r["event"] == "push" and r["head_branch"] == "dev"):
        pushes[(r["event"], r["head_sha"])].append(j)
print("pushes", collections.Counter(k[0] for k in pushes), "job-minutes", round(sum(at(j["completed_at"]) - at(j["started_at"]) for j in jobs) / 60))
for low, high in (("2026-12-10", "2026-12-20"), ("2026-12-20", "2026-12-25"), ("2026-12-21", "2026-12-25")):
    walls, waits, minutes = [], [], []
    for (event, _), js in pushes.items():
        start = min(runs[j["run_id"]]["created_at"] for j in js)
        if event != "pull_request" or not low <= start < high or not any(j["name"].startswith("test (") for j in js):
            continue
        if any(j["conclusion"] == "cancelled" for j in js):
            continue
        walls.append(max(at(j["completed_at"]) for j in js) - at(start))
        waits.append(max(at(j["started_at"]) - at(j["created_at"]) for j in js))
        minutes.append(sum(at(j["completed_at"]) - at(j["started_at"]) for j in js) / 60)
    print(low, high, "| push to last job s:", spread(walls), "| longest queue wait s:", spread(waits), "| job-minutes:", spread(minutes))

tests = sorted((r for r in runs.values() if r["name"] == "Tests" and r["event"] == "pull_request"), key=lambda r: r["created_at"])
ends = collections.defaultdict(float)
for j in jobs:
    ends[j["run_id"]] = max(ends[j["run_id"]], at(j["completed_at"]))
overtaken, spent = 0, {}
for i, r in enumerate(tests):
    newer = next((at(o["created_at"]) for o in tests[i + 1 :] if o["head_branch"] == r["head_branch"] and o["head_sha"] != r["head_sha"]), None)
    if newer and newer < ends[r["id"]]:
        overtaken += 1
        same = [j for j in jobs if runs[j["run_id"]]["head_sha"] == r["head_sha"] and runs[j["run_id"]]["event"] == "pull_request"]
        for j in same:
            spent[j["id"]] = max(0.0, at(j["completed_at"]) - max(newer, at(j["started_at"])))
print("pull-request Tests runs", len(tests), "overtaken", overtaken, "job-minutes after", round(sum(spent.values()) / 60))

marks = []
for j in jobs:
    marks += [(at(j["created_at"]), 0, 1), (at(j["started_at"]), 1, -1), (at(j["started_at"]), 2, 1), (at(j["completed_at"]), 3, -1)]
queued = running = 0
last, held = 0.0, collections.Counter()
for t, kind, step in sorted(marks):
    if queued >= 5:
        held[running] += t - last
    queued, running, last = queued + (step if kind < 2 else 0), running + (step if kind >= 2 else 0), t
print("seconds at each count of running jobs while five or more wait:", [(n, round(s)) for n, s in held.most_common(5)])
