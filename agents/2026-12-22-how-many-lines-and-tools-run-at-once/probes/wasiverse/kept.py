"""16 agents that each keep one session open and never pause: turns a second, waits, memory held. And Python with no snapshot."""
import sys, threading, time, wasiverse
SNAPS, secs = sys.argv[1], 3.0; W = wasiverse.Wasiverse()
def rss(): return int(open("/proc/self/statm").read().split()[1]) * 4096 / 1048576
for name, p, root, n, code in (("js", "js", False, 16, "{let s=0; for (let i=0;i<20000;i++) s+=i%7; console.log(s)}"), ("perl", "perl", False, 16, '{my $s=0; $s+=$_%7 for 0..20000; print "$s\\n"}'),
    ("py-stdlib", "python", False, 16, "import json\nprint(sum(i%7 for i in range(20000)))"), ("py-all", "python", True, 16, "import pandas as pd\nprint(pd.Series(range(20000)).mod(7).sum())")):
    snap = wasiverse.Snapshot.load(f"{SNAPS}/{name}.snap"); b = rss(); ss = [W.open_session(p, snapshot=snap, root=root) for _ in range(n)]
    for s in ss: assert s.run(code).exit_code == 0
    lat = []; end = time.perf_counter() + secs; c0, t0 = time.process_time(), time.perf_counter()
    def agent(s):
        while time.perf_counter() < end:
            t = time.perf_counter(); r = s.run(code); lat.append((time.perf_counter() - t) * 1000); assert r.exit_code == 0
    ts = [threading.Thread(target=agent, args=(s,)) for s in ss]; [t.start() for t in ts]; [t.join() for t in ts]; el = time.perf_counter() - t0; lat.sort()
    print(f"{name:10} {n} kept open: {len(lat)/el:7.1f} turns/s  p50 {lat[len(lat)//2]:5.1f}  p95 {lat[int(len(lat)*.95)]:6.1f} ms  held +{rss()-b:5.0f} MB  cores {(time.process_time()-c0)/el:4.2f}", flush=True)
    for s in ss: s.close()
    del snap, ss
