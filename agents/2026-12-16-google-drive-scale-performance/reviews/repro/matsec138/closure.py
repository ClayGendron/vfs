"""Closure fuzz: random add/remove (sequential, then concurrent from two EngineHosts) vs a from-scratch closure.
usage: closure.py <sqlite|pg> <tag> <steps>
"""

from __future__ import annotations

import asyncio
import random
import sys

from sqlalchemy import select

from vfs.authority import Authority
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
engine, tag, steps = sys.argv[1], sys.argv[2], int(sys.argv[3])
NODES = ["u1", "u2", "group:a", "group:b", "group:c", "group:d", "group:e"]


def make():
    if engine == "pg":
        return PostgresStorage(url="postgresql+asyncpg://vfs:vfs@localhost:15416/rv_matsec138", schema=f"cl_{tag}")
    return SQLiteStorage(path=f"/tmp/claude-0/s/369549116152/scratchpad/agents/matsec138/cl_{tag}.db")


async def compare(st, label):
    t = st._host.tables
    async with st._host.session_factory() as s:
        mem = [(r.principal_id, r.group_id) for r in await s.execute(select(t.memberships.c.principal_id, t.memberships.c.group_id))]
        clo = {(r.member_id, r.ancestor_id) for r in await s.execute(select(t.principal_closure.c.member_id, t.principal_closure.c.ancestor_id))}
    up: dict[str, set[str]] = {}
    for m, g in mem:
        up.setdefault(m, set()).add(g)
    truth = set()
    for start in {m for m, _ in mem}:
        seen, frontier = set(), set(up.get(start, ()))
        while frontier:
            seen |= frontier
            frontier = {g for p in frontier for g in up.get(p, ())} - seen - {start}
        truth |= {(start, g) for g in seen}
    extra, missing = clo - truth, truth - clo
    if extra or missing:
        print(f"{label}: DRIFT extra={sorted(extra)} missing={sorted(missing)} memberships={sorted(mem)}")
        return False
    return True


async def main() -> None:
    a, b = make(), make()
    rng = random.Random(11)
    # Sequential edge cases.
    seq = [
        ("add", "group:a", "u1"), ("add", "group:a", "u1"), ("add", "group:b", "group:a"), ("add", "group:c", "group:b"),
        ("add", "group:d", "group:a"), ("add", "group:c", "group:d"), ("add", "group:a", "group:c"), ("add", "group:a", "group:a"),
        ("rm", "group:c", "group:b"), ("rm", "group:c", "group:b"), ("rm", "group:zz", "u1"), ("rm", "group:c", "group:d"),
        ("add", "group:e", "u2"), ("add", "group:a", "group:e"),
    ]
    for op, g, m in seq:
        fn = a.add_member if op == "add" else a.remove_member
        r = await fn(group=g, member=m, authority=SYSTEM)
        ok = await compare(a, f"seq {op} {g}<-{m}")
        print(f"seq {op:3s} {g}<-{m}: success={r.success} errs={[e.kind.value for e in r.errors]} closure_ok={ok}")
    # Random sequential.
    bad = 0
    for i in range(steps):
        g = rng.choice([n for n in NODES if n.startswith("group:")])
        m = rng.choice([n for n in NODES if n != g])
        fn = a.add_member if rng.random() < 0.55 else a.remove_member
        await fn(group=g, member=m, authority=SYSTEM)
        bad += not await compare(a, f"rand {i}")
    print("random sequential steps", steps, "drifts", bad)
    # Concurrent: pairs of ops from two hosts at once on overlapping groups.
    bad = 0
    raised = 0
    for i in range(steps):
        ops = []
        for st in (a, b):
            g = rng.choice([n for n in NODES if n.startswith("group:")])
            m = rng.choice([n for n in NODES if n != g])
            fn = st.add_member if rng.random() < 0.55 else st.remove_member
            ops.append(fn(group=g, member=m, authority=SYSTEM))
        res = await asyncio.gather(*ops, return_exceptions=True)
        raised += sum(isinstance(x, BaseException) for x in res)
        bad += not await compare(a, f"conc {i}")
    print("concurrent pair steps", steps, "drifts", bad, "raised", raised)
    await a.close()
    await b.close()


asyncio.run(main())
