"""Whether the one statement answers as the referee and the shipped kernel do: whole callers, folders, files, dead numbers, partial passes.

    is_it_right.py VERSION SCHEMA DIR [CASES] [SEED]
"""
import json, random, sys, time
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design";
sys.path[:0] = [str(HERE), str(DESIGN), str(HERE.parent)]
import common
from common import ASK, SCRATCH, asked, connect
from load import load
from referee import Referee, granted, same_as_the_kernel
version, schema, source, cases, seed = int(sys.argv[1]), sys.argv[2], SCRATCH / sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 60, int(sys.argv[5]) if len(sys.argv) > 5 else 1
common.PORTS.setdefault(version, 15400 + version); connect(version).execute("create extension if not exists vector")
if connect(version).execute("select to_regclass(%s)", (schema + ".heavy",)).fetchone()[0] is None: load(version, source, schema)
conn = connect(version, schema); conn.execute((DESIGN / "rank_words.sql").read_text())
ref, rng = Referee(source / "shape.db"), random.Random(seed)
dfs = ref.db.execute("select term, sum(df) from words group by term").fetchall()
bands = {name: [t for t, d in dfs if lo <= d < hi] for name, lo, hi in (("rare", 1, 9), ("few", 9, 200), ("some", 200, 3000), ("common", 3000, 10**9))}
tally = {"cases": 0, "statistics": 0, "rows_and_scores": 0, "ids_as_the_kernel": 0, "scores_as_the_kernel": 0}; bad = []; wall = time.time()
callers = {"whole": None, "one folder": granted(ref, rng, 1, True), "40 folders": granted(ref, rng, 40, True), "300 files": granted(ref, rng, 300, False), "4,000 files": granted(ref, rng, 4000, False)}
seen = {name: ref.visible(r) for name, r in callers.items()}
for case in range(cases):
    name = list(callers)[case % len(callers)]; ranges = callers[name]
    terms = list(dict.fromkeys(rng.choice(bands[rng.choice(list(bands))]) for _ in range(rng.randint(1, 6))))
    k = rng.choice((1, 10, 100, 1000))
    want, top, kernel = ref.answer(terms, k, seen[name])
    rows = conn.execute(ASK, asked(terms, k, ranges and [a for a, _ in ranges], ranges and [b for _, b in ranges])).fetchall()
    stats, got = rows[0][2], [(c, s) for c, s, _ in rows[1:]]
    ids, scores = same_as_the_kernel(got, kernel)
    good = {"statistics": all(stats[x] == want[x] for x in want), "rows_and_scores": got == top, "ids_as_the_kernel": ids, "scores_as_the_kernel": scores}
    tally["cases"] += 1
    for x, y in good.items(): tally[x] += y
    if not all(good.values()): bad.append({"caller": name, "terms": terms, "k": k, **good, "want": want, "got": {x: stats[x] for x in want}, "first_difference": next((i for i, (a, b) in enumerate(zip(got, top)) if a != b), None), "rows": [len(got), len(top)]})
print(json.dumps({"pg": version, "schema": schema, "seed": seed, **tally, "seconds": round(time.time() - wall, 1)}))
for b in bad[:4]: print(json.dumps(b)[:900])
