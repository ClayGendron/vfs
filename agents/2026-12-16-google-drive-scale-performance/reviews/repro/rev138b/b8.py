"""Rev138b B.8: what one grant to a group costs once its members are stored, Postgres.

usage: b8.py <members>   (fresh schema b8_<members>)
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from datetime import UTC, datetime

from sqlalchemy import event, func, insert, select, text

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seed import SYSTEM, grant_paths, who  # noqa: E402

from vfs import Entry, Path  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402
from vfs.storage.backends.database.revision import bump_revision, stamp_principals  # noqa: E402

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/rv138b_scale"
N = int(sys.argv[1])
SCHEMA = f"b8_{N}"


async def one(conn, sql):
    return (await conn.execute(text(sql))).scalar()


async def snapshot(st):
    async with st._host.engine.connect() as c:
        wal = await one(c, "select pg_current_wal_lsn() - '0/0'::pg_lsn")
        xacts = await one(c, "select xact_commit from pg_stat_database where datname = current_database()")
        ins = await one(c, f"select coalesce(sum(n_tup_ins),0) from pg_stat_user_tables where schemaname='{SCHEMA}' and relname like 'vfs_rights_%'")
        calls = await one(c, "select coalesce(sum(calls),0) from pg_stat_statements where query like '%vfs_rights_materialization%'")
    return dict(wal=int(wal), xacts=int(xacts), ins=int(ins), calls=int(calls))


async def main():
    async with DatabaseStorage(url=URL)._host.engine.begin() as c:
        await c.execute(text(f"drop schema if exists {SCHEMA} cascade"))
    st = DatabaseStorage(url=URL, schema=SCHEMA)
    host = st._host
    assert (await st.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    paths = grant_paths(1000)
    assert (await st.write(entries=[Entry(path=Path(p), content="x") for p in paths + ["/team/new.txt"]], parents=True, authority=SYSTEM)).success
    members = [f"m{k:04d}" for k in range(N)]
    async with host.session_factory() as s, s.begin():
        rev = await bump_revision(s, host.tables)
        now = datetime.now(UTC)
        rows = [dict(principal_id=m, path_prefix=p, level="read", granted_by="system", granted_at=now, revision=rev) for m in members for p in paths]
        for i in range(0, len(rows), 5000):
            await s.execute(insert(host.tables.grants), rows[i:i + 5000])
        await stamp_principals(s, host.tables, members, rev)
    for m in members:
        assert (await st.add_member(group="group:team", member=m, authority=SYSTEM)).success
    small = [f"s{k:02d}" for k in range(20)]
    for m in small:
        for i in range(5):
            assert (await st.grant(path=Path(paths[i]), principal=m, level="read", authority=SYSTEM)).success
        assert (await st.add_member(group="group:small", member=m, authority=SYSTEM)).success
    for m in members + small:
        await st.stat(path=Path("/team"), authority=who(m))
    await host.settle_rights_materialization()
    async with st._host.engine.connect() as c:
        await c.execute(text("analyze"))
    t = host.tables
    async with host.session_factory() as s:
        print(f"{N} members stored: states {(await s.execute(select(func.count()).select_from(t.caller_span_state))).scalar_one()},"
              f" spans {(await s.execute(select(func.count()).select_from(t.caller_spans))).scalar_one()},"
              f" roads {(await s.execute(select(func.count()).select_from(t.caller_roads))).scalar_one()}", flush=True)

    # one grant to the group, then every member reads once (their stamp moved), then the writer drains
    slice_rows = []
    tx_ms = []
    begun = {}

    def before(conn, cur, stmt, params, ctx, many):
        if "vfs_rights_materialization" in stmt and stmt.lstrip().upper().startswith("INSERT"):
            slice_rows.append(len(params) if many else 1)

    def on_begin(conn):
        if conn.get_execution_options().get("vfs_begin_tag", None) is not None or True:
            begun[id(conn)] = time.perf_counter()

    def on_commit(conn):
        start = begun.pop(id(conn), None)
        if start is not None and "vfs_rights_materialization" in str(conn.get_execution_options()):
            tx_ms.append(1000 * (time.perf_counter() - start))

    eng = host.engine.sync_engine
    event.listen(eng, "before_cursor_execute", before)
    event.listen(eng, "begin", on_begin)
    event.listen(eng, "commit", on_commit)
    before_snap = await snapshot(st)
    g0 = time.perf_counter()
    assert (await st.grant(path=Path("/team"), principal="group:team", level="read", authority=SYSTEM)).success
    assert (await st.grant(path=Path("/team"), principal="group:small", level="read", authority=SYSTEM)).success
    g1 = time.perf_counter()
    inline_reads = 0
    for m in members:
        r = await st.stat(path=Path("/team/new.txt"), authority=who(m))
        assert r.success and r.rows, r.errors
        inline_reads += 1
    for m in small:
        await st.stat(path=Path("/team/new.txt"), authority=who(m))
    r_end = time.perf_counter()
    await host.settle_rights_materialization()
    d_end = time.perf_counter()
    after_snap = await snapshot(st)
    for k in before_snap:
        print(f"  {k:6} {after_snap[k] - before_snap[k]:>14,}")
    print(f"  grant took {1000 * (g1 - g0):.0f} ms; {inline_reads} member reads {1000 * (r_end - g1):.0f} ms;"
          f" stored rows current again {1000 * (d_end - g1):.0f} ms after the grant")
    print(f"  writer inserts {len(slice_rows)}, largest slice {max(slice_rows) if slice_rows else 0} rows;"
          f" writer transactions timed {len(tx_ms)}, longest {max(tx_ms) if tx_ms else 0:.0f} ms")
    async with host.session_factory() as s:
        st_rows = (await s.execute(select(t.caller_span_state.c.principal_id).where(t.caller_span_state.c.principal_id.like("s%")))).all()
        print(f"  sub-threshold group members stored: {len(st_rows)}")
        print(f"  states now {(await s.execute(select(func.count()).select_from(t.caller_span_state))).scalar_one()}")
    b0 = await snapshot(st)
    r0 = time.perf_counter()
    assert (await st.rebuild()).success
    r1 = time.perf_counter()
    b1 = await snapshot(st)
    print(f"  rebuild with sweep: {1000 * (r1 - r0):.0f} ms, wal {b1['wal'] - b0['wal']:,}, xacts {b1['xacts'] - b0['xacts']:,}")
    await st.close()
    async with DatabaseStorage(url=URL)._host.engine.begin() as c:
        await c.execute(text(f"drop schema if exists {SCHEMA} cascade"))


asyncio.run(main())
