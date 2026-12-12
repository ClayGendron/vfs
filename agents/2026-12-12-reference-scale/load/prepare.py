"""Finish cold subjects, add the foreground overwrite set and prove the lock observers against a held lock."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path as LocalPath
from typing import TYPE_CHECKING

from fixture import BATCH_CALLER, DESK, SCOPE, checked, emit, facts, postgres
from meter import Meter
from sqlalchemy import text

from vfs.models import Entry
from vfs.paths import Path

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

OVERWRITES = 256


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", action="store_true", help="Only re-run calibration on a completed setup")
    parser.add_argument("--save", type=LocalPath, required=True)
    args = parser.parse_args()
    rival = Meter("probe")
    target = Meter("write")
    reader = Meter("read")
    try:
        for m in (target, rival, reader):
            checked(await m.store.first_touch())
        setup = await _complete(target.store, args.prepared)
        for m in (target, rival, reader):
            m.clear()
        search = await _calibrate(rival, target, reader)
        report = {"ready": setup, "probe": target.report(), "reader": reader.report(), "search_under_lock": search}
        emit(report)
        args.save.write_text(json.dumps(report, indent=2) + "\n")
    finally:
        for m in (target, rival, reader):
            await m.store.close()


async def _complete(store: DatabaseStorage, prepared: bool) -> dict:
    if not prepared:
        await _finish(store)
    return await _settings(store)


async def _finish(store: DatabaseStorage) -> None:
    async with store._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await session.execute(
            text("""INSERT INTO vfs_version_subjects(entry_id,version_number,principal_id)
            SELECT entry_id,1,owner_id FROM vfs_entries WHERE kind='file' AND path>='/cold/' AND path<'/cold0'""")
        )
        await session.commit()
    rows = [Entry(path=Path(f"/small/f{i:03}.txt"), content="initial") for i in range(OVERWRITES)]
    checked(await store.write(entries=rows, authority=BATCH_CALLER), len(rows), "created")
    checked(await store.refresh())


async def _settings(store: DatabaseStorage) -> dict:
    counts = await facts(store)
    async with store._host.session_factory() as session:
        counts["subjects"] = (await session.execute(text("SELECT count(*) FROM vfs_version_subjects"))).scalar_one()
        counts["published"] = (
            await session.execute(text("SELECT count(*) FROM vfs_gram_epochs WHERE published_at IS NOT NULL"))
        ).scalar_one()
        if postgres():
            settings = (
                "server_version",
                "fsync",
                "synchronous_commit",
                "log_lock_waits",
                "deadlock_timeout",
                "client_min_messages",
            )
            for key in settings:
                counts[key] = (await session.execute(text(f"SHOW {key}"))).scalar_one()
        else:
            counts["sqlite_version"] = (await session.execute(text("SELECT sqlite_version()"))).scalar_one()
            for key in ("journal_mode", "synchronous", "busy_timeout"):
                counts[key] = (await session.execute(text(f"PRAGMA {key}"))).scalar_one()
    if counts["subjects"] != counts["versions"] or counts["dirty"]:
        raise ValueError(counts)
    return counts


async def _calibrate(rival: Meter, target: Meter, reader: Meter) -> dict:
    async def wanted() -> None:
        async with target.store._host.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True})
            await session.execute(text(lock))
            await session.rollback()

    lock = "SELECT id FROM vfs_entries WHERE path='/seed.txt'"
    if postgres():
        lock += " FOR UPDATE"
    async with rival.store._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await session.execute(text(lock))
        task = asyncio.create_task(wanted())
        try:
            while not _observed(target.report()):
                if task.done():
                    raise ValueError(task.result())
                await asyncio.sleep(0.002)
            if (
                checked(await reader.store.read(path=Path("/seed.txt"), authority=BATCH_CALLER), 1).rows[0].content
                != "tin"
            ):
                raise ValueError("Reader did not see the prior committed body")
            if task.done():
                raise ValueError("Waiter gained the lock before the holder released it")
        finally:
            await session.rollback()
            await task
    async with rival.store._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        await session.execute(text(lock))
        checked(await reader.store.ls(path=Path(DESK), authority=BATCH_CALLER), 16)
        checked(await reader.store.glob(patterns=SCOPE, authority=BATCH_CALLER), 16)
        checked(await reader.store.grep(pattern="lantern", globs=SCOPE, authority=BATCH_CALLER), 16)
        search = checked(await reader.store.search(query="lantern", globs=SCOPE, authority=BATCH_CALLER))
        await session.rollback()
        return {"rows": len(search.rows), "records": [e.kind.value for e in search.errors]}


def _observed(report: dict) -> bool:
    if postgres():
        return any(k.startswith("waiting_") and count for k, count in report.items())
    return report["shm_attempts_busy"]["exclusive_offset_0"][1] > 0


if __name__ == "__main__":

    async def _bounded() -> None:
        async with asyncio.timeout(180):
            await main()

    asyncio.run(_bounded())
