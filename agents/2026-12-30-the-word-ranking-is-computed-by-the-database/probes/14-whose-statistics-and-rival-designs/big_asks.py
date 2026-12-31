"""Many words and many grants in one search, on real files: right or not, the time, and the memory of the server and the host.

    big_asks.py DESIGN,... [SEED]
"""
import json, random, statistics, sys, time
import contest
from referee import Referee, granted
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 9; ref = Referee(contest.SCRATCH / "w/passes/shape.db"); whole = ref.visible(None); paths = sorted({p for p, _, _ in ref.files})
dfs = ref.db.execute("select term, sum(df) from words group by term").fetchall(); common, others = [t for t, n in dfs if n >= 3000], [t for t, n in dfs if 5 <= n < 3000]
for name in sys.argv[1].split(","):
    rng = random.Random(seed); d = contest.load(name)(name, "passes"); d.conn.execute("set statement_timeout = '60s'"); backend = contest.host_pid(d.server, d.run("select pg_backend_pid()")[0][0])
    for words, grants in ((12, None), (30, None), (60, None), (200, None), (12, len(paths) // 2), (60, len(paths) // 2), (3, len(paths))):
        terms = rng.sample(common, min(words // 2, len(common))); terms += rng.sample(others, words - len(terms)); r = None if grants is None else [(p, p + "\x01") for p in sorted(rng.sample(paths, grants))]; seen = whole if r is None else ref.visible(r)
        for k in (10, 1000):
            for corpus in (False, True):
                a = (terms, k, r and [x for x, _ in r], r and [y for _, y in r], corpus); out = {"design": name, "words": words, "files granted": grants or "all", "k": k, "count": "corpus" if corpus else "visible"}
                try:
                    with contest.Peak(backend) as peak: got = d.search(*a)
                    ms = []
                    for _ in range(3): t = time.perf_counter(); d.search(*a); ms.append((time.perf_counter() - t) * 1000)
                    print(json.dumps({**out, "ms": round(statistics.median(ms)), "server_mb": round(peak.server_mb), "host_mb": round(peak.host_mb), "right": [(int(c), int(s)) for c, s in got] == ref.answer(terms, k, seen, whole if corpus else None)[1]}), flush=True)
                except Exception as e: print(json.dumps({**out, "stopped": repr(e)[:160]}), flush=True)
