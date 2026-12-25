"""Read the run history since a date, each run's jobs and each failed test job's log, through ``gh api``.

``python run_history.py 2026-12-10 <folder>`` writes ``runs.json``, ``jobs.json`` and ``logs/<job id>.log``.
"""

import json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = "repos/ClayGendron/vfs/actions"


def api(path):
    for _ in range(3):
        r = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            return json.loads(r.stdout)
    raise SystemExit(path + r.stderr)


def main(since, out):
    out = Path(out)
    out.mkdir(exist_ok=True)
    runs = []
    page = 1
    while True:
        got = api(f"{REPO}/runs?per_page=100&page={page}&created=%3E%3D{since}")["workflow_runs"]
        runs += got
        page += 1
        if len(got) < 100 or page > 10:
            break
    print(len(runs), "runs")
    keep = (
        "id",
        "name",
        "event",
        "head_branch",
        "head_sha",
        "status",
        "conclusion",
        "created_at",
        "run_started_at",
        "updated_at",
        "run_attempt",
    )
    (out / "runs.json").write_text(
        json.dumps([{**{k: r[k] for k in keep}, "prs": [p["number"] for p in r["pull_requests"]]} for r in runs])
    )

    def jobs(r):
        got = api(f"{REPO}/runs/{r['id']}/jobs?per_page=100&filter=all")["jobs"]
        return [
            {
                k: j[k]
                for k in (
                    "id",
                    "run_id",
                    "run_attempt",
                    "name",
                    "status",
                    "conclusion",
                    "created_at",
                    "started_at",
                    "completed_at",
                    "labels",
                    "runner_name",
                    "steps",
                )
            }
            for j in got
        ]

    with ThreadPoolExecutor(6) as pool:
        alljobs = [j for js in pool.map(jobs, runs) for j in js]
    (out / "logs").mkdir(exist_ok=True)
    names = {r["id"]: r["name"] for r in runs}

    def log(j):
        r = subprocess.run(["gh", "api", f"{REPO}/jobs/{j['id']}/logs"], capture_output=True, timeout=90)
        if r.returncode == 0:
            (out / "logs" / f"{j['id']}.log").write_bytes(r.stdout)

    red = [j for j in alljobs if j["conclusion"] == "failure" and names[j["run_id"]] in ("Tests", "Dialect tests")]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(log, red))
    (out / "jobs.json").write_text(json.dumps(alljobs))
    print(len(alljobs), "jobs")


main(*sys.argv[1:])
