"""What each design takes on real files, where most words are rare and the store is small: 92,278 live chunks, with 4 partial passes.

    real_files.py DESIGN,... [ASKS] [SEED]

The same asks go to every design, one after another within an ask, on one warm connection each. The first round is not timed.
"""
import json, random, statistics, sys, time
import contest
from referee import Referee, granted
names, asks, seed = sys.argv[1].split(","), int(sys.argv[2]) if len(sys.argv) > 2 else 60, int(sys.argv[3]) if len(sys.argv) > 3 else 5
ref, rng = Referee(contest.SCRATCH / "w/passes/shape.db"), random.Random(seed); designs = {n: contest.load(n)(n, "passes") for n in names}
who = {"everything": None, "one folder": granted(ref, rng, 1, True), "40 folders": granted(ref, rng, 40, True), "300 files": granted(ref, rng, 300, False)}
terms_by_df = ref.db.execute("select term, sum(df) from words group by term").fetchall(); bands = [[t for t, n in terms_by_df if lo <= n < hi] for lo, hi in ((3, 200), (200, 5000), (5000, 10**9))]
R: dict[tuple, list[float]] = {}
for ask in range(asks):
    caller = list(who)[ask % len(who)]; r = who[caller]; terms = [rng.choice(bands[b]) for b in rng.choice(((0,), (2,), (0, 1), (1, 2), (0, 1, 2), (0, 1, 1, 2, 2), (0, 0, 1, 1, 2, 2, 2)))]; terms = list(dict.fromkeys(terms)); k = (10, 1000)[ask // len(who) % 2]
    for corpus in (False, True):
        for name in rng.sample(names, len(names)):
            a = (terms, k, r and [x for x, _ in r], r and [y for _, y in r], corpus); designs[name].search(*a); ms = []
            for _ in range(3): t = time.perf_counter(); designs[name].search(*a); ms.append((time.perf_counter() - t) * 1000)
            for key in ((name, caller, corpus), (name, "all", corpus)): R.setdefault(key, []).append(statistics.median(ms))
for (name, caller, corpus), v in sorted(R.items()): print(json.dumps({"design": name, "caller": caller, "count": "corpus" if corpus else "visible", "asks": len(v), "ms": round(statistics.median(v), 1), "ms_95th": round(sorted(v)[int(len(v) * 0.95)], 1)}))
