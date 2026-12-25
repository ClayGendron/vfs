"""How often Postgres 16 seeks the entry in a partial caller's corpus aggregate, by the shape of the statement.

A schema of its own, dropped at the end. Three stores: files of one chunk, files of ten chunks, and a caller of forty
grants, whose statement reads the grants itself. The caller reads half. Each plan is taken before and after ANALYZE.
Prints, for each shape: the count of chunks, the buffers read, the doc rows met, how many joins stand above the docs
(one means that every entry is judged before a doc row is met), and the seeks of the entry by its id. No clock.
"""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import event, text
from the_amended_rules_in_memory import corpus, shipped
from what_a_partial_caller_counts_today import BOB, SYSTEM, Path, store, write


def walk(node, under=()):
    yield node, under
    for child in node.get("Plans", ()):
        yield from walk(child, (*under, node))


async def plans(storage, label):
    host, sent = storage._host, []

    def record(conn, cursor, statement, parameters, context, many):
        if "count(*)" in statement and "vfs_lex_docs" in statement:
            sent.append((statement, parameters))

    engine = host.engine.sync_engine
    for shape in ("today", "drafted", "fenced"):
        shipped()
        if shape != "today":
            corpus(shape)
        sent.clear()
        event.listen(engine, "before_cursor_execute", record)
        found = await storage.search(query="lantern", authority=BOB)
        event.remove(engine, "before_cursor_execute", record)
        shipped()
        [(statement, parameters)] = sent
        async with host.engine.connect() as conn:
            await conn.exec_driver_sql("SELECT set_config('jit', 'off', true), set_config('plan_cache_mode', 'force_custom_plan', true)")
            row = (await conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + statement, parameters)).scalar_one()
        plan = (json.loads(row) if isinstance(row, str) else row)[0]["Plan"]
        [docs] = [(n, up) for n, up in walk(plan) if n.get("Relation Name") == "vfs_lex_docs"]
        above = [n for n in docs[1] if "Join" in n["Node Type"] or n["Node Type"] == "Nested Loop"]
        seeks = sum(n["Actual Loops"] for n, _ in walk(plan) if n.get("Index Name") == "ix_vfs_entries_entry_id")
        met, spent = docs[0]["Actual Rows"] * docs[0]["Actual Loops"], plan["Shared Hit Blocks"] + plan["Shared Read Blocks"]
        print(f"  {label}, {shape}: n_docs {found.lexical_stats['n_docs']}, buffers {spent}, doc rows met {met}, joins above the docs {len(above)}, seeks of the entry by its id {seeks}")


async def one(label, files, chunks, grants):
    storage, drop = await store("postgres", None)
    try:
        folders = max(1, grants)
        body = "\n\n".join(f"lantern part {n} " + "filler words here " * 100 for n in range(chunks)) if chunks > 1 else "lantern\n"
        await write(storage, {f"/{side}/g{n % folders:02}/f{n:04}.txt": body for side in ("pub", "hid") for n in range(files)})
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        for folder in [f"/pub/g{n:02}" for n in range(grants)] or ["/pub"]:
            assert (await storage.grant(path=Path(folder), principal="bob", level="read", authority=SYSTEM)).success
        async with storage._host.engine.connect() as conn:
            for table in ("vfs_entries", "vfs_lex_docs"):
                await conn.execute(text(f"ALTER TABLE {storage._host.tables.entry.schema}.{table} SET (autovacuum_enabled = false)"))
            await conn.commit()
        assert (await storage.rebuild()).success
        async with storage._host.engine.connect() as conn:
            held = (await conn.execute(text(f"SELECT count(*), count(DISTINCT entry_id) FROM {storage._host.tables.entry.schema}.vfs_lex_docs"))).one()
        print(f"{label}: {held[1]} files, {held[0]} chunks, half readable")
        await plans(storage, "before ANALYZE")
        async with storage._host.engine.connect() as conn:
            await conn.execute(text("ANALYZE"))
            await conn.commit()
        await plans(storage, "after ANALYZE")
    finally:
        await storage.close()
        await drop()


async def main():
    await one("one chunk a file", 2000, 1, 0)
    await one("many chunks a file", 300, 10, 0)
    await one("forty grants", 1000, 1, 40)


asyncio.run(main())
