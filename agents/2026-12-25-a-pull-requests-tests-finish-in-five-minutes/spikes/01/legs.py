"""Which failures only one leg of a matrix saw: the failed tests of each failed job, compared across its run.

``python legs.py <folder of run_history.py>``
"""

import json, re, sys, collections as C

runs = {r["id"]: r for r in json.load(open(sys.argv[1] + "/runs.json"))}
jobs = json.load(open(sys.argv[1] + "/jobs.json"))
by = C.defaultdict(dict)
for j in jobs:
    n = runs[j["run_id"]]["name"]
    if n not in ("Tests", "Dialect tests"):
        continue
    fs = None
    if j["conclusion"] == "failure":
        t = open(f"{sys.argv[1]}/logs/{j['id']}.log", errors="replace").read()
        fs = set(re.findall(r"Z (?:FAILED|ERROR) (\S+)", t))
        if not fs:
            st = [s["name"] for s in j["steps"] if s["conclusion"] == "failure"]
            extra = "cov" if "fail-under" in t and "Required test coverage" in t else ""
            fs = {"STEP:" + ",".join(st) + extra}
    by[(n, j["run_id"], j["run_attempt"])][j["name"]] = (j["conclusion"], fs)
for wf, ref in (("Tests", "test (3.13)"), ("Dialect tests", "conformance (postgres 19)")):
    print("=====", wf)
    pat = C.Counter()
    for (n, rid, a), legs in sorted(by.items(), key=lambda x: x[0][1]):
        if n != wf:
            continue
        legs = {k: v for k, v in legs.items() if (k.startswith("test (") if wf == "Tests" else 1)}
        failed = {k: v[1] for k, v in legs.items() if v[0] == "failure"}
        if not failed:
            continue
        rc = legs.get(ref, (None,))[0]
        pat[(rc, "only-others" if ref not in failed else "ref-failed")] += 1
        base = failed.get(ref, set())
        for k, f in failed.items():
            d = f - base
            if k != ref and d and (rc in ("success", "failure")):
                print(rid, runs[rid]["created_at"][:16], "ref", rc, "|", k, len(f), "extra", len(d), sorted(d)[:3])
    print(pat)
print("===== which sets of legs would have seen each red run")


def persistent(wf, names, ref_sets):
    red = [
        {k for k, v in legs.items() if v[0] == "failure" and k in names} for (n, _, _), legs in by.items() if n == wf
    ]
    red = [r for r in red if r]
    print(wf, "red runs", len(red))
    for keep in ref_sets:
        missed = [r for r in red if not r & set(keep)]
        print(
            "  keep",
            keep,
            "sees",
            len(red) - len(missed),
            "misses",
            len(missed),
            C.Counter(tuple(sorted(m)) for m in missed).most_common(6),
        )


T = [f"test (3.{v})" for v in (11, 12, 13, 14, 15)]
persistent("Tests", T, [[T[2]], [T[2], T[3]], [T[2], T[0]], [T[2], T[0], T[3]]])
P = [f"conformance (postgres {v})" for v in (15, 16, 17, 18, 19)] + ["conformance (postgres 19, psycopg)"]
persistent("Dialect tests", P, [[P[4]], [P[4], P[5]], [P[0], P[4]], [P[0], P[4], P[5]]])
