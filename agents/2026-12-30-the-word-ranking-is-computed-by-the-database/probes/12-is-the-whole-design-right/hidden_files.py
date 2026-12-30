"""Two stores with the same readable files and different hidden ones must answer one caller alike: rows, scores, statistics.

    hidden_files.py VERSION|sqlite

The caller reads /postgres/src and /tantivy. One store holds every tree; the other lacks two hidden trees whole. Chunk
numbers differ between the stores, so rows are compared as (path, position in the file).
"""
import bisect, json, random, sqlite3, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; sys.path[:0] = [str(HERE), str(DESIGN), str(HERE.parent)]
from common import SCRATCH, connect
from load import load
GRANTS = [("/postgres/src/", "/postgres/src0"), ("/tantivy/", "/tantivy0")]
STORES = {"every tree": "w/plain", "two hidden trees fewer": "w/fewer"}
engine = sys.argv[1]
if not (SCRATCH / "w/fewer/shape.db").exists():
    (SCRATCH / "w/fewer").mkdir(parents=True, exist_ok=True)
    subprocess.run([str(SCRATCH / "cargo2/release/from-index"), str(SCRATCH / "tree/tree.db"), str(SCRATCH / "w/fewer"), "keep=/postgres/,/tantivy/,/pg_textsearch/"], check=True, capture_output=True)
rng, answers, sizes = random.Random(11), {}, {}
dfs = sqlite3.connect(SCRATCH / "w/plain/shape.db").execute("select term, df from words").fetchall()
bands = [[t for t, d in dfs if lo <= d < hi] for lo, hi in ((1, 20), (20, 2000), (2000, 10**9))]
asked = [(list(dict.fromkeys(rng.choice(bands[rng.randrange(3)]) for _ in range(rng.randint(1, 5)))), rng.choice((10, 1000))) for _ in range(80)]
for name, source in STORES.items():
    db = sqlite3.connect(SCRATCH / source / "shape.db"); files = sorted(db.execute("select first_chunk, path from files")); firsts = [f for f, _ in files]
    where = lambda c: (files[i := bisect.bisect_right(firsts, c) - 1][1], c - files[i][0])
    sizes[name] = db.execute("select sum(n) from ranges").fetchone()[0]
    if engine == "sqlite":
        lines = "\n".join(json.dumps({"terms": t, "k": k, "lo": [a for a, _ in GRANTS], "hi": [b for _, b in GRANTS]}) for t, k in asked)
        out = [json.loads(x) for x in subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(SCRATCH / source / "shape.db")], input=lines, capture_output=True, text=True, check=True).stdout.splitlines()]
        answers[name] = [(a["statistics"], [(where(c), s) for c, s in a["rows"]]) for a in out]
    else:
        schema = "hidden_" + source[2:]; load(int(engine), SCRATCH / source, schema); conn = connect(int(engine), schema)
        got = [conn.execute("select * from rank_words(%s, %s, %s, %s)", (t, k, [a for a, _ in GRANTS], [b for _, b in GRANTS])).fetchall() for t, k in asked]
        answers[name] = [(r[0][2], [(where(c), s) for c, s, _ in r[1:]]) for r in got]
a, b = answers.values()
print(json.dumps({"engine": engine, "chunks": sizes, "readable": a[0][0]["n"], "queries": len(asked), "rows_compared": sum(len(x[1]) for x in a), "same_statistics": sum(x[0] == y[0] for x, y in zip(a, b)), "same_rows_and_scores": sum(x[1] == y[1] for x, y in zip(a, b))}))
