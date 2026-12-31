"""One search at full size: bytes, trips, time, the host's memory, and the longest single call into the library."""
import sys, time, json, random, contest, threading
from contest import *
mod = {}
def run(corpus, name, terms, k, lo, hi, corpus_wide=False, limit=60):
    d = contest.load("kernel")("kernel", corpus); w = Wire(PORTS[18]); r = contest.load("kernel")("kernel", corpus, w.port); r.conn.execute(f"set statement_timeout='{limit}s'")
    import inspect; m = sys.modules.get("design_kernel") or inspect.getmodule(type(r)); g = type(r).search.__globals__; longest = [0.0, 0.0]
    def timed(f):
        def x(*a): t = time.perf_counter(); v = f(*a); e = (time.perf_counter() - t) * 1000; longest[0] = max(longest[0], e); longest[1] += e; return v
        return x
    keep = {n: g[n] for n in ("feed", "end", "new")}; g.update({n: timed(f) for n, f in keep.items()}); w.bytes = w.trips = 0
    r.search(["zzzz"], 1, None, None, False); w.bytes = w.trips = 0; longest[:] = [0.0, 0.0]; out = {"corpus": corpus, "ask": name, "words": len(terms), "k": k, "grants": None if lo is None else len(lo)}
    try:
        t = time.perf_counter()
        with Peak(host_pid(18, r.run("select pg_backend_pid()")[0][0])) as p: w.bytes = w.trips = 0; got = r.search(terms, k, lo, hi, corpus_wide)
        out |= {"s": round(time.perf_counter() - t, 2), "mb": round(w.bytes / 1e6, 1), "trips": w.trips, "host_mb": round(p.host_mb), "server_mb": round(p.server_mb), "longest_call_ms": round(longest[0]), "library_ms": round(longest[1]), "rows": len(got), "again": "again" in r.said, "path": "tiers" if "stripes" in r.said else "lists"}
    except Exception as e: out |= {"stopped": repr(e)[:120], "s": round(time.perf_counter() - t, 2), "mb": round(w.bytes / 1e6, 1), "host_mb": round(p.host_mb), "longest_call_ms": round(longest[0])}
    g.update(keep); print(json.dumps(out), flush=True); return r
if __name__ == "__main__":
    W = [f"w{i:02d}" for i in range(20)]; which = sys.argv[1]
    if which == "a":
        whole = (None, None); d = contest.load("kernel")("kernel", "w20")
        for name, t, k, who in (("20 common", W, 10, "whole"), ("20 common", W, 1000, "whole"), ("20 common", W, 100000, "whole"), ("20 common, 10,000 folders", W, 1000, "10000"), ("20 common, 100,000 files", W, 1000, "files:100000"), ("20 common, 50,000 folders", W, 1000, "50000")): run("w20", name, t, k, *callers(d, who))

    if which == "b":   # words repeated stand in for as many different words of the same counts
        d = contest.load("kernel")("kernel", "c100m"); C = ["common_a", "common_b", "common_c"]
        for name, t, k, who in (("40 words of 1,000,000", ["mid"] * 40, 10, "whole"), ("200 words of 100,000", ["scarce"] * 200, 10, "whole"), ("200 words of 100,000 and 3 common", ["scarce"] * 200 + C, 10, "whole"), ("three common, 1,000,000 rows", C, 1000000, "whole"), ("seven, 1,000,000 files", QUERIES["seven"], 1000, "files:1000000")): run("c100m", name, t, k, *callers(d, who))
    if which == "c":
        d = contest.load("kernel")("kernel", "w20")
        for name, t, k, who in (("one word, 1,000,000 rows", W[:1], 1000000, "whole"), ("20 common, 100,000 folders", W, 1000, "100000"), ("20 common, 100,000 folders", W, 10, "100000"), ("20 common, 300,000 folders", W, 1000, "300000"), ("60 words (each three times)", W * 3, 1000, "whole")): run("w20", name, t, k, *callers(d, who))
