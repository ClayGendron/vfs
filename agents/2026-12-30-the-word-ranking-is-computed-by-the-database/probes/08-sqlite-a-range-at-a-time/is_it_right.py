"""Whether the SQLite kernel answers as the referee and the shipped kernel do, over the cases the Postgres function is checked with.

    is_it_right.py DIR [CASES] [SEED] [FEW]
"""
import json, random, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "07-the-whole-design")); sys.path.insert(0, str(HERE.parent))
from common import SCRATCH
from referee import Referee, granted, same_as_the_kernel
source, cases, seed = SCRATCH / sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
ref, rng = Referee(source / "shape.db"), random.Random(seed)
dfs = ref.db.execute("select term, sum(df) from words group by term").fetchall()
bands = {name: [t for t, d in dfs if lo <= d < hi] for name, lo, hi in (("rare", 1, 9), ("few", 9, 200), ("some", 200, 3000), ("common", 3000, 10**9))}
callers = {"whole": None, "one folder": granted(ref, rng, 1, True), "40 folders": granted(ref, rng, 40, True), "300 files": granted(ref, rng, 300, False), "4,000 files": granted(ref, rng, 4000, False)}
seen = {name: ref.visible(r) for name, r in callers.items()}
asked = []
for case in range(cases):
    name = list(callers)[case % len(callers)]
    terms = list(dict.fromkeys(rng.choice(bands[rng.choice(list(bands))]) for _ in range(rng.randint(1, 6))))
    asked.append((name, terms, rng.choice((1, 10, 100, 1000))))
lines = "\n".join(json.dumps({"terms": t, "k": k, "lo": callers[c] and [a for a, _ in callers[c]], "hi": callers[c] and [b for _, b in callers[c]], "everything": callers[c] is None}) for c, t, k in asked)
t = time.time()
out = subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(source / "shape.db")], input=lines, capture_output=True, text=True, timeout=100)
assert out.returncode == 0, out.stderr[-800:]
answers = [json.loads(x) for x in out.stdout.splitlines()]; spent = time.time() - t
tally = {"cases": 0, "statistics": 0, "rows_and_scores": 0, "ids_as_the_kernel": 0, "scores_as_the_kernel": 0}; bad = []
for (name, terms, k), a in zip(asked, answers, strict=True):
    want, top, kernel = ref.answer(terms, k, seen[name]); got = [tuple(x) for x in a["rows"]]
    ids, scores = same_as_the_kernel(got, kernel)
    good = {"statistics": a["statistics"] == want, "rows_and_scores": got == top, "ids_as_the_kernel": ids, "scores_as_the_kernel": scores}
    tally["cases"] += 1
    for x, y in good.items(): tally[x] += y
    if not all(good.values()): bad.append({"caller": name, "terms": terms, "k": k, **good, "want": want, "got": a["statistics"], "rows": [len(got), len(top)], "counts": a["counts"]})
print(json.dumps({"engine": "sqlite", "source": sys.argv[1], "seed": seed, **tally, "seconds_in_the_kernel": round(spent, 1), "process_mb_peak": answers[-1]["counts"]["process_mb_peak"]}))
for b in bad[:3]: print(json.dumps(b)[:900])
