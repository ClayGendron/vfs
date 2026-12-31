"""How well each run ranks: the chunks of a run become files by each file's best chunk, and the file a search is about is looked for among them.

    quality.py DIR RUN,... [BASE]     a run is a file of DIR/runs, or times/NAME for one of DIR/times. nDCG@10, the share of searches whose file is among the first 10 and 100, and against BASE the difference in nDCG@10 with a 95% interval from 2,000 resamples of the searches
"""
import json, math, random, sys
from pathlib import Path
at, runs = Path(sys.argv[1]), sys.argv[2].split(","); asks = {a["id"]: a for a in map(json.loads, open(at / "queries.jsonl"))}; path = [""] + [l.split("\t", 1)[0] for l in open(at / "words.txt")]
def judged(run):
    out = {}
    for line in open(at / (run if "/" in run else f"runs/{run}")):
        i, _, *got = line.rstrip("\n").split("\t"); a = asks[i]; files = list(dict.fromkeys(path[int(x.split(":")[0])] for x in (got[0].split(" ") if got and got[0] else []))); files = [f for f in files if f != a.get("drop")]
        want = a["want"]; gain = lambda g, n: (2 ** g - 1) / math.log2(n + 2); top = sum(gain(g, n) for n, g in enumerate(sorted(want.values(), reverse=True)[:10])); rel = {f for f, g in want.items() if g > 0}
        out[i] = (sum(gain(want.get(f, 0), n) for n, f in enumerate(files[:10])) / top, len(rel & set(files[:10])) / min(10, len(rel)), len(rel & set(files[:100])) / min(100, len(rel)), next((1 / (n + 1) for n, f in enumerate(files[:10]) if f in rel), 0.0), files[:10])
    return out
got = {r: judged(r) for r in runs}; base = sys.argv[3] if len(sys.argv) > 3 else runs[0]; got.setdefault(base, judged(base)); rng = random.Random(1)
for some, pick in [(s, lambda a, s=s: a["set"] == s) for s in dict.fromkeys(a["set"] for a in asks.values())] + [("fewer than 15 words", lambda a: len(a["words"]) < 15), ("15 words or more", lambda a: len(a["words"]) >= 15), ("all", lambda a: True)]:
    for r in runs:
        ids = [i for i in got[r] if i in got[base] and pick(asks[i])]
        if not ids: continue
        mean = lambda j: round(sum(got[r][i][j] for i in ids) / len(ids), 4); d = [got[r][i][0] - got[base][i][0] for i in ids]; line = {"searches": some, "n": len(ids), "run": r, "ndcg@10": mean(0), "found in 10": mean(1), "found in 100": mean(2), "mrr@10": mean(3)}
        if r != base: boots = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(2000)); line |= {"against " + base: round(sum(d) / len(d), 4), "95%": [round(boots[49], 4), round(boots[1949], 4)], "better": sum(x > 1e-9 for x in d), "worse": sum(x < -1e-9 for x in d), "same first ten": round(sum(got[r][i][4] == got[base][i][4] for i in ids) / len(ids), 3)}
        print(json.dumps(line))
