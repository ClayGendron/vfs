"""Inspect the production full-pass entry stamp in scratch transactions that always roll back."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fixture import checked, emit, mount, postgres
from sqlalchemy import event, select, text

from vfs.storage.backends.database import indexing

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database import DatabaseStorage

WAL = """
    WITH own AS (
        SELECT DISTINCT block.start_lsn, rel.relname, block.resource_manager, block.record_type
        FROM pg_get_wal_block_info(CAST(:low AS pg_lsn),CAST(:high AS pg_lsn),false) AS block
        JOIN pg_class rel ON rel.relfilenode=block.relfilenode
        WHERE block.xid=CAST(:xact AS xid)
        AND block.reldatabase=(SELECT oid FROM pg_database WHERE datname=current_database())
        AND (rel.oid='vfs_entries'::regclass OR rel.oid IN
            (SELECT indexrelid FROM pg_index WHERE indrelid='vfs_entries'::regclass)))
    SELECT relname, resource_manager, record_type, count(*) AS records FROM own
    GROUP BY 1,2,3 ORDER BY 1,2,3
"""


class Meter:
    def __init__(self, store: DatabaseStorage) -> None:
        self.reset()
        engine = store._host.engine.sync_engine
        if not postgres():
            event.listen(engine, "connect", self.connect)
        event.listen(engine, "before_cursor_execute", self.before, retval=True)
        event.listen(engine, "after_cursor_execute", self.after)

    def reset(self) -> None:
        self.vm_steps = 0
        self.stepping = False
        self.counts = Counter()
        self.scans = Counter()
        self.plan = Counter()

    def connect(self, dbapi: Any, _record: Any) -> None:
        dbapi.run_async(lambda db: db.set_progress_handler(self.step, 1))

    def step(self) -> int:
        if self.stepping:
            self.vm_steps += 1
        return 0

    def before(self, conn: Any, _cursor: Any, sql: str, params: Any, _ctx: Any, _many: bool) -> tuple[str, Any]:
        if not sql.startswith("UPDATE vfs_entries SET encoded="):
            return sql, params
        self.counts["statements"] += 1
        if postgres():
            return "EXPLAIN (ANALYZE, BUFFERS, WAL, TIMING OFF, FORMAT JSON) " + sql, params
        probe = conn.connection.dbapi_connection.cursor()
        probe.execute("EXPLAIN QUERY PLAN " + sql, params)
        for row in probe.fetchall():
            self.plan[row[-1]] += 1
        probe.close()
        self.stepping = True
        return sql, params

    def after(self, _conn: Any, cursor: Any, sql: str, _params: Any, _ctx: Any, _many: bool) -> None:
        if self.stepping:
            self.stepping = False
            self.counts["updated"] += cursor.rowcount
        elif sql.startswith("EXPLAIN (ANALYZE, BUFFERS, WAL"):
            value = cursor.fetchone()[0]
            if isinstance(value, str):
                value = json.loads(value)
            root = value[0]["Plan"]
            child = root["Plans"][0]
            self.counts["updated"] += child["Actual Rows"] * child["Actual Loops"]
            for node, name in ((root, "whole"), (child, "candidate")):
                for field in (
                    "WAL Records",
                    "WAL Bytes",
                    "WAL FPI",
                    "Shared Hit Blocks",
                    "Shared Read Blocks",
                    "Shared Dirtied Blocks",
                ):
                    self.counts[name + "_" + field.lower().replace(" ", "_")] += node.get(field, 0)
            pending = [child]
            while pending:
                node = pending.pop()
                pending.extend(node.get("Plans", []))
                kind = node["Node Type"]
                self.plan[kind] += 1
                if node.get("Relation Name") == "vfs_entries":
                    loops = node["Actual Loops"]
                    key = node.get("Index Name", kind)
                    self.scans[key] += loops * (node["Actual Rows"] + node.get("Rows Removed by Filter", 0))

    def report(self) -> dict:
        return {
            "counters": self.counts,
            "plan_nodes": self.plan,
            "entry_scan_rows": self.scans,
            "vm_steps": self.vm_steps,
        }


async def sample(session: AsyncSession, statement: str) -> Any:
    return (await session.execute(text(statement))).scalar_one()


async def trial(store: DatabaseStorage, meter: Meter, rows: list, width: int, epoch: int) -> dict:
    host = store._host
    entry = host.tables.entry
    meter.reset()
    async with host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        if postgres():
            xact = await sample(session, "SELECT pg_current_xact_id()::xid")
            low = await sample(session, "SELECT pg_current_wal_insert_lsn()")
        for i in range(0, len(rows), width):
            await indexing._flip_flags(
                session,
                entry,
                host.profile,
                host.parameter_budget,
                host.membership_budget,
                rows[i : i + width],
                assignments={"encoded": True},
                stamp={"indexed_epoch": epoch},
            )
        result = meter.report()
        result["input_slice"] = width
        if postgres():
            high = await sample(session, "SELECT pg_current_wal_insert_lsn()")
            stats = await session.execute(
                text("""SELECT n_tup_upd,n_tup_hot_upd,n_tup_newpage_upd
                FROM pg_stat_xact_user_tables WHERE relname='vfs_entries'""")
            )
            result["transaction"] = dict(stats.mappings().one())
        await session.rollback()
    if postgres():
        async with host.session_factory() as session:
            async with asyncio.timeout(10):
                while await sample(session, "SELECT pg_current_wal_flush_lsn()") < high:
                    await asyncio.sleep(0.10)
            records = await session.execute(text(WAL), {"low": low, "high": high, "xact": xact})
            result["records"] = [dict(row) for row in records.mappings()]
    if result["counters"]["updated"] != len(rows):
        raise ValueError(result)
    return result


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", required=True, type=Path)
    parser.add_argument("--rows", type=int, default=16345)
    parser.add_argument("--prefix", default="/cold/")
    args = parser.parse_args()
    store = mount("stamp")
    meter = Meter(store)
    try:
        checked(await store.first_touch())
        host = store._host
        await host.settle_statistics()
        entry = host.tables.entry
        fields = (entry.c.entry_id, entry.c.version)
        stmt = (
            select(*fields)
            .where(entry.c.path.startswith(args.prefix), entry.c.kind == "file", entry.c.encoded)
            .order_by(entry.c.id)
            .limit(4 * args.rows)
        )
        async with host.session_factory() as session:
            rows = [tuple(row) for row in await session.execute(stmt)]
            epoch = 1 + await sample(session, "SELECT max(epoch) FROM vfs_gram_epochs")
            if len(rows) != 4 * args.rows:
                raise ValueError(len(rows))
            indexes = (
                "SELECT count(*) FROM pg_indexes WHERE tablename='vfs_entries'"
                if postgres()
                else "SELECT count(*) FROM pragma_index_list('vfs_entries')"
            )
            result = {"rows_per_trial": args.rows, "indexes": await sample(session, indexes), "trials": []}
        for i, width in enumerate((args.rows, 256, 256, args.rows)):
            report = await trial(store, meter, rows[i * args.rows : (i + 1) * args.rows], width, epoch)
            result["trials"].append(report)
            emit(width, report["counters"], report["entry_scan_rows"])
        async with host.session_factory() as session:
            result["uncommitted_residue"] = await sample(
                session, f"SELECT count(*) FROM vfs_entries WHERE indexed_epoch={int(epoch)}"
            )
        if result["uncommitted_residue"]:
            raise ValueError("Rollback left a stamp")
        args.save.write_text(json.dumps(result, indent=2) + "\n")
    finally:
        await store.close()


if __name__ == "__main__":

    async def _bounded() -> None:
        async with asyncio.timeout(200):
            await main()

    asyncio.run(_bounded())
