"""Stop a real maintenance transaction after its SQL and try changed and adjacent files."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import struct
import sys
from pathlib import Path as LocalPath
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from model2vec import StaticModel
from pipeline import Meter, mount, notebook, write
from sqlalchemy import select
from waits import Watch

from vfs.authority import Authority
from vfs.paths import Path
from vfs.storage.backends.database import maintenance as m
from vfs.storage.backends.database.embed import unit_vector

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

STAGES = {
    "refresh": ("chunk_dirty", "build_delta", "publish_delta", "write_vectors"),
    "rebuild": ("chunk_dirty", "build_epoch", "publish_epoch", "reclaim_epochs", "write_vectors"),
}


async def held_pass(
    db: DatabaseStorage, reader: Watch, producer: Watch, method: str, phase: str, adjacent: int, revision: int
) -> dict[str, Any]:
    paused = asyncio.Event()
    release = asyncio.Event()
    original = getattr(m, phase)

    async def held(*a: Any, **kw: Any) -> Any:
        answer = await original(*a, **kw)
        if not paused.is_set():
            paused.set()
            await asyncio.wait_for(release.wait(), 30)
        return answer

    await write(db, 0, 1, revision)
    for store in [db, reader.db, producer.db]:
        await store._host.settle_statistics()
    with patch.object(m, phase, held):
        task = asyncio.create_task(getattr(db, method)())
        try:
            await asyncio.wait_for(paused.wait(), 30)
            reader.start()
            read = await reader.db.read(path=Path("/night/0000000.ipynb"), authority=Authority.system())
            assert read.success and read.one().content == notebook(0, revision)
            producer.start()
            writer = asyncio.create_task(write(producer.db, adjacent, 1, revision + 1))
            while not writer.done() and not _blocked(producer):
                await asyncio.sleep(0.002)
            done = writer.done()
        finally:
            release.set()
        result = await task
        assert result.success, result.errors
        await writer
        blocked = _blocked(producer)
        assert done != bool(blocked), producer.report()
    repair = await db.refresh()
    assert repair.success, repair.errors
    return {
        "method": method,
        "phase": phase,
        "target": "adjacent" if adjacent else "changed",
        "reader_returned": True,
        "reader_waits": _blocked(reader),
        "producer_returned": done,
        "producer_wait_events": blocked,
    }


async def verify_snapshot(db: DatabaseStorage, revisions: list[int], meter: Meter) -> str:
    copies = [cell["source"] for n, r in enumerate(revisions) for cell in json.loads(notebook(n, r))["cells"]]
    expected = dict(zip(copies, meter.embed_batch(copies), strict=True))
    chunk, entry = db._host.tables.chunks, db._host.tables.entry
    stmt = select(chunk.c.content, chunk.c.embedding, entry.c.chunked, entry.c.encoded).select_from(
        chunk.join(entry, chunk.c.entry_id == entry.c.entry_id)
    )
    checksum = hashlib.sha256()
    async with db._host.engine.connect() as con:
        for body, v, chunked, encoded in await con.execute(stmt.order_by(chunk.c.content)):
            assert chunked and encoded and v is not None
            packed = struct.pack("<256f", *v)
            assert packed == struct.pack("<256f", *unit_vector(expected.pop(body)))
            checksum.update(packed)
    assert not expected
    return checksum.hexdigest()


async def run(args: argparse.Namespace) -> None:
    meter = Meter(StaticModel.from_pretrained(args.model))
    async with mount(args, meter) as (db, _conn, schema, watches):
        reader = Watch(str(db._host.engine.url), schema, meter, 2)
        try:
            assert (await reader.db.first_touch()).success
            await write(db, 0, 2, 0)
            assert (await db.rebuild()).success
            rows = []
            revisions = [0, 0]
            for method, stages in STAGES.items():
                for stage in stages:
                    for target in [0, 1]:
                        rev = len(rows) * 2 + 1
                        async with asyncio.timeout(60):
                            row = await held_pass(db, reader, watches[1], method, stage, target, rev)
                        revisions[0] = rev
                        revisions[target] = rev + 1
                        row["sha256"] = await verify_snapshot(db, revisions, meter)
                        rows.append(row)
            sys.stdout.write(json.dumps({"engine": args.engine, "probes": rows}, sort_keys=True) + "\n")
        finally:
            await reader.db.close()


def _blocked(watch: Watch) -> int:
    report = watch.report()
    return report.get("waiting", 0) + report.get("writer_busy", 0) + report.get("shared_busy", 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["pg", "sqlite"])
    parser.add_argument("--model", type=LocalPath, required=True)
    parser.add_argument("--database", default="embed")
    parser.set_defaults(deferred=False, pending=False, locks=True)
    asyncio.run(run(parser.parse_args()))
