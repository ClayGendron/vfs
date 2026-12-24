"""Private memory each open session adds, after one small turn. Stops early where the machine runs short."""
import sys, wasiverse
W = wasiverse.Wasiverse()
def private():
    k = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/self/smaps_rollup").read().splitlines()[1:]}
    return (k["Private_Dirty"] + k["Private_Clean"]) / 1024
def free():
    return int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1]) / 1024
CODE = {"python": "print(1)", "js": "console.log(1)", "perl": 'print "1\\n"'}
for name, p, root, n in (("js", "js", False, 16), ("perl", "perl", False, 16), ("py-stdlib", "python", False, 16), ("py-all", "python", True, 4)):
    snap = wasiverse.Snapshot.load(f"{sys.argv[1]}/{name}.snap"); s = W.open_session(p, snapshot=snap, root=root); s.run(CODE[p]); s.close()
    base, live = private(), []
    for _ in range(n):
        if free() < 3000: break
        s = W.open_session(p, snapshot=snap, root=root); assert s.run(CODE[p]).exit_code == 0; live.append(s)
    held = private() - base
    for s in live: s.close()
    print(f"{name:10} {len(live):2} open: {held:7.0f} MB in all, {held/len(live):6.1f} MB each; after closing {private()-base:+.0f} MB", flush=True); del snap, live
