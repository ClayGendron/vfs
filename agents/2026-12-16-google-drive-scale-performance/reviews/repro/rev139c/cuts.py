"""Cut each traverse at every deadline read; an answer not flagged at the wall must be whole and right.

Usage: cuts.py <seed> <calls>   (SQLite). For each cut: unflagged -> nodes equal the uncut answer's and every
selected edge among the nodes is present; flagged -> nodes admitted and no edge outside the true edges.
"""

from __future__ import annotations

import asyncio
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))
import world as W  # noqa: E402

from vfs import deadline as deadline_module  # noqa: E402
from vfs.offload import at_the_wall  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage.backends.memory import InMemoryStorage  # noqa: E402


class Late:
    def __init__(self, n):
        self.n, self.reads = n, 0

    def __call__(self):
        self.reads += 1
        return 0.0 if self.reads < self.n else 1e9


async def run(seed, ncalls):
    rng = random.Random(seed)
    storage = InMemoryStorage()
    st = Counter()
    orig = deadline_module.monotonic
    try:
        await W.build(storage, rng)
        ents = await W.live_entries(storage)
        allp = [r[0] for r in ents]
        raw = [e for e in await W.raw_edges(storage) if e[2] != "fs"]
        callers = W.callers()
        for _ in range(ncalls):
            cname = rng.choice(list(callers))
            auth = callers[cname]
            method = rng.choice(("outbound", "inbound", "neighborhood", "meet"))
            seeds = rng.sample(allp, rng.choice((1, 2, 3)))
            if raw and rng.random() < 0.5:
                a, b, *_ = rng.choice(raw)
                seeds = list(dict.fromkeys([a, b] + seeds))
            kw = dict(method=method, paths=[Path(p) for p in seeds], depth=rng.choice((1, 2, 3, None)),
                      limit=rng.choice((None, 2, 10)), authority=auth)
            deadline_module.monotonic = lambda: 0.0
            whole = await storage.traverse(**kw)
            wnodes = [(str(n.path), n.depth) for n in whole.nodes]
            n = 2
            while True:
                clock = Late(n)
                deadline_module.monotonic = clock
                ans = await storage.traverse(**kw)
                if clock.reads < n:
                    break
                n += 1
                st["cuts"] += 1
                walled = any(at_the_wall(e) for e in ans.errors)
                nodes = {str(x.path) for x in ans.nodes}
                got = {(str(e.source), e.type, str(e.target)) for e in ans.edges}
                true = {(a, t, b) for a, b, t, *_ in raw if a in nodes and b in nodes}
                if not got <= true:
                    st["wrong_edge"] += 1
                    print("WRONG-EDGE", cname, kw["method"], got - true, flush=True)
                if not walled:
                    st["unflagged"] += 1
                    if [(str(x.path), x.depth) for x in ans.nodes] != wnodes or got != true:
                        st["unflagged_bad"] += 1
                        print("UNFLAGGED-BAD", cname, kw["method"], n, true - got, flush=True)
                else:
                    st["walled"] += 1
                    if got != true:
                        st["walled_missing_edges"] += 1
        print(dict(st), flush=True)
    finally:
        deadline_module.monotonic = orig
        await storage.close()


asyncio.run(run(int(sys.argv[1]), int(sys.argv[2])))
