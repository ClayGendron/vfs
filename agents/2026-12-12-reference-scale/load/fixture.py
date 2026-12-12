"""Bulk-load a scratch VFS mount from one real file, then publish real search deltas.

Run once on an empty database before traffic.py. No table drops or remounts.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path as LocalPath
from time import monotonic
from typing import Any

from sqlalchemy import text

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

FILES_PER_DIR = 1000
WRITE_BATCH = 10_000
DESK = "/dept/unit/team/shared/desk"
BULK = "/dept/unit/team/shared/bulk"
SCOPE = (DESK + "/*.txt",)
BATCH_CALLER = Authority.of(Principal("batch"))
SEED = "/seed.txt"
TEMPLATE = "tin"
LOG = "vfs_load_"

# ---------------------------------------------------------------------------
# Scratch store and workload
# ---------------------------------------------------------------------------


def emit(*values: object) -> None:
    sys.stdout.write(" ".join(map(str, values)) + "\n")
    sys.stdout.flush()


def postgres() -> bool:
    return os.environ["LOAD_URL"].startswith("postgresql+asyncpg://")


def mount(role: str) -> DatabaseStorage:
    args = {}
    if postgres():
        args["connect_args"] = {
            "server_settings": {
                "application_name": LOG + role,
                "log_lock_waits": "on",
                "deadlock_timeout": "1ms",
                "client_min_messages": "log",
            }
        }
    return DatabaseStorage(url=os.environ["LOAD_URL"], engine_arguments=args)


def checked(answer: Any, rows: int | None = None, status: str | None = None) -> Any:
    if not answer.success:
        raise ValueError(str(answer.errors[:2]))
    if rows is not None and len(answer.rows) != rows:
        raise ValueError((len(answer.rows), rows))
    if status and {row.status for row in answer.rows} != {status}:
        raise ValueError((str(answer.rows[:1]), status))
    return answer


def batch_entries(revision: int) -> list[Entry]:
    return [Entry(path=Path(f"{BULK}/f{i:05}.txt"), content=body(revision, i)) for i in range(WRITE_BATCH)]


def body(revision: int, index: int) -> str:
    return (f"edition {revision} item {index}\n" + "easy text for measurement\n" * 160)[:4096]


async def facts(store: DatabaseStorage) -> dict[str, int]:
    async with store._host.session_factory() as session:
        sql = """SELECT count(*), sum(CASE WHEN kind = 'file' THEN 1 ELSE 0 END),
            sum(CASE WHEN encoded THEN 0 ELSE 1 END),
            (SELECT count(*) FROM vfs_content), (SELECT count(*) FROM vfs_versions),
            (SELECT count(*) FROM vfs_chunks), (SELECT count(*) FROM vfs_segments),
            (SELECT count(*) FROM vfs_edges)
            FROM vfs_entries"""
        values = (await session.execute(text(sql))).one()
        return dict(
            zip(("entries", "files", "dirty", "texts", "versions", "chunks", "segments", "edges"), values, strict=True)
        )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", type=int, default=20, help="Number of 50k-file groups")
    parser.add_argument("--first", type=int, default=0, help="Resume after a completed group")
    parser.add_argument("--save", type=LocalPath, required=True)
    args = parser.parse_args()
    store = mount("seed")
    async with asyncio.timeout(1600):
        try:
            checked(await store.first_touch())
            if not args.first:
                await _base(store, args.groups)
            for group in range(args.first, args.groups):
                started = monotonic()
                await _seed(store, group)
                elapsed = monotonic() - started
                checked(await store.refresh())
                emit(f"group {group + 1} seed {elapsed:.2f} refresh {monotonic() - started - elapsed:.2f}")
            async with store._host.session_factory() as session:
                await session.connection(execution_options={"vfs_writer": True})
                await session.execute(text("ANALYZE"))
                await session.commit()
            report = await facts(store)
            last = f"/cold/d{args.groups * 50 - 1:04}/f999.txt"
            for path in ["/cold/d0000/f000.txt", last]:
                answer = checked(await store.read(path=Path(path), authority=BATCH_CALLER), 1)
                if answer.rows[0].content != TEMPLATE:
                    raise ValueError(path)
            files = args.groups * 50 * FILES_PER_DIR + WRITE_BATCH + 17
            if (
                report["dirty"]
                or report["files"] != files
                or report["texts"] != files
                or report["versions"] != files
                or report["edges"] != report["entries"] - 1
            ):
                raise ValueError(report)
            emit(report)
            args.save.write_text(json.dumps(report, indent=2) + "\n")
        finally:
            await store.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _base(store: DatabaseStorage, groups: int) -> None:
    if (await facts(store))["files"]:
        raise ValueError("Use a new scratch mount")
    entries = [Entry(path=Path(SEED), content=TEMPLATE)]
    entries += [Entry(path=Path(f"{DESK}/f{i:02}.txt"), content=f"lantern {i}\n") for i in range(16)]
    dirs = [f"/cold/d{i:04}" for i in range(groups * 50)]
    dirs += [f"/shard/d{i:02}" for i in range(16)]
    dirs += ["/hot", "/small", BULK]
    entries += [Entry(path=Path(d), kind="directory") for d in dirs]
    checked(await store.write(entries=entries, parents=True, authority=BATCH_CALLER), len(entries))
    checked(await store.write(entries=batch_entries(0), authority=BATCH_CALLER), WRITE_BATCH, "created")
    emit("warm rows inserted")
    checked(await store.rebuild())
    emit("hot base indexed")


async def _seed(store: DatabaseStorage, group: int) -> None:
    """Set-seed, preserving all entry indexes and the example's measured stamps and body metadata."""
    start = group * 50
    upper = start + 50
    if postgres():
        numbers = "generate_series(0,999) AS numbers(n)"
        leaf = "lpad(cast(n as text),3,'0')"
        identity = "cast('0000000000000000000000000' || substr(d.name,2) || " + leaf + " as uuid)"
    else:
        numbers = (
            "(WITH RECURSIVE numbers(n) AS (SELECT 0 UNION ALL SELECT n+1 FROM numbers WHERE n<999)"
            " SELECT n FROM numbers)"
        )
        leaf = "printf('%03d',n)"
        identity = "cast('000000000' || substr(d.name,2) || " + leaf + " as blob)"
    queries = [
        f"""CREATE TEMP TABLE seeded AS
            SELECT {identity} AS eid,d.entry_id AS parent,d.name AS segment,
              'f' || {leaf} || '.txt' AS leaf,d.path || '/f' || {leaf} || '.txt' AS target
            FROM vfs_entries d CROSS JOIN {numbers}
            WHERE d.path >= '/cold/d{start:04}' AND d.path < '/cold/d{upper:04}' AND d.kind = 'directory'""",
        """INSERT INTO vfs_entries
            (entry_id,parent_id,path,name,kind,version,body_version,content_hash,mime_type,ext,lines,size_bytes,
            executable,chunked,encoded,indexable,chunk_source_hash,chunk_generation,link_source_hash,link_generation,
            source,owner_id,everyone_level,created_at,updated_at)
            SELECT s.eid,s.parent,s.target,s.leaf,t.kind,t.version,t.body_version,t.content_hash,t.mime_type,t.ext,
            t.lines,t.size_bytes,t.executable,t.chunked,false,t.indexable,t.chunk_source_hash,t.chunk_generation,
            t.link_source_hash,t.link_generation,t.source,t.owner_id,t.everyone_level,t.created_at,t.updated_at
            FROM vfs_entries t CROSS JOIN seeded s
            WHERE t.path='/seed.txt'""",
        """INSERT INTO vfs_versions
            (entry_id,version_number,payload_kind,content_hash,lines,size_bytes,actor,provenance,source_identity,
              grant_revision,created_at,source,lines_added,lines_removed)
            SELECT s.eid,v.version_number,v.payload_kind,v.content_hash,v.lines,v.size_bytes,v.actor,v.provenance,
              v.source_identity,v.grant_revision,v.created_at,v.source,v.lines_added,v.lines_removed
            FROM vfs_entries t JOIN vfs_versions v ON t.entry_id=v.entry_id CROSS JOIN seeded s
            WHERE t.path='/seed.txt'""",
        """INSERT INTO vfs_content (entry_id,created_at,content)
            SELECT s.eid,v.created_at,v.content
            FROM vfs_entries t JOIN vfs_content v ON t.entry_id=v.entry_id CROSS JOIN seeded s
            WHERE t.path='/seed.txt'""",
        """INSERT INTO vfs_chunks (entry_id,chunk_index,line_start,line_end,content_hash,encoded,content)
            SELECT s.eid,v.chunk_index,v.line_start,v.line_end,v.content_hash,v.encoded,v.content
            FROM vfs_entries t JOIN vfs_chunks v ON t.entry_id=v.entry_id CROSS JOIN seeded s
            WHERE t.path='/seed.txt'""",
        """INSERT INTO vfs_edges (source_id,target_id,edge_type,provenance)
            SELECT parent,eid,'fs','system' FROM seeded""",
        """INSERT INTO vfs_segments (segment,entry_id) SELECT 'cold',eid FROM seeded""",
        """INSERT INTO vfs_segments (segment,entry_id) SELECT segment,eid FROM seeded""",
        "DROP TABLE seeded",
    ]
    async with store._host.session_factory() as session:
        await session.connection(execution_options={"vfs_writer": True})
        for query in queries:
            await session.execute(text(query))
        await session.commit()


if __name__ == "__main__":
    asyncio.run(main())
