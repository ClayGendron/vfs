"""Stop the real lock holder. Verify wait edges and what still completes without releasing the holder."""

from __future__ import annotations

import asyncio
import json
from argparse import ArgumentParser
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path as LocalPath
from typing import TYPE_CHECKING, Any

from fixture import ACTORS, NAMED, SYSTEM, A, B, X, emit, ensure, fixture, run, sqlite_busy, write
from sqlalchemy import CursorResult, delete, event, select, update
from sqlalchemy.util.concurrency import await_only

from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Coroutine


LABEL = ContextVar("label", default="control")
WAIT = """
SELECT l.locktype, l.mode, a.wait_event, coalesce(c.relname,'') AS relation
FROM pg_stat_activity a
JOIN pg_locks l ON l.pid = a.pid AND NOT l.granted
LEFT JOIN pg_class c ON c.oid = l.relation
WHERE a.pid = $1 AND a.wait_event_type = 'Lock' AND $2 = ANY(pg_blocking_pids(a.pid))
"""
EDGE = Edge(source=A, target=B, edge_type="ref")
NEW = "/d/new"
MEMBER = "visitor"
CASES = {
    "create:parent": ("create", "UPDATE vfs_entries SET version=", "sibling"),
    "create:share": ("create", "FOR SHARE", "posture"),
    "create:unique": ("create", "INSERT INTO vfs_entries", "same_name"),
    "create:key": ("keyed", "INSERT INTO vfs_replays", "keyed"),
    "renew:key": ("keyed", "UPDATE vfs_replays", "keyed"),
    "overwrite:target": ("overwrite", "UPDATE vfs_entries", "chmod"),
    "edit:target": ("edit", "FOR UPDATE", "append"),
    "topology": ("delete", "vfs_lock", "delete_elsewhere"),
    "admin": ("grant", "UPDATE vfs_meta", "add_member"),
    "posture": ("posture", "LOCK TABLE", "create"),
    "relabel": ("posture", "UPDATE vfs_entries SET everyone_level=", "overwrite"),
    "edge:endpoints": ("mkedge", "FOR UPDATE", "delete"),
    "accept:body": ("accept", "vfs_content.entry_id FROM vfs_content", "chmod"),
    "lease": ("refresh", "UPDATE vfs_index_state", "refresh"),
    "refresh:chunks": ("refresh", "UPDATE vfs_entries SET chunked=", "overwrite"),
    "refresh:publish": ("refresh", "UPDATE vfs_entries SET encoded=", "overwrite"),
    "rebuild:publish": ("rebuild", "UPDATE vfs_entries SET encoded=", "overwrite"),
    "rebuild:segments": ("rebuild", "SELECT vfs_entries.entry_id, vfs_entries.path FROM vfs_entries", "overwrite"),
    "rebuild:edges": ("rebuild", "SELECT vfs_entries.entry_id, vfs_entries.parent_id FROM vfs_entries", "overwrite"),
    "rebuild:retention": ("rebuild", "vfs_lock", "delete_elsewhere"),
    "first_touch": ("first_touch", "pg_advisory_xact_lock", "first_touch"),
}


class Tap:
    def __init__(self, schema: str | None, stop: str) -> None:
        self.schema = schema
        self.stop = stop
        self.held = asyncio.Event()
        self.release = asyncio.Event()
        self.writer_sent = asyncio.Event()
        self.pid = {}
        self.last = {}
        self.count = {}
        self.matches = 0
        self.skipped = 0

    def listen(self, stores: list[DatabaseStorage]) -> None:
        for store in stores:
            event.listen(store.engine.sync_engine, "before_cursor_execute", self.before)
            event.listen(store.engine.sync_engine, "after_cursor_execute", self.after)

    def before(self, conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        label = LABEL.get()
        if self.schema:
            self.pid[label] = conn.connection.driver_connection.get_server_pid()
        self.last[label] = " ".join(statement.split()).replace(f"{self.schema}.", "")
        if label == "control" and "SKIP LOCKED" in self.last[label]:
            self.skipped += 1
        self.count[label] = self.count.get(label, 0) + 1
        if label == "rival" and statement.startswith("BEGIN IMMEDIATE"):
            self.writer_sent.set()

    def after(self, _conn: Any, _cursor: Any, _statement: str, *_: Any) -> None:
        if LABEL.get() != "holder" or self.held.is_set():
            return
        marker = self.stop if self.schema else "BEGIN IMMEDIATE"
        if marker in self.last["holder"]:
            if marker.startswith("SELECT vfs_entries") and "FOR UPDATE" not in self.last["holder"]:
                return
            self.matches += 1
            if self.schema and marker.endswith("everyone_level=") and self.matches < 2:
                return
            self.held.set()
            await_only(self.release.wait())

    async def pin(self, observer: Any, waiter: str, blocker: str) -> dict[str, Any]:
        if self.schema:
            while True:
                if waiter in self.pid:
                    row = await observer.fetchrow(WAIT, self.pid[waiter], self.pid[blocker])
                    if row is not None:
                        return {"wait": dict(row), "blocked_sql": self.last[waiter][:120]}
                await asyncio.sleep(0.003)
        await self.writer_sent.wait()
        return {"busy": sqlite_busy(observer), "blocked_sql": self.last[waiter]}


async def experiment(engine: str, name: str) -> dict[str, Any]:
    emit(engine, name)
    holder, marker, rival = CASES[name]
    async with fixture(engine) as (s, observer, schema):
        if holder == "accept":
            entry = s._host.tables.entry
            async with s._host.session_factory() as session:
                await session.execute(update(entry).where(entry.c.path == str(A)).values(content_hash="0" * 64))
                await session.commit()
        ensure(
            await s.write(
                entries=[Entry(path=Path(f"/f/{who}"), content="needle alpha") for who in ACTORS], parents=True
            )
        )
        ensure(await s.rebuild())
        if name == "renew:key":
            ensure(await write(s, NEW, authority=NAMED, request_key="one"))
            heads = s._host.tables.replays
            async with s._host.session_factory() as session:
                await session.execute(update(heads).values(expires_at=datetime(2001, 1, 1, tzinfo=UTC)))
                await session.commit()
        elif name in ("rebuild:segments", "rebuild:edges"):
            tables = s._host.tables
            target = select(tables.entry.c.entry_id).where(tables.entry.c.path == str(A))
            if name == "rebuild:segments":
                statement = delete(tables.segments).where(tables.segments.c.entry_id.in_(target))
            else:
                statement = delete(tables.edges).where(tables.edges.c.target_id.in_(target))
            async with s._host.session_factory() as session:
                removed = await session.execute(statement)
                assert isinstance(removed, CursorResult) and removed.rowcount >= 1
                await session.commit()
        elif holder in ("rebuild", "refresh"):
            ensure(await write(s, str(A), "needle changed"))
        await s._host.settle_statistics()
        extra = []
        if holder == "first_touch":
            extra = [DatabaseStorage(url=s.engine.url, schema=schema) for _ in range(2)]
        tap = Tap(schema, marker)
        tap.listen([s, *extra])
        tasks = {}

        async def invoke(op: str, label: str) -> Any:
            LABEL.set(label)
            match op:
                case "first_touch":
                    return await extra[int(label == "rival")].first_touch()
                case "create" | "same_name" | "keyed":
                    key = "one" if op == "keyed" else None
                    return await write(s, NEW, authority=NAMED, request_key=key, if_absent=op == "same_name")
                case "sibling":
                    return await write(s, "/d/sibling", authority=NAMED)
                case "overwrite" | "append":
                    return await write(s, str(A), "needle updated", append=op == "append", authority=SYSTEM)
                case "edit":
                    return await s.edit(path=A, edits=[EditOperation("alpha", "omega")], authority=NAMED)
                case "chmod":
                    return await s.chmod(path=A, executable=True)
                case "delete" | "delete_elsewhere":
                    return await s.delete(path=B if op == "delete" else X)
                case "posture":
                    return await s.set_posture(path=Path("/d"), posture="read")
                case "grant":
                    return await s.grant(path=Path("/d"), principal=MEMBER, level="read")
                case "add_member":
                    return await s.add_member(group="group:org", member=MEMBER)
                case "mkedge":
                    return await s.mkedge(edges=[EDGE])
                case "accept":
                    return await s.accept_body(path=A, authority=SYSTEM)
                case "refresh" | "rebuild":
                    return await getattr(s, op)()
                case _:
                    raise ValueError(op)

        async def pause_until(awaitable: Coroutine[Any, Any, Any], *watched: asyncio.Task[Any]) -> Any:
            barrier = asyncio.create_task(awaitable)
            try:
                done, _ = await asyncio.wait([barrier, *watched], return_when=asyncio.FIRST_COMPLETED)
                if barrier not in done:
                    raise ValueError(name, tap.last, [x.result() for x in done])
                return barrier.result()
            finally:
                if not barrier.done():
                    barrier.cancel()

        try:
            tasks["holder"] = asyncio.create_task(invoke(holder, "holder"))
            await pause_until(tap.held.wait(), tasks["holder"])
            result = {"held_after": tap.last["holder"][:140], "ordinal": tap.count["holder"]}
            result["reads"] = await _controls(s)
            if schema and name == "renew:key":
                ensure(await s.destroy(path=Path("/.vfs/trash")))
                assert tap.skipped == 2
                result["skip_locked_statements"] = tap.skipped
                assert await observer.fetchval(f"SELECT count(*) FROM {schema}.vfs_replays") == 1
            if schema and name == "posture":
                for who, actor in ACTORS.items():
                    ensure(
                        await s.edit(path=Path(f"/f/{who}"), edits=[EditOperation("alpha", "omega")], authority=actor)
                    )
                result["edits"] = len(ACTORS)
            if schema and name in ("create:parent", "create:share", "topology", "admin", "refresh:publish", "lease"):
                ensure(await write(s, "/e/unrelated", authority=NAMED))
                result["unrelated"] = 1
            tasks["rival"] = asyncio.create_task(invoke(rival, "rival"))
            result.update(await pause_until(tap.pin(observer, "rival", "holder"), *tasks.values()))
            if schema and name == "posture":
                for label, op, blocker in [("sibling", "delete", "rival"), ("remote", "delete_elsewhere", "sibling")]:
                    tasks[label] = asyncio.create_task(invoke(op, label))
                    result[label] = await pause_until(tap.pin(observer, label, blocker), *tasks.values())
            result["completed_before_release"] = sum(t.done() for t in tasks.values())
        finally:
            tap.release.set()
            outcomes = await asyncio.gather(*tasks.values())
            for item in extra:
                await item.close()
        ensure(outcomes[0])
        result["after_release"] = [
            "ok" if item.success else ",".join(str(err.kind) for err in item.errors) for item in outcomes
        ]
        return result


async def main(target: LocalPath, engines: list[str]) -> None:
    data = {}
    for engine in engines:
        data[engine] = {}
        for name in CASES:
            async with asyncio.timeout(15):
                data[engine][name] = await experiment(engine, name)
    (target / "waits.json").write_text(json.dumps(data, indent=2) + "\n")


async def _controls(store: DatabaseStorage) -> dict[str, int]:
    counts = {}
    for who, actor in ACTORS.items():
        for verb, args in [
            ("read", {"path": B}),
            ("ls", {"path": Path("/d")}),
            ("glob", {"patterns": ("/d/**",)}),
            ("grep", {"pattern": "needle"}),
            ("search", {"query": "needle"}),
        ]:
            result = ensure(await getattr(store, verb)(**args, authority=actor))
            if not result.rows:
                raise ValueError(who, verb, result)
            counts[verb] = counts.get(verb, 0) + 1
    return counts


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("target", type=LocalPath)
    parser.add_argument("--postgres-only", action="store_true")
    options = parser.parse_args()
    run(main(options.target, ["postgres"] if options.postgres_only else ["postgres", "sqlite"]), seconds=200)
