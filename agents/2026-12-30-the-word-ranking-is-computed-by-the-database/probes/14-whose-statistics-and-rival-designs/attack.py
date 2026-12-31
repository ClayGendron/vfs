"""Attack one design with the shapes a careful builder forgets, each answer held to the referee's.

    attack.py DESIGN [CASES] [SEED] [CORPUS]

Path ranges nest, overlap, touch, repeat, run backwards, start or end inside a file's name, or miss every file. Words repeat or do not exist.
`k` is 1, or more than there is. Each ask is made under both counts, on real files with 4 partial passes (`passes`)
or 40 (`many`), and on one connection in a random order.
"""
import json, random, sys
import contest
from referee import Referee
name, cases, seed = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 120, int(sys.argv[3]) if len(sys.argv) > 3 else 1
corpus_name = sys.argv[4] if len(sys.argv) > 4 else "passes"; ref, rng = Referee(contest.SCRATCH / "w" / corpus_name / "shape.db"), random.Random(seed); d = contest.load(name)(name, corpus_name)
dfs = ref.db.execute("select term, sum(df) from words group by term").fetchall(); bands = [[t for t, n in dfs if lo <= n < hi] for lo, hi in ((1, 3), (3, 200), (200, 5000), (5000, 10**9))]
paths = sorted({p for p, _, _ in ref.files}); everything = ref.visible(None); tally = {}; bad = []
def one() -> tuple[str, str]:
    p = rng.choice(paths); cut = rng.randint(1, len(p)); kind = rng.randrange(7)
    if kind == 0: return p, p + "\x01"
    if kind == 1: folder = p.rsplit("/", rng.randint(1, max(1, p.count("/") - 1)))[0]; return folder + "/", folder + "0"
    if kind == 2: return tuple(sorted((p, rng.choice(paths))))                 # a run from one file to another, the last left out
    if kind == 3: return p[:cut], p[:cut] + "\U0010ffff"                       # starts inside a name
    if kind == 4: return tuple(sorted((p, rng.choice(paths)), reverse=True))   # backwards: reads nothing
    if kind == 5: return p, p                                                  # empty
    return p + "\x01", p + "\x02"                                              # between two files
for case in range(cases):
    asked = [one() for _ in range(rng.choice((1, 2, 5, 40, 400)))]; asked += rng.sample(asked, len(asked) // 3); rng.shuffle(asked)
    if case % 9 == 0: asked = []
    if case % 13 == 0: asked = None
    seen = everything if asked is None else ref.visible(asked)
    terms = list(dict.fromkeys(rng.choice(bands[rng.randrange(4)]) for _ in range(rng.choice((1, 2, 3, 5, 9, 20))))); rng.shuffle(terms)
    if case % 7 == 0: terms.insert(rng.randint(0, len(terms)), "no_such_word_" + str(case))
    if case % 17 == 0: terms = ["no_such_word"]
    k = rng.choice((1, 2, 10, 137, 1000, 5000, 200000))
    for corpus in rng.sample((False, True), 2):
        want = ref.answer(terms, k, seen, everything if corpus else None)[1]; mode = "corpus" if corpus else "visible"
        try: got = [(int(c), int(s)) for c, s in d.search(terms, k, asked and [a for a, _ in asked] if asked is not None else None, asked and [b for _, b in asked] if asked is not None else None, corpus)] if asked != [] else [(int(c), int(s)) for c, s in d.search(terms, k, [], [], corpus)]
        except Exception as e: got = repr(e)[:300]
        tally[mode] = tally.get(mode, 0) + (got == want)
        if got != want: bad.append({"count": mode, "ranges": asked if asked is None else len(asked), "readable": len(seen), "terms": terms, "k": k, "first_difference": next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), None) if isinstance(got, list) else got, "rows": [len(got) if isinstance(got, list) else None, len(want)]})
print(json.dumps({"design": name, "real files": corpus_name, "asks": cases, "seed": seed, **{f"right, {m}": n for m, n in tally.items()}}))
for b in bad[:4]: print(json.dumps(b)[:700])
