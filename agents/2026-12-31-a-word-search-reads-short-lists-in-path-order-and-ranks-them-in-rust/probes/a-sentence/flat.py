"""Rare words lead, twelve words at most: its time against every word at once, on the corpus of `sentence.py`, k = 1,000. Run beside the research's `contest.py`.

Two searches of the prototype stand in for the two steps, which it does not have. `find` ranks the leading words for the caller. `score` ranks the other words for a caller of 1,000 single files picked at random, which looks 1,000 places up by path as well, so it costs more than the step would.
    flat.py CALLER [skip]     `skip` leaves the search by every word out
"""
import json, random, statistics, sys, time, contest
K = contest.load("kernel"); d = K("kernel", "sentence"); wire = contest.Wire(d.port); far = K("kernel", "sentence", wire.port); df = dict((t, int(n)) for t, n in d.run("select term, df from corpus_words")); c = sys.argv[1]; skip = len(sys.argv) > 2
ORDER = "billing retry invoice payment the card customer when to failed service and account has owner is notify does expired how refund chargeback".split()
def lead(words):
    t = sorted(words, key=df.get)[:12]; m = min(3, len(t)); s = sum(df[x] for x in t[:3])
    while m < len(t) and s + df[t[m]] <= 5e6: s += df[t[m]]; m += 1
    return t[:m], t[m:]
folders = d.run("select count(*) / 10 from files where base")[0][0]
if c.startswith("all but"):
    lo, hi, at = [], [], "/"
    for f in sorted(random.Random(3).sample(range(folders), 1000)): lo.append(at); hi.append(f"/d{f:07d}/"); at = f"/d{f:07d}0"
    lo.append(at); hi.append("0")
else: lo, hi = contest.callers(d, c)
fl, fh = contest.callers(d, "files:1000")
def timed(q, l, h):
    if not q: return 0, 0
    far.search(q, 1000, l, h, False); wire.bytes = 0; far.search(q, 1000, l, h, False); mb = wire.bytes / 1e6; ms = []
    for _ in range(3): t = time.perf_counter(); d.search(q, 1000, l, h, False); ms.append((time.perf_counter() - t) * 1e3)
    return statistics.median(ms), mb
asks = [(f"a sentence of {n}", ORDER[:n]) for n in (1, 3, 6, 10, 14, 18, 22)] + [("what is common", ["when", "has", "does"]), ("what is very common", ["the", "to", "is"])]
for name, q in asks:
    a, b = lead(q); f, fm = timed(a, lo, hi); s, sm = timed(b, fl, fh); every = (0, 0) if skip else timed(q, lo, hi)
    print(json.dumps({"caller": c, "search": name, "every word ms": round(every[0]), "every word mb": round(every[1], 1), "leading": len(a), "scored too": len(b), "find ms": round(f), "score ms": round(s), "both ms": round(f + s), "both mb": round(fm + sm, 1)}), flush=True)
