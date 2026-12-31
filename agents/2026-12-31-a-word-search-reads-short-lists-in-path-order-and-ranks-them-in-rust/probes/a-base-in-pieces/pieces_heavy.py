"""The searches of base_in_pieces.py that differed, again with only the words the cut base was given (its table of rare words was left empty)."""
import json, contest
one = contest.load("faster")("kernel", "c100m"); cut = contest.load("faster")("cut64", "c100m")
light = {r[0] for r in one.run("select distinct term from c100m.light")}; heavy = {r[0] for r in one.run("select distinct term from c100m.heavy")}
words = contest.QUERIES["seven"]; kept = [w for w in words if w in heavy and w not in light]; print(json.dumps({"seven": words, "rare, not given to the cut base": [w for w in words if w in light], "asked": kept}))
asked = same = 0
for c in ("whole", "folder", "one", "1000", "10000", "files:1000"):
    lo, hi = contest.callers(one, c)
    for q in [kept, *[kept[i:i + 2] for i in range(len(kept) - 1)], kept[::-1], *[[w] for w in kept]]:
        for k in (1, 10, 100, 1000): asked += 1; same += one.search(q, k, lo, hi, False) == cut.search(q, k, lo, hi, False)
print(json.dumps({"asked": asked, "same": same}))
