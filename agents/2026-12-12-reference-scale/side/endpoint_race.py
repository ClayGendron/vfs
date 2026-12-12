"""Challenge a missing-link repair with a parent purge between detection and application.

Only the scratch guarded arm changes a decision. The first rebuild runs through
the public API with one scheduling hook. The second has no hooks at all.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path as FilePath
from typing import Any
from unittest.mock import patch

from endpoint import oracle
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError
from stores import SYSTEM, must, store, write

from vfs.paths import Path
from vfs.storage.backends.database import maintenance
from vfs.storage.backends.database.edges import collect_edge_drift, repair_edge_drift


async def conflict(db: Any, parent: str, *, nonkey: bool) -> int:
    """Probe the lock a parent destroy or non-key update would request. Always roll back."""
    entry = db._host.tables.entry
    async with db._host.engine.connect() as conn:
        sqlite = conn.dialect.name == "sqlite"
        if sqlite:
            await conn.execution_options(vfs_writer=True, vfs_busy_timeout_ms=0)
        try:
            stmt = select(entry.c.id).where(entry.c.entry_id == parent).with_for_update(nowait=True, key_share=nonkey)
            assert (await conn.execute(stmt)).scalar_one()
        except DBAPIError as exc:
            if sqlite:
                assert getattr(exc.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY
            else:
                assert getattr(exc.orig, "sqlstate", None) == "55P03"
            return 1
        return 0


async def challenge(engine: str, purge: bool, guard: str) -> None:
    async with store(engine) as db:
        await write(db, {"/d/x.txt": "x"})
        await must(db.delete(path=Path("/d/x.txt"), authority=SYSTEM))
        await must(db.delete(path=Path("/d"), authority=SYSTEM))
        t = db._host.tables
        e, x = t.entry.c, t.edges.c
        async with db._host.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True})
            child, parent = (
                await session.execute(
                    select(e.entry_id, e.parent_id).where(e.path == "/d/x.txt", e.deleted_at.is_not(None))
                )
            ).one()
            # One missing mirror, seeded before either of the two verbs runs.
            removed = await session.execute(delete(t.edges).where(x.target_id == child, x.edge_type == "fs"))
            assert getattr(removed, "rowcount", None) == 1
            await session.commit()

        counts = Counter()

        async def collect(session: Any, tables: Any, state: Any) -> Any:
            result = await collect_edge_drift(session, tables, state)
            assert len(state.deltas) == 1 and state.deltas[0].missing
            delta = state.deltas[0]
            assert (delta.entry_id, delta.parent_id) == (child, parent)
            assert not state.dangling and not delta.wrong_row_ids
            counts["collected"] += 1
            if purge:
                await must(db.destroy(path=Path("/.vfs/trash/d"), authority=SYSTEM))
                counts["purges"] += 1
            return result

        async def repair(session: Any, tables: Any, profile: Any, budget: int, state: Any) -> Any:
            if guard != "current":
                # Deliberately narrow. Only the single absent-row addition in this fixture.
                assert len(state.deltas) == 1
                keys = sorted([parent, child])
                stmt = (
                    select(e.entry_id, e.parent_id)
                    .where(e.entry_id.in_(keys))
                    .order_by(e.entry_id)
                    .with_for_update(nowait=True, read=guard == "key_share", key_share=guard == "key_share")
                )
                held = dict((await session.execute(stmt)).all())
                counts["held"] = len(held)
                if held.get(child) != parent or parent not in held:
                    state.deltas.clear()
                    counts["skipped"] += 1
            result = await repair_edge_drift(session, tables, profile, budget, state)
            # Keep the transaction open after its last statement and before commit.
            async with db._host.engine.connect() as reader:
                seen = await reader.scalar(select(e.parent_id).where(e.entry_id == child))
                assert seen == parent
                counts["reads"] += 1
            if not purge:
                counts["exclusive_conflict"] = await conflict(db, parent, nonkey=False)
                counts["nonkey_conflict"] = await conflict(db, parent, nonkey=True)
            return result

        with (
            patch.object(maintenance, "collect_edge_drift", collect),
            patch.object(maintenance, "repair_edge_drift", repair),
        ):
            first = await must(db.rebuild())
        counts["first_warnings"] = len(first.errors)
        async with db._host.engine.connect() as conn:
            counts["same_parent"] = int((await conn.scalar(select(e.parent_id).where(e.entry_id == child))) == parent)
            counts["parent_present"] = int((await conn.scalar(select(e.id).where(e.entry_id == parent))) is not None)
            counts["incoming"] = len(
                (await conn.execute(select(x.id).where(x.target_id == child, x.edge_type == "fs"))).all()
            )
            drift = await oracle(conn, t)
        assert all(row[0] == "dangling" for row in drift)
        counts["dangling"] = sum(drift.values())
        again = await must(db.rebuild())
        counts["next_warnings"] = len(again.errors)
        async with db._host.engine.connect() as conn:
            assert not await oracle(conn, t)
        version = db._host.engine.dialect.server_version_info
        assert version
        row = {
            "engine": engine,
            "version": ".".join(map(str, version)),
            "purge": purge,
            "guard": guard,
            "counts": counts,
        }
        verify(row)
        sys.stdout.write(json.dumps(row, sort_keys=True) + "\n")
        sys.stdout.flush()


def verify(row: dict) -> None:
    purge, guard = row["purge"], row["guard"]
    guarded = guard != "current"
    c = Counter(row["counts"])
    assert c["collected"] == c["same_parent"] == 1 and c["purges"] == int(purge)
    assert c["parent_present"] == int(not purge)
    assert c["held"] == (2 - int(purge) if guarded else 0)
    assert c["skipped"] == int(guarded and purge)
    assert c["incoming"] == c["first_warnings"] == 1 - c["skipped"]
    assert c["dangling"] == c["next_warnings"] == int(purge and not guarded)
    assert c["reads"] == 1
    if not purge:
        assert c["exclusive_conflict"] == int(guarded or row["engine"] == "sqlite")
        assert c["nonkey_conflict"] == int(guard == "exclusive" or row["engine"] == "sqlite")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--postgres-only", action="store_true")
    args = parser.parse_args()
    if args.check:
        with FilePath(__file__).with_suffix(".jsonl").open() as source:
            rows = [json.loads(line) for line in source]
        assert len({(r["version"], r["purge"], r["guard"]) for r in rows}) == len(rows) == 36
        assert {r["version"].split(".")[0] for r in rows if r["engine"] == "postgres"} == {"15", "16", "17", "18", "19"}
        assert sum(r["engine"] == "sqlite" for r in rows) == 6
        for r in rows:
            verify(r)
        return
    for engine in ("postgres",) if args.postgres_only else ("sqlite", "postgres"):
        for purge in (False, True):
            for guard in ("current", "exclusive", "key_share"):
                async with asyncio.timeout(15):
                    await challenge(engine, purge, guard)


if __name__ == "__main__":
    asyncio.run(main())
