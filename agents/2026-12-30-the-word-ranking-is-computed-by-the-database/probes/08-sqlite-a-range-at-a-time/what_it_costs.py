"""What the SQLite kernel holds and does for each class of words, one fresh process a search, and whether it answers as Postgres does.

    what_it_costs.py SHAPE.db LABEL [PG_VERSION PG_SCHEMA] [callers=whole,1000,...]
"""
import json, random, sqlite3, subprocess, sys
from pathlib import Path
HERE = Path(__file__).parent; sys.path.insert(0, str(HERE.parent))
from common import ASK, SCRATCH, asked, connect
QUERIES = {"one rare word": ["fixed"], "one common word": ["common_a"], "a rare and two common": ["fixed", "common_a", "common_b"], "one in 1,000 and two common": ["scarce", "common_a", "common_b"], "three common words": ["common_a", "common_b", "common_c"]}
db = SCRATCH / sys.argv[1]; rest = [a for a in sys.argv[3:] if "=" not in a]; who = next((a.split("=")[1].split(",") for a in sys.argv if a.startswith("callers=")), ["whole"])
conn = connect(int(rest[0]), rest[1]) if rest else None
folders = sqlite3.connect(db).execute("select count(*) / 10 from files").fetchone()[0]; rng = random.Random(7)
for caller in who:
    grants = None if caller == "whole" else sorted(rng.sample(range(folders), min(int(caller), folders)))
    lo, hi = (None, None) if grants is None else ([f"/d{d:07d}/" for d in grants], [f"/d{d:07d}0" for d in grants])
    for name, words in QUERIES.items():
        for k in (10, 1000):
            a = json.loads(subprocess.run([str(SCRATCH / "cargo2/release/a-range-at-a-time"), str(db)], input=json.dumps({"terms": words, "k": k, "lo": lo, "hi": hi, "everything": lo is None}), capture_output=True, text=True, check=True, timeout=60).stdout)
            same = None
            if conn: rows = conn.execute(ASK, asked(words, k, lo, hi)).fetchall(); same = [[c, s] for c, s, _ in rows[1:]] == a["rows"] and all(rows[0][2][x] == a["statistics"][x] for x in a["statistics"])
            print(json.dumps({"store": sys.argv[2], "caller": caller, "words": name, "k": k, "same_as_postgres": same, **a["counts"]}), flush=True)
