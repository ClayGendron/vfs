"""What is lost when only a query's rarest words are ranked: SciFact's claims, sentences with known right abstracts, and the 40 hand-labelled questions of `tests/fixtures/ranking`.

    fewer_words.py FOLDER       FOLDER holds SciFact's corpus.jsonl, claims_train.jsonl and claims_dev.jsonl. BM25 as vfs scores it, k1 1.2 and b 0.75, over whole documents.
"""
import csv, heapq, json, math, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path
from vfs.models.lexical import tokenize
FIX = Path(__file__).resolve().parents[4] / "tests/fixtures/ranking/vfs_native"
def scifact(folder):
    docs = {str(d["doc_id"]): d["title"] + " " + " ".join(d["abstract"]) for d in map(json.loads, open(folder / "corpus.jsonl"))}; asks = [(c["claim"], {str(x): 1 for x in c["cited_doc_ids"]}) for f in ("train", "dev") for c in map(json.loads, open(folder / f"claims_{f}.jsonl"))]
    return docs, [(q, r) for q, r in asks if r]
def native():
    docs = {str(p.relative_to(FIX / "corpus")): p.read_text() for p in sorted((FIX / "corpus").rglob("*.md"))}; q = {r["qid"]: r["query"] for r in csv.DictReader(open(FIX / "queries.tsv", newline=""), delimiter="\t")}; rel = defaultdict(dict)
    for line in open(FIX / "qrels.txt"): a, _, d, g = line.split(); rel[a][d] = int(g)
    return docs, [(q[i], rel[i]) for i in q if any(rel[i].values())]
def run(name, docs, asks):
    ids = list(docs); tf = [Counter(tokenize(docs[i])) for i in ids]; dl = [sum(c.values()) for c in tf]; mean = sum(dl) / len(dl); held = defaultdict(list)
    for n, c in enumerate(tf):
        for t, f in c.items(): held[t].append((n, f))
    N = len(ids); idf = {t: math.log(1 + (N - len(p) + .5) / (len(p) + .5)) for t, p in held.items()}
    def top(terms, k=10):
        s = defaultdict(float)
        for t in terms:
            for n, f in held.get(t, ()): s[n] += idf[t] * f * 2.2 / (f + 1.2 * (.25 + .75 * dl[n] / mean))
        return [ids[n] for n, _ in heapq.nsmallest(k, s.items(), key=lambda x: (-x[1], x[0]))]
    qs = [(sorted((t for t in dict.fromkeys(tokenize(q)) if t in held), key=lambda t: len(held[t])), r) for q, r in asks]; whole = [top(t) for t, _ in qs]; sizes = [len(t) for t, _ in qs]
    print(json.dumps({"collection": name, "documents": N, "queries": len(qs), "words a query, median": statistics.median(sizes), "most": max(sizes), "15 words or more": sum(s >= 15 for s in sizes)}))
    for some, pick in (("all", lambda s: True), ("15 words or more", lambda s: s >= 15)):
        at = [i for i, s in enumerate(sizes) if pick(s)]
        if not at: continue
        for m in (3, 4, 5, 6, 8, 10, 12, 16, 99):
            nd, rc, same, first = [], [], [], []
            for i in at:
                t, r = qs[i]; got = top(t[:m]); gain = lambda g, n: (2 ** g - 1) / math.log2(n + 2); best = sum(gain(g, n) for n, g in enumerate(sorted(r.values(), reverse=True)[:10]))
                nd.append(sum(gain(r.get(d, 0), n) for n, d in enumerate(got)) / best); good = {d for d, g in r.items() if g}; rc.append(len(good & set(got)) / min(10, len(good))); same.append(len(set(got) & set(whole[i])) / 10); first.append(got[:1] == whole[i][:1])
            print(json.dumps({"collection": name, "queries": some, "n": len(at), "ranked by its rarest": m if m < 99 else "every word", "ndcg@10": round(statistics.mean(nd), 3), "recall@10": round(statistics.mean(rc), 3), "first ten in common": round(statistics.mean(same), 3), "same first": round(statistics.mean(first), 3)}))
if __name__ == "__main__": run("scifact", *scifact(Path(sys.argv[1]))); run("vfs_native", *native())
