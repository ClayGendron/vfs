"""What the limit on words buys: 8 to 20 words, each in 2 to 12 chunks of a hundred, at 100,000,000 chunks. Time, bytes sent, and what the search adds to a fresh process."""
import json, os, subprocess, sys, time
if len(sys.argv) > 1:
    import contest, resource
    n, c, k = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]); K = contest.load("faster"); d = K("kernel", "w20"); wire = contest.Wire(d.port); far = K("kernel", "w20", wire.port)
    folders = d.run("select count(*) / 10 from files where base")[0][0]
    if c == "all but 1,000 folders":
        import random; lo, hi, at = [], [], "/"
        for f in sorted(random.Random(3).sample(range(folders), 1000)): lo.append(at); hi.append(f"/d{f:07d}/"); at = f"/d{f:07d}0"
        lo.append(at); hi.append("0")
    else: lo, hi = contest.callers(d, c)
    a = ([f"w{i * 20 // n:02d}" for i in range(n)], k, lo, hi, False); d.search(["w00"], 10, lo, hi, False)
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss; d.search(*a); after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    ms = []
    for _ in range(3): t = time.perf_counter(); d.search(*a); ms.append((time.perf_counter() - t) * 1e3)
    far.search(["w00"], 10, lo, hi, False); wire.bytes = wire.trips = 0; far.search(*a)
    print(json.dumps({"words": n, "caller": c, "k": k, "ms": round(sorted(ms)[1]), "mb": round(wire.bytes / 1e6, 1), "trips": wire.trips, "rise_mb": round((after - before) / 1024)}))
else:
    for n in (8, 12, 14, 16, 18, 20):
        for c in ("whole", "10000", "all but 1,000 folders"):
            for k in (1000,): print(subprocess.run([sys.executable, __file__, str(n), c, str(k)], capture_output=True, text=True, timeout=40).stdout.strip() or "failed", flush=True)
