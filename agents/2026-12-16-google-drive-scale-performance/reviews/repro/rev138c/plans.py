"""Plans of the closure-reading statements at large grants tables, on one server.

Usage: python plans.py URL TOTAL_GRANTS CALLER_GRANTS GROUPS STATS(none|fresh|stale) OUT.json
Builds a schema rv138c_*, writes 4,000 files, gives ann CALLER_GRANTS grants spread over ann and GROUPS groups,
other principals the rest of TOTAL_GRANTS (bulk SQL), then captures every statement that reads the closure for
grep, glob, ls /h, ls /, search and tree as ann, and EXPLAINs each, custom and generic, second run.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from datetime import UTC, datetime

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
DIRS = 2000


def lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "ARRAY[" + ", ".join(lit(x) for x in v) + "]::text[]"
    return "'" + str(v).replace("'", "''") + "'"


def nodes(plan, above=()):
    yield plan, above
    for c in plan.get("Plans", []):
        yield from nodes(c, (*above, plan))


def summarize(plan):
    out = {"blocks": plan.get("Shared Hit Blocks", 0) + plan.get("Shared Read Blocks", 0),
           "temp": 0, "seq": [], "grants": [], "closure": [], "subplans_on_grants": 0, "entries": []}
    for n, above in nodes(plan):
        out["temp"] += n.get("Temp Written Blocks", 0) + n.get("Temp Read Blocks", 0)
        rel = n.get("Relation Name")
        if n["Node Type"] == "Seq Scan" and n.get("Actual Loops", 0) > 0:
            out["seq"].append((rel, n.get("Actual Loops"), n.get("Actual Rows")))
        if rel == "vfs_grants":
            out["grant_blocks"] = out.get("grant_blocks", 0) + n.get("Shared Hit Blocks", 0) + n.get("Shared Read Blocks", 0)
            out["grants"].append((n["Node Type"], n.get("Index Name"), n.get("Actual Loops")))
            if any(str(a.get("Subplan Name", "")).startswith("SubPlan") for a in (*above, n)):
                out["subplans_on_grants"] += 1
        if rel == "vfs_principal_closure":
            out["closure"].append((n["Node Type"], n.get("Index Name"), n.get("Actual Loops")))
        if rel == "vfs_entries":
            out["entries"].append((n["Node Type"], n.get("Index Name"), n.get("Actual Loops")))
    return out


async def explain(conn, sql, params, generic):
    mode = "force_generic_plan" if generic else "force_custom_plan"
    await conn.exec_driver_sql(f"SET plan_cache_mode = {mode}")
    await conn.exec_driver_sql("SET statement_timeout = '90s'")
    await conn.exec_driver_sql(f"PREPARE rvp AS {sql}")
    try:
        args = f"({', '.join(lit(v) for v in params)})" if params else ""
        q = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) EXECUTE rvp{args}"
        await conn.exec_driver_sql(q)
        raw = (await conn.exec_driver_sql(q)).scalar_one()
    finally:
        await conn.exec_driver_sql("DEALLOCATE rvp")
    return (json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"]


async def main(url, total, caller, groups, stats, out):
    schema = f"rv138c_{uuid.uuid4().hex[:10]}"
    eng = create_async_engine(url)
    async with eng.begin() as c:
        await c.execute(text(f'CREATE SCHEMA "{schema}"'))
    storage = PostgresStorage(url=url, schema=schema, embedder=HashEmbeddingProvider(16))
    result = {"args": [total, caller, groups, stats], "verbs": {}}
    try:
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        host = storage._host
        fq = lambda t: f'"{schema}".{t}'  # noqa: E731
        async with eng.connect() as c:
            await c.execution_options(isolation_level="AUTOCOMMIT")
            for t in ("vfs_entries", "vfs_grants", "vfs_principal_closure"):
                await c.exec_driver_sql(f"ALTER TABLE IF EXISTS {fq(t)} SET (autovacuum_enabled = false)")
        entries = [Entry(path=Path(f"/h/h{n:05d}/f{k}.txt"), content=f"needle doc {n} {k}") for n in range(DIRS) for k in range(2)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        if os.environ.get("NOREBUILD") != "1":
            assert (await storage.rebuild()).success
        gs = [f"group:q{i:03d}" for i in range(groups)]
        for g in gs:
            assert (await storage.add_member(group=g, member="ann", authority=SYSTEM)).success
        holders = ["ann", *gs]
        now = datetime.now(UTC)

        async def bulk(rows):
            async with eng.begin() as c:
                for i in range(0, len(rows), 5000):
                    chunk = rows[i:i + 5000]
                    await c.execute(text(f"INSERT INTO {fq('vfs_grants')} (principal_id, path_prefix, level, granted_by, granted_at, revision) "
                                         "SELECT p, x, l, 'system', :t, 1 FROM unnest(CAST(:ps AS text[]), CAST(:xs AS text[]), CAST(:ls AS text[])) AS u(p, x, l)"),
                                    {"t": now, "ps": [r[0] for r in chunk], "xs": [r[1] for r in chunk], "ls": [r[2] for r in chunk]})

        mine = [(holders[i % len(holders)], f"/h/h{(i * 7) % DIRS:05d}" if i < DIRS // 2 else f"/x/p{i:07d}", "read") for i in range(caller)]
        # dedupe keys
        mine = list({(p, x): (p, x, l) for p, x, l in mine}.values())
        others = [(f"o{i % 5000:05d}", f"/h/h{i % DIRS:05d}/o{i}", "read") for i in range(max(0, total - len(mine)))]
        if stats == "stale":
            await bulk(mine[: max(1, len(mine) // 100)])
            await bulk(others[: len(others) // 100])
            async with eng.connect() as c:
                await c.execution_options(isolation_level="AUTOCOMMIT")
                for t in ("vfs_entries", "vfs_grants", "vfs_principal_closure"):
                    await c.exec_driver_sql(f"ANALYZE {fq(t)}") if t != "vfs_principal_closure" or os.environ.get("BASE") != "1" else None
            await bulk(mine[max(1, len(mine) // 100):])
            await bulk(others[len(others) // 100:])
        else:
            await bulk(mine)
            await bulk(others)
            if stats == "fresh":
                async with eng.connect() as c:
                    await c.execution_options(isolation_level="AUTOCOMMIT")
                    for t in ("vfs_entries", "vfs_grants", "vfs_principal_closure"):
                        if t == "vfs_principal_closure" and os.environ.get("BASE") == "1":
                            continue
                        verb = "VACUUM ANALYZE" if os.environ.get("VACUUM") == "1" else "ANALYZE"
                        await c.exec_driver_sql(f"{verb} {fq(t)}") if t != "vfs_principal_closure" or os.environ.get("BASE") != "1" else None
        # bump the revision so no stale cache could be read (fresh process anyway)
        ann = Authority.of(Principal("ann"))
        seen = []

        def record(conn, cursor, statement, parameters, context, executemany):
            if ("vfs_principal_closure" in statement or os.environ.get("CAPTURE") == "all") and "vfs_entries" in statement and not statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
                seen.append((statement, parameters))

        event.listen(host.engine.sync_engine, "before_cursor_execute", record)
        calls = {
            "grep": lambda: storage.grep(pattern="needle", authority=ann),
            "glob": lambda: storage.glob(patterns=("/h/**",), authority=ann),
            "ls_h": lambda: storage.ls(path=Path("/h"), authority=ann),
            "ls_h_page": lambda: storage.ls(path=Path("/h"), limit=100, authority=ann),
            "ls_root": lambda: storage.ls(path=Path("/"), authority=ann),
            "search": lambda: storage.search(query="needle doc", limit=10, authority=ann),
            "tree_h": lambda: storage.tree(path=Path("/h"), max_depth=1, authority=ann),
        }
        for name, call in calls.items():
            if os.environ.get("ONLY") and name not in os.environ["ONLY"].split(","):
                continue
            seen.clear()
            r = await call()
            stmts = list(seen)
            res = {"success": r.success, "rows": len(getattr(r, "rows", []) or []), "stmts": []}
            for sql, params in stmts:
                one = {"bytes": len(sql)}
                for generic in (False, True):
                    async with host.engine.connect() as c:
                        try:
                            plan = await explain(c, sql, params, generic)
                            one["generic" if generic else "custom"] = summarize(plan)
                            if os.environ.get("RAW") == name:
                                one["raw_" + ("generic" if generic else "custom")] = plan
                                one["sql"] = sql
                                one["params"] = [str(p)[:200] for p in params]
                        except Exception as exc:  # noqa: BLE001
                            one["generic" if generic else "custom"] = {"error": str(exc)[:300]}
                res["stmts"].append(one)
            result["verbs"][name] = res
        event.remove(host.engine.sync_engine, "before_cursor_execute", record)
        async with eng.connect() as c:
            result["server"] = (await c.exec_driver_sql("show server_version")).scalar_one()
            result["grants_rows"] = (await c.exec_driver_sql(f"select count(*) from {fq('vfs_grants')}")).scalar_one()
            result["mine"] = len(mine)
    finally:
        await storage.close()
        async with eng.begin() as c:
            await c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await eng.dispose()
    json.dump(result, open(out, "w"), indent=1)


asyncio.run(main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6]))
