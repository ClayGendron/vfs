"""Engine visits and fetched bytes for one fixed observable query per read verb."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from fixture import BANDS, Population
from sqlalchemy import event, func, select
from stores import GLOB, TARGET, WORD, emit, must, store

from vfs.authority import Authority, Principal
from vfs.paths import Path

if TYPE_CHECKING:
    from sqlalchemy import Connection

    from vfs.storage.backends.database import DatabaseStorage

OBSERVE = """select coalesce(sum(seq_tup_read),0), coalesce(sum(idx_tup_fetch),0)
from pg_stat_xact_user_tables where schemaname = '{}'"""
VERBS: dict[str, dict[str, Any]] = {
    "read": {"path": Path(TARGET)},
    "ls": {"path": Path("/scope")},
    "glob": {"patterns": GLOB},
    "grep": {"pattern": WORD, "globs": GLOB},
    "search": {"query": WORD, "globs": GLOB, "limit": 1},
    "grep_all": {"pattern": WORD},
    "search_all": {"query": WORD, "limit": 1},
}
BLOBS = {"postings", "doc_ids", "tfs", "dls", "blocks"}


@dataclass
class Meter:
    """Difference PG counters inside each transaction, or count visited SQLite loop rows."""

    pg: bool
    counter_sql: str
    counts: Counter = field(default_factory=Counter)
    costs: Counter = field(default_factory=Counter)
    current: tuple = ()
    live: bool = False

    def __post_init__(self) -> None:
        if not self.pg:
            self.lib = ctypes.CDLL("libsqlite3.so.0")
            self.lib.bench_visits.restype = ctypes.c_int64

    def install(self, s: DatabaseStorage) -> None:
        engine = s._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", self.before)
        event.listen(engine, "after_cursor_execute", self.after)

    def read(self, conn: Connection) -> tuple[int, ...]:
        if self.pg:
            return tuple(map(int, conn.exec_driver_sql(self.counter_sql).one()))
        return (self.lib.bench_visits(), 0)

    def before(self, conn: Connection, cursor: Any, sql: str, *args: Any) -> None:
        if not self.live or sql == self.counter_sql or sql.strip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK")):
            return
        self.current = self.read(conn)
        self.counts["stmts"] += 1

    def after(self, conn: Connection, cursor: Any, sql: str, *args: Any) -> None:
        if not self.live or sql == self.counter_sql or sql.strip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK")):
            return
        a, b = self.read(conn)
        if self.pg:
            a, b = a - self.current[0], b - self.current[1]
            assert a >= 0 and b >= 0, (sql, a, b)
            self.counts["seq"] += a
            self.counts["idx"] += b
        self.counts["visits"] += a + b
        if not cursor.description:
            return
        cols = [col[0] for col in cursor.description]
        names = set(cols)
        category = "other"
        for label, term in (
            ("visible corpus", "sum("),
            ("term blocks", "vfs_lex_postings"),
            ("term IDs", "vfs_lex_docs"),
            ("scope", "vfs_segments"),
            ("grams", "vfs_grams_posting_list"),
            ("pointer", "vfs_index_state"),
            ("entries", "vfs_entries"),
            ("other", ""),
        ):
            if term in sql:
                category = label
                break
        self.costs[category] += a + b
        self.counts["fetched"] += len(cursor._rows)
        for blob in names & BLOBS:
            pos = cols.index(blob)
            self.counts["summary" if blob == "blocks" else "bytes"] += sum(len(row[pos]) for row in cursor._rows)

    def start(self) -> None:
        self.counts.clear()
        self.costs.clear()
        self.live = True

    def stop(self) -> dict[str, Any]:
        self.live = False
        return dict({"bytes": 0, "summary": 0}, **self.counts, by_stage=self.costs.copy())


def compare(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])


async def run(engine: str, stages: list[tuple[int, int]], extra: bool) -> None:
    async with store(engine) as storage:
        population = Population(storage)
        await population.seed()
        t = storage._host.tables
        meter = Meter(engine == "postgres", OBSERVE.format(t.entry.schema))
        meter.install(storage)
        async with storage._host.engine.connect() as conn:
            meter.start()
            assert (await conn.scalar(select(func.count()).select_from(t.entry).where(t.entry.c.kind == "file"))) == 3
            calibration = meter.stop()
            assert calibration["visits"] >= 3 and calibration["stmts"] == 1, calibration
        controls = {}
        for size, visible in stages:
            sys.stderr.write(f"Preparing {engine} {size}\n")
            await population.grow(size, visible)
            for n in BANDS:
                if n > visible:
                    break
                caller = Authority.of(Principal(f"v{n}"))
                # Compile each named caller's grants before counting a hot call.
                await must(storage.read(path=Path(TARGET), authority=caller))
                for name, kw in VERBS.items():
                    if name.endswith("_all") and not extra:
                        continue
                    op = name.split("_")[0]
                    meter.start()
                    answer = await getattr(storage, op)(**kw, authority=caller)
                    work = meter.stop()
                    assert answer.success, answer.errors
                    assert not any("wall" in str(e).lower() for e in answer.errors)
                    if op in ("ls", "glob", "read"):
                        assert [str(r.path) for r in answer.rows] == [TARGET], answer
                    if op == "search":
                        assert answer.lexical_stats["n_docs"] == n, answer.lexical_stats
                        assert work["bytes"] > 0 and work["summary"] > 0
                    full = answer.model_dump()
                    control = controls.setdefault((n, name), full)
                    item = dict(
                        engine=engine,
                        size=size,
                        visible=n,
                        call=name,
                        **work,
                        output=len(answer.rows),
                        errors=[e.kind.value for e in answer.errors],
                        changed=compare(full, control),
                    )
                    emit(item)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["sqlite", "postgres"])
    parser.add_argument("--small", action="store_true")
    parser.add_argument("--extra", action="store_true")
    args = parser.parse_args()
    steps = [(50_000, 50_000), (100_000, 50_000), (1_000_000, 500_000)]
    if args.small:
        steps = [(1_000, 1_000), (6_000, 1_000)]
    asyncio.run(run(args.engine, steps, args.extra))
