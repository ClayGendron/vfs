"""Rev138b A.2-A.4, A.6: interrupted writer and orphans, a writer straddling a revoke, the sweep under a reader
that already chose its stamp, and queue overflow.

usage: probe_b.py <sqlite|pg> <tag>
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from sqlalchemy import func, select, text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_a as A  # noqa: E402  (main() of probe_a is guarded below)

from vfs.authority import Authority, Principal  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage.backends.database import engine as engine_module  # noqa: E402
from vfs.storage.backends.database import rights as rights_module  # noqa: E402

SYSTEM = A.SYSTEM
U = Authority.of(Principal("u"))
logging.basicConfig(level=logging.WARNING, format="LOG %(levelname)s %(name)s: %(message)s")


async def counts(st):
    t = st._host.tables
    async with st._host.session_factory() as s:
        state = (await s.execute(select(t.caller_span_state.c.principal_id, t.caller_span_state.c.stamp))).all()
        spans = (await s.execute(select(t.caller_spans.c.stamp, func.count()).group_by(t.caller_spans.c.stamp))).all()
        roads = (await s.execute(select(t.caller_roads.c.stamp, func.count()).group_by(t.caller_roads.c.stamp))).all()
    return sorted(state), sorted(spans), sorted(roads)


async def part_interrupt(a, b):
    print("== A.2 interrupted writer")
    host = a._host
    real = host._commit_rights_slice
    n = [0]

    async def failing(work):
        n[0] += 1
        if n[0] == 3:
            raise OSError("simulated loss of the connection between slices")
        await real(work)

    host._commit_rights_slice = failing
    await a.ls(path=Path("/shares"), authority=U)
    await host.settle_rights_materialization()
    print("after interrupted write  state/spans/roads by stamp:", await counts(a))
    host._commit_rights_slice = real
    assert (await b.grant(path=Path("/hidden/h05.txt"), principal="u", level="read", authority=SYSTEM)).success
    await a.ls(path=Path("/shares"), authority=U)
    await host.settle_rights_materialization()
    print("after grant + new stamp  :", await counts(a))
    assert (await b.rebuild()).success
    print("after rebuild sweep      :", await counts(a))
    print("   (spans of a stamp with no state row are orphans; the sweep reads only state rows)")


async def part_straddle(a, b, d):
    print("== A.3 a writer that resolved before a revoke commits after it")
    host = d._host
    gate = asyncio.Event()
    real = engine_module.materialize_caller

    async def slow(*args, **kw):
        await gate.wait()
        return await real(*args, **kw)

    engine_module.materialize_caller = slow
    assert (await b.grant(path=Path("/hidden/h06.txt"), principal="u", level="read", authority=SYSTEM)).success
    d._rights._cached.clear()
    await d.ls(path=Path("/shares"), authority=U)  # queues u at stamp S on host d, parked at the gate
    await asyncio.sleep(0.3)
    assert (await b.revoke(path=Path("/shares/s001/doc.txt"), principal="u", authority=SYSTEM)).success
    engine_module.materialize_caller = real
    await a.ls(path=Path("/shares"), authority=U)
    await a._host.settle_rights_materialization()  # writes the post-revoke stamp S'
    gate.set()
    await host.settle_rights_materialization()  # the parked writer now writes S, after S'
    print("state rows:", (await counts(a))[0])
    got = await A.answers(a, U)
    want = await A.answers(A_ORACLE, U)
    bad = A.diff(got, want)
    print("parity after straddle: mismatches =", len(bad), bad[:3])


async def part_sweep_race(a, b, d):
    print("== A.4 the sweep under a reader that already chose its stamp")
    await a.ls(path=Path("/shares"), authority=U)
    await a._host.settle_rights_materialization()
    before_ls = await a.ls(path=Path("/shares"), authority=U)
    before_grep = await a.grep(pattern="needle", globs=("/shares/**",), authority=U)
    print("stored stamp in use:", (await counts(a))[0])
    real_prepare = rights_module.Visibility.prepare
    armed = [True]
    seen = {}

    async def racing_prepare(self, session):
        if armed[0] and self.materialized is not None:
            armed[0] = False
            seen["stamp"] = self.materialized.stamp
            assert (await b.grant(path=Path("/hidden/h07.txt"), principal="u", level="read", authority=SYSTEM)).success
            d._rights._cached.clear()
            await d.ls(path=Path("/shares"), authority=U)
            await d._host.settle_rights_materialization()
            assert (await d.rebuild()).success
            seen["after_sweep"] = await counts(d)
        return await real_prepare(self, session)

    rights_module.Visibility.prepare = racing_prepare
    for label, call, before in [
        ("ls /shares", lambda: a.ls(path=Path("/shares"), authority=U), before_ls),
        ("grep needle", lambda: a.grep(pattern="needle", globs=("/shares/**",), authority=U), before_grep),
    ]:
        armed[0] = True
        seen.clear()
        r = await call()
        print(f"  {label}: reader stamp {seen.get('stamp')}, rows before {len(before.rows)}, rows during race {len(r.rows)},"
              f" success {r.success}, errors {[e.kind.value for e in r.errors]}")
        print("     store after the sweep ran inside the read:", seen.get("after_sweep"))
    rights_module.Visibility.prepare = real_prepare


async def part_queue(a, b):
    print("== A.6 queue overflow")
    host = b._host
    for k in range(300):
        assert (await b.add_member(group="group:big", member=f"q{k:03d}", authority=SYSTEM)).success
    for i in range(40):
        assert (await b.grant(path=Path(f"/shares/s{i:03d}/doc.txt"), principal="group:big", level="read", authority=SYSTEM)).success
    peaks = []
    real_req = a._host.request_rights_materialization

    def spy(*x, **k):
        real_req(*x, **k)
        peaks.append(len(a._host._rights_mat_queue))

    a._host.request_rights_materialization = spy
    await asyncio.gather(*(a.stat(path=Path("/shares"), authority=Authority.of(Principal(f"q{k:03d}"))) for k in range(300)))
    await a._host.settle_rights_materialization()
    t = host.tables
    async with host.session_factory() as s:
        n = (await s.execute(select(func.count()).select_from(t.caller_span_state).where(t.caller_span_state.c.principal_id.like("q%")))).scalar_one()
    print(f"300 callers read once: requests {len(peaks)}, peak queue {max(peaks)}, stored after settle {n}")
    await asyncio.gather(*(a.stat(path=Path("/shares"), authority=Authority.of(Principal(f"q{k:03d}"))) for k in range(300)))
    await a._host.settle_rights_materialization()
    async with host.session_factory() as s:
        n = (await s.execute(select(func.count()).select_from(t.caller_span_state).where(t.caller_span_state.c.principal_id.like("q%")))).scalar_one()
        sp = (await s.execute(select(func.count()).select_from(t.caller_spans))).scalar_one()
    print(f"after a second read each: stored {n}; span rows in table {sp}")


async def main():
    global A_ORACLE
    a, b, c, d = (A.make(f"pb_{A.TAG}") for _ in range(4))
    c._rights = None
    c._host.request_rights_materialization = lambda *x, **k: None
    A_ORACLE = c
    await A.seed(b, A.corpus(False))
    await part_interrupt(a, b)
    await part_straddle(a, b, d)
    await part_sweep_race(a, b, d)
    await part_queue(a, b)
    for st in (a, b, c, d):
        await st.close()


A_ORACLE = None
asyncio.run(main())
