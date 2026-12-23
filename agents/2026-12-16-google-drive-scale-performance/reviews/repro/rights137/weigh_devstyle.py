"""Compare PR 137 weight() with the dev-era exact recursive size, over the same Resolution objects."""
import random, sys
from vfs.storage.backends.database.rights import RIGHTS_CACHE_BYTES, Resolution, weight
from vfs.storage.grants import GrantRow
random.seed(1)
def size(v, seen):
    if isinstance(v, tuple):
        if id(v) in seen: return 0
        seen.add(id(v)); return sys.getsizeof(v) + sum(size(i, seen) for i in v)
    return sys.getsizeof(v)
def dev_weight(res):
    held=0; seen=set()
    compiles=[r for f in (res,*res.joined()) for r in f.compiled()]
    kept=[tuple((a.owner,a.prefixes) for a in r.owner_arms) for r in compiles]
    for r,arms in zip(compiles,kept):
        for part in (r.spans,r.roots,r.holes,r.sealed,arms,r.ranges()):
            held+=size(part,seen)
    return held
def rows_for(n, subjects):
    out=[]
    for i in range(n):
        segs=[f"team{random.randrange(100):03d}", *(f"dir{random.randrange(30):02d}" for _ in range(4))]
        path="/"+"/".join(segs) if i%5==0 else "/"+"/".join(segs)+f"/file-{i:06d}-quarterly-report.md"
        out.append(GrantRow(random.choice(subjects), path, random.choice(["read","read","list","read_write"])))
    return out
for n in (5, 50, 1000):
  for members in (1,2):
    subs=["ann"] if members==1 else ["ann","agent:bot"]
    res=Resolution.compile({s: frozenset({"group:eng"}) for s in subs}, rows_for(n,[*subs,"group:eng"]), owner_floor=True, pending=[])
    w=weight(res); d=dev_weight(res)
    print(f"grants={n:>5} members={members} pr137_weight={w:>9} dev_style_weight={d:>9} ratio={w/d:4.2f} entries_fit_pr={RIGHTS_CACHE_BYTES//w} entries_fit_dev={RIGHTS_CACHE_BYTES//d}")
res=Resolution.compile({"ann": frozenset()}, [], owner_floor=True, pending=[])
print("zero grants", weight(res), dev_weight(res), RIGHTS_CACHE_BYTES//weight(res))
