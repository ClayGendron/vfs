"""What one search takes from the shared database server, from vfs's own process, and from the network between them.

    what_a_search_takes.py cpu DESIGN,... CORPUS                 processor time of the server's process and of this one, a search
    what_a_search_takes.py network DESIGN,... CORPUS             the wait behind a link of a given delay and width
    what_a_search_takes.py words DESIGN,... w20                  1 to 20 common words, with the memory of both sides

Processor time is the kernel's own count for the process (`/proc/PID/schedstat`), so it does not hold the time a search waits. The link is a relay in a
process of its own that holds every byte back by half the round trip and by its size over the width. It has no slow start, as a warm connection has none.
"""
import json, multiprocessing as mp, queue, socket, statistics, sys, threading, time
from pathlib import Path
sys.path[:0] = [str(next(Path(__file__).resolve().parent.parent.glob("14-*")))]
import contest
CALLERS, WORDS = ("whole", "folder", "1000", "10000"), ("one common", "a rare and two common", "three common", "seven")
def link(gate: socket.socket, to: int, trip: float, width: float) -> None:
    def pass_on(a: socket.socket, b: socket.socket) -> None:
        held: queue.SimpleQueue = queue.SimpleQueue()
        def send() -> None:
            while (x := held.get())[1]: wait = x[0] - time.perf_counter(); wait > 0 and time.sleep(wait); b.sendall(x[1])
        threading.Thread(target=send, daemon=True).start(); free = 0.0
        while data := a.recv(1 << 16): free = max(free, time.perf_counter()) + len(data) * 8 / width; held.put((free + trip / 2, data))
        held.put((0, b""))
    while True:
        near, _ = gate.accept(); far = socket.create_connection(("127.0.0.1", to))
        for s in (near, far): s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        for x in ((near, far), (far, near)): threading.Thread(target=pass_on, args=x, daemon=True).start()
def ran(pid: int) -> float: return int(Path(f"/proc/{pid}/schedstat").read_text().split()[0]) / 1e6
def middle(xs: list[float]) -> float: return round(statistics.median(xs), 1)
if __name__ == "__main__":
    verb, names, corpus = sys.argv[1], sys.argv[2].split(","), sys.argv[3]
    for name in names:
        d = contest.load(name)(name, corpus); d.conn.execute("set statement_timeout = '60s'"); pid = contest.host_pid(d.server, d.run("select pg_backend_pid()")[0][0]); mix = [(c, w, k) for c in CALLERS for w in WORDS for k in (10, 1000)]
        if verb == "cpu":
            total = [0.0, 0.0, 0.0]
            for c, w, k in mix:
                a = (contest.QUERIES[w], k, *contest.callers(d, c), False); d.search(*a); R = []
                for _ in range(3): s, h, t = ran(pid), time.process_time(), time.perf_counter(); d.search(*a); R.append((ran(pid) - s, (time.process_time() - h) * 1000, (time.perf_counter() - t) * 1000))
                m = [middle(list(x)) for x in zip(*R)]; total = [x + y for x, y in zip(total, m)]; print(json.dumps({"design": name, "caller": c, "words": w, "k": k, "server_cpu_ms": m[0], "host_cpu_ms": m[1], "ms": m[2]}), flush=True)
            print(json.dumps({"design": name, "all of them": len(mix), "server_cpu_ms, mean": round(total[0] / len(mix), 1), "host_cpu_ms, mean": round(total[1] / len(mix), 1), "ms, mean": round(total[2] / len(mix), 1)}), flush=True)
        elif verb == "network":
            for label, trip, width in (("same zone: 0.5 ms, 5 Gbit/s", 0.0005, 5e9), ("same region: 1 ms, 1 Gbit/s", 0.001, 1e9), ("far: 10 ms, 1 Gbit/s", 0.010, 1e9)):
                gate = socket.create_server(("127.0.0.1", 0)); p = mp.Process(target=link, args=(gate, d.port, trip, width), daemon=True); p.start(); far = contest.load(name)(name, corpus, gate.getsockname()[1])
                for c, w, k in [(c, w, 1000) for c in CALLERS for w in ("one common", "three common", "seven")]:
                    a = (contest.QUERIES[w], k, *contest.callers(d, c), False); far.search(*a); ms = []
                    for _ in range(3): t = time.perf_counter(); far.search(*a); ms.append((time.perf_counter() - t) * 1000)
                    print(json.dumps({"design": name, "link": label, "caller": c, "words": w, "k": k, "ms": middle(ms)}), flush=True)
                p.terminate()
        else:
            for n in (1, 3, 6, 9, 12, 13, 16, 20):
                for c in ("whole", "folder", "10000"):
                    for k in (10, 1000):
                        a = ([f"w{i * 20 // n:02d}" for i in range(n)], k, *contest.callers(d, c), False); out = {"design": name, "words": n, "caller": c, "k": k}
                        try:
                            with contest.Peak(pid) as peak: got = d.search(*a)
                            t = time.perf_counter(); d.search(*a); ms = (time.perf_counter() - t) * 1000
                            print(json.dumps({**out, "ms": round(ms, 1), "server_mb": round(peak.server_mb), "host_mb": round(peak.host_mb), "answer": hash(tuple((int(x), int(y)) for x, y in got))}), flush=True)
                        except Exception as e: print(json.dumps({**out, "stopped": repr(e)[:120]}), flush=True)
