"""The design at 100,000,000 chunks, on the made corpus of 22 words, beside Lucene on the same one.

    made.py words DIR              DIR/words22.txt for the maker, and DIR/searches.txt: five searches of each length, about a third of the words common ones
    made.py callers DIR            DIR/NAME.txt: which runs of 100 chunks, each a folder, a caller of part may read
    made.py load DIR SCHEMA
    made.py time DIR SCHEMA K ROUNDS [POSTINGS SCORED [CALLER]]     beside DIR/lucene.K of LuceneMade and DIR/truth.1000, or DIR/truth_CALLER.1000, of the program `truth`

The corpus holds no text, only which words a chunk has. Where the design reads the text of what it found, it is given a page chunk of the handbook in its place, so the time is right and the last order is not.
So the true ranking comes from `truth`, which scores every chunk. `true first 10` is the share of its first ten among the chunks the design scores exactly, `true first 100` of its first hundred among all it returns.
"""
import json, random, statistics, sys, time
from pathlib import Path
import vfs_engine
from vfs_engine import ASK, Engine, load
WORDS = [("the", .73, .7), ("to", .72, .6), ("is", .65, .5), ("and", .57, .6), ("when", .16, .476), ("has", .15, .476), ("does", .07, .42), ("how", .05, .42), ("failed", .035, .42), ("owner", .023, .42), ("service", .02, .476), ("customer", .01, .476), ("account", .01, .476),
         ("retry", .006, .42), ("payment", .005, .476), ("notify", .0045, .42), ("card", .003, .42), ("invoice", .003, .476), ("billing", .002, .476), ("expired", .001, .36), ("refund", .0005, .42), ("chargeback", .0001, .36)]
verb, at = sys.argv[1], Path(sys.argv[2])
if verb == "words":
    at.mkdir(exist_ok=True, parents=True); (at / "words22.txt").write_text("".join(f"{w} {p} {m}\n" for w, p, m in WORDS)); rng = random.Random(4); names = [w for w, _, _ in WORDS]
    with open(at / "searches.txt", "w") as o:
        for n in (1, 2, 3, 4, 6, 8, 10, 12, 15, 18, 22):
            for i in range(5):
                c = min(8, round(n * .3)) if n < 22 else 8; some = rng.sample(names[:8], c) + rng.sample(names[8:], n - c); o.write(f"{n}.{i}\t{' '.join(some)}\n")
elif verb == "callers":
    rng = random.Random(9); some = rng.sample(range(10**6), 11000)
    for name, runs in {"one_tree": range(300_000, 310_000), "10000_folders": some[:10_000], "all_but_1000": sorted(set(range(10**6)) - set(some[10_000:]))}.items(): (at / f"{name}.txt").write_text("".join(f"{r}\n" for r in sorted(runs)))
elif verb == "load": print(json.dumps(load(at, sys.argv[3], texts=False)))
else:
    ASK[4] = ASK[5] = (b"k_texts", b"select c, t.content from unnest($1::int[]) c join handbook.chunk_text t on t.chunk = c % 28231 + 1", 1); schema, k, rounds = sys.argv[3], int(sys.argv[4]), int(sys.argv[5]); how = dict(zip(("postings", "scored"), map(int, sys.argv[6:8]))); who = sys.argv[8] if len(sys.argv) > 8 else ""
    folders = [int(x) for x in open(at / f"{who}.txt")] if who else []; path = lambda r: f"/{r // 1000:03d}/{r % 1000:03d}"
    if who == "one_tree": names = sorted({path(r)[:4] for r in folders})
    elif who == "all_but_1000": names = None  # the regions between the folders left out
    else: names = [path(r) for r in folders]
    if names is None: gone = sorted(set(range(10**6)) - set(folders)); edges = [path(r) for r in gone]; lo, hi = ["/"] + [p + "0" for p in edges], [p + "/" for p in edges] + ["0"]
    else: lo, hi = [p + "/" for p in names], [p + "0" for p in names]
    span = (lo, hi) if who else (None, None); e = Engine(schema)
    best = {n: (float(a), float(b), [int(x) for x in c.split()]) for n, a, b, c in (l.rstrip("\n").split("\t") for l in open(at / f"lucene.{k}"))} if not who and (at / f"lucene.{k}").exists() else {}; true = {n: [int(x) for x in c.split()] for n, _, _, c in (l.rstrip("\n").split("\t") for l in open(at / (f"truth_{who}.1000" if who else "truth.1000")))}; by: dict[int, list] = {}
    for line in open(at / "searches.txt"):
        name, words = line.rstrip("\n").split("\t"); e.search(words.split(), k, *span, **how); ms = []
        for _ in range(rounds): t = time.perf_counter(); got = [c for c, _ in e.search(words.split(), k, *span, **how)]; ms.append((time.perf_counter() - t) * 1e3)
        by.setdefault(int(name.split(".")[0]), []).append((statistics.median(ms), max(ms), e.sent / 1e6, e.asked, best.get(name), got, e.exact, true[name]))
    for n, rows in by.items():
        line = {"caller": who or "everything", "words": n, "k": k, **how, "ms": round(statistics.median(r[0] for r in rows), 1), "slowest search ms": round(max(r[0] for r in rows), 1), "mb sent": round(statistics.median(r[2] for r in rows), 1), "most mb sent": round(max(r[2] for r in rows), 1), "statements": max(r[3] for r in rows), "every posting read": sum(r[6] for r in rows)}
        n = how.get("scored", 1000); line |= {"true first 10": round(statistics.mean(len(set(r[7][:10]) & set(r[5][:n])) / 10 for r in rows), 3), "true first 100": round(statistics.mean(len(set(r[7][:100]) & set(r[5])) / 100 for r in rows), 3)}
        if best: line |= {"lucene ms": round(statistics.median(r[4][0] for r in rows), 1), "lucene slowest ms": round(max(r[4][0] for r in rows), 1)}
        print(json.dumps(line), flush=True)
