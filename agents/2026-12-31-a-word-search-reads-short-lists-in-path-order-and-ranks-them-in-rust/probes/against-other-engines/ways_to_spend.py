"""One budget of postings, spent in several ways: what each way does to the ranking. Plain arithmetic over numpy arrays, no engine.

    ways_to_spend.py DIR SHARE,... [SEARCHES] [WAY,...]     SHARE of the store's chunks is how many postings a search may read to find its chunks

  rare-12, rare-all    whole lists of the rarest words while the budget lasts, three at least. The best 1,000 chunks are scored by twelve words, or by every word.
  text-200, text-1000  as best-all, but only that many of the best chunks are scored by every word, and the rest of the 1,000 follow in the order they were found. A tier too large for what is left is passed over, and smaller ones after it are still taken. A posting counts for the middle of its tier.
  best-all, best-24    the heaviest postings of every word first. Each word's list is cut in tiers of like weight, as the index holds them, and the tiers are taken by what a posting in them is worth.
                       The best 1,000 chunks by what was read are scored by every word, or by the 24 rarest.
"""
import json, math, os, random, statistics, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
from reference import Reference
SHARES = (.01, .02, .04, .07, .11, .16, .22, .30, .40, .55, .75, 1.0); at = Path(sys.argv[1]); ref = Reference(at); path = ref.paths; AVG = ref.dl[1:].mean(); KEEP = 1000
asks = [json.loads(x) for x in open(at / "queries.jsonl")]
if len(sys.argv) > 3 and int(sys.argv[3]): asks = random.Random(5).sample(asks, min(int(sys.argv[3]), len(asks)))
WAYS = sys.argv[4].split(",") if len(sys.argv) > 4 else ["rare-12", "rare-all", "best-all", "best-24", "best-12"]
def weights(t): c, tf = ref.held(t); return c, tf * 2.2 / (tf + 1.2 * (.25 + .75 * ref.dl[c] / AVG))
def first(score, k): at = np.flatnonzero(score > 0); at = at[np.argpartition(-score[at], k)[:k]] if len(at) > k else at; return at[np.lexsort((at, -np.round(score[at], 9)))]
def one(a):
    words = [t for t in a["words"][:64] if t in ref.ids]; held = {t: weights(t) for t in words}; idf = {t: ref.idf(ref.n, len(held[t][0])) for t in words}; order = sorted(words, key=lambda t: len(held[t][0])); out = {}
    def total(ts, only=None):
        s = np.zeros(ref.n + 1)
        for t in ts: c, w = held[t]; s[c] += idf[t] * w
        if only is not None: m = np.zeros(ref.n + 1, bool); m[only] = True; s[~m] = 0
        return s
    full = first(total(words), KEEP); out["exact"] = (full, 1.0, sum(len(held[t][0]) for t in words))
    for share in map(float, sys.argv[2].split(",")):
        budget = share * ref.n
        for way in WAYS:
            kind, _, most = way.partition("-"); kept = order[:64 if most == "all" or kind == "text" else int(most)]
            if kind == "rare":
                m, read = min(3, len(kept)), sum(len(held[t][0]) for t in kept[:3])
                while m < len(kept) and read + len(held[kept[m]][0]) <= budget: read += len(held[kept[m]][0]); m += 1
                s = total(kept[:m])
            else:
                tiers, read, s = [], 0, np.zeros(ref.n + 1)
                for t in kept:
                    c, w = held[t]; by = np.argsort(-w, kind="stable"); cuts = sorted({max(1, math.ceil(x * len(c))) for x in SHARES}) if len(c) >= 64 else [len(c)]
                    for lo, hi in zip([0, *cuts], cuts): tiers.append((-idf[t] * (w[by[lo]] if kind == "best" else (w[by[lo]] + w[by[hi - 1]]) / 2), t, by[lo:hi]))
                closed = set()
                for worth, t, some in sorted(tiers, key=lambda x: x[0]):
                    if read and read + len(some) > budget:
                        if kind == "best": break
                        closed.add(t)
                    if t in closed: continue
                    read += len(some); c, w = held[t]; s[c[some]] += idf[t] * w[some] if kind == "best" else -worth
            if kind == "text": f = first(s, KEEP); n = int(most); got = np.concatenate([first(total(kept, f[:n]), n), f[n:]])
            else: got = first(total(kept, first(s, KEEP)), KEEP)
            out[f"{way} {share:g}"] = (got, len(np.intersect1d(got[:100], full[:100])) / max(1, len(full[:100])), read)
    want, rows = a["want"], {}
    for way, (got, same, read) in out.items():
        files = [f for f in dict.fromkeys(path[c - 1] for c in got) if f != a.get("drop")]; gain = lambda g, n: (2 ** g - 1) / math.log2(n + 2); top = sum(gain(g, n) for n, g in enumerate(sorted(want.values(), reverse=True)[:10])); rel = {f for f, g in want.items() if g > 0}
        rows[way] = (sum(gain(want.get(f, 0), n) for n, f in enumerate(files[:10])) / top, len(rel & set(files[:100])) / min(100, len(rel)), same, read)
    return len(a["words"]), rows
if __name__ == "__main__":
    with Pool(os.cpu_count()) as pool: got = pool.map(one, asks, 16)
    rng = random.Random(2)
    for some, pick in (("4 to 14 words", lambda n: 4 <= n < 15), ("15 words or more", lambda n: n >= 15)):
        mine = [r for n, r in got if pick(n)]
        for way in mine[0]:
            v = list(zip(*(r[way] for r in mine))); d = [r[way][0] - r["exact"][0] for r in mine]; b = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(500)); print(json.dumps({"searches": some, "n": len(mine), "way": way, "ndcg@10": round(statistics.mean(v[0]), 4), "against exact": round(statistics.mean(d), 4), "95%": [round(b[12], 4), round(b[487], 4)], "found in 100": round(statistics.mean(v[1]), 4), "first 100 chunks in common": round(statistics.mean(v[2]), 3), "postings read, mean": round(statistics.mean(v[3]))}))
