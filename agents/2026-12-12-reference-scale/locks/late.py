"""Move only the existing parent guard after result construction for new-only batches in a scratch process."""

from __future__ import annotations

import json
import sys
from contextlib import ExitStack
from pathlib import Path as LocalPath
from time import perf_counter_ns
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from fixture import NAMED, emit, ensure, fixture, run, sqlite_busy, write
from sqlalchemy import event, func, select, update

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import writes

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.storage.backends.database import DatabaseStorage


PARENT = Path("/d")


class Probe:
    """Hold the arguments, never a new lock. Only file inserts with an existing parent are eligible."""

    def __init__(
        self, store: DatabaseStorage, mode: str, schema: str | None, rival: Callable[..., Awaitable[None]] | None
    ) -> None:
        self.mode = mode
        self.schema = schema
        self.engine = store.engine.sync_engine
        self.rival = rival
        self.outstanding = {}
        self.observed = 0
        self.after_bump = 0
        self.bumped = False
        self.bumps = 0
        self.statements = 0
        self.clocks = {}
        self.original_finish = writes._finish
        self.original_bump = writes._bump_parents
        self.original_observe = writes.observe_staged

    def after(self, _conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        sql = statement.replace(f"{self.schema}.", "")
        self.statements += 1
        for marker, step in [
            ("BEGIN IMMEDIATE", "writer"),
            ("UPDATE vfs_entries SET version=", "parent"),
            ("FOR SHARE", "stamp"),
        ]:
            if marker in sql:
                self.clocks.setdefault(step, perf_counter_ns())

    def checked_in(self, *_: Any) -> None:
        self.clocks.setdefault("end", perf_counter_ns())

    def observe(self, *args: Any) -> Any:
        self.observed += 1
        self.after_bump += int(self.bumped)
        return self.original_observe(*args)

    async def bump(self, session: Any, *args: Any) -> list[Any]:
        if self.mode == "current":
            return await self.apply(session, *args)
        plan = args[-1]
        if any(s.persistence != "insert" or s.parent != PARENT or s.kind != "file" for s in plan.staged.values()):
            raise RuntimeError("outside the new-only experiment")
        self.outstanding[session] = args
        return []

    async def apply(self, session: Any, *args: Any) -> list[Any]:
        self.bumps += 1
        result = await self.original_bump(session, *args)
        self.bumped = True
        return result

    async def finish(self, session: Any, *args: Any, **kwargs: Any) -> Any:
        result = await self.original_finish(session, *args, **kwargs)
        if session in self.outstanding:
            held = self.outstanding.pop(session)
            if not result.success or any(row.status != "created" for row in result.rows):
                raise RuntimeError("unexpected result")
            if self.rival and not self.bumps:
                await self.rival(session)
            if await self.apply(session, *held):
                raise RuntimeError("guard unsupported")
        return result

    async def measure(self, call: Awaitable[Any]) -> Any:
        event.listen(self.engine, "after_cursor_execute", self.after)
        event.listen(self.engine, "checkin", self.checked_in)
        try:
            with ExitStack() as stack:
                for name, method in [
                    ("_finish", self.finish),
                    ("_bump_parents", self.bump),
                    ("observe_staged", self.observe),
                ]:
                    stack.enter_context(patch.object(writes, name, method))
                self.clocks["call"] = perf_counter_ns()
                result = await call
        finally:
            event.remove(self.engine, "after_cursor_execute", self.after)
            event.remove(self.engine, "checkin", self.checked_in)
        if not self.rival:
            end = self.clocks.pop("end")
            emit(self.mode, {k: round((end - n) / 1e6, 3) for k, n in self.clocks.items()})
        return result


async def trial(engine: str, mode: str, n: int) -> dict[str, Any]:
    async with fixture(engine) as (store, observer, schema):
        ensure(await write(store, "/e/prep", authority=NAMED))
        await store._host.settle_statistics()
        original = ensure(await store.stat(path=PARENT)).rows[0]
        paths = [Path(f"/d/item{i:05d}") for i in range(n)]
        batch = [Entry(path=p, content="alpha") for p in paths]
        entry = store._host.tables.entry

        async def rival(session: Any) -> None:
            if schema:
                move = ResolvedPair(src=PARENT, dest=Path("/moved"))
                ensure(await store.move(operations=[move]))
            else:
                assert sqlite_busy(observer) == 1
                await session.execute(update(entry).where(entry.c.path == str(PARENT)).values(path="/moved"))

        probe = Probe(store, mode, schema, rival if mode == "race" else None)
        result = await probe.measure(store.write(entries=batch, authority=NAMED))
        moved = mode == "race" and bool(schema)
        if moved:
            assert not result.success and not result.rows
            async with store._host.session_factory() as session:
                leaked = select(func.count()).select_from(entry).where(entry.c.path.in_([str(p) for p in paths]))
                assert (await session.scalar(leaked)) == 0
            assert (await store.stat(path=Path("/moved"))).success
        else:
            ensure(result)
            assert [row.path for row in result.rows] == paths
            current = ensure(await store.stat(path=PARENT)).rows[0]
            assert current.version == original.version + 1
            for start in range(0, n, 500):
                found = ensure(await store.stat(paths=paths[start : start + 500]))
                assert [(r.path, r.vid, r.version) for r in found.rows] == [
                    (r.path, r.vid, r.version) for r in result.rows[start : start + 500]
                ]
        return {
            "batch": n,
            "returned": len(result.rows),
            "bumps_attempted": probe.bumps,
            "observed": probe.observed,
            "observed_under_parent": probe.after_bump,
            "cursor_statements": probe.statements,
            "errors": [str(err.kind) for err in result.errors],
        }


async def main(target: LocalPath, n: int) -> None:
    evidence = {}
    for engine in ("postgres", "sqlite"):
        evidence[engine] = {}
        for mode in ("race", "current", "late"):
            emit(engine, mode)
            result = await trial(engine, mode, 8 if mode == "race" else n)
            emit(result)
            evidence[engine][mode] = result
    (target / "late.json").write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    run(main(LocalPath(sys.argv[1]), int(sys.argv[2])), seconds=420)
