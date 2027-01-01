"""Many searches at once, each with a connection and a process of its own, over 100,000,000 made-up chunks.

    at_once.py DIR SCHEMA SECONDS POSTINGS[,..] CLIENTS[,..] [RATE [PORT NOTE]]     run from ../against-other-engines; DIR is the one made.py reads

RATE 0: each client asks again as soon as it is answered. Otherwise so many searches arrive a second, at random times, and wait for a free client; the time counts from the arrival. PORT: where the server is reached, as through link.py.

Every search has 4 to 22 words and spends its whole budget: half of them for a caller of everything, half for one of 10,000 scattered folders.
The clients and the server share one machine, so the rates are the least that can be expected. `server cpu ms` and `host cpu ms` are of one search.
"""
import json, multiprocessing, os, random, resource, statistics, sys, time
from pathlib import Path
sys.path.insert(0, os.getcwd())
import vfs_engine
from vfs_engine import ASK, Engine
at, schema, seconds = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3]); rate = float(sys.argv[6]) if len(sys.argv) > 6 else 0.0; note = sys.argv[8] if len(sys.argv) > 8 else ""
if len(sys.argv) > 7: vfs_engine.PORT = int(sys.argv[7])
ASK[4] = ASK[5] = (b"k_texts", b"select c, t.content from unnest($1::int[]) c join handbook.chunk_text t on t.chunk = c % 28231 + 1", 1)
ASKS = [w.split() for n, w in (x.rstrip("\n").split("\t") for x in open(at / "searches.txt")) if int(n.split(".")[0]) >= 4]
FOLDERS = sorted(f"/{r // 1000:03d}/{r % 1000:03d}" for r in map(int, open(at / "10000_folders.txt"))); PART = ([f + "/" for f in FOLDERS], [f + "0" for f in FOLDERS])
def spent(pid: int) -> float: f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split(); return (int(f[11]) + int(f[12])) * 1e3 / os.sysconf("SC_CLK_TCK")
def servers() -> float:
    total = 0.0
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            if open(f"/proc/{p}/comm").read().startswith("postgres"): total += spent(int(p))
        except OSError: pass
    return total
def client(i: int, postings: int, ready, go, come, out, leave) -> None:
    rng = random.Random(i); first = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss; e = Engine(schema); own = lambda n: PART if n % 2 else (None, None)
    for n in range(2): e.search(ASKS[n], 1000, *own(n), postings=postings)
    base = resource.getrusage(resource.RUSAGE_SELF); ready.release(); go.wait(); ms, mb, n, end = [], [], i, time.perf_counter() + seconds
    while (t := come.get() if rate else time.perf_counter()) and (rate or t < end): e.search(rng.choice(ASKS), 1000, *own(rng.randrange(2) if rate else n), postings=postings); ms.append((time.perf_counter() - t) * 1e3); mb.append(e.sent / 1e6); n += 1
    last = resource.getrusage(resource.RUSAGE_SELF); out.put((ms, mb, (last.ru_utime + last.ru_stime - base.ru_utime - base.ru_stime) * 1e3, (last.ru_maxrss - first) / 1024)); leave.wait()
if __name__ == "__main__":
    for postings in map(int, sys.argv[4].split(",")):
        for many in map(int, sys.argv[5].split(",")):
            ready, go, come, out, leave = multiprocessing.Semaphore(0), multiprocessing.Event(), multiprocessing.Queue(), multiprocessing.Queue(), multiprocessing.Event(); who = [multiprocessing.Process(target=client, args=(i, postings, ready, go, come, out, leave)) for i in range(many)]
            for p in who: p.start()
            for _ in who: ready.acquire()
            was = servers(); t = time.perf_counter(); go.set(); rng = random.Random(1); due = t
            while rate and (due := due + rng.expovariate(rate)) < t + seconds: time.sleep(max(0, due - time.perf_counter())); come.put(due)
            for _ in who: come.put(0)
            got = [out.get() for _ in who]; took = time.perf_counter() - t; cpu = servers() - was; leave.set()
            come.cancel_join_thread()
            for p in who: p.join()
            ms = sorted(x for g in got for x in g[0]); mb = [x for g in got for x in g[1]]
            print(json.dumps({"postings": postings, "at once": many, **({"arrive a second": rate} if rate else {}), **({"note": note} if note else {}), "searches": len(ms), "a second": round(len(ms) / took, 1), "middle ms": round(statistics.median(ms)), "95 of 100 ms": round(ms[int(len(ms) * .95)]), "middle mb": round(statistics.median(mb), 1), "most mb": round(max(mb), 1), "mb a second": round(sum(mb) / took), "server cpu ms": round(cpu / len(ms)), "host cpu ms": round(sum(g[2] for g in got) / len(ms)), "most memory added to a process mb": round(max(g[3] for g in got))}), flush=True)
