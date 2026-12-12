"""Attribute retained locks to statement ordinals in real storage calls. Run on a tiny isolated fixture only."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
from collections import Counter
from contextlib import nullcontext
from pathlib import Path as LocalPath
from time import perf_counter_ns
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import asyncpg
from fixture import NAMED, SYSTEM, A, B, X, emit, ensure, fixture, run, sqlite_busy, write
from sqlalchemy import event, update
from sqlalchemy.util.concurrency import await_only

from vfs.models import Edge, Entry
from vfs.paths import Path, trash_path_of
from vfs.storage import ResolvedPair
from vfs.storage.backends.database.engine import STATISTICS_NAME
from vfs.storage.calls import WriteCall
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.storage.backends.database import DatabaseStorage


RELATIONS = """
SELECT c.relkind::text, c.relname, l.mode
FROM pg_locks l JOIN pg_class c ON c.oid = l.relation
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE l.pid = $1 AND n.nspname = $2 AND l.granted AND l.locktype = 'relation'
"""
TUPLES = """
SELECT x.mode, count(*) FROM pgrowlocks($1) p, unnest(p.pids, p.modes) AS x(pid, mode)
WHERE x.pid = $2 GROUP BY 1
"""


class Clock:
    """Upper bound for each retained lock from before issue to pool checkin."""

    def __init__(self) -> None:
        self.pending = []
        self.elapsed = []

    def before(self, *_: Any) -> None:
        if not _background():
            self.pending.append(perf_counter_ns())

    def checkin(self, *_: Any) -> None:
        if not _background():
            end = perf_counter_ns()
            self.elapsed.extend(round((end - start) / 1e6, 3) for start in self.pending)
            self.pending.clear()


class Trace:
    def __init__(self, observer: Any, schema: str | None) -> None:
        self.observer = observer
        self.schema = schema
        self.lines = []
        self.have = set()
        self.tuples = {}
        self.busy = 0
        self.copies = 0
        self.ends = Counter()
        self.ends_at = []
        self.sql = []

    def end(self, action: str) -> Callable[..., None]:
        def on_end(_conn: Any) -> None:
            if not _background():
                self.ends[action] += 1
                self.lines.append(f"{len(self.sql)} {action}")
                self.ends_at.append(f"{len(self.sql)} {action}")
                self.have.clear()
                self.tuples.clear()

        return on_end

    async def snapshot(self, pid: int, ordinal: int) -> None:
        held = await self.observer.fetch(RELATIONS, pid, self.schema)
        relations = {f"{mode} {name}" for kind, name, mode in held if kind == "r"}
        self.lines.extend(f"{ordinal} {label}" for label in sorted(relations - self.have))
        self.have = relations
        possible = {name for kind, name, mode in held if kind == "r" and mode != "AccessShareLock"}
        for table in sorted(possible):
            rows = await self.observer.fetch(TUPLES, f"{self.schema}.{table}", pid)
            for mode, count in sorted(rows):
                if count != self.tuples.get((table, mode)):
                    self.lines.append(f"{ordinal} {mode} {table} x{count}")
                    self.tuples[table, mode] = count

    def after(self, conn: Any, _cursor: Any, statement: str, _parameters: Any, _context: Any, _many: bool) -> None:
        if _background():
            return
        sql = " ".join(statement.split())
        self.sql.append(sql.replace(f"{self.schema}.", "") if self.schema else sql)
        if self.schema:
            await_only(self.snapshot(conn.connection.driver_connection.get_server_pid(), len(self.sql)))
        else:
            self.busy += sqlite_busy(self.observer)

    def result(self, keep_sql: bool) -> dict[str, Any]:
        trace = {"count": len(self.sql), "commit": self.ends["commit"], "rollback": self.ends["rollback"]}
        if self.schema:
            trace["copies"] = self.copies
            trace["locks"] = self.lines
        else:
            trace["busy"] = self.busy
            trace["ends"] = self.ends_at
        if keep_sql:
            trace["sql"] = self.sql
        return trace


async def capture(store: DatabaseStorage, observer: Any, schema: str | None, *, timing: bool = False) -> dict[str, Any]:
    result = {}
    engine = store.engine.sync_engine
    original = asyncpg.Connection.copy_records_to_table

    async def measure(name: str, call: Awaitable[Any], *, keep: bool = False) -> None:
        await store._host.settle_statistics()
        trace = Trace(observer, schema)
        clock = Clock()

        async def copy(conn: Any, table_name: str, **kwargs: Any) -> Any:
            if timing:
                clock.before()
                return await original(conn, table_name, **kwargs)
            result = await original(conn, table_name, **kwargs)
            trace.sql.append(f"COPY {table_name} FROM STDIN BINARY ({len(kwargs['records'])} rows)")
            trace.copies += 1
            await trace.snapshot(conn.get_server_pid(), len(trace.sql))
            return result

        hooks = {"commit": trace.end("commit"), "rollback": trace.end("rollback"), "after_cursor_execute": trace.after}
        if timing:
            hooks = {"before_cursor_execute": clock.before, "checkin": clock.checkin}
        for action, handler in hooks.items():
            event.listen(engine, action, handler)
        try:
            with patch.object(asyncpg.Connection, "copy_records_to_table", copy) if schema else nullcontext():
                answer = await call
                if name == "open_postures":
                    assert answer
                else:
                    ensure(answer)
                    if name == "blob_read":
                        assert [row.data for row in answer.rows] == [b"binary"]
        finally:
            for action, handler in hooks.items():
                event.remove(engine, action, handler)
        if timing:
            if clock.pending:
                raise ValueError("unfinished transaction")
            result[name] = clock.elapsed
        else:
            result[name] = trace.result(keep)

    await measure("cold", write(store, "/d/cold.txt", authority=NAMED), keep=True)
    await measure("write", write(store, "/d/new.txt", authority=NAMED), keep=True)
    await measure("overwrite", write(store, "/d/new.txt", "needle beta", authority=NAMED), keep=True)
    await measure("unchanged", write(store, "/d/new.txt", "needle beta", authority=NAMED))
    await measure("root", write(store, "/root.txt", authority=NAMED))
    await measure("keyed", write(store, "/d/keyed.txt", request_key="operation", authority=NAMED))
    await measure("resend", write(store, "/d/keyed.txt", request_key="operation", authority=NAMED))
    keyed = WriteCall(entries=[Entry(path=Path("/d/keyed.txt"), content="needle alpha")])
    await measure("lookup_replay", store.lookup_replay(keyed, request_key="operation", authority=NAMED))
    await measure("admits", store.admits(keyed, authority=NAMED))
    await measure("open_postures", store.open_postures())
    await measure("system", write(store, "/d/system.txt", authority=SYSTEM))
    await measure("append", write(store, "/d/new.txt", " end", append=True, authority=NAMED))
    edit = [EditOperation("alpha", "gamma")]
    await measure("edit", store.edit(path=A, edits=edit, authority=NAMED))
    await measure("multi_edit", store.edit(paths=[B, X], edits=edit, authority=NAMED))
    await measure("chmod", store.chmod(executable=True, path=A, authority=NAMED))
    await measure("mkdir", store.mkdir(path=Path("/d/sub"), authority=NAMED))
    await measure("rebuild", store.rebuild())
    ensure(await write(store, "/d/delta.txt", authority=NAMED))
    await measure("refresh", store.refresh())
    for name in ("read", "stat", "versions", "ls", "tree"):
        await measure(name, getattr(store, name)(path=A if name not in ("ls", "tree") else Path("/d"), authority=NAMED))
    await measure("glob", store.glob(patterns=("/d/**",), authority=NAMED))
    await measure("grep", store.grep(pattern="needle", authority=NAMED))
    await measure("search", store.search(query="needle", authority=NAMED))
    await measure("historical", store.read(path=A, version=1, authority=NAMED))
    edge = Edge(source=A, target=B, edge_type="ref")
    await measure("mkedge", store.mkedge(edges=[edge], authority=NAMED))
    await measure("traverse", store.traverse(path=A, method="outbound", authority=NAMED))
    await measure("rmedge", store.rmedge(edges=[edge], authority=NAMED))
    await measure("copy", store.copy(operations=[ResolvedPair(src=A, dest=Path("/e/copy"))], authority=NAMED))
    await measure("move", store.move(operations=[ResolvedPair(src=X, dest=Path("/d/moved"))], authority=NAMED))
    await measure("delete", store.delete(path=B, authority=NAMED))
    await measure("restore", store.restore(path=B, authority=NAMED))
    await measure("set_trash_days", store.set_trash_days(0))
    ensure(await store.delete(path=B))
    await measure("destroy_one", store.destroy(path=Path(trash_path_of(str(B)))))
    ensure(await store.delete(path=Path("/e/copy")))
    await measure("destroy", store.destroy(path=Path("/.vfs/trash")))
    entry = store._host.tables.entry
    async with store._host.session_factory() as session:
        await session.execute(update(entry).where(entry.c.path == str(A)).values(content_hash="0" * 64))
        await session.commit()
    await measure("accept_body", store.accept_body(path=A, authority=SYSTEM))
    path = Path("/d")
    await measure("grant", store.grant(path=path, principal="visitor", level="read"))
    await measure("grants", store.grants(path=path))
    await measure("holds", store.holds(path=path, level="read", authority=NAMED))
    await measure("revoke", store.revoke(path=path, principal="visitor"))
    await measure("add_member", store.add_member(group="group:test", member="visitor"))
    await measure("remove_member", store.remove_member(group="group:test", member="visitor"))
    await measure("set_posture", store.set_posture(path=path, posture="read"))
    await measure("rebuild_dirty", store.rebuild())
    raw = Path("/e/raw.bin")
    await measure("blob", store.write(entries=[Entry(path=raw, data=b"binary")], authority=NAMED))
    await measure("blob_read", store.read(path=raw, authority=NAMED, columns=frozenset({"data"})))
    await measure("blob_replace", store.write(entries=[Entry(path=raw, data=b"updated")], authority=NAMED))
    await measure("subtree_move", store.move(operations=[ResolvedPair(src=Path("/e"), dest=Path("/moved"))]))
    await measure("subtree_delete", store.delete(path=Path("/moved")))
    await measure("subtree_restore", store.restore(path=Path("/moved")))
    await measure("install_extensions", store.install_extensions())
    return result


async def main(target: LocalPath) -> None:
    result = {}
    timing = "--timings" in sys.argv
    for engine in ("sqlite", "postgres"):
        async with fixture(engine) as (store, observer, schema):
            version = await observer.fetchval("show server_version") if schema else sqlite3.sqlite_version
            calls = await capture(store, observer, schema, timing=timing)
            if timing:
                original = json.loads((target / "inventory.json").read_text())[engine]["calls"]
                for name, measurements in calls.items():
                    assert len(measurements) == original[name]["count"], (engine, name, measurements)
                emit(engine, json.dumps(calls))
                continue
            result[engine] = {"version": version, "calls": calls}
            emit(engine, {name: trace["count"] for name, trace in calls.items()})
    if not timing:
        (target / "inventory.json").write_text(json.dumps(result, indent=2) + "\n")


def _background() -> bool:
    task = asyncio.current_task()
    return task is not None and task.get_name().startswith(STATISTICS_NAME)


if __name__ == "__main__":
    run(main(LocalPath(sys.argv[1])), seconds=150)
