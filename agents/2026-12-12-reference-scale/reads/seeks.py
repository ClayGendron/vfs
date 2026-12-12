"""Spike for a direct directory and a literal-root glob. Probe grants before materializing the scope."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from fixture import BANDS, Population
from matrix import OBSERVE, VERBS, Meter, compare
from sqlalchemy import event, select, text, union_all
from stores import TARGET, emit, must, store

from vfs.authority import Authority, Principal
from vfs.paths import Path
from vfs.storage.backends.database import backend, grep, search
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database import DatabaseStorage
    from vfs.storage.backends.database.rights import Visibility


async def candidates(db: AsyncSession, table: Table, view: Visibility, pin_owner: bool) -> tuple[list[str], list[int]]:
    """Live /scope descendants only. Read the pieces clipped to the strict subtree."""
    c = table.c
    lo, hi = "/scope/", "/scope0"
    q = select(c.id, c.path, c.kind, c.owner_id, c.everyone_level).where(c.deleted_at.is_(None))
    scoped = q.where(c.path > lo, c.path < hi)
    rights = view.rights
    probes = [scoped.where(c.everyone_level.in_([rank for rank in LEVEL_RANK.values() if rank >= rights.need]))]
    for arm in rights.owner_arms:
        if pin_owner:
            owner = text(
                "SELECT id,path,kind,owner_id,everyone_level FROM vfs_entries "
                "INDEXED BY ix_vfs_entries_owner_id WHERE deleted_at IS NULL AND owner_id=:owner "
                "AND path>:lo AND path<:hi"
            ).bindparams(owner=arm.owner, lo=lo, hi=hi)
            probes.append(owner.columns(c.id, c.path, c.kind, c.owner_id, c.everyone_level))
        else:
            probes.append(scoped.where(c.owner_id == arm.owner))
    grant = rights.ranges().arms
    points = [p for p in grant.points if lo < p < hi]
    if points:
        probes.append(q.where(c.path.in_(points)))
    for left, right in grant.opens:
        if max(left, lo) < min(right, hi):
            probes.append(q.where(c.path > max(left, lo), c.path < min(right, hi)))
    paths, ids = set(), set()
    for m in (await db.execute(union_all(*probes))).mappings():
        if not view.holds(m, view.need):
            continue
        p = m["path"]
        while p != "/scope":
            paths.add(p)
            p = p.rsplit("/", 1)[0]
        if m["kind"] == "file":
            ids.add(m["id"])
    return sorted(paths), sorted(ids)


@contextmanager
def scoped(storage: DatabaseStorage, verb: str, pin_owner: bool) -> Iterator[list[int]]:
    """The original target check, final authorization and pattern matching remain in place."""
    host = storage._host
    engine = host.engine.sync_engine
    key = verb + "_rows"
    actual = getattr(backend, key)
    trace = []

    async def probe(*args: Any, **kw: Any) -> Any:
        view = args[6] if verb == "ls" else kw["view"]
        paths, ids = await candidates(args[0], args[1].entry, view, pin_owner)

        async def allow(*a: Any, **k: Any) -> list[int]:
            trace.append(len(ids))
            return ids

        def filter_paths(conn: Any, stmt: Any, multi: Any, params: Any, options: Any) -> tuple:
            if hasattr(stmt, "selected_columns"):
                keys = set(stmt.selected_columns.keys())
                wanted = {"path", "kind", "owner_id", "everyone_level"}
                if wanted <= keys and (verb == "glob" or "parent_id" in keys):
                    trace.append(len(paths))
                    stmt = stmt.where(args[1].entry.c.path.in_(paths))
            return stmt, multi, params

        if verb in ("grep", "search"):
            with patch.object(grep if verb == "grep" else search, "allow_list_ids", allow):
                return await actual(*args, **kw)
        event.listen(engine, "before_execute", filter_paths, retval=True)
        try:
            return await actual(*args, **kw)
        finally:
            event.remove(engine, "before_execute", filter_paths)

    with patch.object(backend, key, probe):
        yield trace


async def measure(storage: DatabaseStorage, engine: str, size: int, visible: int, free: bool = False) -> None:
    """Compare the one-hit scope with direct lookups of its only readable file in the same snapshot of data."""
    m = Meter(engine == "postgres", OBSERVE.format(storage._host.tables.entry.schema))
    m.install(storage)
    for n in BANDS:
        if n > visible:
            break
        caller = Authority.of(Principal(f"v{n}"))
        await must(storage.read(path=Path(TARGET), authority=caller))
        for op in ("ls", "glob", "grep", "search"):
            if op == "search" and (n != 100 or size > 100_000):
                continue
            direct = dict(VERBS[op])
            if op == "ls":
                direct["path"] = Path(TARGET)
            elif op == "glob":
                direct["patterns"] = (TARGET,)
            else:
                direct["globs"] = (TARGET,)
            control = await must(getattr(storage, op)(**direct, authority=caller))
            with scoped(storage, op, engine == "sqlite" and not free) as trace:
                m.start()
                result = await must(getattr(storage, op)(**VERBS[op], authority=caller))
                work = m.stop()
            assert trace == [1], trace
            changed = compare(result.model_dump(), control.model_dump())
            assert not changed and len(result.rows) == 1, (n, op, changed)
            emit(
                dict(
                    engine=engine,
                    size=size,
                    free=free,
                    visible=n,
                    call=op,
                    **work,
                    allowed=trace[0],
                    changed=changed,
                )
            )


async def run(engine: str, through: int, free: bool) -> None:
    async with store(engine) as storage:
        data = Population(storage)
        await data.seed()
        stages = [(50_000, 50_000), (100_000, 50_000), (1_000_000, 500_000)]
        if through == 10_000:
            stages = [(10_000, 1000)]
        for size, top in stages:
            if size > through:
                break
            await data.grow(size, top)
            if size != 50_000:
                await measure(storage, engine, size, top, free)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["sqlite", "postgres"])
    parser.add_argument("--through", type=int, choices=(10_000, 100_000, 1_000_000), default=1_000_000)
    parser.add_argument("--free", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.engine, args.through, args.free))
