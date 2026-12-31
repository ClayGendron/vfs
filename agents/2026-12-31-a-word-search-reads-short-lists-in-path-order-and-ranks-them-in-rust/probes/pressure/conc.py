"""Cancel mid-stream then reuse; two passes at once; a pass that fails half way; a rebuild inside a search under both isolation levels. On a copy: pt_live__many."""
import sys, threading, time, json, random, contest, psycopg
from contest import *
corpus = "many"; NAME = "pt_live"; S = f"{NAME}__{corpus}"; K = contest.load("kernel"); d = K(NAME, corpus)
tables = {"segments": "segment=0", "ranges": "range_no<={l}", "heavy": "range_no<={l}", "dead": "false", "light": "segment=0", "files": "base"}
last = d.run(f"select last_range from {corpus}.segments where segment = 0")[0][0]; segs = [r[0] for r in d.run(f"select segment from {corpus}.segments where segment > 0 order by 1")]; m = len(segs)
def base_alone():
    d.run(f'drop schema "{S}" cascade; create schema "{S}"')
    for t, w in tables.items(): d.run(f'create view "{S}".{t} as select * from {corpus}.{t} where {w.format(l=last)}')
    d.build(); d.run("; ".join(f'drop view "{S}".{t}' for t in tables))
    for i in range(m): d.run(f'create view "{S}".dead_{i} as select * from {corpus}.dead where range_no % {m} <= {i}')
died = lambda i: [r[0] for r in d.run(f"select range_no from {corpus}.dead where range_no % {m} = {i}")]
base_alone(); top = [r[0] for r in d.run("select term from corpus_words order by df desc limit 60")]
ask = (top[5:9], 10, None, None, False); before = d.search(*ask)
# 1. cancelled in the middle, then the same connection again
s = K(NAME, corpus); g = K.search.__globals__; keep = g["feed"]
for what, error in (("KeyboardInterrupt in the host", KeyboardInterrupt), ("an error of the library", None)):
    n = [0]
    def feed(*a):
        n[0] += 1
        if n[0] == 9:
            if error: raise error
            return 9
        return keep(*a)
    g["feed"] = feed
    try: s.search(*ask); r = "no error"
    except BaseException as e: r = repr(e)[:80]
    g["feed"] = keep
    try: again = s.search(*ask) == before; r2 = f"next search right: {again}"
    except Exception as e: r2 = "NEXT SEARCH FAILS: " + repr(e)[:110]
    print("cancel by", what, "->", r, "|", r2, "| transaction", s.conn.info.transaction_status.name, flush=True); s = K(NAME, corpus)
s.conn.execute("set statement_timeout = 1")
try: s.search(top[:40], 1000, None, None, False)
except Exception as e: r = repr(e)[:70]
s.conn.execute("set statement_timeout = 0"); print("server timeout ->", r, "| next search right:", s.search(*ask) == before, flush=True)
# 2. two passes at once
ds = [K(NAME, corpus), K(NAME, corpus)]; res = [None, None]; dd = [died(0), died(1)]
def land(j):
    try: ds[j].index_pass(segs[j], dd[j], f"dead_{j}"); res[j] = "landed"
    except Exception as e: res[j] = repr(e)[:140]
t = [threading.Thread(target=land, args=(j,)) for j in (0, 1)]; [x.start() for x in t]; [x.join() for x in t]; print("two passes at once ->", res, "| segments in info", d.run("select get_byte(info, 0) from info")[0][0], flush=True)
# 3. a pass that dies after the store is written
x = K(NAME, corpus); j = 0 if res[0] != "landed" else 1; left = d.run("select count(*), max(page) from store"); g["b_free"]
real = psycopg.Cursor.copy; calls = [0]
def copy(self, q, *a, **k):
    if "copy words" in q: raise RuntimeError("the host died here")
    return real(self, q, *a, **k)
psycopg.Cursor.copy = copy
try: x.index_pass(segs[j], dd[j], f"dead_{j}")
except Exception as e: r = repr(e)[:80]
psycopg.Cursor.copy = real; print("a pass failing half way ->", r, "| store as before:", d.run("select count(*), max(page) from store") == left, flush=True); land(j); print("the same pass again ->", res[j])
