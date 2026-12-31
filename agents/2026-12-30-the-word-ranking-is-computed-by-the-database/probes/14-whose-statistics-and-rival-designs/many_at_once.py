"""Searches a second and the wait of each, with many callers at once on one server: a closed loop, each caller on a connection and in a process of its own.

    many_at_once.py DESIGN,... CORPUS [AT_ONCE=1,4,16] [SECONDS=8]

Each caller draws at random from the callers, words and k of `contest.py cost`, visible counts. The server and the callers share this machine's cores.
"""
import json, multiprocessing as mp, random, statistics, sys, time
import contest
def loop(name: str, corpus: str, seed: int, start, seconds: float, out) -> None:
    d = contest.load(name)(name, corpus); rng = random.Random(seed); who = {c: contest.callers(d, c) for c in ("whole", "folder", "one", "1000", "10000")}; ms = []
    asks = [(contest.QUERIES[w], k, *who[c], False) for w in ("one common", "a rare and two common", "three common", "seven") for k in (10, 1000) for c in who]
    for a in asks[:: 7]: d.search(*a)
    start.wait(); end = time.perf_counter() + seconds
    while time.perf_counter() < end: a = rng.choice(asks); t = time.perf_counter(); d.search(*a); ms.append((time.perf_counter() - t) * 1000)
    out.put(ms)
if __name__ == "__main__":
    names, corpus = sys.argv[1].split(","), sys.argv[2]; levels = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "1,4,16").split(",")]; seconds = float(sys.argv[4]) if len(sys.argv) > 4 else 8
    for name in names:
        for n in levels:
            start, out = mp.Barrier(n), mp.Queue(); ps = [mp.Process(target=loop, args=(name, corpus, i, start, seconds, out)) for i in range(n)]
            for p in ps: p.start()
            ms = sorted(x for _ in ps for x in out.get())
            for p in ps: p.join()
            print(json.dumps({"design": name, "corpus": corpus, "at once": n, "searches a second": round(len(ms) / seconds, 1), "ms": round(statistics.median(ms), 1), "ms_95th": round(ms[int(len(ms) * 0.95)], 1), "longest": round(ms[-1])}), flush=True)
