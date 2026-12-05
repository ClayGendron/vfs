"""What the history table of the spec costs on SQLite at sizes far past the reference deployment's.

The table is the one decision 3 of the spec decides, written as SQLite DDL by hand, keyed on
`revision` alone. It is filled with made-up changes, then timed for the operator's queries that
have no index: a window of time, and one principal's changes. Run with:
    uv run --project <checkout> python <this file> <scratch directory>
"""

from __future__ import annotations

import json
import random
import sqlite3
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

DDL = """
CREATE TABLE vfs_rights_history (
    revision INTEGER NOT NULL PRIMARY KEY,
    changed_at DATETIME NOT NULL,
    verb VARCHAR(16) NOT NULL,
    path_prefix VARCHAR(1024),
    principal_id VARCHAR(255) NOT NULL,
    group_id VARCHAR(255),
    level VARCHAR(16),
    previous_level VARCHAR(16),
    previous_revision BIGINT,
    actor VARCHAR(255) NOT NULL,
    actor_kind VARCHAR(16) NOT NULL,
    provenance VARCHAR(16) NOT NULL,
    source_identity VARCHAR(255),
    subjects TEXT NOT NULL
)
"""
LEVELS = ("list", "read", "add", "contribute", "read_write")


def row(revision: int, at: datetime, rng: random.Random) -> tuple[object, ...]:
    verb = rng.choice(("grant", "grant", "revoke", "set_posture", "add_member", "remove_member"))
    person = f"user-{rng.randrange(1_000):04}@example.com"
    actor = f"admin-{rng.randrange(20):02}@example.com"
    member = verb in {"add_member", "remove_member"}
    path = None if member else "/" + "/".join(f"dir{rng.randrange(40)}" for _ in range(rng.randrange(1, 7)))
    principal = "*" if verb == "set_posture" else person
    level = None if verb in {"revoke", "add_member", "remove_member"} else rng.choice(LEVELS)
    return (
        revision, at.isoformat(sep=" "), verb, path, principal,
        f"group:team-{rng.randrange(50)}" if member else None,
        level, rng.choice((None, *LEVELS)) if not member else None, revision - rng.randrange(1, 500) if not member else None,
        actor, "user", "edge", actor, json.dumps([actor], separators=(",", ":")),
    )


def timed(connection: sqlite3.Connection, sql: str, args: tuple[object, ...]) -> tuple[float, int]:
    start = time.perf_counter()
    found = connection.execute(sql, args).fetchone()[0]
    return (time.perf_counter() - start) * 1000, int(found)


def main(scratch: Path) -> None:
    rng = random.Random(7)
    for size in (10_000, 1_000_000):
        db = scratch / f"history-{size}.sqlite"
        db.unlink(missing_ok=True)
        connection = sqlite3.connect(db)
        connection.execute(DDL)
        start = datetime(2026, 1, 1, tzinfo=UTC)
        step = timedelta(days=3650) / size
        connection.executemany(
            "INSERT INTO vfs_rights_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (row(n, start + n * step, rng) for n in range(1, size + 1)),
        )
        connection.commit()
        pages = connection.execute("PRAGMA page_count").fetchone()[0]
        page = connection.execute("PRAGMA page_size").fetchone()[0]
        print(f"{size:>9,} rows: {pages * page / size:.0f} bytes a row, {pages * page / 2**20:.1f} MiB")
        window = ((start + timedelta(days=1800)).isoformat(sep=" "), (start + timedelta(days=1830)).isoformat(sep=" "))
        for label, sql, args in (
            ("a month's window, no index", "SELECT count(*) FROM vfs_rights_history WHERE changed_at >= ? AND changed_at < ?", window),
            ("one principal, no index", "SELECT count(*) FROM vfs_rights_history WHERE principal_id = ?", ("user-0042@example.com",)),
            ("one group's members, no index", "SELECT count(*) FROM vfs_rights_history WHERE group_id = ?", ("group:team-7",)),
            ("a revision range, the key", "SELECT count(*) FROM vfs_rights_history WHERE revision BETWEEN ? AND ?", (size // 2, size // 2 + 1000)),
        ):
            timed(connection, sql, args)
            runs = [timed(connection, sql, args) for _ in range(5)]
            best = min(ms for ms, _ in runs)
            print(f"   {label}: {best:.2f} ms, {runs[0][1]} rows")
        plan = connection.execute(
            "EXPLAIN QUERY PLAN SELECT count(*) FROM vfs_rights_history WHERE principal_id = ?", ("x",)
        ).fetchall()
        print(f"   plan of the principal query: {[r[-1] for r in plan]}")
        insert = "INSERT INTO vfs_rights_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        began = time.perf_counter()
        for n in range(size + 1, size + 201):
            connection.execute(insert, row(n, start + n * step, rng))
            connection.commit()
        print(f"   one insert and its commit: {(time.perf_counter() - began) * 1000 / 200:.3f} ms, mean of 200")
        connection.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
