"""What one batch of records written alone costs: 5,000 rows of the eight-column record table in one commit.

Usage: uv run python h4_record_batch.py <empty scratch directory>
A measurement for the Cost section, not a test: statements are counted, and the time is one machine's.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import time

COLUMNS = 8
PARAMETERS = 32_700
ROWS_A_STATEMENT = PARAMETERS // COLUMNS
BATCH = 5_000
EXISTING = 100_000


def main(base: str) -> None:
    db = sqlite3.connect(os.path.join(base, "records.db"), isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(
        "CREATE TABLE vfs_local_files (path TEXT PRIMARY KEY, kind TEXT NOT NULL, size INTEGER, mtime_ns INTEGER,"
        " inode INTEGER, executable INTEGER NOT NULL, content_hash TEXT, settled INTEGER NOT NULL) WITHOUT ROWID"
    )

    def rows(start: int, count: int, inode_base: int):
        return [(f"/d{i // 100:05d}/f{i:07d}.md", "f", 4096, 1_700_000_000_000_000_000 + i, inode_base + i, 0, "a" * 64, 1) for i in range(start, start + count)]

    def write(batch) -> tuple[int, float]:
        statements = 0
        began = time.perf_counter()
        db.execute("BEGIN IMMEDIATE")
        for at in range(0, len(batch), ROWS_A_STATEMENT):
            chunk = batch[at : at + ROWS_A_STATEMENT]
            marks = ",".join(["(?,?,?,?,?,?,?,?)"] * len(chunk))
            db.execute(f"INSERT OR REPLACE INTO vfs_local_files VALUES {marks}", [v for row in chunk for v in row])
            statements += 1
        db.execute("COMMIT")
        return statements, time.perf_counter() - began

    print("sqlite", sqlite3.sqlite_version, "| rows a statement", ROWS_A_STATEMENT)
    for at in range(0, EXISTING, BATCH):
        write(rows(at, BATCH, 0))
    times = []
    for at in range(0, EXISTING, BATCH):
        statements, seconds = write(rows(at, BATCH, 10_000_000))
        times.append(seconds)
    print(f"records written alone over {EXISTING:,} existing: {len(times)} commits, {statements} statements a commit,"
          f" writer held {min(times) * 1000:.0f} to {max(times) * 1000:.0f} ms a commit, {sum(times):.2f} s in all")


if __name__ == "__main__":
    main(sys.argv[1])
