"""K callers that never pause, each opening a new session from the snapshot for every call. Rate, waits, memory, cores."""
import os, sys, threading, time, wasiverse
sys.path.insert(0, os.path.dirname(__file__))
open("/proc/self/oom_score_adj", "w").write("1000")
SNAPS, name, secs = sys.argv[1], sys.argv[2], float(sys.argv[3]); KS = [int(k) for k in sys.argv[4:]]
p, root, code = {"js": ("js", False, "let s=0; for (let i=0;i<20000;i++) s+=i%7; console.log(s)"),
    "perl": ("perl", False, 'my $s=0; $s+=$_%7 for 0..20000; print "$s\\n"'),
    "py-stdlib": ("python", False, "import json\nprint(sum(i%7 for i in range(20000)))"),
    "py-all": ("python", True, "import pandas as pd\nprint(pd.Series(range(20000)).mod(7).sum())")}[name]
def mem(key="MemAvailable"): return int(next(l for l in open("/proc/meminfo") if l.startswith(key)).split()[1]) / 1024
def rss(): return int(open("/proc/self/statm").read().split()[1]) * 4096 / 1048576
W = wasiverse.Wasiverse(); snap = wasiverse.Snapshot.load(f"{SNAPS}/{name}.snap")
def one():
    s = W.open_session(p, snapshot=snap, root=root); r = s.run(code); s.close(); assert r.exit_code == 0, r.stderr
one(); base = rss(); peak = [0.0]; low = [1e9]; done_all = threading.Event()
def watch():
    while not done_all.wait(0.004):
        peak[0] = max(peak[0], rss()); m = mem(); low[0] = min(low[0], m)
        if m < 1800: print(f"{name:10} STOPPED: {m:.0f} MB left on the machine, this process at {rss():.0f} MB, with {k} callers", flush=True); os._exit(3)
k = 0; threading.Thread(target=watch, daemon=True).start()
for k in KS:
    peak[0] = 0; lat = []; end = time.perf_counter() + secs; c0, t0 = time.process_time(), time.perf_counter()
    def caller():
        while time.perf_counter() < end:
            t = time.perf_counter(); one(); lat.append((time.perf_counter() - t) * 1000)
    ts = [threading.Thread(target=caller) for _ in range(k)]; [t.start() for t in ts]; [t.join() for t in ts]
    el = time.perf_counter() - t0; lat.sort()
    print(f"{name:10} {k:3} at once: {len(lat)/el:6.1f} calls/s  p50 {lat[len(lat)//2]:6.0f}  p95 {lat[int(len(lat)*.95)]:6.0f} ms  peak +{peak[0]-base:5.0f} MB  cores {(time.process_time()-c0)/el:4.2f}", flush=True)
done_all.set()
