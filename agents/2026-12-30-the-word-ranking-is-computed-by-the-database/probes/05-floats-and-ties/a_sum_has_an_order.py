"""Whether SQL's SUM over float8 weights moves with the plan and the engine, and whether that reorders a tie.

The same weights are summed three ways: by a hash aggregate, by a sorted aggregate that meets the words in
another order, and by SQLite. Then the integer weights are summed the same three ways. The second half gives
every word one idf, as words of equal document frequency have: two chunks that hold the same weights under
different words tie exactly, and the order of the sum then decides which is first.
"""
import sqlite3, sys
from math import log
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common import connect
from vfs.models.lexical import idf as rust_idf  # the shipped formula

conn = connect(19, "c1m", max_parallel_workers_per_gather=0)
n, total = map(int, conn.execute("select sum(n), sum(total_dl) from ranges").fetchone())
terms = [1, 2, 3, 4]
df = dict(conn.execute("select term_id, count(*) from rows group by 1").fetchall())
idfs = [rust_idf(df[t], n) for t in terms]
W = "idf * tf * (1.2::float8 + 1.0) / (tf + 1.2::float8 * (1.0 - 0.75::float8 + 0.75::float8 * dl / %s::float8))"
Q = "from rows join unnest(%s::int[], %s::float8[]) q(term_id, idf) using (term_id)"
def run(kind, value):
    if kind == "hash":
        conn.execute("set enable_sort = on; set enable_hashagg = on")
        return dict(conn.execute(f"select chunk, sum({value}) {Q} group by chunk", (total / n, terms, idfs)).fetchall())
    order = "desc" if kind == "backward" else "asc"
    return dict(conn.execute(f"select chunk, sum(w order by term_id {order}) from (select chunk, term_id, {value} w {Q}) x group by chunk", (total / n, terms, idfs)).fetchall())
FLOAT, INT = W, f"trunc(({W}) * 4294967296 + 0.5)::bigint"
def top(scores, k=1000):
    return [c for c, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]
lite = sqlite3.connect(":memory:")
lite.execute("create table rows(term_id int, chunk int, tf int, dl int)")
lite.executemany("insert into rows values (?,?,?,?)", conn.execute("select term_id, chunk, tf, dl from rows where term_id = any(%s) order by term_id, chunk", (terms,)))
lite.execute("create table q(term_id int primary key, idf real)");
for title, idfs in (("each word its own idf", idfs), ("one idf for every word", [idfs[0]] * len(terms))):
    print(title)
    lite.execute("delete from q"); lite.executemany("insert into q values (?,?)", list(zip(terms, idfs)))
    LW = f"idf * tf * (1.2 + 1.0) / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dl / {total / n!r}))"
    for name, value, lvalue in (("float8", FLOAT, LW), ("integer", INT, f"cast(({LW}) * 4294967296 + 0.5 as integer)")):
        a, b, c = run("hash", value), run("backward", value), run("forward", value)
        d = dict(lite.execute(f"select chunk, sum({lvalue}) from rows join q using (term_id) group by chunk").fetchall())
        for label, other in (("sorted, words backward", b), ("sorted, words forward", c), ("SQLite", d)):
            moved = sum(a[k] != other[k] for k in a)
            ta, tb = top(a), top(other)
            print(f"{name:8} hash aggregate against {label:24} {moved:7} of {len(a)} sums differ; top 1000 in another place: {sum(x != y for x, y in zip(ta, tb))}; ids that differ: {len(set(ta) ^ set(tb))}")
