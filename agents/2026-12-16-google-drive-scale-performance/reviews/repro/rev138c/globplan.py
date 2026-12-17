"""EXPLAIN the statements of glob_team_scoped / glob_all_headers_paged for u0003 on a clone of a bench template.

Usage: python globplan.py SCHEMA_VERSION OUT.json  (run with the interpreter of the matching head)
"""

from __future__ import annotations

import asyncio
import json
import sys

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.pattern_matching.glob import ScopeChannel
from vfs.storage.backends.postgres import PostgresStorage

ADMIN = "postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs"


def nodes(p):
    yield p
    for c in p.get("Plans", []):
        yield from nodes(c)


async def main(version: str, out: str) -> None:
    db = f"rv138c_s{version}"
    admin = create_async_engine(ADMIN, isolation_level="AUTOCOMMIT")
    async with admin.connect() as c:
        await c.execute(text(f'DROP DATABASE IF EXISTS "{db}"'))
        await c.execute(text(f'CREATE DATABASE "{db}" TEMPLATE "vfs_bench_tpl_small_s{version}"'))
    url = f"postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/{db}"
    storage = PostgresStorage(url=url)
    res = {}
    try:
        who = Authority.of(Principal("u0003"))
        seen: list = []
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute",
                     lambda conn, cur, st, params, ctx, many: seen.append((st, params)))
        calls = {
            "team_scoped": lambda: storage.glob(patterns=("**/*.c",), scope=ScopeChannel(roots=(Path("/teams/team-003"),), arms=("**",)), authority=who),
            "headers_paged": lambda: storage.glob(patterns=("/**/*.h",), limit=50, authority=who),
        }
        for name, call in calls.items():
            await call()
            seen.clear()
            r = await call()
            stmts = [(s, p) for s, p in seen if "vfs_entries" in s]
            res[name] = {"rows": len(r.rows), "stmts": []}
            eng = create_async_engine(url)
            for sql, params in stmts:
                async with eng.connect() as c:
                    try:
                        raw = (await c.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params)).scalar_one()
                        plan = (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]
                        b = plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0)
                        shape = [(n["Node Type"], n.get("Relation Name"), n.get("Index Name"), n.get("Actual Loops"),
                                  n.get("Shared Hit Blocks", 0) + n.get("Shared Read Blocks", 0)) for n in nodes(plan) if n.get("Relation Name") or n.get("Index Name")]
                        res[name]["stmts"].append({"blocks": b, "shape": shape, "sql": sql[:300]})
                    except Exception as exc:  # noqa: BLE001
                        res[name]["stmts"].append({"error": str(exc)[:200]})
            await eng.dispose()
        async with admin.connect() as c:
            pass
        e2 = create_async_engine(url)
        async with e2.connect() as c:
            res["sizes"] = (await c.exec_driver_sql("select relname, reltuples::bigint, relpages from pg_class where relname in ('vfs_entries','ix_vfs_entries_owner_id','vfs_grants','ix_vfs_entries_live_path') order by 1")).all()
            res["sizes"] = [list(x) for x in res["sizes"]]
        await e2.dispose()
    finally:
        await storage.close()
        async with admin.connect() as c:
            await c.execute(text(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)'))
        await admin.dispose()
    json.dump(res, open(out, "w"), indent=1, default=str)


asyncio.run(main(sys.argv[1], sys.argv[2]))
