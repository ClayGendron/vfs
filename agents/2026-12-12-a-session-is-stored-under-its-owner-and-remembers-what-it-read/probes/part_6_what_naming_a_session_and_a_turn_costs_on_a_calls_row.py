"""What two more columns and one more index cost on the call log's row, and what the index saves a reader.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_6_what_naming_a_session_and_a_turn_costs_on_a_calls_row.py "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"

The one argument is a libpq connection string for a scratch Postgres. The probe makes and drops
the schema ``probe_part_6_calls`` there, and two SQLite files in a temporary directory. On each
engine it builds the call log's table twice, with 1,000,000 standing calls in each: once as the
branch of spec 2 builds it, with its two indexes, and once with the two columns and the one index
part 6 adds. The 36 columns are those of the branch's ``build_kernel_tables``; the text columns
are null. Every call is made through a session, which is the dearest case for the new index.

It times statements, so its figures are research and no test asserts them. It is in no gate.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import statistics
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

CALLS = 1_000_000
CALLS_A_SESSION = 41
CALLS_A_TURN = 10
DAYS = 7
FLUSH = 1_024
FLUSHES = 15
READS = 200
START = datetime(2026, 12, 1, tzinfo=UTC)
STEP = timedelta(days=DAYS) / CALLS

BASE_COLUMNS = (
    "call_id", "parent_call_id", "started_at", "elapsed_ns", "verb", "status", "error_kind", "exit_code", "rows",
    "rows_changed", "actor", "actor_kind", "provenance", "owner_key", "source_identity", "mount", "mounts", "path",
    "target", "path_count", "paths", "session_id", "turn_id", "job_id", "request_key", "client", "arguments", "line",
    "stdout", "stderr", "error_message", "stdout_chars", "stderr_chars", "clipped", "version", "vid",
)  # fmt: skip
NEW_COLUMNS = (*BASE_COLUMNS, "session_owner_id", "turn_number")

SQLITE_BASE = """
CREATE TABLE vfs_calls (
    call_id BLOB NOT NULL PRIMARY KEY, parent_call_id BLOB, started_at TIMESTAMP NOT NULL, elapsed_ns BIGINT,
    verb VARCHAR(32) NOT NULL, status VARCHAR(16) NOT NULL, error_kind VARCHAR(64), exit_code INTEGER, rows INTEGER,
    rows_changed INTEGER, actor VARCHAR(255) NOT NULL, actor_kind VARCHAR(16) NOT NULL,
    provenance VARCHAR(16) NOT NULL, owner_key VARCHAR(64), source_identity VARCHAR(255), mount VARCHAR(1024),
    mounts INTEGER NOT NULL, path VARCHAR(1024), target VARCHAR(1024), path_count INTEGER NOT NULL, paths TEXT,
    session_id VARCHAR(255), turn_id VARCHAR(255), job_id VARCHAR(32), request_key VARCHAR(255),
    client VARCHAR(255), arguments TEXT, line TEXT, stdout TEXT, stderr TEXT, error_message TEXT,
    stdout_chars INTEGER, stderr_chars INTEGER, clipped BOOLEAN NOT NULL, version INTEGER, vid VARCHAR(20){more}
);
CREATE INDEX ix_vfs_calls_started_at ON vfs_calls (started_at);
CREATE INDEX ix_vfs_calls_actor ON vfs_calls (actor, started_at);
"""
POSTGRES_BASE = """
CREATE TABLE {name} (
    call_id UUID NOT NULL PRIMARY KEY, parent_call_id UUID, started_at TIMESTAMPTZ NOT NULL, elapsed_ns BIGINT,
    verb VARCHAR(32) NOT NULL, status VARCHAR(16) NOT NULL, error_kind VARCHAR(64), exit_code INTEGER, rows INTEGER,
    rows_changed INTEGER, actor VARCHAR(255) COLLATE "C" NOT NULL, actor_kind VARCHAR(16) NOT NULL,
    provenance VARCHAR(16) NOT NULL, owner_key VARCHAR(64) COLLATE "C", source_identity VARCHAR(255),
    mount VARCHAR(1024) COLLATE "C", mounts INTEGER NOT NULL, path VARCHAR(1024) COLLATE "C",
    target VARCHAR(1024) COLLATE "C", path_count INTEGER NOT NULL, paths TEXT,
    session_id VARCHAR(255) COLLATE "C", turn_id VARCHAR(255) COLLATE "C", job_id VARCHAR(32) COLLATE "C",
    request_key VARCHAR(255) COLLATE "C", client VARCHAR(255), arguments TEXT, line TEXT, stdout TEXT, stderr TEXT,
    error_message TEXT, stdout_chars INTEGER, stderr_chars INTEGER, clipped BOOLEAN NOT NULL, version INTEGER,
    vid VARCHAR(20) COLLATE "C"{more}
);
CREATE INDEX ix_{name}_started_at ON {name} (started_at);
CREATE INDEX ix_{name}_actor ON {name} (actor, started_at);
"""
SQLITE_MORE = ", session_owner_id VARCHAR(255), turn_number BIGINT"
POSTGRES_MORE = ', session_owner_id VARCHAR(255) COLLATE "C", turn_number BIGINT'
SESSION_INDEX = (
    "CREATE INDEX {index} ON {name} {key} WHERE session_id IS NOT NULL"
)
SESSION_KEY = "(session_owner_id, session_id, turn_id)"
# Other keys the index could have, each built once over the same rows and measured.
OTHER_KEYS = {
    "the owner id, the session id, the turn id and the time": "(session_owner_id, session_id, turn_id, started_at)",
    "the owner id, the session id and the turn number": "(session_owner_id, session_id, turn_number)",
    "the session id and the turn number": "(session_id, turn_number)",
}

BY_THE_INDEX = (
    "SELECT call_id, verb, path, started_at FROM {name} "
    "WHERE session_owner_id = {m} AND session_id = {m} AND turn_id = {m} ORDER BY started_at"
)
A_WHOLE_SESSION = (
    "SELECT call_id, verb, path, turn_number, started_at FROM {name} "
    "WHERE session_owner_id = {m} AND session_id = {m} ORDER BY turn_number, started_at"
)
BY_A_DAY = (
    "SELECT call_id, verb, path, started_at FROM {name} "
    "WHERE started_at >= {m} AND started_at < {m} AND session_id = {m} ORDER BY started_at"
)
BY_NO_WINDOW = "SELECT call_id, verb, path, started_at FROM {name} WHERE session_id = {m} ORDER BY started_at"


def say(engine: str, what: str, value: object) -> None:
    print(f"- **{engine}: {what}:** {value}")


def digest(text: str) -> str:
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def session_of(at: int) -> tuple[str, str, str, int]:
    """The owner id, the session id, the turn id and the turn number of call *at*; ids are 36 characters."""
    session = at // CALLS_A_SESSION
    turn = (at % CALLS_A_SESSION) // CALLS_A_TURN + 1
    return (
        f"user-{session % 1000}@example.com",
        str(uuid.UUID(digest(f"conv {session}"))),
        str(uuid.UUID(digest(f"msg {session} {turn}"))),
        turn,
    )


def call(at: int, *, new: bool, binary: bool) -> tuple[object, ...]:
    """One call's row, in the order of ``BASE_COLUMNS`` or ``NEW_COLUMNS``."""
    started = START + STEP * at
    raw = int(started.timestamp() * 1000).to_bytes(6, "big") + os.urandom(10)
    owner, session, turn, number = session_of(at)
    row: tuple[object, ...] = (
        raw if binary else uuid.UUID(bytes=raw), None, started, 1_500_000, "read", "ok", None, None, 1, None,
        "assistant", "service", "constructed", digest(owner) * 2, None, "/", 1, f"/docs/file-{at % 5000}.md", None,
        1, None, session, turn if new else None, None, None, None, None, None, None, None, None, None, None, False,
        None, None,
    )  # fmt: skip
    return (*row, owner, number) if new else row


def median_ms(samples: list[float]) -> str:
    return f"{statistics.median(samples) * 1000:.2f} ms"


# ---------------------------------------------------------------------------
# SQLite
# ---------------------------------------------------------------------------


def run_sqlite() -> None:
    with tempfile.TemporaryDirectory() as directory:
        sizes: dict[str, int] = {}
        for label, new in (("as spec 2 builds it", False), ("with the two columns and the index", True)):
            path = Path(directory) / f"{'new' if new else 'base'}.db"
            db = sqlite3.connect(path, isolation_level=None)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.executescript(SQLITE_BASE.format(more=SQLITE_MORE if new else ""))
            if new:
                db.execute(SESSION_INDEX.format(index="ix_vfs_calls_session", name="vfs_calls", key=SESSION_KEY))
            columns = NEW_COLUMNS if new else BASE_COLUMNS
            insert = (
                f"INSERT INTO vfs_calls ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))}) "
                "ON CONFLICT (call_id) DO NOTHING"
            )
            db.execute("BEGIN")
            db.executemany(insert, (call(at, new=new, binary=True) for at in range(CALLS)))
            db.execute("COMMIT")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            sizes[label] = path.stat().st_size
            say("SQLite", f"bytes of the file at {CALLS:,} calls, {label}", f"{sizes[label]:,}, {sizes[label] / CALLS:.0f} a call")
            if new:
                try:
                    index = db.execute("SELECT sum(pgsize) FROM dbstat WHERE name = 'ix_vfs_calls_session'").fetchone()[0]
                    say("SQLite", "of which the index ix_vfs_calls_session, grown a row at a time", f"{index:,}, {index / CALLS:.0f} a call")
                except sqlite3.OperationalError as error:
                    say("SQLite", "the size of the index alone", f"not read: {error}")
            flushes = []
            for flush in range(FLUSHES):
                rows = [call(CALLS + flush * FLUSH + at, new=new, binary=True) for at in range(FLUSH)]
                began = time.perf_counter()
                db.execute("BEGIN IMMEDIATE")
                db.executemany(insert, rows)
                db.execute("COMMIT")
                flushes.append(time.perf_counter() - began)
            say("SQLite", f"a flush of {FLUSH:,} calls, the median of {FLUSHES}, {label}", median_ms(flushes))

            def timed(sql: str, args: tuple[object, ...]) -> str:
                statement = sql.format(name="vfs_calls", m="?")
                plan = "; ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + statement, args))  # noqa: B023
                samples, count = [], 0
                for _ in range(READS if "INDEX" in plan and "SCAN" not in plan else 5):
                    began = time.perf_counter()
                    count = len(db.execute(statement, args).fetchall())  # noqa: B023
                    samples.append(time.perf_counter() - began)
                return f"{count} rows in {median_ms(samples)}; {plan}"

            owner, session, turn, _ = session_of(CALLS // 2)
            day = START + timedelta(days=3)
            if new:
                say("SQLite", "the calls of one session and turn", timed(BY_THE_INDEX, (owner, session, turn)))
                say("SQLite", "the calls of one session, turn by turn", timed(A_WHOLE_SESSION, (owner, session)))
                for label_of_key, key in {"the key the spec takes, built in one pass": SESSION_KEY, **OTHER_KEYS}.items():
                    db.execute(SESSION_INDEX.format(index="other", name="vfs_calls", key=key))
                    other = db.execute("SELECT sum(pgsize) FROM dbstat WHERE name = 'other'").fetchone()[0]
                    say("SQLite", f"bytes a call of an index on {label_of_key}", f"{other / (CALLS + FLUSH * FLUSHES):.0f}")
                    db.execute("DROP INDEX other")
            else:
                say("SQLite", "the calls of one session inside a known day, by the time index", timed(BY_A_DAY, (day, day + timedelta(days=1), session)))
                say("SQLite", "the calls of one session with no window", timed(BY_NO_WINDOW, (session,)))
            db.close()
        base, new_size = sizes.values()
        say("SQLite", "bytes a call the two columns and the index add", f"{(new_size - base) / CALLS:.0f}")


# ---------------------------------------------------------------------------
# Postgres
# ---------------------------------------------------------------------------


def run_postgres(conninfo: str) -> None:
    with psycopg.connect(conninfo, autocommit=True) as db:
        say("Postgres", "server", db.execute("SHOW server_version").fetchone()[0])
        db.execute("DROP SCHEMA IF EXISTS probe_part_6_calls CASCADE")
        db.execute("CREATE SCHEMA probe_part_6_calls")
        db.execute("SET search_path = probe_part_6_calls")
        totals: dict[str, int] = {}
        for label, new, name in (
            ("as spec 2 builds it", False, "calls_base"),
            ("with the two columns and the index", True, "calls_new"),
        ):
            db.execute(POSTGRES_BASE.format(name=name, more=POSTGRES_MORE if new else ""))
            if new:
                db.execute(SESSION_INDEX.format(index="ix_vfs_calls_session", name=name, key=SESSION_KEY))
            columns = NEW_COLUMNS if new else BASE_COLUMNS
            with db.cursor().copy(f"COPY {name} ({', '.join(columns)}) FROM STDIN") as copy:
                for at in range(CALLS):
                    copy.write_row(call(at, new=new, binary=False))
            db.execute(f"VACUUM ANALYZE {name}")
            totals[label] = db.execute("SELECT pg_total_relation_size(%s)", (name,)).fetchone()[0]
            heap = db.execute("SELECT pg_relation_size(%s)", (name,)).fetchone()[0]
            say("Postgres", f"bytes of the table and its indexes at {CALLS:,} calls, {label}", f"{totals[label]:,}, {totals[label] / CALLS:.0f} a call, of which the rows are {heap / CALLS:.0f}")
            if new:
                index = db.execute("SELECT pg_relation_size('ix_vfs_calls_session')").fetchone()[0]
                say("Postgres", "of which the index ix_vfs_calls_session, grown a row at a time", f"{index:,}, {index / CALLS:.0f} a call")
            insert = (
                f"INSERT INTO {name} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))}) "
                "ON CONFLICT (call_id) DO NOTHING"
            )
            flushes = []
            for flush in range(FLUSHES):
                rows = [call(CALLS + flush * FLUSH + at, new=new, binary=False) for at in range(FLUSH)]
                began = time.perf_counter()
                with db.transaction(), db.cursor() as cursor:
                    cursor.executemany(insert, rows)
                flushes.append(time.perf_counter() - began)
            say("Postgres", f"a flush of {FLUSH:,} calls, the median of {FLUSHES}, {label}", median_ms(flushes))

            def timed(sql: str, args: tuple[object, ...]) -> str:
                statement = sql.format(name=name, m="%s")  # noqa: B023
                lines = [row[0].strip() for row in db.execute("EXPLAIN (COSTS OFF) " + statement, args)]
                plan = "; ".join(line for line in lines if "Scan" in line or "Sort" in line)
                samples, count = [], 0
                for _ in range(5 if "Seq Scan" in plan else READS):
                    began = time.perf_counter()
                    count = len(db.execute(statement, args).fetchall())
                    samples.append(time.perf_counter() - began)
                return f"{count} rows in {median_ms(samples)}; {plan}"

            owner, session, turn, _ = session_of(CALLS // 2)
            day = START + timedelta(days=3)
            if new:
                say("Postgres", "the calls of one session and turn", timed(BY_THE_INDEX, (owner, session, turn)))
                say("Postgres", "the calls of one session, turn by turn", timed(A_WHOLE_SESSION, (owner, session)))
                for label_of_key, key in {"the key the spec takes, built in one pass": SESSION_KEY, **OTHER_KEYS}.items():
                    db.execute(SESSION_INDEX.format(index="other", name=name, key=key))
                    other = db.execute("SELECT pg_relation_size('other')").fetchone()[0]
                    say("Postgres", f"bytes a call of an index on {label_of_key}", f"{other / (CALLS + FLUSH * FLUSHES):.0f}")
                    db.execute("DROP INDEX other")
            else:
                say("Postgres", "the calls of one session inside a known day, by the time index", timed(BY_A_DAY, (day, day + timedelta(days=1), session)))
                say("Postgres", "the calls of one session with no window", timed(BY_NO_WINDOW, (session,)))
        base, new_total = totals.values()
        say("Postgres", "bytes a call the two columns and the index add", f"{(new_total - base) / CALLS:.0f}")
        db.execute("DROP SCHEMA probe_part_6_calls CASCADE")


if __name__ == "__main__":
    run_sqlite()
    run_postgres(sys.argv[1])
