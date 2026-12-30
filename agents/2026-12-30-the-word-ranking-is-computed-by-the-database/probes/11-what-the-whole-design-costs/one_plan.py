"""Whether each statement inside the function has one plan: the plans the server ran, before any statistics exist and after ANALYZE.

    one_plan.py VERSION SCHEMA DIR

A plan is written as its node types with the index each uses. The statements are read out of the server with auto_explain.
"""
import json, os, random, re, sys
from pathlib import Path
HERE = Path(__file__).parent; DESIGN = HERE.parent / "07-the-whole-design"; sys.path[:0] = [str(DESIGN), str(HERE.parent)]
import common
from common import ASK, SCRATCH, asked, connect
from load import load
from referee import Referee, granted
version, schema = int(sys.argv[1]), sys.argv[2]; common.PORTS.setdefault(version, 15400 + version)
conn = connect(version); conn.execute("create extension if not exists vector")
if conn.execute("select to_regclass(%s)", (schema + ".heavy",)).fetchone()[0] is None: load(version, SCRATCH / sys.argv[3], schema)
conn = connect(version, schema); conn.execute(Path(os.environ.get("RANK_WORDS", DESIGN / "rank_words.sql")).read_text()); ref, rng = Referee(SCRATCH / sys.argv[3] / "shape.db"), random.Random(5)
CALLERS = {"whole": None, "40 folders": granted(ref, rng, 40, True), "4,000 files": granted(ref, rng, 4000, False)}
WORDS = {"rare": ["levenshtein"], "mixed": ["tupletablesort", "postings", "the", "index"], "common": ["the", "int", "return"]}
def plans() -> dict[str, set[str]]:
    held: dict[str, set[str]] = {}
    def note(n) -> None:
        text = n.message_primary or ""; head = re.search(r"Query Text: (.*?)\n(?=\S.*\(cost=)", text, re.S)
        if not head: return
        nodes = [re.sub(r"^\s*(->\s+)?", "", x).split("  (cost")[0] for x in text.splitlines() if "  (cost" in x]
        held.setdefault(re.sub(r"\s+", " ", head[1])[:70], set()).add(" < ".join(nodes))
    for ranges in CALLERS.values():
        for words in WORDS.values():
            c = connect(version, schema, work_mem="4MB"); c.add_notice_handler(note); c.execute("load 'auto_explain'")
            for name, value in (("auto_explain.log_min_duration", "0"), ("auto_explain.log_nested_statements", "on"), ("client_min_messages", "log")): c.execute(f"set {name} = {value}")
            c.execute(ASK, asked(words, 1000, ranges and [a for a, _ in ranges], ranges and [b for _, b in ranges])).fetchall(); c.close()
    return held
conn.execute(f"delete from pg_statistic where starelid in (select oid from pg_class where relnamespace = '{schema}'::regnamespace)")
conn.execute(f"update pg_class set reltuples = -1, relpages = 0 where relnamespace = '{schema}'::regnamespace and relkind = 'r'")
before = plans(); conn.execute("analyze"); after = plans(); changed = {q: [sorted(before.get(q, ())), sorted(after.get(q, ()))] for q in before.keys() | after.keys() if before.get(q) != after.get(q)}
tables = ("heavy", "light", "files", "ranges", "dead")
reached = {t: sorted({n for ps in (*before.values(), *after.values()) for p in ps for n in p.split(" < ") if re.search(rf"\b{t}(_pkey)?\b", n)}) for t in tables}
print(json.dumps({"pg": version, "statements": len(before | after), "statements_with_another_plan_after_analyze": len(changed), "how_each_table_is_reached": reached}))
for q, x in changed.items(): print(json.dumps({"statement": q, "before": x[0], "after": x[1]})[:700])
