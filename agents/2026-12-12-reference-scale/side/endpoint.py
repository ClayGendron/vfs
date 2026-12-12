"""Compare three paged mirror probes against the shipping collectors on private VFS stores.

Run with PYTHONPATH=<sibling reads directory>, READS_URL for the private Postgres
and the instrumented SQLite library. Production tables and verbs stay unchanged.
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import gc
import json
import sys
import time
import tracemalloc
from collections import Counter
from itertools import islice
from math import ceil
from pathlib import Path as FilePath
from tempfile import TemporaryFile
from typing import TYPE_CHECKING, Any

from sqlalchemy import bindparam, case, column, delete, event, literal_column, select, tuple_, update, values
from sqlalchemy.ext.asyncio import AsyncSession
from stores import SYSTEM, must, store, write
from ulid import ULID

from vfs.models import Edge
from vfs.paths import Path
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.edges import EdgeRebuildState, collect_edge_drift, fs_row
from vfs.storage.backends.database.flags import FlagRebuildState, collect_flag_drift
from vfs.storage.backends.database.segments import (
    SegmentRebuildState,
    collect_segment_drift,
    path_segments,
    segment_rows,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import TextIO

    from sqlalchemy.ext.asyncio import AsyncConnection

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database import DatabaseStorage

LOW = str(ULID.from_int(0))
HIGH = str(ULID.from_int(2**128 - 1))
FS = literal_column("'fs'")
DRIFT = {"missing": 2, "extra": 2, "orphan": 20, "flag": 1, "missing_fs": 3, "wrong_fs": 2, "dangling": 5}
STAR = {"missing": 1, "extra": 2, "orphan": 2, "missing_fs": 2, "wrong_fs": 1, "dangling": 2}


async def oracle(conn: AsyncConnection, tables: VFSTables) -> Counter:
    """Normalize the exact repair intents, including guard values and internal edge ids."""
    paths, graph, flags = SegmentRebuildState(), EdgeRebuildState(), FlagRebuildState()
    async with AsyncSession(bind=conn) as session:
        await must(collect_segment_drift(session, tables, paths))
        await must(collect_edge_drift(session, tables, graph))
        await must(collect_flag_drift(session, tables, flags))
    actions = Counter()
    for delta in paths.deltas:
        for kind, names in (("missing", delta.missing), ("extra", delta.excess)):
            actions.update((kind, delta.entry_id, delta.path, term) for term in names)
    for key, names in paths.orphans.items():
        actions.update(("orphan", key, name) for name in names)
    for fix in graph.deltas:
        if fix.missing:
            actions["missing_fs", fix.entry_id, fix.parent_id] += 1
        actions.update(("wrong_fs", fix.entry_id, fix.parent_id, i) for i in fix.wrong_row_ids)
    actions.update(("dangling", i) for i in graph.dangling)
    actions.update(("flag", key) for key in flags.ids)
    return actions


class Audit:
    """Scan three independent key spaces. Spill drift incrementally to a test sink."""

    def __init__(self, conn: AsyncConnection, tables: VFSTables, page: int, form: str, sink: TextIO) -> None:
        self.conn = conn
        self.t = tables
        self.page = page
        self.form = form
        self.sink = sink
        self.rows = Counter()
        self.calls = Counter()
        self.max_rows = 0
        self.binds = 0
        self.queries = 0
        self.transactions = 0
        self.probe = None
        self.reuses = 0
        self.samples = {}
        self.request = ""

    def meter(self, _conn: Any, _cursor: Any, sql: str, args: Any, _ctx: Any, many: bool) -> None:
        if sql.startswith(("SELECT ", "WITH ")):
            assert not many
            self.binds = max(self.binds, len(args))
            self.queries += 1
            self.samples.setdefault(self.request, (sql, args))

    def absent(self, lookup: Any) -> Any:
        if self.form == "exists":
            return ~lookup.exists()
        return lookup.limit(1).scalar_subquery().is_(None)

    def report(self, *drift: Any) -> None:
        self.sink.write(json.dumps(drift) + "\n")

    async def query(self, name: str, stmt: Any, parameters: dict | None = None) -> Sequence:
        self.request = name
        rows = (await self.conn.execute(stmt, parameters)).all()
        self.calls[name] += 1
        self.rows[name] += len(rows)
        self.max_rows = max(len(rows), self.max_rows)
        assert len(rows) <= self.page
        return rows

    def missing(self, batch: list) -> Any:
        seg = self.t.segments.c
        wanted = values(column("name", seg.segment.type), column("key", seg.entry_id.type)).data(batch).cte("wanted")
        lookup = select(seg.entry_id).where(seg.segment == wanted.c.name, seg.entry_id == wanted.c.key)
        return select(wanted).where(self.absent(lookup))

    async def expected(self, rows: Sequence) -> None:
        """Probe only the derived terms in this page, including terms of tombstones."""
        paths = {r.entry_id: r.path for r in rows}
        terms = ((name, key) for key, path in paths.items() for name in sorted(path_segments(path)))
        seg = self.t.segments.c
        while batch := list(islice(terms, self.page)):
            params = None
            if self.form == "cached" and len(batch) == self.page:
                if self.probe is None:
                    slots = [
                        (bindparam(f"n{i}", type_=seg.segment.type), bindparam(f"k{i}", type_=seg.entry_id.type))
                        for i in range(self.page)
                    ]
                    self.probe = self.missing(slots).compile(self.conn.sync_connection)
                else:
                    self.reuses += 1
                params = {f"n{i}": term for i, (term, _) in enumerate(batch)}
                params.update({f"k{i}": key for i, (_, key) in enumerate(batch)})
                missing = self.probe
            else:
                missing = self.missing(batch)
            for name, key in await self.query("expected", missing, params):
                self.report("missing", key, paths[key], name)

    async def scan(self) -> None:
        t = self.t
        e, s, x = t.entry.c, t.segments.c, t.edges.c
        parent = t.entry.alias("parent")
        has_parent = ~self.absent(select(parent.c.id).where(parent.c.entry_id == e.parent_id))
        no_link = self.absent(
            select(x.id).where(x.target_id == e.entry_id, x.edge_type == FS, x.source_id == e.parent_id)
        )
        nodes = select(
            e.id, e.entry_id, e.path, e.parent_id, e.kind, e.encoded, (has_parent & no_link).label("missing")
        )
        # An actual pair needs the current path only. Even one corrupt id with many
        # extra postings spans bounded pages of the (segment, entry_id) primary key.
        path = select(e.path).where(e.entry_id == s.entry_id).scalar_subquery()
        terms = select(s.segment, s.entry_id, path)
        parent_id = select(e.parent_id).where(e.entry_id == x.target_id).scalar_subquery()
        absent = self.absent(select(e.id).where(e.entry_id == x.source_id)) | self.absent(
            select(e.id).where(e.entry_id == x.target_id)
        )
        links = select(x.id, x.source_id, x.target_id, x.edge_type, case((x.edge_type == FS, parent_id)), absent)
        for name, stmt, key in (
            ("nodes", nodes, e.id),
            ("terms", terms, tuple_(s.segment, s.entry_id)),
            ("edges", links, x.id),
        ):
            marker = None
            order = [s.segment, s.entry_id] if name == "terms" else [key]
            base = stmt.order_by(*order).limit(self.page)
            while True:
                async with self.conn.begin():
                    self.transactions += 1
                    rows = await self.query(name, base if marker is None else base.where(key > marker))
                    if not rows:
                        break
                    if name == "nodes":
                        await self.expected(rows)
                        for r in rows:
                            if r.missing:
                                self.report("missing_fs", r.entry_id, r.parent_id)
                            if r.kind == "directory" and not r.encoded:
                                self.report("flag", r.entry_id)
                    elif name == "terms":
                        for term, item, current in rows:
                            if current is None:
                                self.report("orphan", item, term)
                            elif term not in path_segments(current):
                                self.report("extra", item, current, term)
                    else:
                        for i, source, target, kind, expected, gone in rows:
                            if gone:
                                self.report("dangling", i)
                            elif kind == "fs" and source != expected:
                                self.report("wrong_fs", target, expected, i)
                    marker = tuple(rows[-1][:2]) if name == "terms" else rows[-1][0]


async def visits(conn: AsyncConnection, schema: str | None) -> Counter:
    if conn.dialect.name == "sqlite":
        fn = ctypes.CDLL("libsqlite3.so.0").bench_visits
        fn.restype = ctypes.c_int64
        return Counter(visits=fn())
    async with conn.begin():
        await conn.exec_driver_sql("SELECT pg_stat_force_next_flush()")
    async with conn.begin():
        result = await conn.exec_driver_sql(
            """SELECT relname, seq_tup_read, coalesce((SELECT sum(idx_tup_read)
                FROM pg_stat_user_indexes i WHERE i.relid=t.relid),0)
                FROM pg_stat_user_tables t WHERE t.schemaname=$1
                AND relname IN ('vfs_entries','vfs_segments','vfs_edges')""",
            (schema,),
        )
        counts = Counter()
        for table, seq, idx in result:
            counts[table + "_seq"] = seq
            counts[table + "_idx"] = int(idx)
            counts["visits"] += seq + int(idx)
        return counts


async def inspect_plans(conn: AsyncConnection, samples: dict) -> dict:
    """Reissue each first page as a separate diagnostic after the counters stop."""
    plans = {}
    async with conn.begin():
        for name, (sql, args) in samples.items():
            if conn.dialect.name == "sqlite":
                records = await conn.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, args)
                plans[name] = [row[-1] for row in records]
            else:
                records = await conn.exec_driver_sql("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + sql, args)
                plan = records.scalar_one()
                if isinstance(plan, str):
                    plan = json.loads(plan)
                nodes = [plan[0]["Plan"]]
                for node in nodes:
                    nodes.extend(node.get("Plans", []))
                plans[name] = [
                    [x["Node Type"], x.get("Index Name", x.get("Relation Name")), x["Actual Loops"], x["Actual Rows"]]
                    for x in nodes
                ]
    return plans


async def allocation(conn: AsyncConnection, t: VFSTables, page: int, truth: Counter) -> dict:
    """Separate warm run. Report incremental Python allocation, never a limit or a process-wide RSS claim."""
    gc.collect()
    tracemalloc.start()
    try:
        assert await oracle(conn, t) == truth
        reference = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    gc.collect()
    with TemporaryFile(mode="w+t") as sink:
        tracemalloc.start()
        try:
            scan = Audit(conn, t, page, "cached", sink)
            await scan.scan()
            sink.flush()
            candidate = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        sink.seek(0)
        assert Counter(tuple(json.loads(line)) for line in sink) == truth
    return {"oracle": reference, "cached": candidate}


async def compare(db: DatabaseStorage, case_name: str, page: int, expected: dict[str, int]) -> None:
    """Measure only detection. Check exact spilled results against the unbounded oracle on an idle fixture."""
    await db._host.settle_statistics()
    t = db._host.tables
    async with db._host.engine.connect() as conn:
        engine = conn.dialect.name
        if engine == "postgresql":
            await conn.execution_options(isolation_level="REPEATABLE READ")
        before = await visits(conn, t.entry.schema)
        started = time.monotonic()
        truth = await oracle(conn, t)
        baseline = time.monotonic() - started
        after = await visits(conn, t.entry.schema)
        reference = after if engine == "sqlite" else after - before
        for form in ("exists", "scalar", "cached"):
            with TemporaryFile(mode="w+t") as sink:
                audit = Audit(conn, t, page, form, sink)
                before = await visits(conn, t.entry.schema)
                event.listen(conn.sync_connection, "before_cursor_execute", audit.meter)
                start = time.monotonic()
                await audit.scan()
                sink.flush()
                elapsed = time.monotonic() - start
                event.remove(conn.sync_connection, "before_cursor_execute", audit.meter)
                after = await visits(conn, t.entry.schema)
                cost = after if engine == "sqlite" else after - before
                sink.seek(0)
                actions = Counter(tuple(json.loads(line)) for line in sink)
            assert actions == truth, (actions - truth, truth - actions)
            counts = Counter(a[0] for a in actions.elements())
            assert counts == expected, (counts, expected)
            result = {
                "engine": engine,
                "case": case_name,
                "form": form,
                "page": page,
                "counts": counts,
                "rows": audit.rows,
                "queries": audit.queries,
                "transactions": audit.transactions,
                "max_rows": audit.max_rows,
                "binds": audit.binds,
                "visits": cost["visits"],
                "work": cost,
                "reference": reference,
                "reference_seconds": round(baseline, 5),
                "probes": audit.calls["expected"],
                "reuses": audit.reuses,
                "seconds": round(elapsed, 5),
            }
            if form == "cached" and case_name.startswith("star"):
                result["traced_bytes"] = await allocation(conn, t, page, truth)
            if form != "cached" and case_name.startswith("star"):
                result["plans"] = await inspect_plans(conn, audit.samples)
            check(result)
            sys.stdout.write(json.dumps(result, sort_keys=True) + "\n")
            sys.stdout.flush()


def check(r: dict) -> None:
    rows, page = r["rows"], r["page"]
    assert r["queries"] == r["transactions"] + r["probes"]
    assert r["transactions"] == sum(ceil(rows[k] / page) + 1 for k in ("nodes", "terms", "edges"))
    assert r["max_rows"] <= page and r["binds"] <= 2 * page + 2
    assert r["visits"] >= sum(rows[k] for k in ("nodes", "terms", "edges"))
    assert rows["expected"] == r["counts"].get("missing", 0)
    if r["case"].startswith("star"):
        n = int(r["case"][4:])
        assert (r["reuses"] > 0) == (r["form"] == "cached")
        if r["form"] == "cached":
            assert set(r["traced_bytes"]) == {"oracle", "cached"}
        else:
            assert set(r["plans"]) == {"nodes", "edges", "terms", "expected"}
        assert rows == {"nodes": n + 7, "terms": 5 * n + 18, "edges": 3 * n + 7, "expected": 1}
        assert r["counts"] == STAR
    else:
        assert r["counts"] == (DRIFT if r["case"] == "drift" else {})
        assert (
            rows
            == {
                "destroyed": {"nodes": 10, "terms": 7, "edges": 11, "expected": 0},
                "drift": {"nodes": 10, "terms": 27, "edges": 15, "expected": 2},
                "repaired": {"nodes": 10, "terms": 7, "edges": 11, "expected": 0},
                "restored": {"nodes": 11, "terms": 7, "edges": 13, "expected": 0},
            }[r["case"]]
        )


def link(source: str, target: str, kind: str) -> dict:
    return {"source_id": source, "target_id": target, "edge_type": kind, "provenance": "user"}


async def inject(db: DatabaseStorage) -> None:
    t = db._host.tables
    e, s, x = t.entry, t.segments, t.edges
    async with db._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        ids = {r.path: r.entry_id for r in await session.execute(select(e.c.path, e.c.entry_id))}
        root, victim, bad, buried, dead = (
            ids[p] for p in ("/", "/public/x.txt", "/Top", "/buried/child.txt", "/dead/file.txt")
        )
        await session.execute(delete(s).where(s.c.entry_id == dead, s.c.segment == "dead"))
        await session.execute(delete(s).where(s.c.entry_id == ids["/Top/Top/β/one.md"], s.c.segment == "Top"))
        await bulk_insert(
            session,
            s,
            [
                {"segment": "top", "entry_id": ids["/Top/Top/β/one.md"]},
                {"segment": "excess", "entry_id": victim},
                {"segment": "z", "entry_id": LOW},
                *({"segment": f"z{i}", "entry_id": HIGH} for i in range(19)),
            ],
        )
        await session.execute(update(e).where(e.c.entry_id == bad).values(encoded=False))
        await session.execute(delete(x).where(x.c.edge_type == "fs", x.c.target_id.in_([bad, buried, victim])))
        await bulk_insert(
            session,
            x,
            [
                fs_row(LOW, victim),
                fs_row(victim, HIGH),
                fs_row(victim, bad),
                fs_row(bad, root),
                link(LOW, victim, "ref"),
                link(victim, HIGH, "link"),
                link(HIGH, LOW, "other"),
            ],
        )
        await session.commit()


async def verify_topology(db: DatabaseStorage, *, restored: bool) -> None:
    """Verify both classes of deleted endpoints and that surviving references stay intact through repair."""
    t = db._host.tables
    e, x = t.entry.c, t.edges.c
    async with db._host.engine.connect() as conn:
        entries = {r.path: r for r in await conn.execute(select(e.path, e.entry_id, e.parent_id, e.deleted_at))}
        links = set(await conn.execute(select(x.source_id, x.target_id, x.edge_type)))
    child = entries["/dead/file.txt"]
    buried = entries["/buried/child.txt"]
    live = entries["/public/x.txt"]
    for row in (child, buried, entries["/buried"]):
        assert (row.deleted_at is None) == restored
    assert (child.parent_id in {r.entry_id for r in entries.values()}) == restored
    if restored:
        assert child.parent_id == entries["/dead"].entry_id
    assert ((child.parent_id, child.entry_id, "fs") in links) == restored
    assert (entries["/buried"].entry_id, buried.entry_id, "fs") in links
    assert (child.entry_id, live.entry_id, "ref") in links
    assert (live.entry_id, buried.entry_id, "other") in links
    assert (entries["/Top/Top/β/one.md"].entry_id, live.entry_id, "links") in links


async def lifecycle(engine: str) -> None:
    async with store(engine) as db:
        await write(
            db,
            {
                "/Top/Top/β/one.md": "[see](/public/x.txt)",
                "/public/x.txt": "x",
                "/dead/file.txt": "d",
                "/buried/child.txt": "b",
            },
        )
        await must(
            db.mkedge(
                edges=[
                    Edge(source=Path("/dead/file.txt"), target=Path("/public/x.txt"), edge_type="ref"),
                    Edge(source=Path("/public/x.txt"), target=Path("/buried/child.txt"), edge_type="other"),
                ],
                authority=SYSTEM,
            )
        )
        await must(db.rebuild())
        await must(db.delete(path=Path("/dead/file.txt"), authority=SYSTEM))
        await must(db.delete(path=Path("/dead"), authority=SYSTEM))
        await must(db.destroy(path=Path("/.vfs/trash/dead"), authority=SYSTEM))
        await must(db.delete(path=Path("/buried"), authority=SYSTEM))
        await verify_topology(db, restored=False)
        await compare(db, "destroyed", 3, {})
        await inject(db)
        await compare(db, "drift", 3, DRIFT)
        repair = await must(db.rebuild())
        assert repair.errors
        await verify_topology(db, restored=False)
        await compare(db, "repaired", 3, {})
        await must(db.mkdir(path=Path("/dead"), authority=SYSTEM))
        await must(db.restore(path=Path("/dead/file.txt"), authority=SYSTEM))
        await must(db.restore(path=Path("/buried"), authority=SYSTEM))
        await verify_topology(db, restored=True)
        await compare(db, "restored", 3, {})


async def star(engine: str, n: int) -> None:
    """Bulk seed just the mirrors on a real schema. All n leaves share a parent and link in both directions to a hub."""
    directory = "/r/a/b/c/d"
    head = directory + "/hub.txt"
    async with store(engine) as db:
        await write(db, {head: "x"})
        await db._host.settle_statistics()
        t = db._host.tables
        async with db._host.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True})
            ids = {r.path: r.entry_id for r in await session.execute(select(t.entry.c.path, t.entry.c.entry_id))}
            hub, parent = ids[head], ids[directory]
            for start in range(1, n + 1, 256):
                nodes, terms, edges = [], [], []
                for i in range(start, min(n + 1, start + 256)):
                    key = str(ULID.from_int((i << 80) + i))
                    name = f"x{i}.txt"
                    path = directory + "/" + name
                    nodes.append(
                        {
                            "entry_id": key,
                            "parent_id": parent,
                            "path": path,
                            "name": name,
                            "kind": "file",
                            "everyone_level": 0,
                        }
                    )
                    terms.extend(s for s in segment_rows(key, path) if i != n or s["segment"] != "c")
                    if i in (1, n):
                        terms.append({"entry_id": key, "segment": "excess"})
                    edges.extend((link(key, hub, "points"), link(hub, key, "returns")))
                    if i != n // 2:
                        edges.append(fs_row(hub if i == n else parent, key))
                await bulk_insert(session, t.entry, nodes)
                await bulk_insert(session, t.segments, terms)
                await bulk_insert(session, t.edges, edges)
            await bulk_insert(session, t.segments, [{"entry_id": k, "segment": "lost"} for k in (LOW, HIGH)])
            await bulk_insert(session, t.edges, [link(LOW, hub, "points"), link(hub, HIGH, "returns")])
            await session.commit()
        async with db._host.engine.begin() as conn:
            for table in (t.entry, t.segments, t.edges):
                await conn.exec_driver_sql("ANALYZE " + table.fullname)
        await compare(db, f"star{n}", 256, STAR)


def replay() -> None:
    with FilePath(__file__).with_suffix(".jsonl").open() as source:
        rows = [json.loads(line) for line in source]
    cells = {(r["engine"], r["case"], r["form"]): r for r in rows}
    cases = ("destroyed", "drift", "repaired", "restored", "star257", "star1000", "star10000")
    assert len(cells) == len(rows) == len(cases) * 6
    for name in cases:
        for engine in ("postgresql", "sqlite"):
            for form in ("exists", "scalar", "cached"):
                r = cells[engine, name, form]
                check(r)
                assert all(
                    r[field] == cells["sqlite", name, "exists"][field]
                    for field in ("rows", "counts", "page", "queries", "transactions", "probes")
                )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--only", choices=("lifecycle", "star"))
    parser.add_argument("--sizes", type=int, nargs="+", default=[257, 1000, 10000])
    args = parser.parse_args()
    if args.check:
        replay()
        return
    for engine in ("sqlite", "postgres"):
        if args.only != "star":
            async with asyncio.timeout(60):
                await lifecycle(engine)
        if args.only != "lifecycle":
            for n in args.sizes:
                async with asyncio.timeout(240):
                    await star(engine, n)


if __name__ == "__main__":
    asyncio.run(main())
