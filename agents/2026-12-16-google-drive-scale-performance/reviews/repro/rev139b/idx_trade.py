"""The index trade on Postgres 16: three adjacency index variants on one world, reads and writes counted.

Usage: idx_trade.py cluster <db>          adds a 2,000-node cluster of 50 edges each to <db>
       idx_trade.py measure <db> <A|B|C>  recreates the adjacency indexes as variant and measures
"""

import asyncio
import random
import sys
import time

import asyncpg

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
VARIANTS = {
    "A": ("(source_id, edge_type)", "(target_id, edge_type)", ""),
    "B": ("(source_id, edge_type, target_id)", "(target_id, edge_type, source_id)", ""),
    "C": ("(source_id, edge_type, target_id)", "(target_id, edge_type, source_id)", " INCLUDE (weight, distance)"),
}


def nb(i):
    return f"/p/nb/d{i // 1000:03d}/x{i:06d}.md"


def cl(i):
    return nb(50_000 + i)


async def cluster(db):
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}", schema="s")
    rng = random.Random(7)
    pairs = {(i, j) for i in range(2000) for j in rng.sample(range(2000), 50) if i != j}
    edges = [Edge(source=Path(cl(i)), target=Path(cl(j)), edge_type="imports", weight=1.0, distance=0.5) for i, j in sorted(pairs)]
    for s in range(0, len(edges), 10_000):
        r = await st.mkedge(edges=edges[s:s + 10_000], authority=SYSTEM)
        assert r.success, r.errors
    await st.close()


async def measure(db, variant):
    url = f"postgresql://vfs:vfs@127.0.0.1:15416/{db}"
    admin = await asyncpg.connect(url)
    fwd, rev, inc = VARIANTS[variant]
    if not WRITES_ONLY:
        await admin.execute("DROP INDEX s.ix_vfs_edges_fwd; DROP INDEX s.ix_vfs_edges_rev")
        await admin.execute(f"CREATE INDEX ix_vfs_edges_fwd ON s.vfs_edges {fwd}{inc}")
        await admin.execute(f"CREATE INDEX ix_vfs_edges_rev ON s.vfs_edges {rev}{inc}")
    await admin.execute("VACUUM ANALYZE s.vfs_edges")
    await admin.execute("VACUUM ANALYZE s.vfs_entries")
    sizes = await admin.fetch("SELECT relname, pg_relation_size(oid) FROM pg_class WHERE relname IN ('ix_vfs_edges_fwd','ix_vfs_edges_rev','uq_vfs_edges_src_tgt_type','vfs_edges') AND relnamespace = 's'::regnamespace ORDER BY 1")
    print(variant, "sizes", {r[0]: round(r[1] / 1e6, 2) for r in sizes}, flush=True)
    dbid = await admin.fetchval("SELECT oid FROM pg_database WHERE datname=$1", db)
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}", schema="s")

    async def counted(label, coro_fn):
        if WRITES_ONLY:
            await admin.execute("VACUUM s.vfs_edges")
            await admin.execute("CHECKPOINT")
        await admin.execute("SELECT pg_stat_statements_reset(0, $1, 0)", dbid)
        r = await coro_fn()
        row = await admin.fetchrow("SELECT coalesce(sum(shared_blks_hit+shared_blks_read),0) b, coalesce(sum(wal_bytes),0) w, coalesce(sum(calls),0) c FROM pg_stat_statements WHERE dbid=$1 AND query NOT LIKE '%pg_stat_statements%'", dbid)
        print(variant, label, "blocks", row["b"], "wal", int(row["w"]), "statements", row["c"], flush=True)
        return r

    orig = tm._can_use_recursive_cte
    walk_off = lambda *a: False  # noqa: E731
    g10k = Authority.of(Principal("g10k"))
    for who, auth in (() if WRITES_ONLY else (("system", SYSTEM), ("g10k", g10k))):
        for depth in (1, 2, 3):
            for method in ("outbound", "neighborhood"):
                for mode in (("stmt", "walk") if depth == 1 else ("walk",)):
                    tm._can_use_recursive_cte = orig if mode == "stmt" else walk_off
                    call = lambda: st.traverse(method=method, path=Path(cl(0)), depth=depth, limit=128, authority=auth)  # noqa: B023,E731
                    await call()
                    await counted(f"read {who} cluster {method} d{depth} {mode}", call)
        tm._can_use_recursive_cte = orig
    # writes
    up0 = await admin.fetchrow("SELECT n_tup_upd, n_tup_hot_upd FROM pg_stat_user_tables WHERE relid='s.vfs_edges'::regclass")
    files = [f"/w{int(WRITES_ONLY)}/{variant}/d{i // 100:02d}/f{i:04d}.md" for i in range(2000)]
    await counted("write 2000 files (fs edges)", lambda: st.write(entries=[Entry(path=Path(p), content="x") for p in files], parents=True, authority=SYSTEM))
    rng = random.Random(11 + 100 * int(WRITES_ONLY))
    pairs = sorted({(rng.randrange(2000), rng.randrange(2000)) for _ in range(10_500)})[:10_000]
    mk = lambda w, prov="system": st.mkedge(edges=[Edge(source=Path(cl(i)), target=Path(cl(j)), edge_type="cites", weight=w, distance=0.5) for i, j in pairs], provenance=prov, authority=SYSTEM)  # noqa: E731
    await counted("mkedge 10000 new", lambda: mk(1.0))
    await asyncio.sleep(1.5)
    a = await admin.fetchrow("SELECT n_tup_upd, n_tup_hot_upd FROM pg_stat_user_tables WHERE relid='s.vfs_edges'::regclass")
    await counted("mkedge 10000 weight change", lambda: mk(2.0))
    await asyncio.sleep(1.5)
    b = await admin.fetchrow("SELECT n_tup_upd, n_tup_hot_upd FROM pg_stat_user_tables WHERE relid='s.vfs_edges'::regclass")
    await counted("mkedge 10000 provenance change", lambda: mk(2.0, "agent"))
    await asyncio.sleep(1.5)
    c = await admin.fetchrow("SELECT n_tup_upd, n_tup_hot_upd FROM pg_stat_user_tables WHERE relid='s.vfs_edges'::regclass")
    print(variant, "weight updates", b[0] - a[0], "hot", b[1] - a[1], "| provenance updates", c[0] - b[0], "hot", c[1] - b[1], flush=True)
    await counted("rmedge 10000", lambda: st.rmedge(edges=[Edge(source=Path(cl(i)), target=Path(cl(j)), edge_type="cites") for i, j in pairs], authority=SYSTEM))
    await st.close()
    await admin.close()


WRITES_ONLY = len(sys.argv) > 4

if __name__ == "__main__":
    if sys.argv[1] == "cluster":
        asyncio.run(cluster(sys.argv[2]))
    else:
        asyncio.run(measure(sys.argv[2], sys.argv[3]))
