"""A caller who reads everything but some scattered folders or files: private homes, and files changed since the last pass."""
import json, random, sys, time
import contest
d = contest.load("kernel")("kernel", "c100m"); pid = contest.host_pid(d.server, d.run("select pg_backend_pid()")[0][0])
wire = contest.Wire(d.port); far = contest.load("kernel")("kernel", "c100m", wire.port)
folders = d.run("select count(*) / 10 from files where base")[0][0]
def without(cut):  # cut: sorted disjoint (lo, hi)
    lo, hi, at = [], [], "/"
    for a, b in cut:
        if at < a: lo.append(at); hi.append(a)
        at = b
    lo.append(at); hi.append("0"); return lo, hi
def homes(n): return [(f"/d{f:07d}/", f"/d{f:07d}0") for f in sorted(random.Random(3).sample(range(folders), n))]
def files(n): return [(f"/d{f // 10:07d}/f{f % 10}", f"/d{f // 10:07d}/f{f % 10}\x01") for f in sorted(random.Random(4).sample(range(folders * 10), n))]
cases = {"everything, asked as everything": (None, None), "everything, asked as one range": (["/"], ["0"]), "all but 1,000 folders": without(homes(1000)), "all but 10,000 folders": without(homes(10000)), "all but 2,500 files": without(files(2500)), "all but 42,000 files": without(files(42000))}
for name, (lo, hi) in cases.items():
    for w in ("one common", "a rare and two common", "three common", "seven"):
        for k in (100, 1000):
            a = (contest.QUERIES[w], k, lo, hi, False); far.search(*a); wire.bytes = wire.trips = 0; far.search(*a); mb, trips = wire.bytes / 1e6, wire.trips
            with contest.Peak(pid) as p: d.search(*a)
            t = time.perf_counter(); got = d.search(*a); ms = (time.perf_counter() - t) * 1000
            print(json.dumps({"caller": name, "words": w, "k": k, "ms": round(ms, 1), "mb": round(mb, 2), "trips": trips, "host_mb": round(p.host_mb), "server_mb": round(p.server_mb), "rows": len(got)}), flush=True)
