"""Probe the current maintenance path in fresh, disposable mounts on both engines."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import resource
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from contextlib import ExitStack, asynccontextmanager, nullcontext
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import asyncpg
import corpus
from sqlalchemy import URL, event, func, select
from tests.support.database_helpers import writer_engine
from tests.support.statements import is_statistics_statement

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path as VPath
from vfs.results import Maintenance
from vfs.storage.backends.database import DatabaseStorage, indexing, lexical, maintenance
from vfs.storage.ranking import PageRank, Ranker, Signal

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

SYSTEM = Authority.system()
PHASES = {
    maintenance: [
        "_render_step",
        "_chunk_pass",
        "publish_epoch",
        "publish_delta",
        "reclaim_epochs",
        "collect_segment_drift",
        "collect_edge_drift",
        "collect_flag_drift",
        "_signal_phase",
        "collect_graph",
    ],
    indexing: ["_post_epoch", "build_lexical_epoch", "build_lexical_delta"],
    lexical: ["_fed", "_drained"],
}
WORDS = [corpus.VOCAB[corpus._perm[r]] for r in (4992, 4874, 4725, 1500, 400)]
PATTERNS = [*WORDS, corpus.IDENTS[17], corpus.IDENTS[311], "was", r"parse_entry_9\d\d", "score(Query|Handle)[0-9]+"]
ENGINE = "sqlite"
SIDES = ("collect_segment_drift", "collect_edge_drift", "collect_flag_drift", "_signal_phase")


def emit(label: str, **fields: Any) -> None:
    sys.stdout.write(json.dumps({"engine": ENGINE, "label": label, **fields}) + "\n")
    sys.stdout.flush()


def rss_kib() -> int:
    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") // 1024


class Peak:
    def __init__(self) -> None:
        self.entry = self.peak = rss_kib()
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.thread.start()

    def sample(self) -> None:
        while not self.done.wait(0.01):
            self.peak = max(self.peak, rss_kib())

    def finish(self) -> list[int]:
        self.done.set()
        self.thread.join()
        return [self.entry, max(self.peak, rss_kib())]


class Meter:
    """Track adapter invocations and raw COPYs. Sample engine work independently on refresh."""

    def __init__(self, storage: DatabaseStorage, hooks: ExitStack) -> None:
        self.storage = storage
        self.active = False
        self.lib = None
        self.stats = Counter()
        self.times = Counter()
        self.samples = {}
        self.detail = False
        self.diagnose = False
        if ENGINE == "sqlite":
            self.lib = ctypes.CDLL("libsqlite3.so.0")
            self.lib.bench_visits.restype = self.lib.bench_statements.restype = ctypes.c_int64
        else:
            copy = asyncpg.Connection.copy_records_to_table

            async def copied(conn: asyncpg.Connection, *args: Any, **kwargs: Any) -> Any:
                if self.active:
                    self.stats["copy"] += 1
                return await copy(conn, *args, **kwargs)

            hooks.enter_context(patch.object(asyncpg.Connection, "copy_records_to_table", copied))
            event.listen(storage.engine.sync_engine, "before_cursor_execute", self.record_plan)
        event.listen(storage.engine.sync_engine, "after_cursor_execute", self.account)
        for module, names in PHASES.items():
            for name in names:
                hooks.enter_context(patch.object(module, name, self.timed(getattr(module, name), name)))

    def timed(self, fn: Callable[..., Awaitable[Any]], name: str) -> Callable[..., Awaitable[Any]]:
        async def phase(*args: Any, **kwargs: Any) -> Any:
            if not self.active:
                return await fn(*args, **kwargs)
            peak = Peak() if self.detail and name in SIDES else None
            start = time.perf_counter()
            try:
                result = await fn(*args, **kwargs)
            finally:
                self.times[name] += time.perf_counter() - start
                if peak:
                    self.samples[name] = peak.finish()
            if name == "_post_epoch":
                self.stats["files_posted"] += len(result)
            if name == "_fed":
                self.stats["lexical_docs"] += result
            return result

        return phase

    def record_plan(self, conn: Any, cursor: Any, sql: str, parameters: Any, context: Any, many: bool) -> None:
        if not (self.active and self.diagnose) or many or "vfs_entries" not in sql:
            return
        if not sql.startswith(("SELECT", "UPDATE", "DELETE", "WITH")):
            return
        probe = conn.connection.dbapi_connection.cursor()
        probe.execute("EXPLAIN (FORMAT JSON) " + sql, parameters)
        value = probe.fetchone()[0]
        probe.close()
        if isinstance(value, str):
            value = json.loads(value)
        root = value[0]["Plan"]
        nodes = [root]
        for node in nodes:
            nodes.extend(node.get("Plans", []))
        scans = [
            node.get("Index Name", node["Node Type"])
            for node in nodes
            if node.get("Relation Name") == "vfs_entries" and "Scan" in node["Node Type"]
        ]
        if scans:
            schema = self.storage._host.tables.entry.schema
            table_sql = sql.replace(schema + ".", "") if schema else sql
            emit("plan", sql=table_sql[:110], binds=len(parameters), plans=scans)

    def account(self, conn: Any, cursor: Any, sql: str, parameters: Any, context: Any, many: bool) -> None:
        if not self.active:
            return
        key = "planner" if is_statistics_statement(sql) else "adapter"
        self.stats[key] += 1
        if sql.startswith("DELETE"):
            self.stats["deleted"] += cursor.rowcount
        if not sql.startswith("SELECT") or context._is_server_side:
            return
        if "vfs_grams_posting_list" in sql:
            prefix = "gram" if ".postings" in sql else "meta"
        elif "vfs_lex_postings" in sql:
            prefix = "block"
        elif "vfs_lex_df" in sql:
            prefix = "summary"
        else:
            return
        self.stats[prefix + "_rows"] += len(cursor._rows)
        self.stats[prefix + "_bytes"] += sum(
            len(v) for r in cursor._rows for v in r if isinstance(v, (bytes, memoryview))
        )

    async def snapshot(self) -> Counter[str]:
        """Flush the single worker connection, then sample schema counters in a fresh transaction."""
        schema = self.storage._host.tables.entry.schema
        async with self.storage._host.engine.begin() as conn:
            await conn.exec_driver_sql("SELECT pg_stat_force_next_flush()")
        async with self.storage._host.engine.connect() as conn:
            rows = await conn.exec_driver_sql(
                "SELECT t.relname, t.seq_tup_read, coalesce(t.idx_tup_fetch,0), "
                "coalesce((SELECT sum(i.idx_tup_read) FROM pg_stat_user_indexes i WHERE i.relid=t.relid),0) "
                "FROM pg_stat_user_tables t WHERE t.schemaname=$1",
                (schema,),
            )
            counts = Counter()
            for name, seq, heap, idx in rows:
                counts["seq_" + name] = seq
                counts["idx_" + name] = int(idx)
                counts["heap"] += seq + heap
                counts["visits"] += seq + int(idx)
            return counts

    async def measure(
        self, label: str, task: Awaitable[Any], *, visits: bool = False, detail: bool = False, **fields: Any
    ) -> Any:
        await self.storage._host.settle_statistics()
        self.stats.clear()
        self.times.clear()
        self.samples.clear()
        self.detail = detail
        self.diagnose = detail and visits
        if self.lib:
            self.lib.bench_visits()
            self.lib.bench_statements()
        before = await self.snapshot() if visits and not self.lib else None
        self.active = True
        start = time.perf_counter()
        try:
            answer = await task
            elapsed = time.perf_counter() - start
            await self.storage._host.settle_statistics()
        finally:
            self.active = False
        if before is not None:
            self.stats.update(await self.snapshot() - before)
        if self.lib:
            self.stats["visits"] = self.lib.bench_visits()
            self.stats["profile_events"] = self.lib.bench_statements()
        assert answer.success, answer.errors
        if hasattr(answer, "rows"):
            self.stats["results"] = len(answer.rows)
        timed = {k: round(v, 5) for k, v in self.times.items()}
        if self.samples:
            fields["side_entry_peak_kib"] = self.samples
        emit(
            label,
            **fields,
            **self.stats,
            phase_seconds=timed,
            seconds=round(elapsed, 5),
            rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            warnings=[str(e.message) for e in answer.errors],
        )
        return answer


@asynccontextmanager
async def fixture(signal: bool = False) -> AsyncIterator[tuple[DatabaseStorage, Meter]]:
    with tempfile.TemporaryDirectory() as temp:
        conn = None
        if ENGINE == "postgres":
            schema = "bench_" + uuid.uuid4().hex
            conn = await asyncpg.connect(database="idx")
            await conn.execute(f"CREATE SCHEMA {schema}")
            url = URL.create(
                "postgresql+asyncpg",
                username=os.environ["PGUSER"],
                host=os.environ["PGHOST"],
                port=int(os.environ["PGPORT"]),
                database="idx",
            )
        else:
            url = f"sqlite+aiosqlite:///{Path(temp) / 'study.db'}"
            schema = None
        ranker = Ranker(signals=(Signal("links", measure=PageRank()),)) if signal else None
        store = DatabaseStorage(url=url, schema=schema, ranker=ranker)
        try:
            refused = await store._host.ensure_ready()
            assert refused is None, refused
            with ExitStack() as stack:
                yield store, Meter(store, stack)
        finally:
            await store.close()
            if conn:
                await conn.execute(f"DROP SCHEMA {schema} CASCADE")
                await conn.close()


async def write(store: DatabaseStorage, pairs: list[tuple[str, str]]) -> Any:
    items = [Entry(path=VPath(p), content=c) for p, c in pairs]
    result = await store.write(entries=items, parents=True, authority=SYSTEM)
    assert result.success, result.errors
    return result


async def counters(store: DatabaseStorage, meter: Meter) -> None:
    """Calibrate the visit meter against a point seek and a forced predicate scan, including statement reuse."""
    schema = store._host.tables.entry.schema
    table = f"{schema}.sample" if schema else "sample"
    async with writer_engine(store._host.engine).begin() as conn:
        await conn.exec_driver_sql(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, bucket INTEGER)")
        await conn.exec_driver_sql(f"""
            WITH RECURSIVE g(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM g WHERE i<999)
            INSERT INTO {table} SELECT i, i%3 FROM g""")
        await conn.exec_driver_sql(f"ANALYZE {table}")

    async def probe(predicate: str) -> Maintenance:
        async with store._host.engine.connect() as conn:
            result = await conn.exec_driver_sql(f"SELECT id FROM {table} WHERE {predicate}")
            meter.stats["selected"] = len(result.all())
        return Maintenance(ops=("rebuild",))

    await meter.measure("warm", probe("id=-1"), visits=True)
    for trial in (1, 2):
        await meter.measure("control", probe("id=-1"), visits=True, trial=trial)
        await meter.measure("seek", probe("id=8"), visits=True, trial=trial)
        await meter.measure("filter", probe("bucket=2"), visits=True, trial=trial)


async def fill(store: DatabaseStorage, n: int, wide: bool, rev: int = 0) -> None:
    batch = []
    source = (
        corpus.generate(n, salt=rev)
        if wide
        else ((corpus.path_for(i), f"amber lantern violet record number {i} rev {rev}\n") for i in range(n))
    )
    for pair in source:
        batch.append(pair)
        if len(batch) == 2000:
            await write(store, batch)
            batch.clear()
    if batch:
        await write(store, batch)


async def sizes(store: DatabaseStorage, label: str, *, space: bool = False) -> None:
    t = store._host.tables
    result = {}
    async with store._host.engine.connect() as c:
        for table in (t.chunks, *t.epoch_scoped()):
            result[table.name] = (await c.execute(select(func.count()).select_from(table))).scalar_one()
        result["gram_bytes"] = (await c.execute(select(func.sum(t.posting_list.c.byte_size)))).scalar_one()
        result["chunks_in_stats"] = (await c.execute(select(func.sum(t.lex_stats.c.n_docs)))).scalar_one()
        if space and ENGINE == "postgres":
            allocated = await c.exec_driver_sql(
                "SELECT SUM(pg_total_relation_size(c.oid))::bigint FROM pg_class c "
                "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=$1 AND c.relkind='r'",
                (t.entry.schema,),
            )
            result["relations_bytes"] = allocated.scalar_one()
        elif space:
            db = Path(str(c.engine.url.database))
            wal = db.with_name(db.name + "-wal")
            result["main_bytes"] = db.stat().st_size
            result["wal_bytes"] = wal.stat().st_size if wal.exists() else 0
    emit(label, **result)


async def builds(store: DatabaseStorage, meter: Meter, n: int, wide: bool) -> None:
    start = time.perf_counter()
    await fill(store, n, wide)
    if not wide:
        elapsed = time.perf_counter() - start
        emit("fill", n=n, seconds=round(elapsed, 5), rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        await sizes(store, "written", space=True)
    await meter.measure("cold", store.rebuild(), n=n, wide=wide, detail=not wide)
    await sizes(store, "base", space=not wide)
    await meter.measure("clean", store.rebuild(), n=n, detail=not wide)
    if wide and n == 10000:
        await greps(store, meter, 0)
        await fill(store, n // 20, wide, 1)
        await greps(store, meter, n // 20)
        await meter.measure("stale_refresh", store.refresh())
        await greps(store, meter, 0)
    else:
        await fill(store, 1, wide, 1)
    await meter.measure("fold_or_dirty", store.rebuild(), n=n, detail=not wide)
    await sizes(store, "folded", space=not wide)


async def greps(store: DatabaseStorage, meter: Meter, dirty: int) -> None:
    for i, pattern in enumerate(PATTERNS):
        await meter.measure(
            "suite",
            store.grep(pattern=pattern, fixed_strings=i in (5, 6), authority=SYSTEM),
            dirty=dirty,
            pattern=pattern,
        )


async def fanout(store: DatabaseStorage, meter: Meter) -> None:
    author = Authority.of(Principal("writer"))
    for i in range(97):
        task = store.write(entries=[Entry(path=VPath("/f.txt"), content=f"lantern amber {i}")], authority=author)
        if i in (1, 49, 96):
            await meter.measure("overwrite", task, deltas=i - 1)
        else:
            answer = await task
            assert answer.success, answer.errors
        result = await (store.refresh() if i else store.rebuild())
        assert result.success, result.errors
        if i in (0, 1, 12, 32, 48, 64, 96):
            await sizes(store, f"live_{i}")
            await meter.measure("grep", store.grep(pattern="lantern", authority=SYSTEM), deltas=i)
            await meter.measure("search", store.search(query="lantern", authority=SYSTEM), deltas=i)
    await meter.measure("fold", store.rebuild())
    await sizes(store, "folded")
    await meter.measure("grep", store.grep(pattern="lantern", authority=SYSTEM), deltas=0)
    await meter.measure("search", store.search(query="lantern", authority=SYSTEM), deltas=0)


async def inversion(store: DatabaseStorage, meter: Meter) -> None:
    # Two equal-length candidates. Many retired amber-only chunks in the base.
    await write(
        store,
        [("/a.txt", "amber"), ("/b.txt", "violet"), ("/c.txt", "violet")]
        + [(f"/old{i}.txt", "amber") for i in range(5)],
    )
    await meter.measure("old", store.rebuild())
    await write(store, [(f"/old{i}.txt", "green") for i in range(5)])
    for stage, task in (("delta", store.refresh), ("clean", store.rebuild)):
        await meter.measure(stage, task())
        await sizes(store, stage + "_rows")
        result = await store.search(query="amber violet", authority=SYSTEM)
        grep = await store.grep(pattern="amber", authority=SYSTEM)
        assert result.success and grep.success
        emit(
            stage + "_ranking",
            rank=[(str(r.path), r.score) for r in result.rows],
            grep=[str(r.path) for r in grep.rows],
            warnings=[e.message for e in result.errors],
        )


async def refresh(store: DatabaseStorage, meter: Meter, n: int, mode: str) -> None:
    """Start with a real base for every file being rewritten, then pad the four indexed tables."""
    dirty = 2500
    assert n >= dirty
    await fill(store, dirty, False)
    assert (await store.rebuild()).success
    t = store._host.tables
    filler = n - dirty
    pg = ENGINE == "postgres"
    if pg:
        source = f"SELECT i, lpad(to_hex(i),32,'0')::uuid AS k FROM generate_series(1,{filler}) g(i)"
    else:
        source = f"""WITH RECURSIVE g(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM g WHERE i<{filler})
                     SELECT i, CAST(printf('%016d',i) AS BLOB) AS k FROM g WHERE i<={filler}"""
    async with writer_engine(store._host.engine).begin() as c:
        if pg:
            await c.exec_driver_sql(f"SET LOCAL search_path TO {t.entry.schema}, public")
        await c.exec_driver_sql(f"""
            INSERT INTO vfs_entries(entry_id,path,name,kind,version,body_version,lines,size_bytes,
                                    chunked,encoded,indexable,indexed_epoch,source,everyone_level)
            SELECT k,'/z'||i,'z'||i,'file',1,1,1,6,true,true,true,1,'text',2 FROM ({source}) p""")
        await c.exec_driver_sql("""INSERT INTO vfs_content(entry_id,created_at,content)
                                   SELECT entry_id,CURRENT_TIMESTAMP,'filler' FROM vfs_entries WHERE name LIKE 'z%'""")
        await c.exec_driver_sql("""INSERT INTO vfs_chunks(entry_id,chunk_index,line_start,line_end,encoded,content)
                                   SELECT entry_id,0,1,1,true,'filler' FROM vfs_entries WHERE name LIKE 'z%'""")
        await c.exec_driver_sql("""INSERT INTO vfs_lex_docs(epoch,chunk_id,entry_id,dl)
                                   SELECT 1,id,entry_id,1 FROM vfs_chunks WHERE content='filler'""")
        for table in ("vfs_entries", "vfs_chunks", "vfs_content", "vfs_lex_docs"):
            await c.exec_driver_sql(f"ANALYZE {table}")
    await fill(store, dirty, False, 1)
    await sizes(store, "padded")
    flip = indexing._flip_flags

    async def pages(
        session: Any,
        entry: Any,
        profile: Any,
        parameter_budget: int,
        membership_budget: int,
        pairs: list[tuple[str, int]],
        **kw: Any,
    ) -> None:
        args = (session, entry, profile, parameter_budget, membership_budget)
        if "encoded" not in kw["assignments"]:
            await flip(*args, pairs, **kw)
            return
        for start in range(0, len(pairs), indexing.CHUNK_SLICE_ENTRIES):
            await flip(*args, pairs[start : start + indexing.CHUNK_SLICE_ENTRIES], **kw)

    patched = mode in ("paged", "plans")
    diagnostic = mode in ("trace", "plans")
    with patch.object(indexing, "_flip_flags", pages) if patched else nullcontext():
        await meter.measure("paged" if patched else "refresh", store.refresh(), visits=True, detail=diagnostic, n=n)
    await sizes(store, "refreshed")
    await meter.measure("quiet", store.refresh(), visits=True, detail=diagnostic, n=n)


async def main() -> None:
    global ENGINE
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["postgres", "sqlite"])
    parser.add_argument(
        "task", choices=["wide", "short", "fanout", "inversion", "refresh", "trace", "paged", "plans", "counters"]
    )
    parser.add_argument("n", type=int, nargs="?", default=10000)
    args = parser.parse_args()
    ENGINE = args.engine
    async with fixture(signal=args.task == "short") as (store, meter):
        if args.task == "counters":
            await counters(store, meter)
        elif args.task == "fanout":
            await fanout(store, meter)
        elif args.task == "inversion":
            await inversion(store, meter)
        elif args.task in ("refresh", "trace", "paged", "plans"):
            await refresh(store, meter, args.n, args.task)
        else:
            await builds(store, meter, args.n, args.task == "wide")


if __name__ == "__main__":
    asyncio.run(main())
