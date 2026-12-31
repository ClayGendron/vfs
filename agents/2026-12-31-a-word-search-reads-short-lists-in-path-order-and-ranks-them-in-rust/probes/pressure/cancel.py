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
import os; AT = int(os.environ.get('AT', 9))
top = [r[0] for r in d.run("select term from corpus_words order by df desc limit 60")]
ask = (top[5:9], 10, None, None, False); before = d.search(*ask); big = (top[:12], 1000, None, None, False)
# 1. cancelled in the middle, then the same connection again
s = K(NAME, corpus); g = K.search.__globals__; keep = g["feed"]
for what, error in (("KeyboardInterrupt in the host", KeyboardInterrupt), ("an error of the library", None)):
    n = [0]
    def feed(*a):
        n[0] += 1
        if n[0] == AT:
            if error: raise error
            return 9
        return keep(*a)
    g["feed"] = feed
    try: s.search(*big); r = "no error"
    except BaseException as e: r = repr(e)[:80]
    g["feed"] = keep
    try: again = s.search(*ask) == before; r2 = f"next search right: {again}"
    except Exception as e: r2 = "NEXT SEARCH FAILS: " + repr(e)[:110]
    print("cancel by", what, "->", r, "|", r2, "| transaction", s.conn.info.transaction_status.name, flush=True); s = K(NAME, corpus)
s.conn.execute("set statement_timeout = 1")
try: s.search(top[:40], 1000, None, None, False)
except Exception as e: r = repr(e)[:70]
s.conn.execute("set statement_timeout = 0"); print("server timeout ->", r, "| next search right:", s.search(*ask) == before, flush=True)

# a rebuild landing inside one search, by three ways of putting it in place
def rebuild_like(how):
    w = K(NAME, corpus)
    if how == "delete and insert, one transaction":
        with w.conn.transaction():
            for t in ("store", "words", "folders", "info"): w.conn.execute(f'delete from {t}'); w.conn.execute(f'insert into {t} select * from "kernel__{corpus}".{t}')
    elif how == "truncate and insert, one transaction":
        with w.conn.transaction():
            w.conn.execute("set local lock_timeout = '2s'"); w.conn.execute("truncate store, words, folders, info")
            for t in ("store", "words", "folders", "info"): w.conn.execute(f'insert into {t} select * from "kernel__{corpus}".{t}')
def back():
    w = K(NAME, corpus)
    with w.conn.transaction():
        for t in ("store", "words", "folders", "info"): w.conn.execute(f"truncate {t}"); w.conn.execute(f"insert into {t} select * from pt_keep.{t}")
d.run("drop schema if exists pt_keep cascade; create schema pt_keep")
for t in ("store", "words", "folders", "info"): d.run(f"create unlogged table pt_keep.{t} as select * from {t}")
old = d.search(*big); fresh = K("kernel", corpus).search(*big); f = K.ask
for how in ("delete and insert, one transaction", "truncate and insert, one transaction"):
    for level in ("read committed", "repeatable read, read only"):
        r = []
        for at in (1, 2, 3, 4, 5):
            back(); s = K(NAME, corpus); n = [0]; said = [""]
            def ask_(self, what, params, h):
                if n[0] == at:
                    try: rebuild_like(how)
                    except Exception as e: said[0] = " rebuild refused: " + type(e).__name__
                n[0] += 1; return f(self, what, params, h)
            K.ask = ask_
            try:
                if "repeatable" in level:
                    with s.conn.transaction(): s.conn.execute("set transaction isolation level repeatable read, read only"); got = s.search(*big)
                else: got = s.search(*big)
                v = "old" if got == old else "new" if got == fresh else "WRONG, no error"
            except Exception as e: v = "raised " + str(e)[:40]
            K.ask = f; r.append(v + said[0] if n[0] > at else "-")
        print(how, "|", level, "| before statement 2, 3, 4, 5, 6 ->", r, flush=True)
d.run("drop schema pt_keep cascade")
