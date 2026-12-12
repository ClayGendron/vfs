"""Falsification probe for replacing one parent increment by a shared guard and per-lane increments.

This is intentionally incomplete. Only single-parent sibling creates have a
replacement writer. The return of a caller naming the parent exposes an
unchanged reader. Fold each trial into the scratch parent before the next.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path as LocalPath
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from fixture import BATCH_CALLER, checked, emit, postgres
from hot import LANE, raced
from meter import Meter
from sqlalchemy import bindparam, text

from vfs.models import Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import writes
from vfs.storage.backends.database.dialects import StaleSnapshot

if TYPE_CHECKING:
    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import AsyncSession

VIRTUAL_VERSION = """SELECT version,coalesce(sum(delta),0),count(s.lane)
    FROM vfs_entries e LEFT JOIN load_lanes s ON s.parent=e.entry_id
    WHERE path='/hot' GROUP BY e.entry_id,version"""


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=LocalPath, required=True)
    parser.add_argument("--total", type=int, default=160)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--stale-proof", action="store_true", help="Use a fresh empty scratch database")
    args = parser.parse_args()
    if args.total <= 0 or args.total % 16:
        raise ValueError("Use a positive multiple of 16")
    m = Meter("hot")
    report = {"pairs": []}
    try:
        checked(await m.store.first_touch())
        kind = "uuid" if postgres() else "blob"
        async with m.store._host.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True})
            await session.execute(
                text(f"""CREATE TABLE IF NOT EXISTS load_lanes
              (parent {kind} NOT NULL,lane integer NOT NULL, delta bigint NOT NULL, PRIMARY KEY(parent,lane))""")
            )
            await session.commit()
        if args.stale_proof:
            outcome = await _condition(m)
            args.save.write_text(json.dumps(outcome, indent=2) + "\n")
            return
        report["guard"] = await _guard(m)
        for index, lanes in enumerate((8, 16, 16, 8)):
            for striped in (True, False) if index % 2 else (False, True):
                pair = await _pair(m, lanes, args.total, striped, f"{args.tag}-{index}-{int(striped)}")
                report["pairs"].append(pair)
                emit(pair)
        for striped in (False, True):
            name = f"{args.tag}-parent-{int(striped)}"
            report["striped" if striped else "direct"] = await _visible(m, striped, name)
        report["named_after_wait"] = await _correct_named(m, args.tag)
        args.save.write_text(json.dumps(report, indent=2) + "\n")
    finally:
        await m.store.close()


async def _condition(m: Meter) -> dict:
    """Test a real source-directory precondition on a fresh disposable store."""
    parent = Path("/hot")
    checked(await m.store.write(entries=[Entry(path=parent, kind="directory")], authority=BATCH_CALLER), 1, "created")
    reports = {}
    for mode in ("direct", "striped", "after_fold"):
        seen = checked(await m.store.stat(path=parent, authority=BATCH_CALLER), 1).rows[0]
        if seen.vid is None:
            raise ValueError("Expected versioned directory")
        child = Entry(path=Path(f"/hot/{mode}.txt"), content="created after stat")
        with _writer(mode != "direct"):
            checked(await m.store.write(entries=[child], authority=BATCH_CALLER), 1, "created")
        if mode == "after_fold":
            await _fold(m)
        base, delta, _ = await _version(m)
        dest = Path(f"/copy_{mode}")
        copy = await m.store.copy(
            operations=[ResolvedPair(parent, dest)], if_vids={parent: seen.vid}, authority=BATCH_CALLER
        )
        at_dest = await m.store.read(path=Path(f"{dest}/{mode}.txt"), authority=BATCH_CALLER)
        reports[mode] = {
            "version_at_stat": seen.version,
            "base": base,
            "effective": base + delta,
            "accepted": copy.success,
            "errors": [str(e.kind) for e in copy.errors],
            "new_child_copied": bool(at_dest.success and at_dest.rows and at_dest.rows[0].content == child.content),
        }
        if mode == "striped":
            await _fold(m)
    return reports


async def _values(
    session: AsyncSession, entry: Table, _budget: int, _membership: int, pairs: list[tuple[str, str]], **_options: Any
) -> None:
    if len(pairs) != 1 or pairs[0][1] != "/hot":
        raise ValueError(pairs)
    await _bump(session, entry, pairs[0][0], pairs[0][1], LANE.get())


async def _rowcount(
    session: AsyncSession, entry: Table, _membership: int, pairs: list[tuple[str, str]], **options: Any
) -> None:
    await _values(session, entry, 0, _membership, pairs, **options)


async def _bump(session: AsyncSession, entry: Table, parent: str, path: str, lane: int) -> None:
    guard = "FOR SHARE" if postgres() else ""
    query = text(f"""WITH stable AS (
        SELECT entry_id FROM vfs_entries WHERE entry_id=:id AND path=:path AND deleted_at IS NULL {guard}
    )
    INSERT INTO load_lanes (parent,lane,delta) SELECT entry_id,:lane,1 FROM stable WHERE true
    ON CONFLICT(parent,lane) DO UPDATE SET delta=load_lanes.delta+1 RETURNING delta""")
    query = query.bindparams(bindparam("id", type_=entry.c.entry_id.type))
    if not (await session.execute(query, {"id": parent, "path": path, "lane": lane})).first():
        raise StaleSnapshot("stale parent")


def _writer(striped: bool) -> Any:
    return patch.multiple(
        writes,
        _bump_by_values=_values if striped else writes._bump_by_values,
        _bump_by_rowcount=_rowcount if striped else writes._bump_by_rowcount,
    )


async def _version(m: Meter) -> tuple[int, int, int]:
    async with m.store._host.session_factory() as session:
        base, added, width = (await session.execute(text(VIRTUAL_VERSION))).one()
        return int(base), int(added), int(width)


async def _fold(m: Meter) -> None:
    async with m.store._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await session.execute(
            text("""UPDATE vfs_entries
           SET version=version+(SELECT coalesce(sum(delta),0) FROM load_lanes WHERE parent=vfs_entries.entry_id)
           WHERE path='/hot'""")
        )
        await session.execute(
            text("DELETE FROM load_lanes WHERE parent=(SELECT entry_id FROM vfs_entries WHERE path='/hot')")
        )
        await session.commit()


async def _pair(m: Meter, lanes: int, total: int, striped: bool, tag: str) -> dict:
    start, added, _ = await _version(m)
    if added:
        raise ValueError("unexpected pending deltas")
    with _writer(striped):
        result = await raced(m, lanes, total, True, tag)
    final, delta, width = await _version(m)
    if final + delta - start != result["ok"] or (striped and delta != result["ok"]):
        raise ValueError((start, final, delta, width, result))
    result.update(
        strategy="stripes" if striped else "direct", width=width, committed_version_step=final + delta - start
    )
    if striped:
        await _fold(m)
    return result


async def _visible(m: Meter, striped: bool, name: str) -> dict:
    initial, _, _ = await _version(m)
    entries = [Entry(path=Path("/hot"), kind="directory"), Entry(path=Path(f"/hot/{name}.txt"), content="child")]
    with _writer(striped):
        result = checked(await m.store.write(entries=entries, authority=BATCH_CALLER), 2)
    observed = next(item.version for item in result.rows if str(item.path) == "/hot")
    base, added, _ = await _version(m)
    if striped:
        await _fold(m)
    if base + added != initial + 1:
        raise ValueError((base, added, initial))
    return {"before": initial, "returned": observed, "base": base, "effective": base + added}


async def _correct_named(m: Meter, tag: str) -> dict:
    """First a real, paused sibling. A write returning its parent must wait, then read the stripes too."""
    staged, release = asyncio.Event(), asyncio.Event()
    rival = Meter("probe")
    checked(await rival.store.first_touch())
    rival.clear()
    original = writes._bump_parents

    async def choose(
        session: AsyncSession, entry: Table, profile: Any, budget: int, membership: int, plan: Any
    ) -> list:
        if "/hot" in {str(path) for path, _ in plan.pending}:
            errors = await original(session, entry, profile, budget, membership, plan)
            if not errors:
                base, delta, _ = (await session.execute(text(VIRTUAL_VERSION))).one()
                plan.bump_versions["/hot"] = int(base + delta)
            return errors
        await _values(session, entry, budget, membership, [(plan.derive_bumps()["/hot"], "/hot")])
        staged.set()
        await release.wait()
        return []

    before, _, _ = await _version(m)
    first = [Entry(path=Path(f"/hot/{tag}-held.txt"), content="held")]
    second = [Entry(path=Path("/hot"), kind="directory"), Entry(path=Path(f"/hot/{tag}-named.txt"), content="named")]
    try:
        with patch.object(writes, "_bump_parents", choose):
            held = asyncio.create_task(m.store.write(entries=first, authority=BATCH_CALLER))
            signal = asyncio.create_task(staged.wait())
            try:
                done, _ = await asyncio.wait((held, signal), return_when=asyncio.FIRST_COMPLETED)
                if held in done:
                    raise ValueError(held.result())
                named = asyncio.create_task(rival.store.write(entries=second, authority=BATCH_CALLER))
                while not _queued(rival.report()):
                    if named.done():
                        raise ValueError(named.result())
                    await asyncio.sleep(0.002)
            finally:
                release.set()
                signal.cancel()
                checked(await held, 1, "created")
            result = checked(await named, 2)
            reported = next(item.version for item in result.rows if str(item.path) == "/hot")
        locks = rival.report()
        prior = checked(await rival.store.stat(path=Path("/hot"), authority=BATCH_CALLER), 1).rows[0].version
        base, added, _ = await _version(m)
        await _fold(m)
        after = checked(await rival.store.stat(path=Path("/hot"), authority=BATCH_CALLER), 1).rows[0].version
        if before + 2 != reported or reported != base + added or after != reported:
            raise ValueError((before, reported, base + added, after))
        return {
            "before": before,
            "returned": reported,
            "before_fold_stat": prior,
            "effective": base + added,
            "after_fold_stat": after,
            "rival": locks,
        }
    finally:
        await rival.store.close()


async def _guard(m: Meter) -> dict:
    """A shared proof excludes a simultaneous UPDATE. A wrong path cannot mint a counter."""
    rival = Meter("probe")
    checked(await rival.store.first_touch())
    rival.clear()
    session_factory = m.store._host.session_factory
    entry = m.store._host.tables.entry

    async def conflict() -> None:
        async with rival.store._host.session_factory() as other:
            await other.connection(execution_options={"vfs_writer": True})
            await other.execute(text("UPDATE vfs_entries SET path=path WHERE path='/hot'"))
            await other.rollback()

    try:
        initial = await _version(m)
        async with session_factory() as holder:
            await holder.connection(execution_options={"vfs_writer": True})
            key = (await holder.execute(entry.select().where(entry.c.path == "/hot"))).one().entry_id
            try:
                await _bump(holder, entry, key, "/detached", 0)
            except StaleSnapshot:
                refused = 1
            else:
                raise ValueError("Stale path accepted")
            await _bump(holder, entry, key, "/hot", 0)
            waiter = asyncio.create_task(conflict())
            try:
                while not _queued(rival.report()):
                    if waiter.done():
                        raise ValueError(waiter.result())
                    await asyncio.sleep(0.002)
                visible = await _version(m)
                if visible != initial or waiter.done():
                    raise ValueError((visible, initial))
            finally:
                await holder.rollback()
                await waiter
        after = await _version(m)
        if initial != after:
            raise ValueError("rollback left a counter")
        return {"wrong_path_refused": refused, "prior_version_visible": 1, "rollback_clean": 1, "rival": rival.report()}
    finally:
        await rival.store.close()


def _queued(report: dict) -> bool:
    if postgres():
        return any(key.startswith("waiting_") for key in report)
    return report["shm_attempts_busy"]["exclusive_offset_0"][1] > 0


if __name__ == "__main__":

    async def _bounded() -> None:
        async with asyncio.timeout(360):
            await main()

    asyncio.run(_bounded())
