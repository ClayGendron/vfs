"""The engine against the plain reference, row for row and score for score: real searches of a collection, four kinds of caller, read whole and with one budget, and budgets from nothing to everything.

    is_it_right.py DIR SCHEMA SEARCHES [SEED]
"""
import json, random, re, sys
from collections import Counter
from pathlib import Path
from reference import Reference
from vfs_engine import Engine
at, schema, many = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]); ref, eng, rng = Reference(at), Engine(schema), random.Random(int(sys.argv[4]) if len(sys.argv) > 4 else 1)
asks = [json.loads(x) for x in open(at / "queries.jsonl")]; folders = sorted({p.rsplit("/", i)[0] for p in set(ref.paths) for i in (1, 2) if p.count("/") > i}); first: dict[str, list[int]] = {}
for c, p in enumerate(ref.paths, 1): first.setdefault(p, [c, c])[1] = c
files = sorted(first, key=lambda p: p.encode())
def caller(kind):
    if kind == "everything": return None, None, None
    some = sorted(rng.sample(folders if kind != "files" else files, {"one folder": 1, "40 folders": 40, "files": 300}[kind])); lo, hi = ([f + "/" for f in some], [f + "0" for f in some]) if kind != "files" else (some, [f + "\x01" for f in some])
    see = sorted({tuple(first[p]) for p in files if any(a <= p < b for a, b in zip(lo, hi))}); runs = []
    for a, b in see: runs[-1].__setitem__(1, b) if runs and runs[-1][1] + 1 == a else runs.append([a, b])
    return lo, hi, runs
tally, wrong, near = Counter(), [], []
for i in range(many):
    kind = ("everything", "one folder", "40 folders", "files")[i % 4]; lo, hi, runs = caller(kind); terms = rng.choice(asks)["words"][:rng.choice((1, 3, 64, 64, 64))]; k = rng.choice((1, 10, 100, 1000))
    if not terms or (runs is not None and not runs): continue
    how = rng.choice(({"exact": True}, {}, {"below": 0, "postings": rng.choice((0, 300, 1400, 20_000, 10**9)), "keep": rng.choice((50, 1000)), "scored": rng.choice((20, 200, 1000))})); got = eng.search(terms, k, lo, hi, **how); key = (kind, "every posting" if eng.exact else "one budget"); tally[key] += 1
    if eng.exact: ok = got == ref.search(terms, k, runs)
    else:
        # The chunks scored from their text have the exact score, in order. The rest follow, none twice and none hidden.
        s = ref.scores(terms, runs, set(json.loads(re.findall(r"counted (\[.*?\])", eng.said)[-1]))); n = min(how.get("scored", 1000), len(got)); see = ref.seen(runs); ok = all(s[c] == x for c, x in got[:n]) and [c for c, _ in got[:n]] == [c for _, c in sorted((-s[c], c) for c, _ in got[:n])] and all(see[c] and s[c] > 0 for c, _ in got) and len({c for c, _ in got}) == len(got) and [x for _, x in got] == sorted((x for _, x in got), reverse=True)
        if how.get("postings", 0) == 10**9 and how.get("scored") == 1000 == how.get("keep"): best = [c for c, _ in ref.best(s, min(k, 10))]; near.append(len(set(best) & {c for c, _ in got[:10]}) / len(best) if best else 1.0)
    if not ok: wrong.append((kind, how, k, terms, runs and len(runs), len(got)))
print(json.dumps({"searches": sum(tally.values()), "wrong": len(wrong), "of each kind": {f"{a}, {b}": n for (a, b), n in sorted(tally.items())}, "with a budget for everything, first ten in common": near and round(sum(near) / len(near), 3)})); [print(str(w)[:400]) for w in wrong[:6]]
