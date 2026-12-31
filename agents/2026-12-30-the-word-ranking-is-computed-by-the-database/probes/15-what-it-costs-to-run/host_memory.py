"""The memory `kernel` takes in vfs's own process, from the system's own record of the peak (`VmHWM`, set back before each measurement).

    host_memory.py alone CORPUS             each search in a new process, so nothing kept from an earlier one hides its cost
    host_memory.py together CORPUS [N,...] [M]  N callers at once in one process, each on a connection of its own, for eight seconds, with at most M searches running
    host_memory.py rebuild CORPUS           the whole index written again

What is counted is the rise over the process as it stood with Python, the driver, the library and the connections already there.
"""
import json, multiprocessing as mp, random, sys, threading, time
from pathlib import Path
sys.path[:0] = [str(next(Path(__file__).resolve().parent.parent.glob("14-*")))]
import contest
def status(key: str) -> float: return int(next(l for l in Path("/proc/self/status").read_text().splitlines() if l.startswith(key)).split()[1]) / 1024
def reset() -> float: Path("/proc/self/clear_refs").write_text("5"); return status("VmRSS")
def words(corpus: str) -> dict[str, list[str]]:
    if corpus == "w20": return {f"{n} common": [f"w{i * 20 // n:02d}" for i in range(n)] for n in (3, 6, 12, 20)}
    return {w: contest.QUERIES[w] for w in ("one common", "a rare and two common", "three common", "seven")}
def alone(corpus: str, caller: str, w: str, k: int, out) -> None:
    d = contest.load("kernel")("kernel", corpus); a = (words(corpus)[w], k, *contest.callers(d, caller), False); d.run("select 1"); was = reset(); d.search(*a); out.put({"caller": caller, "words": w, "k": k, "before_mb": round(was), "rise_mb": round(status("VmHWM") - was, 1)})
def together(corpus: str, n: int, most: int, out) -> None:
    ds = [contest.load("kernel")("kernel", corpus) for _ in range(n)]; who = {c: contest.callers(ds[0], c) for c in ("whole", "folder", "1000", "10000")}; asks = [(w, k, *who[c], False) for w in words(corpus).values() for k in (10, 1000) for c in who]
    was = reset(); end = time.perf_counter() + 8; done = [0] * n; ms: list[float] = []; turn = threading.Semaphore(most)
    def loop(i: int) -> None:
        rng = random.Random(i)
        while (t := time.perf_counter()) < end:
            with turn: ds[i].search(*rng.choice(asks))
            done[i] += 1; ms.append((time.perf_counter() - t) * 1000)
    ts = [threading.Thread(target=loop, args=(i,)) for i in range(n)]; [t.start() for t in ts]; [t.join() for t in ts]
    ms.sort(); out.put({"at once": n, "running at most": most, "searches": sum(done), "ms": round(ms[len(ms) // 2]), "ms_95th": round(ms[int(len(ms) * 0.95)]), "before_mb": round(was), "rise_mb": round(status("VmHWM") - was, 1), "still held after_mb": round(status("VmRSS") - was, 1)})
def rebuild(corpus: str, out) -> None:
    d = contest.load("kernel")("kernel", corpus); d.run(f'drop schema "kernel__{corpus}" cascade; create schema "kernel__{corpus}"'); was = reset(); t = time.time(); d.build(); out.put({"rebuild": corpus, "seconds": round(time.time() - t, 1), "before_mb": round(was), "rise_mb": round(status("VmHWM") - was, 1)})
def new(f, *a) -> None:
    ctx = mp.get_context("spawn"); out = ctx.Queue(); p = ctx.Process(target=f, args=(*a, out)); p.start(); print(json.dumps({"corpus": a[0], **out.get(timeout=100)}), flush=True); p.join()
if __name__ == "__main__":
    verb, corpus = sys.argv[1], sys.argv[2]
    if verb == "alone": [new(alone, corpus, c, w, k) for c in ("whole", "folder", "1000", "10000") for w in words(corpus) for k in (10, 1000)]
    elif verb == "together": [new(together, corpus, int(n), int(sys.argv[4]) if len(sys.argv) > 4 else int(n)) for n in (sys.argv[3] if len(sys.argv) > 3 else "1,4,16").split(",")]
    else: new(rebuild, corpus)
