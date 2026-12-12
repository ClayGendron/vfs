"""Snapshot a local PostgreSQL pipeline process and its private schema, including partial runs."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import asyncpg


def proc(pid: int) -> dict[str, float | int]:
    directory = Path("/proc") / str(pid)
    fields = (directory / "stat").read_text().split()
    memory = (directory / "status").read_text()
    ticks = os.sysconf("SC_CLK_TCK")
    elapsed = float(Path("/proc/uptime").read_text().split()[0]) - int(fields[21]) / ticks
    return {
        "age_s": round(elapsed, 2),
        "cpu_s": (int(fields[13]) + int(fields[14])) / ticks,
        "hwm_kib": int(memory.split("VmHWM:")[1].split()[0]),
    }


async def sample(conn: Any, args: argparse.Namespace) -> dict[str, Any]:
    row = await conn.fetchrow(
        "SELECT calls,rows,wal_bytes::bigint AS wal_bytes,total_exec_time AS update_ms "
        "FROM pg_stat_statements WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database()) "
        "AND starts_with(query,$1)",
        f"UPDATE {args.schema}.vfs_chunks SET embedding=",
    )
    counts = await conn.fetchrow(
        f"SELECT count(*) AS chunks,count(embedding) AS landed, "
        f"pg_relation_size('{args.schema}.ix_vfs_chunks_embedding') AS ann_bytes "
        f"FROM {args.schema}.vfs_chunks"
    )
    return {"process": proc(args.pid), "pg_update": dict(row) if row else {}, "committed": dict(counts)}


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int)
    parser.add_argument("schema")
    parser.add_argument("--database", default="embed")
    args = parser.parse_args()
    if not re.fullmatch("night_[0-9a-f]{32}", args.schema):
        parser.error("use a disposable pipeline schema")
    conn = await asyncpg.connect(database=args.database)
    try:
        while True:
            try:
                record = await sample(conn, args)
            except (asyncpg.UndefinedTableError, asyncpg.InvalidSchemaNameError, FileNotFoundError):
                return
            sys.stdout.write(json.dumps(record, sort_keys=True) + "\n")
            sys.stdout.flush()
            await asyncio.sleep(45)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
