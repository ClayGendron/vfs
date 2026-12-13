"""Part 2's free, reclaim and delete of a marker, as amended in its seventh round, run against a row that a fork opened, on SQLite and on Postgres.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_2_what_a_free_does_to_a_row_that_opened.py "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"

The one argument is a libpq connection string for a scratch Postgres. The probe makes and drops
the schema ``probe_part_2_r7`` there, and a SQLite file in WAL mode in a temporary directory. A
forming row is a row of ``vfs_sessions`` inserted with ``removed_at`` set and ``id`` kept, as part
8's making writes it; its opening is part 8's ``UPDATE`` that sets ``removed_at`` to null. Each
order the review of part 8 ran is run again with part 2's amended statements: the reclaim's read,
its free with ``RETURNING``, ``reclaim_markers``'s locking read and its deletes, the removal's
close, free and second read. A child table of turns stands in for ``SESSION_CHILDREN``. The clock
is a value the probe binds, so a row's age is set and not waited for. The statements are sent as
text, through ``sqlite3`` and ``psycopg``, and not through the kernel store's members. It is not a
test: it asserts nothing and is in no gate.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

SCHEMA = "probe_part_2_r7"
GRACE = timedelta(hours=1)
START = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
WAIT = 0.4

SESSIONS = """
CREATE TABLE vfs_sessions (
    session_key {key},
    owner_id VARCHAR(255) {c} NOT NULL,
    id VARCHAR(255) {c},
    removed_at {ts},
    last_used_at {ts} NOT NULL,
    life VARCHAR(26) NOT NULL,
    CONSTRAINT uq_vfs_sessions_owner_id UNIQUE (owner_id, id)
)
"""
TURNS = "CREATE TABLE vfs_session_turns (session_key BIGINT NOT NULL, number BIGINT NOT NULL, PRIMARY KEY (session_key, number))"

# Part 2 as amended in its seventh round.
RECLAIM_READ = (
    "SELECT session_key, owner_id, id, life FROM vfs_sessions WHERE removed_at IS NOT NULL AND removed_at <= ? "
    "AND (id IS NULL OR removed_at <= ?) ORDER BY removed_at, session_key LIMIT 5000"
)
ROUND_FREE = "UPDATE vfs_sessions SET id = NULL WHERE session_key IN ({keys}) AND id IS NOT NULL AND removed_at <= ? RETURNING session_key"
REMOVAL_READ = "SELECT session_key, life, removed_at FROM vfs_sessions WHERE owner_id = ? AND id = ?"
REMOVAL_CLOSE = "UPDATE vfs_sessions SET removed_at = ? WHERE session_key = ? AND removed_at IS NULL"
REMOVAL_FREE = "UPDATE vfs_sessions SET id = NULL WHERE session_key = ? AND id IS NOT NULL AND removed_at <= ?"
READ_AGAIN = "SELECT id, removed_at FROM vfs_sessions WHERE session_key = ?"
MARKERS_LOCK = (
    "SELECT session_key FROM vfs_sessions WHERE session_key IN ({keys}) AND id IS NULL AND removed_at IS NOT NULL "
    "ORDER BY session_key{lock}"
)
CHILDREN_DELETE = "DELETE FROM vfs_session_turns WHERE session_key = ?"
MARKERS_DELETE = "DELETE FROM vfs_sessions WHERE session_key IN ({keys}) AND id IS NULL AND removed_at IS NOT NULL"
# Part 8's opening, step 4.3.
OPENING = "UPDATE vfs_sessions SET removed_at = NULL, last_used_at = ? WHERE session_key = ? AND removed_at IS NOT NULL AND id IS NOT NULL"
# Part 2 as it stood at 3852fb81, for the one line that shows what the amendment changes.
FREE_AS_IT_STOOD = "UPDATE vfs_sessions SET id = NULL WHERE session_key = ? AND id IS NOT NULL"
FREE_IS_NOT_NULL_ONLY = "UPDATE vfs_sessions SET id = NULL WHERE session_key = ? AND id IS NOT NULL AND removed_at IS NOT NULL"


class Engine:
    """One engine's connections, placeholders and clock values."""

    def __init__(self, name: str, dsn_or_path: str) -> None:
        self.name = name
        self.where = dsn_or_path

    @property
    def postgres(self) -> bool:
        return self.name == "Postgres"

    def connect(self) -> Any:
        if self.postgres:
            connection = psycopg.connect(self.where, autocommit=True)
            connection.execute(f"SET search_path = {SCHEMA}")
            return connection
        connection = sqlite3.connect(self.where, isolation_level=None, check_same_thread=False, timeout=10)
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def sql(self, text: str, **parts: str) -> str:
        text = text.format(**parts) if parts else text
        return text.replace("?", "%s") if self.postgres else text

    def begin(self, connection: Any) -> None:
        connection.execute("BEGIN" if self.postgres else "BEGIN IMMEDIATE")

    def at(self, moment: datetime) -> Any:
        return moment if self.postgres else moment.strftime("%Y-%m-%d %H:%M:%S.%f")

    def lock(self) -> str:
        return " FOR UPDATE" if self.postgres else ""


def keys_sql(engine: Engine, text: str, keys: Sequence[int], **parts: str) -> str:
    return engine.sql(text, keys=", ".join("?" for _ in keys) or "NULL", **parts)


def run(connection: Any, text: str, binds: Sequence[Any] = ()) -> Any:
    return connection.execute(text, tuple(binds))


def line(engine: str, what: str, value: object) -> None:
    print(f"- **{engine}: {what}:** {value}")


def setup(engine: Engine) -> None:
    if engine.postgres:
        with psycopg.connect(engine.where, autocommit=True) as connection:
            connection.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
            connection.execute(f"CREATE SCHEMA {SCHEMA}")
            connection.execute(f"SET search_path = {SCHEMA}")
            connection.execute(
                SESSIONS.format(key="BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY", c='COLLATE "C"', ts="TIMESTAMPTZ")
            )
            connection.execute(TURNS)
        return
    connection = sqlite3.connect(engine.where, isolation_level=None)
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute(SESSIONS.format(key="INTEGER PRIMARY KEY AUTOINCREMENT", c="", ts="VARCHAR(32)"))
    connection.execute(TURNS)
    connection.close()


def row(engine: Engine, connection: Any, name: str, *, removed_at: datetime | None, marker: bool = False) -> int:
    """A row with four turns: forming or closing when ``removed_at`` is set, a marker when ``marker``."""
    engine.begin(connection)
    key = run(
        connection,
        engine.sql("INSERT INTO vfs_sessions (owner_id, id, removed_at, last_used_at, life) VALUES ('ann', ?, ?, ?, ?) RETURNING session_key"),
        (None if marker else name, None if removed_at is None else engine.at(removed_at), engine.at(START), "life-" + name),
    ).fetchone()[0]
    for number in range(1, 5):
        run(connection, engine.sql("INSERT INTO vfs_session_turns VALUES (?, ?)"), (key, number))
    run(connection, "COMMIT")
    return key


def state(engine: Engine, connection: Any, key: int) -> str:
    found = run(connection, engine.sql("SELECT id, removed_at IS NULL FROM vfs_sessions WHERE session_key = ?"), (key,)).fetchone()
    turns = run(connection, engine.sql("SELECT count(*) FROM vfs_session_turns WHERE session_key = ?"), (key,)).fetchone()[0]
    if found is None:
        return f"no row, {turns} turns"
    kind = "live" if found[1] else ("marker" if found[0] is None else "closing")
    return f"{kind}, id {found[0]!r}, {turns} turns"


def markers_left(engine: Engine, connection: Any) -> int:
    return run(connection, "SELECT count(*) FROM vfs_sessions WHERE id IS NULL").fetchone()[0]


def opening(engine: Engine, connection: Any, key: int, now: datetime, *, commit: bool = True) -> int:
    engine.begin(connection)
    changed = run(connection, engine.sql(OPENING), (engine.at(now), key)).rowcount
    if commit:
        run(connection, "COMMIT")
    return changed


def round_free(engine: Engine, connection: Any, keys: Sequence[int], grace: datetime) -> list[int]:
    engine.begin(connection)
    freed = [r[0] for r in run(connection, keys_sql(engine, ROUND_FREE, keys), (*keys, engine.at(grace))).fetchall()]
    run(connection, "COMMIT")
    return sorted(freed)


def reclaim_markers(engine: Engine, connection: Any, keys: Sequence[int]) -> tuple[list[int], list[int], int]:
    """The locking read, the children of the keys it read, and the answer: reclaimed, not markers, rows deleted."""
    engine.begin(connection)
    markers = [r[0] for r in run(connection, keys_sql(engine, MARKERS_LOCK, keys, lock=engine.lock()), keys).fetchall()]
    standing = {r[0] for r in run(connection, keys_sql(engine, "SELECT session_key FROM vfs_sessions WHERE session_key IN ({keys})", keys), keys).fetchall()}
    deleted = sum(run(connection, engine.sql(CHILDREN_DELETE), (key,)).rowcount for key in markers)
    run(connection, "COMMIT")
    not_markers = sorted(standing - set(markers))
    reclaimed = sorted(set(keys) - set(not_markers))
    return reclaimed, not_markers, deleted


def delete_markers(engine: Engine, connection: Any, keys: Sequence[int]) -> int:
    engine.begin(connection)
    deleted = run(connection, keys_sql(engine, MARKERS_DELETE, keys), keys).rowcount
    run(connection, "COMMIT")
    return deleted


def reclaim_round(engine: Engine, connection: Any, now: datetime, *, between: Any = None) -> dict[str, object]:
    """One round of the pass's reclaim: the read, ``between`` (a rival's work), the free, the reclaim, the delete."""
    grace = now - GRACE
    read = run(connection, engine.sql(RECLAIM_READ), (engine.at(now), engine.at(grace))).fetchall()
    closing = [r[0] for r in read if r[2] is not None]
    markers = [r[0] for r in read if r[2] is None]
    if between is not None:
        between()
    freed = round_free(engine, connection, closing, grace) if closing else []
    round_keys = sorted(markers + freed)
    reclaimed, not_markers, children = reclaim_markers(engine, connection, round_keys) if round_keys else ([], [], 0)
    deleted = delete_markers(engine, connection, reclaimed) if reclaimed else 0
    return {
        "read as closing": closing,
        "read as markers": markers,
        "freed": freed,
        "reclaimed": reclaimed,
        "not markers": not_markers,
        "children deleted": children,
        "markers deleted": deleted,
    }


def removal(engine: Engine, connection: Any, name: str, now: datetime, *, between: Any = None, free: str = REMOVAL_FREE) -> str:
    """Part 2's ``remove_session`` of one name, its endings left empty, with ``between`` run after the take-on."""
    found = run(connection, engine.sql(REMOVAL_READ), ("ann", name)).fetchone()
    if found is None:
        return "False: no row"
    key = found[0]
    engine.begin(connection)
    closed = run(connection, engine.sql(REMOVAL_CLOSE), (engine.at(now), key)).rowcount
    run(connection, "COMMIT")
    if closed:
        closed_by = now
        how = "closed it"
    else:
        again = run(connection, engine.sql(READ_AGAIN), (key,)).fetchone()
        if again is None:
            return "False: no row"
        if again[0] is None or not removed_before(engine, again[1], now - GRACE):
            return "busy: another call's or the pass's"
        closed_by = now - GRACE
        how = "took it on past the grace"
    if between is not None:
        between()
    engine.begin(connection)
    binds = (key,) if free == FREE_AS_IT_STOOD or free == FREE_IS_NOT_NULL_ONLY else (key, engine.at(closed_by))
    freed = run(connection, engine.sql(free), binds).rowcount
    run(connection, "COMMIT")
    if not freed:
        again = run(connection, engine.sql(READ_AGAIN), (key,)).fetchone()
        if again is not None and again[0] is not None:
            return f"{how}; the free changed no row; read again: {'live' if again[1] is None else 'closing'}; busy, no step 4"
    reclaimed, not_markers, children = reclaim_markers(engine, connection, [key])
    deleted = delete_markers(engine, connection, reclaimed) if reclaimed else 0
    return f"{how}; freed {freed}; step 4 deleted {children} turns and {deleted} marker; True"


def removed_before(engine: Engine, value: Any, bound: datetime) -> bool:
    if engine.postgres:
        return value <= bound
    return value <= engine.at(bound)


def concurrently(first: Any, second: Any, *, commit_first: Any) -> tuple[object, bool]:
    """``first`` holds its transaction open; ``second`` is sent; then ``first`` commits. Returns what ``second`` answered and whether it waited."""
    first()
    out: dict[str, object] = {}

    def go() -> None:
        out["answer"] = second()
        out["at"] = time.monotonic()

    sent = time.monotonic()
    thread = threading.Thread(target=go)
    thread.start()
    time.sleep(WAIT)
    returned_before_commit = "at" in out
    commit_first()
    thread.join(10)
    return out.get("answer"), not returned_before_commit and float(out.get("at", sent)) - sent >= WAIT  # type: ignore[arg-type]


def probe(engine: Engine) -> None:
    setup(engine)
    a, b, c = engine.connect(), engine.connect(), engine.connect()
    name = engine.name
    if engine.postgres:
        line(name, "server", a.execute("SHOW server_version").fetchone()[0])
    else:
        line(name, "version", sqlite3.sqlite_version)
    now = START + timedelta(hours=2)
    old = START

    # 1. The pass reads a forming row past the grace, the fork opens, then the pass frees and reclaims.
    fork = row(engine, a, "fork-1", removed_at=old)
    left = row(engine, a, "left-1", removed_at=old)
    marker = row(engine, a, "marker-1", removed_at=old, marker=True)
    answer = reclaim_round(engine, b, now, between=lambda: line(name, "1. the fork's opening, after the pass's read", f"{opening(engine, a, fork, now)} row opened"))
    line(name, "1. the round, with a forming row opened since its read, a closing row and a marker", answer)
    line(name, "1. the opened fork after the round", state(engine, c, fork))
    line(name, "1. the closing row and the marker after the round", (state(engine, c, left), state(engine, c, marker)))

    # 1b. The same order with the free as it stood, for the difference.
    fork = row(engine, a, "fork-1b", removed_at=old)
    run(b, engine.sql(RECLAIM_READ), (engine.at(now), engine.at(now - GRACE))).fetchall()
    opening(engine, a, fork, now)
    engine.begin(b)
    freed = run(b, engine.sql(FREE_AS_IT_STOOD), (fork,)).rowcount
    run(b, "COMMIT")
    line(name, "1b. the same order with the free as it stood at 3852fb81", f"freed {freed}; the fork: {state(engine, c, fork)}")
    engine.begin(a)
    run(a, engine.sql("UPDATE vfs_sessions SET id = 'fork-1b' WHERE session_key = ?"), (fork,))
    run(a, "COMMIT")

    # 2. The opening is open, not committed, when the pass's free is sent.
    fork = row(engine, a, "fork-2", removed_at=old)
    grace = now - GRACE
    run(b, engine.sql(RECLAIM_READ), (engine.at(now), engine.at(grace))).fetchall()
    freed, waited = concurrently(
        lambda: opening(engine, a, fork, now, commit=False),
        lambda: round_free(engine, b, [fork], grace),
        commit_first=lambda: run(a, "COMMIT"),
    )
    line(name, "2. the free sent while the opening was open: waited, then freed", f"{waited}, {freed}")
    line(name, "2. the opened fork after the round", state(engine, c, fork))

    # 3. The pass's free is open, not committed, when the fork's opening is sent.
    fork = row(engine, a, "fork-3", removed_at=old)
    run(b, engine.sql(RECLAIM_READ), (engine.at(now), engine.at(grace))).fetchall()
    held: dict[str, list[int]] = {}

    def free_open() -> None:
        engine.begin(b)
        held["freed"] = [r[0] for r in run(b, keys_sql(engine, ROUND_FREE, [fork]), (fork, engine.at(grace))).fetchall()]

    opened, waited = concurrently(free_open, lambda: opening(engine, a, fork, now), commit_first=lambda: run(b, "COMMIT"))
    line(name, "3. the opening sent while the free was open: waited, then opened", f"{waited}, {opened} rows: the fork answers that it was ended before it was made")
    reclaimed = reclaim_markers(engine, b, held["freed"])
    deleted = delete_markers(engine, b, reclaimed[0])
    line(name, "3. the round's reclaim of the freed key", f"reclaimed {reclaimed[0]}, {reclaimed[2]} turns, {deleted} marker; the key: {state(engine, c, fork)}")

    # 4. A removal takes on a forming row past the grace, the fork opens, then the removal frees.
    fork = row(engine, a, "fork-4", removed_at=old)
    answer = removal(engine, b, "fork-4", now, between=lambda: opening(engine, a, fork, now))
    line(name, "4. a removal that took on a forming row before its opening", answer)
    line(name, "4. the opened fork after it", state(engine, c, fork))
    line(name, "4. the removal called again", removal(engine, b, "fork-4", now + timedelta(minutes=1)))
    line(name, "4. the fork's key after it", state(engine, c, fork))

    # 5. A removal takes on a forming row, the fork opens, a second removal closes it, then the first frees.
    for label, free in (("as amended", REMOVAL_FREE), ("with removed_at IS NOT NULL alone", FREE_IS_NOT_NULL_ONLY)):
        fork = row(engine, a, "fork-5" + label[:2], removed_at=old)
        later = now + timedelta(minutes=2)

        def open_then_close(key: int = fork, at: datetime = later) -> None:
            opening(engine, a, key, now)
            engine.begin(c)
            run(c, engine.sql(REMOVAL_CLOSE), (engine.at(at), key))
            run(c, "COMMIT")

        answer = removal(engine, b, "fork-5" + label[:2], now, between=open_then_close, free=free)
        line(name, f"5. {label}: the first removal, after the fork opened and a second removal closed it", answer)
        line(name, f"5. {label}: the row the second removal is closing", state(engine, c, fork))

    # 6. reclaim_markers handed a key whose row is live: nothing of it is deleted.
    fork = row(engine, a, "fork-6", removed_at=None)
    line(name, "6. reclaim_markers of a live row's key: reclaimed, not markers, turns deleted", reclaim_markers(engine, b, [fork]))
    line(name, "6. the delete of markers by that key", f"{delete_markers(engine, b, [fork])} rows; the row: {state(engine, c, fork)}")

    # 7. What a later pass finds: every marker is read and reclaimed, and no forming row is left forming.
    final = reclaim_round(engine, b, now + timedelta(hours=3))
    line(name, "7. a later pass's round", final)
    line(name, "7. markers left after it", markers_left(engine, c))
    standing = run(c, "SELECT id, removed_at IS NULL FROM vfs_sessions ORDER BY session_key").fetchall()
    line(name, "7. rows standing, id and live", [(r[0], bool(r[1])) for r in standing])

    for connection in (a, b, c):
        connection.close()
    if engine.postgres:
        with psycopg.connect(engine.where, autocommit=True) as connection:
            connection.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
        line(name, "schema dropped", SCHEMA)


def main() -> None:
    print("# Part 2: what a free does to a row that opened\n")
    with tempfile.TemporaryDirectory() as directory:
        probe(Engine("SQLite", str(Path(directory) / "probe.db")))
    probe(Engine("Postgres", sys.argv[1]))


if __name__ == "__main__":
    main()
