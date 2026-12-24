"""What one open does: read() bytes, page faults, processor time, with and without the snapshot, once warm."""
import resource, sys, time, wasiverse
def io():
    d = dict(l.split(": ") for l in open("/proc/self/io").read().splitlines()); return int(d["rchar"]) / 1e6
W = wasiverse.Wasiverse()
def show(label, fn, n=4):
    fn(); a, u0, t = io(), resource.getrusage(resource.RUSAGE_SELF), time.perf_counter()
    for _ in range(n): fn()
    el, u1 = time.perf_counter() - t, resource.getrusage(resource.RUSAGE_SELF)
    print(f"{label:34} wall {1000*el/n:7.1f} ms  user {1000*(u1.ru_utime-u0.ru_utime)/n:7.1f}  sys {1000*(u1.ru_stime-u0.ru_stime)/n:6.1f}  read {(io()-a)/n:7.1f} MB  minor faults {(u1.ru_minflt-u0.ru_minflt)//n}", flush=True)
def opened(p, **k):
    def go():
        s = W.open_session(p, **k); s.close()
    return go
for name, p, root in (("py-stdlib", "python", False), ("py-all", "python", True), ("js", "js", False), ("perl", "perl", False)):
    snap = W.load_snapshot(f"{sys.argv[1]}/{name}.snap") if hasattr(W, "load_snapshot") else wasiverse.Snapshot.load(f"{sys.argv[1]}/{name}.snap")
    show(f"{name}: open from snapshot", opened(p, snapshot=snap, root=root))
    if name != "py-all": show(f"{p}: open, no snapshot", opened(p, root=root))
