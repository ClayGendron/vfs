"""Part 8's fork, run statement by statement on SQLite and on Postgres, and printed as it ran.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_8_what_a_fork_sends_and_waits_for_on_each_engine.py "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"

The one argument is a libpq connection string for a scratch Postgres. The probe makes and drops
the schema ``probe_part_8`` there, and a SQLite file in a temporary directory. It builds the
tables of parts 2, 5 and 6 as those parts give them, with the four lineage columns part 8 adds,
fills one parent of 10,000 turns and 100,000 stamps, and runs every statement a fork sends: the
read, the making of the row, the copy in chunks and the opening. The statements are sent as text,
through ``sqlite3`` and ``psycopg``, and not through the kernel store's members. It is not a
test: it asserts nothing and is in no gate. Times are one machine's and are printed as research.
"""

from __future__ import annotations

import re
import sqlite3
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

import psycopg

SCHEMA = "probe_part_8"
CHUNK = 5_000
PATHS = 20_000
STAMPS_A_PATH = 5

SESSIONS_COLUMNS = """
    owner_id VARCHAR(255) {c} NOT NULL,
    audience_key {big},
    id VARCHAR(255) {c},
    actor VARCHAR(255) {c} NOT NULL,
    created_at {ts} NOT NULL,
    last_used_at {ts} NOT NULL,
    removed_at {ts},
    life VARCHAR(26) NOT NULL,
    turn_counter BIGINT NOT NULL DEFAULT 0,
    parent_owner_id VARCHAR(255) {c},
    parent_id VARCHAR(255) {c},
    fork_before VARCHAR(255) {c},
    fork_number BIGINT,
    CONSTRAINT uq_vfs_sessions_owner_id UNIQUE (owner_id, id),
    CONSTRAINT ck_vfs_sessions_lineage CHECK (
        (parent_id IS NULL) = (parent_owner_id IS NULL)
        AND (parent_id IS NULL) = (fork_number IS NULL)
        AND (fork_before IS NULL OR parent_id IS NOT NULL)
    )
"""

TABLES = """
CREATE TABLE vfs_audiences ({audience_key}, member_digest VARCHAR(64) {c} NOT NULL, created_at {ts} NOT NULL, check_at {ts});
CREATE INDEX ix_vfs_audiences_digest ON vfs_audiences (member_digest, audience_key);
CREATE TABLE vfs_audience_members (audience_key {big} NOT NULL, principal_id VARCHAR(255) {c} NOT NULL, PRIMARY KEY (audience_key, principal_id));
CREATE TABLE vfs_sessions ({session_key}, {sessions});
CREATE INDEX ix_vfs_sessions_audience ON vfs_sessions (audience_key, id) WHERE audience_key IS NOT NULL;
CREATE TABLE vfs_session_turns (
    session_key {big} NOT NULL, number BIGINT NOT NULL, turn_id VARCHAR(255) {c}, shell_state TEXT, started_at {ts} NOT NULL,
    PRIMARY KEY (session_key, number), CONSTRAINT uq_vfs_session_turns_id UNIQUE (session_key, turn_id)
);
CREATE INDEX ix_vfs_session_turns_state ON vfs_session_turns (session_key, number) WHERE shell_state IS NOT NULL;
CREATE TABLE vfs_session_stamps (
    session_key {big} NOT NULL, path VARCHAR(1024) {c} NOT NULL, turn_number BIGINT NOT NULL, vid VARCHAR(20),
    PRIMARY KEY (session_key, path, turn_number)
){without_rowid};
"""

# Every statement the fork sends, with {name} where a bind goes.
FIND_PARENT = "SELECT session_key, turn_counter, audience_key FROM vfs_sessions WHERE owner_id = {o} AND id = {i} AND removed_at IS NULL"
STORED_DIGEST = "SELECT member_digest FROM vfs_audiences WHERE audience_key = {k}"
CUT_OF_TURN = "SELECT number FROM vfs_session_turns WHERE session_key = {k} AND turn_id = {t}"
NAME_BY_OWNER = "SELECT session_key, removed_at FROM vfs_sessions WHERE owner_id = {o} AND id = {i}"
NAME_BY_SET = (
    "SELECT s.session_key, s.removed_at FROM vfs_audiences a "
    "JOIN vfs_sessions s ON s.audience_key = a.audience_key AND s.id = {i} "
    "WHERE a.member_digest = {d} ORDER BY a.audience_key LIMIT 1"
)
OLDEST_AUDIENCE = "SELECT audience_key FROM vfs_audiences WHERE member_digest = {d} ORDER BY audience_key LIMIT 1"
INSERT_AUDIENCE = "INSERT INTO vfs_audiences (member_digest, created_at) VALUES ({d}, {now}) RETURNING audience_key"
INSERT_FORMING = (
    "INSERT INTO vfs_sessions (owner_id, audience_key, id, actor, created_at, last_used_at, removed_at, life, "
    "turn_counter, parent_owner_id, parent_id, fork_before, fork_number) "
    "VALUES ({o}, {a}, {i}, {actor}, {now}, {now2}, {now3}, {life}, {counter}, {po}, {pi}, {fb}, {fn}) "
    "ON CONFLICT (owner_id, id) DO NOTHING"
)
KEY_BY_NAME = "SELECT session_key, removed_at FROM vfs_sessions WHERE owner_id = {o} AND id = {i}"
FORMING = "SELECT session_key FROM vfs_sessions WHERE session_key = {k} AND removed_at IS NOT NULL AND id IS NOT NULL"
LAST_TURN_COPIED = "SELECT number FROM vfs_session_turns WHERE session_key = {k} ORDER BY number DESC LIMIT 1"
COPY_TURNS = (
    "INSERT INTO vfs_session_turns (session_key, number, turn_id, shell_state, started_at) "
    "SELECT {new}, t.number, t.turn_id, CASE WHEN {keep} = 1 THEN t.shell_state END, t.started_at "
    "FROM vfs_session_turns t WHERE t.session_key = {src} AND t.number > {after} AND t.number < {cut} "
    "ORDER BY t.number LIMIT {chunk}"
)
LAST_STAMP_COPIED = (
    "SELECT path, turn_number FROM vfs_session_stamps WHERE session_key = {k} ORDER BY path DESC, turn_number DESC LIMIT 1"
)
COPY_STAMPS = (
    "INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid) "
    "SELECT {new}, s.path, s.turn_number, s.vid FROM vfs_session_stamps s "
    "WHERE s.session_key = {src} AND (s.path, s.turn_number) > ({after_path}, {after_turn}) AND s.turn_number < {cut} "
    "ORDER BY s.path, s.turn_number LIMIT {chunk}"
)
# The same copy that leaves out a stamp whose turn number has no row; part 8 does not take it.
COPY_LIVE_STAMPS = COPY_STAMPS.replace(
    "AND s.turn_number < {cut} ",
    "AND s.turn_number < {cut} AND (s.turn_number = 0 OR EXISTS (SELECT 1 FROM vfs_session_turns t "
    "WHERE t.session_key = s.session_key AND t.number = s.turn_number)) ",
)
PARENT_LIVE = "SELECT session_key FROM vfs_sessions WHERE session_key = {k} AND removed_at IS NULL"
# Part 7's hold of a rewind, and part 2's close and free of a removal, each on the parent's row.
REWIND_HOLD = "SELECT session_key FROM vfs_sessions WHERE owner_id = {o} AND id = {i} AND removed_at IS NULL FOR UPDATE"
CLOSE_PARENT = "UPDATE vfs_sessions SET removed_at = {now} WHERE session_key = {k} AND removed_at IS NULL"
FREE_PARENT = "UPDATE vfs_sessions SET id = NULL WHERE session_key = {k} AND id IS NOT NULL AND removed_at IS NOT NULL"
SAME_TOP = (
    "SELECT (SELECT number FROM vfs_session_turns WHERE session_key = {src} AND number >= {lowest} AND number < {cut} "
    "ORDER BY number DESC LIMIT 1), "
    "(SELECT number FROM vfs_session_turns WHERE session_key = {new} ORDER BY number DESC LIMIT 1)"
)
OPEN = (
    "UPDATE vfs_sessions SET removed_at = NULL, last_used_at = {now} "
    "WHERE session_key = {k} AND removed_at IS NOT NULL AND id IS NOT NULL"
)
FREE = "UPDATE vfs_sessions SET id = NULL WHERE session_key = {k} AND id IS NOT NULL AND removed_at IS NOT NULL"
REMOVE_TURNS = (
    "DELETE FROM vfs_session_turns WHERE (session_key, number) IN "
    "(SELECT session_key, number FROM vfs_session_turns WHERE session_key = {k} ORDER BY number LIMIT {chunk})"
)
REMOVE_STAMPS = (
    "DELETE FROM vfs_session_stamps WHERE (session_key, path, turn_number) IN "
    "(SELECT session_key, path, turn_number FROM vfs_session_stamps WHERE session_key = {k} LIMIT {chunk})"
)
DELETE_MARKER = "DELETE FROM vfs_sessions WHERE session_key = {k} AND id IS NULL"
START_TURN_TAKE = "UPDATE vfs_sessions SET turn_counter = turn_counter + 1 WHERE session_key = {k} RETURNING turn_counter"
START_TURN_INSERT = (
    "INSERT INTO vfs_session_turns (session_key, number, turn_id, shell_state, started_at) VALUES ({k}, {n}, {t}, NULL, {now}) "
    "ON CONFLICT (session_key, turn_id) DO NOTHING"
)
REWIND_TURNS = "DELETE FROM vfs_session_turns WHERE session_key = {k} AND number >= {n}"
REWIND_STAMPS = "DELETE FROM vfs_session_stamps WHERE session_key = {k} AND turn_number >= {n}"
STAMP_UPSERT = (
    "INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid) VALUES ({k}, {p}, {n}, {v}) "
    "ON CONFLICT (session_key, path, turn_number) DO UPDATE SET vid = excluded.vid"
)
RESOLVE_PARENT = "SELECT session_key FROM vfs_sessions WHERE owner_id = {o} AND id = {i} AND removed_at IS NULL FOR KEY SHARE"
PAGE_OF_TURNS = "SELECT number, turn_id FROM vfs_session_turns WHERE session_key = {k} AND number > {after} ORDER BY number LIMIT {limit}"

NOW = "2026-12-13T10:00:00+00:00"
DIGEST_ANN_BOB = "d" * 64
DIGEST_ANN_CY = "e" * 64
STATE = '{"cwd":"/projects/acme","env":{"HOME":"/","LC_ALL":"C.UTF-8"}}'


def say(engine: str, what: str, value: object) -> None:
    print(f"- **{engine}: {what}:** {value}")


def binds_of(sql: str) -> int:
    return len(set(re.findall(r"\{(\w+)\}", sql)))


class Db:
    """One connection, with the statements' {name} written as the driver's own named marker."""

    def __init__(self, connection: sqlite3.Connection | psycopg.Connection, engine: str) -> None:
        self.connection = connection
        self.engine = engine
        self.sent = 0

    def text(self, sql: str) -> str:
        mark = ":{}" if self.engine == "SQLite" else "%({})s"
        return re.sub(r"\{(\w+)\}", lambda m: mark.format(m.group(1)), sql)

    def run(self, sql: str, **binds: object) -> object:
        self.sent += 1
        return self.connection.execute(self.text(sql), binds)

    def begin_writer(self) -> None:
        if self.engine == "SQLite":
            self.connection.execute("BEGIN IMMEDIATE")

    def begin_reader(self) -> None:
        if self.engine == "SQLite":
            self.connection.execute("BEGIN")

    def commit(self) -> None:
        if self.engine == "Postgres":
            self.connection.commit()
        elif self.connection.in_transaction:
            self.connection.execute("COMMIT")

    def rollback(self) -> None:
        if self.engine == "Postgres":
            self.connection.rollback()
        elif self.connection.in_transaction:
            self.connection.execute("ROLLBACK")

    def point(self, digest: str) -> None:
        if self.engine == "Postgres":
            self.run("SELECT pg_advisory_xact_lock(hashtextextended({d}, 0))", d="vfs.audience:" + digest)

    def key_share(self) -> str:
        return " FOR KEY SHARE" if self.engine == "Postgres" else ""


# ---------------------------------------------------------------------------
# The parent
# ---------------------------------------------------------------------------


def fill(db: Db) -> None:
    """One parent of 10,000 turns and 100,000 stamps, beside a second session that the fork must not touch."""
    db.run("INSERT INTO vfs_audiences (member_digest, created_at) VALUES ({d}, {now})", d=DIGEST_ANN_BOB, now=NOW)
    db.run("INSERT INTO vfs_audience_members VALUES (1, 'ann'), (1, 'bob')")
    for owner, audience, sid in (("audience:1", 1, "thread-7"), ("ann", None, "other")):
        db.run(
            "INSERT INTO vfs_sessions (owner_id, audience_key, id, actor, created_at, last_used_at, life, turn_counter) "
            "VALUES ({o}, {a}, {i}, 'room-bot', {now}, {now2}, 'lifeoftheparent0000000000a', 10100)",
            o=owner, a=audience, i=sid, now=NOW, now2=NOW,
        )
    if db.engine == "SQLite":
        series = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < {top}) "
        path = "printf('/projects/acme/src/module_%05d/file_%05d.py', x / 100, x)"
        db.connection.execute(
            series.format(top=10100)
            + "INSERT INTO vfs_session_turns SELECT 1, x, 'msg_' || x, CASE WHEN x % 10 = 0 THEN ? END, ? FROM n "
            "WHERE x <= 4000 OR x > 4100",
            (STATE, NOW),
        )
        stamps = (
            series.format(top=PATHS) + ", j(y) AS (SELECT 0 UNION ALL SELECT y + 1 FROM j WHERE y < 4) "
            f"INSERT INTO vfs_session_stamps SELECT 1, {path}, y * 2000 + (x % 2000) + 1, 'v' || printf('%019d', x) FROM n, j"
        )
        db.connection.execute(stamps)
        db.connection.execute(
            series.format(top=1000) + f"INSERT INTO vfs_session_stamps SELECT 2, {path}, 1, 'w' || printf('%019d', x) FROM n"
        )
    else:
        db.connection.execute(
            "INSERT INTO vfs_session_turns SELECT 1, x, 'msg_' || x, CASE WHEN x %% 10 = 0 THEN %s END, %s "
            "FROM generate_series(1, 10100) x WHERE x <= 4000 OR x > 4100",
            (STATE, NOW),
        )
        path = "format('/projects/acme/src/module_%s/file_%s.py', lpad((x / 100)::text, 5, '0'), lpad(x::text, 5, '0'))"
        db.connection.execute(
            f"INSERT INTO vfs_session_stamps SELECT 1, {path}, y * 2000 + (x % 2000) + 1, 'v' || lpad(x::text, 19, '0') "
            f"FROM generate_series(1, {PATHS}) x, generate_series(0, 4) y"
        )
        db.connection.execute(
            f"INSERT INTO vfs_session_stamps SELECT 2, {path}, 1, 'w' || lpad(x::text, 19, '0') FROM generate_series(1, 1000) x"
        )
    db.run("INSERT INTO vfs_session_turns VALUES (1, 0, NULL, {s}, {now})", s=STATE, now=NOW)
    db.commit()
    if db.engine == "Postgres":
        db.connection.execute("ANALYZE")
        db.commit()


def counts(db: Db, key: int) -> tuple[int, int, int]:
    turns = db.run("SELECT count(*) FROM vfs_session_turns WHERE session_key = {k}", k=key).fetchone()[0]
    states = db.run("SELECT count(*) FROM vfs_session_turns WHERE session_key = {k} AND shell_state IS NOT NULL", k=key).fetchone()[0]
    stamps = db.run("SELECT count(*) FROM vfs_session_stamps WHERE session_key = {k}", k=key).fetchone()[0]
    return turns, states, stamps


# ---------------------------------------------------------------------------
# The fork, as part 8 orders it
# ---------------------------------------------------------------------------


class Fork:
    """The fork's transactions, each counted: the read, the making, the chunks and the opening."""

    def __init__(self, db: Db, *, new_owner: str, new_digest: str, new_id: str, before: str | None, full: bool) -> None:
        self.db = db
        self.new_owner = new_owner
        self.new_digest = new_digest
        self.new_id = new_id
        self.before = before
        self.full = full
        self.log: list[str] = []
        self.key: int | None = None
        self.src = 0
        self.cut = 0
        self.chunk_ms: list[float] = []

    def read(self) -> str | None:
        db = self.db
        start = db.sent
        db.begin_reader()
        src, counter, audience = db.run(FIND_PARENT, o="audience:1", i="thread-7").fetchone()
        db.run(STORED_DIGEST, k=audience).fetchone()
        if self.before is None:
            cut = counter + 1
        else:
            found = db.run(CUT_OF_TURN, k=src, t=self.before).fetchone()
            if found is None:
                db.rollback()
                return "no such turn"
            cut = found[0]
        taken = db.run(NAME_BY_OWNER, o=self.new_owner, i=self.new_id).fetchone() or db.run(
            NAME_BY_SET, i=self.new_id, d=self.new_digest
        ).fetchone()
        db.rollback()
        self.src, self.cut = src, cut
        self.log.append(f"the read: {db.sent - start} statements")
        return "taken" if taken else None

    def make(self) -> str | None:
        db = self.db
        start = db.sent
        db.begin_writer()
        db.point(self.new_digest)
        taken = db.run(NAME_BY_OWNER, o=self.new_owner, i=self.new_id).fetchone()
        if taken:
            db.rollback()
            return "exists" if taken[1] is None else "being made or removed"
        db.run(FIND_PARENT, o="audience:1", i="thread-7").fetchone()
        db.run(STORED_DIGEST, k=1).fetchone()
        if self.before is not None:
            db.run(CUT_OF_TURN, k=self.src, t=self.before).fetchone()
        found = db.run(OLDEST_AUDIENCE, d=self.new_digest).fetchone()
        audience = found[0] if found else db.run(INSERT_AUDIENCE, d=self.new_digest, now=NOW).fetchone()[0]
        written = db.run(
            INSERT_FORMING, o=self.new_owner, a=audience, i=self.new_id, actor="room-bot", now=NOW, now2=NOW, now3=NOW,
            life="lifeofthefork0000000000000", counter=self.cut - 1, po="audience:1", pi="thread-7",
            fb=self.before, fn=self.cut,
        ).rowcount
        key, removed = db.run(KEY_BY_NAME, o=self.new_owner, i=self.new_id).fetchone()
        db.commit()
        self.key = key
        self.log.append(f"the making: {db.sent - start} statements, {written} row written, forming={removed is not None}")
        return None

    def copy(self, table: str) -> int:
        """Chunks of one table, each its own commit; the rows each copied."""
        db = self.db
        chunks: list[int] = []
        while True:
            t0 = time.perf_counter()
            start = db.sent
            db.begin_writer()
            if db.run(FORMING + db.key_share(), k=self.key).fetchone() is None:
                db.rollback()
                self.log.append(f"{table}: the forming row was taken; stopped")
                return -1
            if db.run(PARENT_LIVE + db.key_share(), k=self.src).fetchone() is None:
                db.rollback()
                self.log.append(f"{table}: the parent is not stored; stopped")
                return -2
            if table == "turns":
                top = db.run(LAST_TURN_COPIED, k=self.key).fetchone()
                after = top[0] if top is not None else (-1 if self.full else 0)
                wrote = db.run(COPY_TURNS, new=self.key, keep=1 if self.full else 0, src=self.src, after=after, cut=self.cut, chunk=CHUNK).rowcount
            else:
                last = db.run(LAST_STAMP_COPIED, k=self.key).fetchone() or ("", -1)
                wrote = db.run(
                    COPY_STAMPS, new=self.key, src=self.src, after_path=last[0], after_turn=last[1], cut=self.cut, chunk=CHUNK
                ).rowcount
            db.commit()
            self.chunk_ms.append((time.perf_counter() - t0) * 1000)
            chunks.append(wrote)
            sent = db.sent - start
            if wrote < CHUNK:
                break
        self.log.append(f"{table}: {len(chunks)} chunks of {sent} statements each, rows {chunks}")
        return sum(chunks)

    def open(self) -> str | None:
        db = self.db
        start = db.sent
        db.begin_writer()
        if db.run(PARENT_LIVE + db.key_share(), k=self.src).fetchone() is None:
            db.rollback()
            return "parent removed"
        mine, theirs = db.run(SAME_TOP, src=self.src, lowest=0 if self.full else 1, cut=self.cut, new=self.key).fetchone()
        if mine != theirs:
            db.rollback()
            self.log.append(f"the opening: the parent's top below the cut is {mine}, the fork's is {theirs}")
            return "rewound"
        opened = db.run(OPEN, k=self.key, now=NOW).rowcount
        db.commit()
        self.log.append(f"the opening: {db.sent - start} statements, {opened} row opened")
        return None if opened == 1 else "taken"

    def unmake(self) -> list[int]:
        """What a fork that failed after its making removes: the free, the children by chunk, the marker."""
        db = self.db
        db.begin_writer()
        db.run(FREE, k=self.key)
        db.commit()
        removed: list[int] = []
        for statement in (REMOVE_STAMPS, REMOVE_TURNS):
            while True:
                db.begin_writer()
                gone = db.run(statement, k=self.key, chunk=CHUNK).rowcount
                db.commit()
                removed.append(gone)
                if gone < CHUNK:
                    break
        db.begin_writer()
        removed.append(db.run(DELETE_MARKER, k=self.key).rowcount)
        db.commit()
        return removed

    def whole(self) -> str:
        refused = self.read() or self.make()
        if refused:
            return refused
        self.copy("turns")
        if self.full:
            self.copy("stamps")
        return self.open() or "made"


def run_forks(db: Db, plans: Callable[[], None]) -> None:
    engine = db.engine
    say(engine, "turns, stored states and stamps of the parent", counts(db, 1))
    say(engine, "turns, stored states and stamps of the other session", counts(db, 2))
    cases = (
        ("to the same people, every turn", dict(new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="thread-7b", before=None, full=True)),
        ("to the same people, before the turn msg_8000", dict(new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="thread-7c", before="msg_8000", full=True)),
        ("to people who were not all in it, every turn", dict(new_owner="audience:2", new_digest=DIGEST_ANN_CY, new_id="thread-7", before=None, full=False)),
    )
    for label, args in cases:
        before = time.perf_counter()
        fork = Fork(db, **args)
        outcome = fork.whole()
        took = (time.perf_counter() - before) * 1000
        say(engine, f"a fork {label}", f"{outcome}; " + "; ".join(fork.log))
        say(engine, f"a fork {label}: turns, stored states and stamps it holds", counts(db, fork.key))
        say(engine, f"a fork {label}: the cut and the counter", db.run("SELECT fork_number, turn_counter, removed_at IS NULL FROM vfs_sessions WHERE session_key = {k}", k=fork.key).fetchone())
        say(engine, f"a fork {label}: the longest chunk, and the whole fork (one machine, research)", f"{max(fork.chunk_ms):.1f} ms, {took:.0f} ms")
        db.commit()
    say(engine, "the parent and the other session after three forks", (counts(db, 1), counts(db, 2)))
    db.commit()
    plans()
    again = Fork(db, new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="thread-7b", before=None, full=True)
    say(engine, "a second fork to a name the first made: the read answers", again.read())
    say(engine, "a second fork to a name the first made: the making answers", again.make())
    missing = Fork(db, new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="thread-7z", before="msg_4050", full=True)
    say(engine, "a fork before a turn the parent does not have (a dead number)", missing.read())
    db.commit()

    # A rewind of the parent after the first chunk of turns: above what was copied, and then below it.
    for name, rewind_to in (("thread-7r", 9000), ("thread-7s", 3000)):
        torn = Fork(db, new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id=name, before=None, full=True)
        torn.read()
        torn.make()
        db.begin_writer()
        db.run(FORMING + db.key_share(), k=torn.key)
        db.run(COPY_TURNS, new=torn.key, keep=1, src=1, after=-1, cut=torn.cut, chunk=CHUNK)
        db.commit()
        copied_top = db.run(LAST_TURN_COPIED, k=torn.key).fetchone()[0]  # one chunk was copied
        db.commit()
        db.begin_writer()
        gone = db.run(REWIND_TURNS, k=1, n=rewind_to).rowcount, db.run(REWIND_STAMPS, k=1, n=rewind_to).rowcount
        db.commit()
        torn.copy("turns")
        torn.copy("stamps")
        label = f"a rewind of the parent to before its turn {rewind_to}, after a first chunk that copied up to turn {copied_top}"
        say(engine, f"{label}: it removed (turns, stamps)", gone)
        say(engine, f"{label}: the opening answers", (torn.open() or "made") + "; " + torn.log[-1])
        if torn.log[-1].startswith("the opening: the parent's top"):
            say(engine, f"{label}: what the fork then removes: stamps by chunk, turns by chunk, the marker", torn.unmake())
            say(engine, f"{label}: the rows and the session row left under that fork's key", (counts(db, torn.key), db.run("SELECT count(*) FROM vfs_sessions WHERE session_key = {k}", k=torn.key).fetchone()[0]))
        else:
            say(engine, f"{label}: turns, stored states and stamps the fork holds, against the parent's", (counts(db, torn.key), counts(db, 1)))
        db.commit()
    widest = max((INSERT_FORMING, COPY_TURNS, COPY_STAMPS, SAME_TOP, FIND_PARENT, NAME_BY_SET), key=binds_of)
    say(engine, "the binds of the widest statement the fork sends itself", f"{binds_of(widest)}, in the insert of the forming row; a copy sends {binds_of(COPY_TURNS)} and {binds_of(COPY_STAMPS)}")


# ---------------------------------------------------------------------------
# SQLite
# ---------------------------------------------------------------------------


def run_sqlite() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "root.db"
        connection = sqlite3.connect(path, isolation_level=None)
        connection.execute("PRAGMA journal_mode=WAL")
        db = Db(connection, "SQLite")
        say("SQLite", "version", sqlite3.sqlite_version)
        for statement in TABLES.format(
            c="", big="INTEGER", ts="TIMESTAMP", without_rowid=" WITHOUT ROWID",
            audience_key="audience_key INTEGER PRIMARY KEY AUTOINCREMENT",
            session_key="session_key INTEGER PRIMARY KEY AUTOINCREMENT",
            sessions=SESSIONS_COLUMNS.format(c="", big="INTEGER", ts="TIMESTAMP"),
        ).split(";"):
            if statement.strip():
                connection.execute(statement)
        connection.execute("BEGIN")
        fill(db)

        def plan(sql: str, **binds: object) -> str:
            rows = connection.execute("EXPLAIN QUERY PLAN " + db.text(sql), binds).fetchall()
            return "; ".join(row[3] for row in rows)

        def plans() -> None:
            say("SQLite", "the plan of the copy of a chunk of turns", plan(COPY_TURNS, new=99, keep=1, src=1, after=5000, cut=10101, chunk=CHUNK))
            say("SQLite", "the plan of the copy of a chunk of stamps", plan(COPY_STAMPS, new=99, src=1, after_path="/projects/acme/src/module_00050/file_05000.py", after_turn=3, cut=10101, chunk=CHUNK))
            say("SQLite", "the plan of the same copy that also left out stamps of dead numbers", plan(COPY_LIVE_STAMPS, new=99, src=1, after_path="/projects/acme/src/module_00050/file_05000.py", after_turn=3, cut=10101, chunk=CHUNK))
            say("SQLite", "the plan of the read of the last stamp copied", plan(LAST_STAMP_COPIED, k=3))
            say("SQLite", "the plan of the read of the last turn copied", plan(LAST_TURN_COPIED, k=3))
            say("SQLite", "the plan of the check of the top turn below the cut", plan(SAME_TOP, src=1, lowest=0, cut=10101, new=3))
            say("SQLite", "the plan of the read of the name by its set", plan(NAME_BY_SET, i="thread-7", d=DIGEST_ANN_BOB))

        run_forks(db, plans)

        # A writer holding a chunk open: a plain read returns, a second writer waits for the commit.
        writer = Db(sqlite3.connect(path, isolation_level=None), "SQLite")
        reader = sqlite3.connect(path, isolation_level=None, timeout=0.2)
        fork = Fork(writer, new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="thread-7w", before=None, full=True)
        fork.read()
        fork.make()
        writer.begin_writer()
        writer.run(COPY_TURNS, new=fork.key, keep=1, src=1, after=-1, cut=fork.cut, chunk=CHUNK)
        read_back = reader.execute("SELECT count(*) FROM vfs_session_turns WHERE session_key = 1").fetchone()[0]
        say("SQLite", "a plain read of the parent's turns while a chunk is open", f"did not wait, and read {read_back} rows")
        say("SQLite", "a plain read of the fork's turns while a chunk is open", reader.execute("SELECT count(*) FROM vfs_session_turns WHERE session_key = ?", (fork.key,)).fetchone()[0])
        try:
            reader.execute("BEGIN IMMEDIATE")
            say("SQLite", "a second writer while a chunk is open", "did not wait")
            reader.execute("ROLLBACK")
        except sqlite3.OperationalError as error:
            say("SQLite", "a second writer while a chunk is open", f"waited, and after 0.2 s was told: {error}")
        writer.commit()
        reader.execute("BEGIN IMMEDIATE")
        reader.execute("ROLLBACK")
        say("SQLite", "the second writer once the chunk committed", "began")
        connection.close()


# ---------------------------------------------------------------------------
# Postgres
# ---------------------------------------------------------------------------


def waits(db: Db, sql: str, **binds: object) -> str:
    """Whether *sql* returned inside the lock timeout; rolled back either way."""
    try:
        db.run(sql, **binds)
    except psycopg.errors.LockNotAvailable:
        db.rollback()
        return "waited"
    db.rollback()
    return "did not wait"


def run_postgres(conninfo: str) -> None:
    with psycopg.connect(conninfo, autocommit=True) as admin:
        say("Postgres", "server", admin.execute("SHOW server_version").fetchone()[0])
        admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        admin.execute(f"CREATE SCHEMA {SCHEMA}")
    quick = f"-c search_path={SCHEMA} -c lock_timeout=500 -c default_transaction_isolation=read\\ committed"
    patient = f"-c search_path={SCHEMA} -c lock_timeout=30000"
    try:
        with psycopg.connect(conninfo, options=quick) as one, psycopg.connect(conninfo, options=quick) as two:
            db, other = Db(one, "Postgres"), Db(two, "Postgres")
            say("Postgres", "isolation", one.execute("SHOW transaction_isolation").fetchone()[0])
            one.execute(TABLES.format(
                c='COLLATE "C"', big="BIGINT", ts="TIMESTAMPTZ", without_rowid="",
                audience_key="audience_key BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
                session_key="session_key BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
                sessions=SESSIONS_COLUMNS.format(c='COLLATE "C"', big="BIGINT", ts="TIMESTAMPTZ"),
            ))
            one.commit()
            fill(db)

            def explain(sql: str, **binds: object) -> str:
                lines = [row[0].strip() for row in one.execute("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF, SUMMARY OFF) " + db.text(sql), binds)]
                one.rollback()
                return " | ".join(lines)

            def plans() -> None:
                one.execute("ANALYZE")
                one.commit()
                say("Postgres", "the copy of a chunk of turns, run and rolled back", explain(COPY_TURNS, new=99, keep=1, src=1, after=5000, cut=10101, chunk=CHUNK))
                say("Postgres", "the copy of a chunk of stamps, run and rolled back", explain(COPY_STAMPS, new=99, src=1, after_path="/projects/acme/src/module_00050/file_05000.py", after_turn=3, cut=10101, chunk=CHUNK))
                say("Postgres", "the same copy that also left out stamps of dead numbers, run and rolled back", explain(COPY_LIVE_STAMPS, new=99, src=1, after_path="/projects/acme/src/module_00050/file_05000.py", after_turn=3, cut=10101, chunk=CHUNK))
                say("Postgres", "the read of the last stamp copied", explain(LAST_STAMP_COPIED, k=3))
                say("Postgres", "the read of the last turn copied", explain(LAST_TURN_COPIED, k=3))
                say("Postgres", "the check of the top turn below the cut", explain(SAME_TOP, src=1, lowest=0, cut=10101, new=3))

            run_forks(db, plans)

            # The making holds the new set's point: who waits behind it.
            fork = Fork(db, new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="race-1", before=None, full=True)
            fork.read()
            one.execute(db.text("SELECT pg_advisory_xact_lock(hashtextextended({d}, 0))"), {"d": "vfs.audience:" + DIGEST_ANN_BOB})
            db.run(INSERT_FORMING, o="audience:1", a=1, i="race-1", actor="room-bot", now=NOW, now2=NOW, now3=NOW,
                   life="lifeofthefork0000000000001", counter=fork.cut - 1, po="audience:1", pi="thread-7", fb=None, fn=fork.cut)
            say("Postgres", "while a making is open: a second making of the same set takes the point", waits(other, "SELECT pg_advisory_xact_lock(hashtextextended({d}, 0))", d="vfs.audience:" + DIGEST_ANN_BOB))
            say("Postgres", "while a making is open: an insert of the same name with no point", waits(other, INSERT_FORMING, o="audience:1", a=1, i="race-1", actor="b", now=NOW, now2=NOW, now3=NOW, life="x" * 26, counter=0, po="audience:1", pi="thread-7", fb=None, fn=1))
            say("Postgres", "while a making is open: the point of another set", waits(other, "SELECT pg_advisory_xact_lock(hashtextextended({d}, 0))", d="vfs.audience:" + DIGEST_ANN_CY))
            say("Postgres", "while a making is open: a plain read of the name", waits(other, NAME_BY_SET, i="race-1", d=DIGEST_ANN_BOB))
            say("Postgres", "while a making is open: a plain read of the parent's turns", waits(other, PAGE_OF_TURNS, k=1, after=0, limit=101))
            say("Postgres", "while a making is open: the parent resolved FOR KEY SHARE", waits(other, RESOLVE_PARENT, o="audience:1", i="thread-7"))
            say("Postgres", "while a making is open: a start_turn's take of a number on the parent", waits(other, START_TURN_TAKE, k=1))
            one.commit()
            fork.key = db.run(KEY_BY_NAME, o="audience:1", i="race-1").fetchone()[0]
            one.commit()
            other.run("SELECT pg_advisory_xact_lock(hashtextextended({d}, 0))", d="vfs.audience:" + DIGEST_ANN_BOB)
            seen = other.run(NAME_BY_OWNER, o="audience:1", i="race-1").fetchone()
            wrote = other.run(INSERT_FORMING, o="audience:1", a=1, i="race-1", actor="b", now=NOW, now2=NOW, now3=NOW, life="x" * 26, counter=0, po="audience:1", pi="thread-7", fb=None, fn=1).rowcount
            other.rollback()
            say("Postgres", "the second making, once the first committed", f"read the name as forming={seen[1] is not None}, and its insert wrote {wrote} rows")

            # A chunk open: who waits.
            one.execute(db.text(FORMING + " FOR KEY SHARE"), {"k": fork.key})
            one.execute(db.text(PARENT_LIVE + " FOR KEY SHARE"), {"k": 1})
            db.run(COPY_TURNS, new=fork.key, keep=1, src=1, after=-1, cut=fork.cut, chunk=CHUNK)
            for label, sql, binds in (
                ("a plain read of the parent's turns", PAGE_OF_TURNS, dict(k=1, after=0, limit=101)),
                ("a plain read of the fork's turns", PAGE_OF_TURNS, dict(k=fork.key, after=0, limit=101)),
                ("a plain read of the fork's name", NAME_BY_SET, dict(i="race-1", d=DIGEST_ANN_BOB)),
                ("a start_turn's take of a number on the parent", START_TURN_TAKE, dict(k=1)),
                ("a stamp's upsert on the parent", STAMP_UPSERT, dict(k=1, p="/projects/acme/src/module_00000/file_00001.py", n=2, v="z" * 20)),
                ("a rewind's delete of the parent's turns", REWIND_TURNS, dict(k=1, n=10050)),
                ("the parent resolved FOR KEY SHARE", RESOLVE_PARENT, dict(o="audience:1", i="thread-7")),
                ("the point of the fork's set, as a first call of those people takes it", "SELECT pg_advisory_xact_lock(hashtextextended({d}, 0))", dict(d="vfs.audience:" + DIGEST_ANN_BOB)),
                ("the free of the forming row, as a removal that took it on sends it", FREE, dict(k=fork.key)),
                ("a rewind's hold of the parent FOR UPDATE", REWIND_HOLD, dict(o="audience:1", i="thread-7")),
                ("a removal's close of the parent", CLOSE_PARENT, dict(k=1, now=NOW)),
            ):
                say("Postgres", f"while a chunk is open: {label}", waits(other, sql, **binds))
            one.rollback()

            # A rewind holding the parent: a chunk's take of the parent waits, then reads what the rewind left.
            other.begin_writer()
            other.run(REWIND_HOLD, o="audience:1", i="thread-7").fetchone()
            other.run(REWIND_TURNS, k=1, n=10100)
            say("Postgres", "while a rewind holds the parent: a chunk's take of the parent FOR KEY SHARE", waits(db, PARENT_LIVE + " FOR KEY SHARE", k=1))
            say("Postgres", "while a rewind holds the parent: a plain read of the parent's turns", waits(db, PAGE_OF_TURNS, k=1, after=10090, limit=101))
            other.rollback()
            # A removal's close of the parent committed: its free waits for a chunk that took the parent.
            one.execute(db.text(PARENT_LIVE + " FOR KEY SHARE"), {"k": 1})
            other.begin_writer()
            closed = other.run(CLOSE_PARENT, k=1, now=NOW).rowcount
            say("Postgres", "while a chunk holds the parent: a removal's close, then its free", f"closed {closed}; the free {waits(other, FREE_PARENT, k=1)}")
            one.rollback()

            # A start_turn on the parent beside a fork: its number is above the cut and is not copied.
            other.begin_writer()
            number = other.run(START_TURN_TAKE, k=1).fetchone()[0]
            other.run(START_TURN_INSERT, k=1, n=number, t="msg_late", now=NOW)
            other.commit()
            fork.copy("turns")
            fork.copy("stamps")
            say("Postgres", "a start_turn on the parent between the making and the copy took the number", f"{number}, against the cut {fork.cut}")
            say("Postgres", "the fork's opening after it", (fork.open() or "made") + "; " + fork.log[-1])
            say("Postgres", "the turn msg_late in the fork", db.run("SELECT count(*) FROM vfs_session_turns WHERE session_key = {k} AND turn_id = 'msg_late'", k=fork.key).fetchone()[0])
            one.commit()

            # Eight forks to one name at once, each its own connection: one is made.
            answers: list[str] = []

            def rival(at: int) -> None:
                with psycopg.connect(conninfo, options=patient) as mine:
                    me = Fork(Db(mine, "Postgres"), new_owner="audience:1", new_digest=DIGEST_ANN_BOB, new_id="race-8", before=None, full=True)
                    me.src, me.cut = 1, 10101
                    answers.append(me.make() or "made")

            threads = [threading.Thread(target=rival, args=(at,)) for at in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            say("Postgres", "eight makings of one name at once", sorted(answers))
            say("Postgres", "rows under that name", db.run("SELECT count(*) FROM vfs_sessions WHERE owner_id = 'audience:1' AND id = 'race-8'").fetchone()[0])
            one.commit()
    finally:
        with psycopg.connect(conninfo, autocommit=True) as admin:
            admin.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
            say("Postgres", "schema dropped", SCHEMA)


if __name__ == "__main__":
    print("# Part 8: what a fork sends and waits for on each engine\n")
    run_sqlite()
    run_postgres(sys.argv[1])
