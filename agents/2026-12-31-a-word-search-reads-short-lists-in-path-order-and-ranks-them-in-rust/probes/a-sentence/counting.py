"""What it costs to count common words over what a caller may read: a search for the one best chunk (k = 1), which must count every word asked. An upper bound, since it ranks as well. Run beside the research's `contest.py`."""
import json, random, statistics, sys, time, contest
K = contest.load("kernel"); d = K("kernel", "sentence"); folders = d.run("select count(*) / 10 from files where base")[0][0]; COMMON = "the to is and when has does how failed".split()
for c in sys.argv[1:]:
    if c.startswith("all but"):
        lo, hi, at = [], [], "/"
        for f in sorted(random.Random(3).sample(range(folders), 1000)): lo.append(at); hi.append(f"/d{f:07d}/"); at = f"/d{f:07d}0"
        lo.append(at); hi.append("0")
    else: lo, hi = contest.callers(d, c)
    for q in (["billing"], ["the"], ["when"], COMMON[:3], COMMON[:6], COMMON):
        ms = []; d.search(q, 1, lo, hi, False)
        for _ in range(3): t = time.perf_counter(); d.search(q, 1, lo, hi, False); ms.append((time.perf_counter() - t) * 1e3)
        print(json.dumps({"caller": c, "words": len(q), "first": q[0], "ms": round(statistics.median(ms), 1)}), flush=True)
