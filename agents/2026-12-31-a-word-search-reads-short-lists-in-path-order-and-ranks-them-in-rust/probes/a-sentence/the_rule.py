"""The rule of decision 20 whole, against an exact ranking, on the queries of `fewer_words.py`: a sample of 1,024 documents orders the words, twelve stay, the rare ones lead, the best 200 are scored by all twelve.

A word seen in at most two of the sample counts as unseen, and unseen words keep the order of the query: these collections are so small that a sample would tell their rare words apart better than it could at full size.
    the_rule.py FOLDER
"""
import json, math, random, statistics, sys
from collections import Counter
from pathlib import Path
import fewer_words as F
from vfs.models.lexical import tokenize
def run(name, docs, asks):
    ids = list(docs); tf = [Counter(tokenize(docs[i])) for i in ids]; dl = [sum(c.values()) for c in tf]; mean = sum(dl) / len(dl); N = len(ids); held = {}; rng = random.Random(11)
    for n, c in enumerate(tf):
        for t in c: held.setdefault(t, []).append(n)
    idf = lambda share: math.log(1 + (1 - share) / share); part = lambda t, n: (f := tf[n].get(t, 0)) * 2.2 / (f + 1.2 * (.25 + .75 * dl[n] / mean)) if t in tf[n] else 0.0
    def best(among, weight, k): return sorted(among, key=lambda n: (-round(sum(w * part(t, n) for t, w in weight.items()), 9), n))[:k]
    def score(r, got): gain = lambda g, n: (2 ** g - 1) / math.log2(n + 2); top = sum(gain(g, n) for n, g in enumerate(sorted(r.values(), reverse=True)[:10])); return sum(gain(r.get(ids[n], 0), at) for at, n in enumerate(got[:10])) / top
    rows = []
    for q, r in asks:
        words = [t for t in dict.fromkeys(tokenize(q)) if t in held]; exact = {t: idf(len(held[t]) / N) for t in words}; full = best(set().union(*(held[t] for t in words)), exact, 10)
        if len(words) <= 3: rows.append((len(words), score(r, full), score(r, full), 1.0)); continue
        some = [rng.randrange(N) for _ in range(1024)]; seen = {t: c if (c := sum(t in tf[n] for n in some)) > 2 else 0 for t in words}; order = sorted(words, key=lambda t: (seen[t], words.index(t)))[:12]; m, total = min(3, len(order)), sum(max(.5, seen[t]) for t in order[:3])
        while m < len(order) and total + max(.5, seen[order[m]]) <= 1024 / 20: total += max(.5, seen[order[m]]); m += 1
        lead = {t: exact[t] for t in order[:m]}; every = lead | {t: idf(max(.5, seen[t]) / 1024) for t in order[m:]}; got = best(best(set().union(*(held[t] for t in lead)), lead, 200), every, 10); rows.append((len(words), score(r, full), score(r, got), len(set(full) & set(got)) / len(full)))
    for some, pick in (("all", lambda n: True), ("15 words or more", lambda n: n >= 15)):
        at = [x for x in rows if pick(x[0])]
        if at: print(json.dumps({"collection": name, "queries": some, "n": len(at), "exact ndcg@10": round(statistics.mean(x[1] for x in at), 3), "rule ndcg@10": round(statistics.mean(x[2] for x in at), 3), "first ten in common": round(statistics.mean(x[3] for x in at), 3), "better": sum(x[2] > x[1] + 1e-9 for x in at), "worse": sum(x[2] < x[1] - 1e-9 for x in at)}))
if __name__ == "__main__": run("scifact", *F.scifact(Path(sys.argv[1]))); run("vfs_native", *F.native())
