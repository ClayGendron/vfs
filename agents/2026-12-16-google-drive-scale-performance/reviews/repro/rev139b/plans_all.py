"""EXPLAIN (ANALYZE, BUFFERS) of every statement of a one-hop call, statement against walk, on one server.

Usage: plans_all.py <port> <db> <label> [generic]
Prints per call: blocks summed from each statement's top Buffers line, any Seq Scan on vfs_edges or vfs_entries,
temp blocks, and the RECURSIVE statement's plan file.
"""

import asyncio
import re
import sys

import asyncpg
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.postgres import PostgresStorage

OUT = "/tmp/claude-0/s/369549116152/scratchpad/agents/rev139b/plans"


async def main(port, db, label, generic):
    st = PostgresStorage(url=f"postgresql+asyncpg://vfs:vfs@127.0.0.1:{port}/{db}", schema="s")
    admin = await asyncpg.connect(f"postgresql://vfs:vfs@127.0.0.1:{port}/{db}")
    stmts = []
    event.listen(st._host.engine.sync_engine, "before_cursor_execute", lambda c, cur, s, p, ctx, m: stmts.append((s, p)))
    orig = tm._can_use_recursive_cte
    callers = {"system": Authority.system(), "g250": Authority.of(Principal("g250")), "g10k": Authority.of(Principal("g10k"))}
    for cname, auth in callers.items():
        for sname in ("leaf", "n10", "n1k", "hub"):
            for method in ("outbound", "neighborhood"):
                for mode in ("stmt", "walk"):
                    tm._can_use_recursive_cte = orig if mode == "stmt" else (lambda *a: False)
                    stmts.clear()
                    r = await st.traverse(method=method, path=Path(f"/p/{sname}.md"), limit=128, authority=auth)
                    assert r.success, r.errors
                    total, temp, seqs = 0, 0, []
                    for q, params in list(stmts):
                        if not q.lstrip().upper().startswith(("SELECT", "WITH")) or "set_config" in q:
                            continue
                        async with admin.transaction():
                            await admin.execute("SET LOCAL search_path = s, public")
                            await admin.execute("SET LOCAL jit = off")
                            await admin.execute(f"SET LOCAL plan_cache_mode = {'force_generic_plan' if generic else 'force_custom_plan'}")
                            plan = [row[0] for row in await admin.fetch("EXPLAIN (ANALYZE, BUFFERS) " + q, *params)]
                        top = next((line for line in plan if "Buffers:" in line), "")
                        total += sum(int(x) for x in re.findall(r"(?:hit|read)=(\d+)", top.split("temp")[0]))
                        temp += sum(int(x) for x in re.findall(r"written=(\d+)", top))
                        seqs += [line.strip() for line in plan if "Seq Scan on vfs_edges" in line or "Seq Scan on vfs_entries" in line]
                        if "RECURSIVE" in q:
                            with open(f"{OUT}/{label}_{cname}_{sname}_{method}_{'generic' if generic else 'custom'}.txt", "w") as f:
                                f.write("\n".join(plan))
                    print(label, "generic" if generic else "custom", cname, sname, method, mode, "stmts", len(stmts), "blocks", total, "temp", temp, "seq", seqs[:2], sep="\t", flush=True)
    tm._can_use_recursive_cte = orig
    await admin.close()
    await st.close()


asyncio.run(main(int(sys.argv[1]), sys.argv[2], sys.argv[3], len(sys.argv) > 4))
