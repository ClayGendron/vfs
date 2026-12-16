"""weight() vs real heap of a cached Resolution after a view has used it, at 50..10,000 grants.

Also times (op count via len) the Python compile: resolve_rungs over N grant rows.
"""

from __future__ import annotations

import gc
import random
import sys
import time
import tracemalloc

from vfs.storage.backends.database.rights import RIGHTS_CACHE, RIGHTS_CACHE_BYTES, Resolution, weight
from vfs.storage.grants import GrantRow

random.seed(1)


def rows_for(n: int, subjects: list[str]) -> list[GrantRow]:
    out = []
    for i in range(n):
        depth = 6
        segs = [f"team{random.randrange(100):03d}", *(f"dir{random.randrange(30):02d}" for _ in range(depth - 2))]
        if i % 5 == 0:
            path = "/" + "/".join(segs)
        else:
            path = "/" + "/".join(segs) + f"/file-{i:06d}-quarterly-report.md"
        level = random.choice(["read", "read", "list", "read_write"])
        out.append(GrantRow(random.choice(subjects), path, level))
    return out


for n in (50, 1_000, 10_000, 40_000):
    for members in (1, 2):
        subs = ["ann"] if members == 1 else ["ann", "agent:bot"]
        closures = {s: frozenset({"group:eng"}) for s in subs}
        rows = rows_for(n, [*subs, "group:eng"])
        gc.collect()
        tracemalloc.start()
        snap0 = tracemalloc.take_snapshot()
        t0 = time.perf_counter()
        res = Resolution.compile(closures, rows, owner_floor=True, pending=[])
        t1 = time.perf_counter()
        w = weight(res)
        # what views force over the life of the entry
        for level in ("read_write", "read", "list"):
            r = res.at(level)
            r.ranges()
            r.span_pieces()
            r.owner_road_pieces()
            r.sorted_roots()
        gc.collect()
        snap1 = tracemalloc.take_snapshot()
        tracemalloc.stop()
        real = sum(s.size_diff for s in snap1.compare_to(snap0, "filename"))
        del rows
        print(
            f"grants={n:>6} members={members} weight={w:>10} real_heap={real:>10} ratio={real / w:5.2f} "
            f"compile={1000 * (t1 - t0):7.1f}ms entries_in_64MiB_by_weight={RIGHTS_CACHE_BYTES // max(w, 1)} "
            f"by_real={RIGHTS_CACHE_BYTES // max(real, 1)} spans(read)={len(res.at('read').spans)}"
        )
print("RIGHTS_CACHE", RIGHTS_CACHE, "BYTES", RIGHTS_CACHE_BYTES)
