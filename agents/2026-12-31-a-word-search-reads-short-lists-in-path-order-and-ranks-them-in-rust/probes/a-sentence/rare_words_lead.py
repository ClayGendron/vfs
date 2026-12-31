"""What is lost when the rarest words find the candidates and every word then scores them, on the queries of `fewer_words.py`.

A leading word is one of the three rarest, or one more while the leading words together stand in at most `share` of the documents. The best `candidates` by the leading words are scored by every word.
With `sample`, the words that do not lead are not counted: their share is read from that many documents picked at random.
    rare_words_lead.py FOLDER
"""
import json, math, random, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path
import fewer_words as F
from vfs.models.lexical import tokenize
def run(name, docs, asks):
    ids = list(docs); tf = [Counter(tokenize(docs[i])) for i in ids]; dl = [sum(c.values()) for c in tf]; mean = sum(dl) / len(dl); held = defaultdict(list); N = len(ids)
    for n, c in enumerate(tf):
        for t in c: held[t].append(n)
    idf = {t: math.log(1 + (N - len(p) + .5) / (len(p) + .5)) for t, p in held.items()}; w = lambda t, n: idf[t] * (f := tf[n].get(t, 0)) * 2.2 / (f + 1.2 * (.25 + .75 * dl[n] / mean)) if t in tf[n] else 0.0
    def best(among, terms, k, said={}): return sorted(among, key=lambda n: (-round(sum(w(t, n) * said.get(t, 1) for t in terms), 9), n))[:k]
    rng = random.Random(4)
    qs = [(sorted((t for t in dict.fromkeys(tokenize(q)) if t in held), key=lambda t: len(held[t])), r) for q, r in asks]; full = [best(set().union(*(held[t] for t in t_)), t_, 100) for t_, _ in qs]
    def score(i, got):
        r = qs[i][1]; gain = lambda g, n: (2 ** g - 1) / math.log2(n + 2); top = sum(gain(g, n) for n, g in enumerate(sorted(r.values(), reverse=True)[:10])); return sum(gain(r.get(ids[n], 0), at) for at, n in enumerate(got[:10])) / top
    for some, pick in (("all", lambda t: True), ("15 words or more", lambda t: len(t) >= 15)):
        at = [i for i, (t, _) in enumerate(qs) if pick(t)]
        if not at: continue
        print(json.dumps({"collection": name, "queries": some, "n": len(at), "way": "every word, exact", "ndcg@10": round(statistics.mean(score(i, full[i]) for i in at), 3)}))
        for share, cands, most, sample in [(s, c, 99, 0) for s in (.02, .05, .1, .2) for c in (50, 200)] + [(.05, 200, m, 0) for m in (8, 10, 12, 16)] + [(.05, 200, 12, 1024), (.05, 200, 12, 256)]:
            if at:
                nd, ten, hundred, led = [], [], [], []
                for i in at:
                    t = qs[i][0][:most]; m, total = min(3, len(t)), sum(len(held[x]) for x in t[:3])
                    while m < len(t) and total + len(held[t[m]]) <= share * N: total += len(held[t[m]]); m += 1
                    found = best(set().union(*(held[x] for x in t[:m])), t[:m], cands); some_ = [rng.randrange(N) for _ in range(sample)]; said = {x: math.log(1 + (1 - s) / s) / idf[x] for x in t[m:] for s in [max(.5, sum(x in tf[n] for n in some_)) / sample]} if sample else {}; got = best(found, t, 100, said); nd.append(score(i, got)); led.append(m); a = full[i][:10]; ten.append(len(set(a) & set(got[:10])) / max(1, len(a))); h = full[i][:50]; hundred.append(len(set(h) & set(got[:50])) / max(1, len(h)))
                print(json.dumps({"collection": name, "queries": some, "way": f"rare words lead, to {share:.0%} of documents, {cands} candidates" + (f", {most} words at most" if most < 99 else "") + (f", the others counted in {sample}" if sample else ""), "leading words, median": statistics.median(led), "ndcg@10": round(statistics.mean(nd), 3), "first ten in common": round(statistics.mean(ten), 3), "first fifty in common": round(statistics.mean(hundred), 3)}))
if __name__ == "__main__": run("scifact", *F.scifact(Path(sys.argv[1]))); run("vfs_native", *F.native())
