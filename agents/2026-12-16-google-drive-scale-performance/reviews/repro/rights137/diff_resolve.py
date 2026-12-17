"""Differential: PR 137 Resolution compile (resolve_rungs) vs dev's per-level resolve, random worlds.

Paths include characters below '/', '%', '_', unicode, and grants on paths that do not exist; 1-3 members;
nested groups; owner floor on and off. Compares admits() on every path of a probe set at every rung.
"""
import random, sys
sys.path.insert(0, "/tmp/claude-0/s/369549116152/scratchpad/agents/rights137/devmod")
import devgrants as D
from vfs.storage import grants as P
from vfs.storage.backends.database.rights import Resolution

SEGS = ["a", "a-b", "a.b", "a b", "a%", "_x", "é", "日本", "a!", "z", "ab", "a0"]
def rnd_path(depth):
    return "/" + "/".join(random.choice(SEGS) for _ in range(depth))
random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
bad = 0
for trial in range(3000):
    members = random.sample(["ann", "agent:x", "bob"], random.randint(1, 3))
    groups = ["group:g", "group:h", "group:k"]
    closures = {m: frozenset(random.sample(groups, random.randint(0, 3))) for m in members}
    rows = []
    seen = set()
    for _ in range(random.randint(0, 25)):
        pid = random.choice(members + groups)
        p = "/" if random.random() < 0.02 else rnd_path(random.randint(1, 4))
        if (pid, p) in seen: continue
        seen.add((pid, p))
        rows.append((pid, p, random.choice(P.GRANTABLE_LEVELS)))
    floor = random.random() < 0.8
    prs = Resolution.compile(closures, [P.GrantRow(*r) for r in rows], owner_floor=floor, pending=[])
    probes = {rnd_path(random.randint(1, 5)) for _ in range(60)} | {r[1] for r in rows} | {r[1] + "/" + random.choice(SEGS) for r in rows}
    for level in P.GRANTABLE_LEVELS:
        dv = D.resolve(closures, [D.GrantRow(*r) for r in rows], level, owner_floor=floor, pending=[])
        pv = prs.at(level)
        for path in probes:
            for owner in [None, *members, "zed"]:
                for ev in range(6):
                    a, b = dv.admits(path, owner, ev), pv.admits(path, owner, ev)
                    if a != b:
                        bad += 1
                        if bad < 5: print("MISMATCH", level, path, owner, ev, a, b, rows, closures)
        if tuple(dv.spans) != tuple(pv.spans) or tuple(dv.roots) != tuple(pv.roots):
            bad += 1
            if bad < 5: print("SPANS/ROOTS differ", level, rows, dv.roots, pv.roots)
        dr, pr = dv.ranges(), pv.ranges()
        if tuple(dr) != tuple(pr):
            bad += 1
            if bad < 5: print("RANGES differ", level, rows, closures, dr, pr)
print("trials 3000 mismatches", bad)
