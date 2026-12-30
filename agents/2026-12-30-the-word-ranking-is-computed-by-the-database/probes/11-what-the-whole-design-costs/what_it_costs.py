"""What one search of the whole design costs in the server, for each class of words and each kind of caller.

    what_it_costs.py VERSION SCHEMA LABEL [callers=whole,...] [k=10,1000] [words=...]

Callers: `whole`; `everything` (one grant on the root); `folder` (one grant, 1/100 of the files); `1000` and `10000`
(so many folders of 100 chunks each, spread over the corpus).
"""
import json, random, sys
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE.parent))
from common import ASK, Peak, asked, connect, counts, plan
version, schema, label = int(sys.argv[1]), sys.argv[2], sys.argv[3]
opt = {a.split("=")[0]: [x.replace("#", ",") for x in a.split("=")[1].split(",")] for a in sys.argv[4:]}  # "#" stands for a comma in a name
QUERIES = {"one rare word": ["fixed"], "one common word": ["common_a"], "a rare and two common": ["fixed", "common_a", "common_b"], "one in 1,000 and two common": ["scarce", "common_a", "common_b"], "three common words": ["common_a", "common_b", "common_c"]}
conn = connect(version, schema, work_mem="4MB"); conn.execute((HERE.parent / "07-the-whole-design" / "rank_words.sql").read_text())
folders = conn.execute("select count(*) / 10 from files where base").fetchone()[0]
rng = random.Random(7); name = lambda d: f"/d{d:07d}"
def spread(count): return [(name(d) + "/", name(d) + "0") for d in sorted(rng.sample(range(folders), min(count, folders)))]
CALLERS = {"whole": None, "everything": [("/", "0")], "folder": [(name(folders // 3), name(folders // 3 + folders // 100))], "1000": spread(1000), "10000": spread(10000)}
for who in opt.get("callers", ["whole"]):
    ranges = CALLERS[who]
    for words in opt.get("words", list(QUERIES)):
        for k in map(int, opt.get("k", ["10", "1000"])):
            args = asked(QUERIES[words], k, ranges and [a for a, _ in ranges], ranges and [b for _, b in ranges]); q = ASK
            with Peak(version, conn) as peak: rows = conn.execute(q, args).fetchall()
            p = counts(plan(conn, q, args)); s = rows[0][2]
            full = ({"pg": version, "store": label, "caller": who, "words": words, "k": k, "readable_chunks": s["n"], "df": s["dfs"], "rows_to_host": len(rows), "statements": 1, "ms": p["ms"], "pages": p["pages"], "temp_mb": p["temp_mb"], "backend_peak_mb": peak.mb,
                **{x: s[x] for x in ("ranges_met", "ranges_counted", "ranges_visited", "ranges_marked", "chunks_scored")}}); print(json.dumps(full), flush=True)
