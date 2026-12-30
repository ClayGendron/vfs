"""Pages one search reads on the real corpus with its whole vocabulary, before any statistics exist and after ANALYZE.

    plans_on_real_words.py VERSION SCHEMA DIR
"""
import json, random, sys
from pathlib import Path
HERE = Path(__file__).parent; sys.path[:0] = [str(HERE.parent / "07-the-whole-design"), str(HERE.parent)]
from common import ASK, SCRATCH, asked, connect, counts, plan
from referee import Referee, granted
version, schema = int(sys.argv[1]), sys.argv[2]
conn = connect(version, schema); conn.execute((HERE.parent / "07-the-whole-design" / "rank_words.sql").read_text()); ref, rng = Referee(SCRATCH / sys.argv[3] / "shape.db"), random.Random(5)
CALLERS = {"whole": None, "40 folders": granted(ref, rng, 40, True), "4,000 files": granted(ref, rng, 4000, False)}
WORDS = {"rare": ["levenshtein"], "mixed": ["tupletablesort", "postings", "the", "index"], "common": ["the", "int", "return"]}
def pages() -> dict[str, int]:
    out = {}
    for who, ranges in CALLERS.items():
        for name, words in WORDS.items():
            fresh = connect(version, schema, work_mem="4MB"); args = asked(words, 1000, ranges and [a for a, _ in ranges], ranges and [b for _, b in ranges])
            fresh.execute(ASK, args).fetchall(); out[f"{who}, {name}"] = counts(plan(fresh, ASK, args))["pages"]; fresh.close()
    return out
conn.execute(f"delete from pg_statistic where starelid in (select oid from pg_class where relnamespace = '{schema}'::regnamespace)")
conn.execute(f"update pg_class set reltuples = -1, relpages = 0 where relnamespace = '{schema}'::regnamespace and relkind = 'r'")
before = pages(); conn.execute("analyze"); after = pages()
print(json.dumps({"pg": version, "schema": schema, "index_rows": conn.execute("select count(*) from heavy").fetchone()[0], "pages, before and after ANALYZE": {x: [before[x], after[x]] for x in before}}))
