"""A base built as 64 pieces in path order, each a segment of its own, beside a base built as one. The answers must be the same; the cost is what a bound on the rebuild's memory takes."""
import json, sys, time, contest
N = int(sys.argv[1]); one = contest.load("faster")("kernel", "c100m"); cut = contest.load("faster")(f"cut{N}", "c100m")
rows = one.run("select segment, first_range, last_range from c100m.segments order by 2"); assert len(rows) == 1; _, a, b = rows[0]; size = -(-(b - a + 1) // N)
if not cut.run("select to_regclass('info')")[0][0]:
    cut.run("create table segments as select i + 1 as segment, %d + i * %d as first_range, least(%d, %d + (i + 1) * %d - 1) as last_range from generate_series(0, %d) i" % (a, size, b, a, size, (b - a) // size)); cut.run("create table light as select * from c100m.light where false")
    t = time.time(); cut.build(); print(json.dumps({"pieces": N, "build_s": round(time.time() - t, 1), "mb": round(float(cut.run("select sum(pg_total_relation_size(c.oid)) from pg_class c where relnamespace = 'cut%d__c100m'::regnamespace and relkind = 'r'" % N)[0][0]) / 1e6), "one_mb": round(float(one.run("select sum(pg_total_relation_size(c.oid)) from pg_class c where relnamespace = 'kernel__c100m'::regnamespace and relkind = 'r'")[0][0]) / 1e6)}), flush=True)
wires = [contest.Wire(one.port) for _ in range(2)]; far = [contest.load("faster")(n, "c100m", w.port) for n, w in zip(("kernel", f"cut{N}"), wires)]; asked = same = 0
for c in ("whole", "folder", "1000", "10000"):
    lo, hi = contest.callers(one, c)
    for w in ("one common", "three common", "seven"):
        for k in (10, 1000):
            x = (contest.QUERIES[w], k, lo, hi, False); got, ms, mb, trips = [], [], [], []
            for d, f, wire in ((one, far[0], wires[0]), (cut, far[1], wires[1])):
                d.search(*x); r = []
                for _ in range(3): t = time.perf_counter(); g = d.search(*x); r.append(time.perf_counter() - t)
                f.search(*x); wire.bytes = wire.trips = 0; f.search(*x); got.append(g); ms.append(round(sorted(r)[1] * 1e3, 1)); mb.append(round(wire.bytes / 1e6, 2)); trips.append(wire.trips)
            asked += 1; same += got[0] == got[1]; print(json.dumps({"caller": c, "words": w, "k": k, "ms one, cut": ms, "mb one, cut": mb, "trips one, cut": trips, "same": got[0] == got[1]}), flush=True)
print(json.dumps({"asked": asked, "same": same}))
