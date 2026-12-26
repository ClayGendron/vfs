"""The tests of a run made with ``--cov-context=test`` that reach each line another run left uncovered."""
import re, sys, coverage
data = coverage.CoverageData(sys.argv[1]); data.read()
files = {f.split("/vfs/", 1)[1]: f for f in data.measured_files() if "/src/vfs/" in f} if False else {f: f for f in data.measured_files()}
for line in open(sys.argv[2]):
    m = re.match(r"(src/vfs/\S+)\s+\d+\s+\d+\s+\d+%\s+(.*)", line)
    if not m: continue
    [f] = [f for f in files if f.endswith(m[1])]
    ctx = data.contexts_by_lineno(f)
    for part in m[2].split(", "):
        lo, _, hi = part.partition("-")
        for n in range(int(lo), int(hi or lo) + 1):
            who = sorted(c.split("|")[0] for c in ctx.get(n, []) if c)
            if who: print(m[1], n, len(who), who[:4])
