"""The failing test's own shape: which page of ls picks the leaf-name index, and what it then costs."""
import asyncio, json, sys
sys.path.insert(0, ".")
from vfs import Entry
from vfs.paths import Path
from vfs.authority import Authority
from tests.storage.test_conformance import _server_storage
from tests.support.cursor_contract import drain, paged_selects, _scans

SYSTEM = Authority.system()

async def explain(storage, sql, parameters, verbose=False):
    async with storage._host.engine.connect() as conn:
        raw = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, parameters)).scalar_one()
    plan = (raw if isinstance(raw, list) else json.loads(raw))[0]["Plan"]
    nodes = _scans(plan)
    visited = sum(n["Actual Rows"] + n.get("Rows Removed by Filter", 0) for n in nodes)
    names = "/".join(sorted(str(n.get("Index Name")).replace("ix_vfs_entries_", "") for n in nodes))
    if verbose:
        print(json.dumps(plan, indent=1)[:1800])
    return names, visited, round(plan["Total Cost"], 2)

async def main():
    async with _server_storage("VFS_TEST_POSTGRES_URL") as storage:
        table = storage._host.tables.entry.fullname
        r = await storage.write(entries=[Entry(path=Path(f"/d/f{i:05d}.txt"), content="x") for i in range(1000)], parents=True, authority=SYSTEM)
        assert r.success, r.error_message
        r = await storage.delete(paths=[Path(f"/d/f{i:05d}.txt") for i in range(900)])
        assert r.success, r.error_message
        _rows, pages = await drain(storage, storage.ls, 10, path=Path("/d"), authority=SYSTEM)
        async with storage._host.engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.exec_driver_sql(f"ALTER TABLE {table} SET (autovacuum_enabled = false)")
            await conn.exec_driver_sql(f"VACUUM (ANALYZE) {table}")
        stmts = [paged_selects(p)[0] for p in pages]
        got = [await explain(storage, s, p) for s, p in stmts]
        print("the test's shape:", got)
        wrong = [i for i, g in enumerate(got) if "live_name" in g[0]]
        if wrong:
            await explain(storage, *stmts[wrong[0]], verbose=True)
        for d in range(40):
            r = await storage.write(entries=[Entry(path=Path(f"/o/{d:03d}/g{i:05d}.txt"), content="x") for i in range(1000)], parents=True, authority=SYSTEM)
            assert r.success, r.error_message
        got = [await explain(storage, s, p) for s, p in stmts]
        print("statistics predate 40,000 later-named files elsewhere:", got)
        async with storage._host.engine.begin() as conn:
            await conn.exec_driver_sql(f"ANALYZE {table}")
        print("after ANALYZE:", [await explain(storage, s, p) for s, p in stmts])
        return bool(wrong)

asyncio.run(main())
