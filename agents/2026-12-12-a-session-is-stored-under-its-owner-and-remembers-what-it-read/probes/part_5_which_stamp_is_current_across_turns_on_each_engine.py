"""Part 5's amended statements: which stamp of a path is current across turns, a stamp of a removed turn, and a keyed change sent twice.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_5_which_stamp_is_current_across_turns_on_each_engine.py "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"

The one argument is a libpq connection string for a scratch Postgres. The probe makes and drops a
schema of its own there, ``probe_part_5``, and a SQLite file in a temporary directory. It sends
each statement as text, through ``sqlite3`` and ``psycopg``, and not through the kernel store. Its
last sections run ``write``, ``edit``, ``delete``, ``move`` and ``copy`` with ``request_key`` on a
file system in memory on ``dev``, filled as the amended guard fills them, and a kind written behind
on a kernel store in memory whose write function trims eight rows and puts the rest behind again.
The second round added the overlap of two flushes, the size of a row-value ``IN`` list, a key of
64 characters, the keyed ``delete``, ``move`` and ``copy``, two callers of one key, and the trim's
order. The third round added a miniature of the guard's steps 4 and 6 and of decision 9, each keyed
verb in its batch form sent twice on SQLite and on Postgres, and the trim's rows at a drain and a
close. It is not a test: it asserts nothing and is in no gate.
"""

from __future__ import annotations

import asyncio
import itertools
import sqlite3
import sys
import tempfile
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import psycopg

from vfs import AsyncVirtualFileSystem, Authority, Principal, RecordPlace
from vfs.models import Entry
from vfs.paths import Path as VPath
from vfs.kernel_store import BehindKind, KernelStore
from vfs.storage.backends.database.replays import request_id_of
from vfs.storage.backends.postgres import PostgresStorage

SQLITE_TABLES = """
CREATE TABLE vfs_session_turns (
    session_key INTEGER NOT NULL,
    number INTEGER NOT NULL,
    turn_id VARCHAR(255),
    PRIMARY KEY (session_key, number)
);
CREATE TABLE vfs_session_stamps (
    session_key INTEGER NOT NULL,
    path VARCHAR(1024) NOT NULL,
    turn_number INTEGER NOT NULL,
    vid VARCHAR(20),
    request_key VARCHAR(64),
    held VARCHAR(20),
    PRIMARY KEY (session_key, path, turn_number)
) WITHOUT ROWID;
"""
SQLITE_FOUR_COLUMNS = """
CREATE TABLE four (
    session_key INTEGER NOT NULL,
    path VARCHAR(1024) NOT NULL,
    turn_number INTEGER NOT NULL,
    vid VARCHAR(20),
    PRIMARY KEY (session_key, path, turn_number)
) WITHOUT ROWID;
"""

POSTGRES_TABLES = """
CREATE TABLE vfs_session_turns (
    session_key BIGINT NOT NULL,
    number BIGINT NOT NULL,
    turn_id VARCHAR(255) COLLATE "C",
    PRIMARY KEY (session_key, number)
);
CREATE TABLE vfs_session_stamps (
    session_key BIGINT NOT NULL,
    path VARCHAR(1024) COLLATE "C" NOT NULL,
    turn_number BIGINT NOT NULL,
    vid VARCHAR(20),
    request_key VARCHAR(64) COLLATE "C",
    held VARCHAR(20),
    PRIMARY KEY (session_key, path, turn_number)
);
"""

# The statements, with {p} where a bind goes: "?" on SQLite and "%s" on Postgres.
UPSERT = (
    "INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid, request_key, held) VALUES {rows} "
    "ON CONFLICT (session_key, path, turn_number) DO UPDATE "
    "SET vid = excluded.vid, request_key = excluded.request_key, held = excluded.held"
)
ONE_ROW = "({p}, {p}, {p}, {p}, {p}, {p})"
CURRENT = (
    "SELECT s.path, s.vid, s.request_key, s.held FROM vfs_session_stamps s "
    "WHERE s.session_key = {p} AND s.path IN ({paths}) "
    "AND s.turn_number = (SELECT max(m.turn_number) FROM vfs_session_stamps m "
    "WHERE m.session_key = s.session_key AND m.path = s.path) ORDER BY s.path"
)
# What the amendment adds to write_stamps: before the upsert, one delete for each turn number of the flush.
DELETE_ABOVE = "DELETE FROM vfs_session_stamps WHERE turn_number > {p} AND (session_key, path) IN ({pairs})"
# What the amendment adds to the forgetting: the rows above its number in its ranges go first.
FORGET_DELETE_ABOVE = "DELETE FROM vfs_session_stamps WHERE session_key = {p} AND turn_number > {p} AND ({ranges})"
FORGET_INSERT = (
    "INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid, request_key, held) "
    "SELECT s.session_key, s.path, {p}, NULL, NULL, NULL FROM vfs_session_stamps s "
    "WHERE s.session_key = {p} AND ({sranges}) AND s.vid IS NOT NULL "
    "AND s.turn_number = (SELECT max(m.turn_number) FROM vfs_session_stamps m "
    "WHERE m.session_key = s.session_key AND m.path = s.path) "
    "ON CONFLICT (session_key, path, turn_number) DO UPDATE SET vid = NULL, request_key = NULL, held = NULL"
)
RANGE = "(path >= {p} AND path < {p})"
SRANGE = "(s.path >= {p} AND s.path < {p})"
# What part 7 adds to write_stamps, by the rule of part 5's decision 5: the live numbers of the flush's rows.
LIVE_PAIRS = "SELECT session_key, number FROM vfs_session_turns WHERE (session_key, number) IN ({pairs})"
REWIND_STAMPS = "DELETE FROM vfs_session_stamps WHERE session_key = {p} AND turn_number >= {p}"
REWIND_TURNS = "DELETE FROM vfs_session_turns WHERE session_key = {p} AND number >= {p}"


def say(engine: str, what: str, value: object) -> None:
    print(f"- **{engine}: {what}:** {value}")


def vid(number: int) -> str:
    return f"v{number:019d}"


def path_of(number: int) -> str:
    """A path of 61 bytes; the source spec measured a mean of 57."""
    return f"/projects/acme/reports/2026/quarter-3/notes/f{number:07d}.markdown"


class Engine:
    """One connection and the driver's marker, so each scenario runs the same text on both engines."""

    def __init__(self, name: str, connection: Any, mark: str) -> None:
        self.name = name
        self.db = connection
        self.p = mark

    def run(self, sql: str, args: tuple[object, ...] | list[object] = ()) -> Any:
        return self.db.execute(sql, args)

    def put(self, key: int, path: str, turn: int, value: str | None, request_key: str | None = None, held: str | None = None) -> None:
        """A one-row flush as the amended write_stamps writes it: the delete above, then the upsert."""
        p = self.p
        self.run(DELETE_ABOVE.format(p=p, pairs=f"({p}, {p})"), (turn, key, path))
        self.run(UPSERT.format(rows=ONE_ROW.format(p=p)), (key, path, turn, value, request_key, held))

    def put_as_reviewed(self, key: int, path: str, turn: int, value: str | None) -> None:
        """The flush as the reviewed draft wrote it: the upsert alone."""
        self.run(UPSERT.format(rows=ONE_ROW.format(p=self.p)), (key, path, turn, value, None, None))

    def current(self, key: int, *paths: str) -> list[tuple[object, ...]]:
        sql = CURRENT.format(p=self.p, paths=", ".join([self.p] * len(paths)))
        return [tuple(row) for row in self.run(sql, (key, *paths)).fetchall()]

    def rows(self, key: int) -> list[tuple[object, ...]]:
        sql = f"SELECT path, turn_number, vid FROM vfs_session_stamps WHERE session_key = {self.p} ORDER BY path, turn_number"
        return [tuple(row) for row in self.run(sql, (key,)).fetchall()]

    def forget(self, key: int, turn: int, directory: str) -> tuple[int, int]:
        p = self.p
        lower, upper = f"{directory}/", f"{directory}0"
        gone = self.run(FORGET_DELETE_ABOVE.format(p=p, ranges=RANGE.format(p=p)), (key, turn, lower, upper)).rowcount
        wrote = self.run(FORGET_INSERT.format(p=p, sranges=SRANGE.format(p=p)), (turn, key, lower, upper)).rowcount
        return gone, wrote

    def forget_as_reviewed(self, key: int, turn: int, directory: str) -> int:
        p = self.p
        return self.run(FORGET_INSERT.format(p=p, sranges=SRANGE.format(p=p)), (turn, key, f"{directory}/", f"{directory}0")).rowcount


def scenarios(e: Engine) -> None:
    """The cases of the two reviews, each first as reviewed where it differs, then as amended."""
    # 1. The review's case: turn 5 stores v1, then a handle in turn 4 is shown v2.
    e.put_as_reviewed(1, "/a.md", 5, vid(1))
    e.put_as_reviewed(1, "/a.md", 4, vid(2))
    say(e.name, "as reviewed, turn 5's v1 and then turn 4's v2 leave current", e.current(1, "/a.md"))
    e.put(2, "/a.md", 5, vid(1))
    e.put(2, "/a.md", 4, vid(2))
    say(e.name, "as amended, the same two stamps leave current", e.current(2, "/a.md"))
    say(e.name, "and the rows of that path left", e.rows(2))
    e.put(2, "/a.md", 0, vid(3))
    say(e.name, "a handle outside every turn is then shown v3: current, and the rows left", (e.current(2, "/a.md"), e.rows(2)))
    e.put(2, "/a.md", 0, None)
    say(e.name, "the same handle then reads it as not found, a null stamp: current", e.current(2, "/a.md"))
    e.put(2, "/a.md", 6, vid(4))
    say(e.name, "a handle in turn 6 is then shown v4: current, and the rows left", (e.current(2, "/a.md"), e.rows(2)))

    # 2. The forgetting beneath /d under number 0 beside a row of turn 5.
    for key in (3, 4):
        e.put_as_reviewed(key, "/d/a.md", 2, vid(5))
        e.put_as_reviewed(key, "/d/a.md", 5, vid(7))
        e.put_as_reviewed(key, "/d/b.md", 0, vid(8))
        e.put_as_reviewed(key, "/e.md", 5, vid(9))
    e.forget_as_reviewed(3, 0, "/d")
    say(e.name, "as reviewed, a forgetting beneath /d under 0 beside turn 5's v7 leaves current", e.current(3, "/d/a.md", "/d/b.md", "/e.md"))
    gone, wrote = e.forget(4, 0, "/d")
    say(e.name, "as amended, the same forgetting deletes and writes", f"{gone} rows above 0 and {wrote} null rows")
    say(e.name, "and leaves current, /d/a.md left out as never shown", e.current(4, "/d/a.md", "/d/b.md", "/e.md"))
    say(e.name, "the amended forgetting sent again deletes and writes", e.forget(4, 0, "/d"))

    # 3. A rewind loses nothing by the delete: turn 1 v1, turn 3 v3, then a handle in turn 2 is shown v6.
    for key, amended in ((5, False), (6, True)):
        write = e.put if amended else e.put_as_reviewed
        write(key, "/r.md", 1, vid(11))
        write(key, "/r.md", 3, vid(13))
        write(key, "/r.md", 2, vid(16))
    for key, label in ((5, "as reviewed"), (6, "as amended")):
        e.run(REWIND_STAMPS.format(p=e.p), (key, 4))
        after_four = e.current(key, "/r.md")
        e.run(REWIND_STAMPS.format(p=e.p), (key, 3))
        after_three = e.current(key, "/r.md")
        e.run(REWIND_STAMPS.format(p=e.p), (key, 2))
        after_two = e.current(key, "/r.md")
        say(e.name, f"{label}, current after a rewind before turn 4, then before 3, then before 2", (after_four, after_three, after_two))

    # 4. A stamp of a removed turn that lands late. Turns 1 to 5 stood, a rewind removed 5, msg_5 began again as 6.
    e.run("INSERT INTO vfs_session_turns VALUES " + ", ".join([f"(7, {n}, 'msg_{n}')" for n in (1, 2, 3, 4, 6)]))
    e.put(7, "/late.md", 6, vid(21))
    e.put(7, "/late.md", 5, vid(20))
    say(e.name, "with no test of a live number, a late stamp of the removed turn 5 leaves current, and the rows left", (e.current(7, "/late.md"), e.rows(7)))
    e.run("DELETE FROM vfs_session_stamps WHERE session_key = 7")
    e.put(7, "/late.md", 6, vid(21))
    live = e.run(LIVE_PAIRS.format(pairs=f"({e.p}, {e.p}), ({e.p}, {e.p})"), (7, 5, 7, 6)).fetchall()
    say(e.name, "part 7's read of live numbers for (7, 5) and (7, 6) returns", sorted(tuple(row) for row in live))
    say(e.name, "the late stamp of turn 5 is then dropped, and current is", e.current(7, "/late.md"))

    # 5. One flush of rows in three turn numbers: one delete for each number, then one upsert.
    for path, turn in (("/f1.md", 9), ("/f2.md", 9), ("/f3.md", 9)):
        e.put(8, path, turn, vid(30))
    flush = [("/f1.md", 2, vid(31)), ("/f2.md", 3, vid(32)), ("/f3.md", 9, vid(33)), ("/f4.md", 2, vid(34))]
    numbers = sorted({turn for _, turn, _ in flush})
    deleted = []
    for number in numbers:
        pairs = [(8, path) for path, turn, _ in flush if turn == number]
        sql = DELETE_ABOVE.format(p=e.p, pairs=", ".join([f"({e.p}, {e.p})"] * len(pairs)))
        deleted.append(e.run(sql, [number] + [bound for pair in pairs for bound in pair]).rowcount)
    rows = ", ".join([ONE_ROW.format(p=e.p)] * len(flush))
    wrote = e.run(UPSERT.format(rows=rows), [bound for path, turn, value in flush for bound in (8, path, turn, value, None, None)]).rowcount
    say(e.name, "a flush of four rows in turns 2, 3 and 9: deletes sent, rows each deleted, rows upserted", (len(numbers), deleted, wrote))
    say(e.name, "and current", e.current(8, "/f1.md", "/f2.md", "/f3.md", "/f4.md"))

    # 6. A null stamp of another process that lands after the session's later stamp.
    e.put(9, "/x.md", 0, vid(40))
    e.put(9, "/x.md", 0, vid(41))
    e.put(9, "/x.md", 0, None)
    say(e.name, "a stamp of v41 stored, then a null stamp held in another process lands: current", e.current(9, "/x.md"))

    # 7. A keyed change's stamp carries its key and the vid the path was filled with.
    e.put(10, "/k.md", 0, vid(51), "req-1", vid(50))
    say(e.name, "the stamp a keyed write leaves, as the lookup returns it", e.current(10, "/k.md"))


def run_sqlite() -> None:
    with tempfile.TemporaryDirectory() as directory:
        db = sqlite3.connect(Path(directory) / "probe.db", isolation_level=None)
        say("SQLite", "version", sqlite3.sqlite_version)
        db.executescript(SQLITE_TABLES)
        e = Engine("SQLite", db, "?")
        scenarios(e)
        plan = lambda sql, args: "; ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql, args))  # noqa: E731
        say("SQLite", "the plan of the delete above, for two pairs", plan(DELETE_ABOVE.format(p="?", pairs="(?, ?), (?, ?)"), (2, 1, "/a.md", 1, "/b.md")))
        say("SQLite", "the plan of the forgetting's delete above", plan(FORGET_DELETE_ABOVE.format(p="?", ranges=RANGE.format(p="?")), (1, 0, "/d/", "/d0")))
        say("SQLite", "the plan of the read of live numbers", plan(LIVE_PAIRS.format(pairs="(?, ?), (?, ?)"), (7, 5, 7, 6)))
        db.close()
        for name, script, columns in (("four", SQLITE_FOUR_COLUMNS, 4), ("vfs_session_stamps", SQLITE_TABLES, 6)):
            sized = sqlite3.connect(Path(directory) / f"{name}.db")
            sized.executescript(script)
            marks = ", ".join(["?"] * columns)
            for keyed in (False, True) if columns == 6 else (False,):
                sized.execute(f"DELETE FROM {name}")
                rows = (
                    (1 + i // 50, path_of(i), 0, vid(i), *((f"{i:064x}", vid(i)) if keyed else (None, None)))[:columns]
                    for i in range(100_000)
                )
                sized.executemany(f"INSERT INTO {name} VALUES ({marks})", rows)
                sized.commit()
                sized.execute("VACUUM")
                pages, size = sized.execute("PRAGMA page_count").fetchone()[0], sized.execute("PRAGMA page_size").fetchone()[0]
                label = f"{columns} columns" + (", every row keyed with a 64-byte digest" if keyed else (", the two new ones null" if columns == 6 else ""))
                say("SQLite", f"bytes a row at 100,000 rows of a 61-byte path, {label}", round(pages * size / 100_000))
            sized.close()


def run_postgres(conninfo: str) -> None:
    with psycopg.connect(conninfo, autocommit=True) as admin:
        say("Postgres", "server", admin.execute("SHOW server_version").fetchone()[0])
        admin.execute("DROP SCHEMA IF EXISTS probe_part_5 CASCADE")
        admin.execute("CREATE SCHEMA probe_part_5")
        options = "-c search_path=probe_part_5 -c lock_timeout=500"
        try:
            with psycopg.connect(conninfo, options=options, autocommit=True) as one:
                one.execute(POSTGRES_TABLES)
                e = Engine("Postgres", one, "%s")
                scenarios(e)
                at_size(one)
                row_values(one)
            deadlock(conninfo)
            overlap(conninfo)
        finally:
            admin.execute("DROP SCHEMA IF EXISTS probe_part_5 CASCADE")


def at_size(one: psycopg.Connection) -> None:
    """Plans and bytes on 400,000 rows of 4,000 other sessions and one session of 60,000 rows in three turns."""
    one.execute(
        "INSERT INTO vfs_session_stamps SELECT 1000 + s, '/projects/acme/reports/2026/quarter-3/notes/f' || lpad(n::text, 7, '0') || '.markdown', 0, "
        "lpad(to_hex(n), 20, '0'), NULL, NULL FROM generate_series(1, 4000) s, generate_series(1, 100) n"
    )
    one.execute(
        "INSERT INTO vfs_session_stamps SELECT 77, '/projects/acme/reports/2026/quarter-3/notes/f' || lpad(n::text, 7, '0') || '.markdown', n % 3, "
        "lpad(to_hex(n), 20, '0'), NULL, NULL FROM generate_series(1, 60000) n"
    )
    one.execute("VACUUM FULL vfs_session_stamps")
    one.execute("ANALYZE vfs_session_stamps")

    def plan(sql: str, args: list[object]) -> str:
        lines = [row[0].strip() for row in one.execute("EXPLAIN " + sql, args)]
        return "; ".join(line.split("  (cost")[0] for line in lines if "Scan" in line or line.startswith(("->", "Delete", "Insert")))

    pairs = [(77, path_of(n)) for n in range(1, 1025)]
    sql = DELETE_ABOVE.format(p="%s", pairs=", ".join(["(%s, %s)"] * len(pairs)))
    args: list[object] = [1, *[bound for pair in pairs for bound in pair]]
    nodes = [row[0].strip() for row in one.execute("EXPLAIN " + sql, args)]
    probes = sum("Bitmap Index Scan on vfs_session_stamps_pkey" in node for node in nodes)
    shape = [node.split("  (cost")[0] for node in nodes if node.startswith(("Delete", "->"))]
    heads = "; ".join(dict.fromkeys(shape))
    say("Postgres", "the plan of the delete above for 1,024 pairs of the session of 60,000 rows, each node named once", heads)
    say("Postgres", "bitmap index scans of the primary key in that plan", probes)
    one.execute("BEGIN")
    say("Postgres", "rows that delete removes, turn numbers 2 above 1", one.execute(sql, args).rowcount)
    one.execute("ROLLBACK")
    forget = FORGET_DELETE_ABOVE.format(p="%s", ranges=RANGE.format(p="%s"))
    say("Postgres", "the plan of the forgetting's delete above, one range", plan(forget, [77, 0, "/projects/acme/", "/projects/acme0"]))
    total = one.execute("SELECT count(*) FROM vfs_session_stamps").fetchone()[0]
    size = one.execute("SELECT pg_total_relation_size('vfs_session_stamps'), pg_relation_size('vfs_session_stamps')").fetchone()
    say("Postgres", "rows, and bytes a row of the six-column table with its key's index, and of the table alone, the two new columns null, after VACUUM FULL", f"{total}, {round(size[0] / total)} and {round(size[1] / total)}")
    # A fresh table and not an UPDATE: a snapshot held by another client of the server keeps an UPDATE's dead rows through VACUUM FULL.
    one.execute("CREATE TABLE keyed (LIKE vfs_session_stamps INCLUDING ALL)")
    one.execute("INSERT INTO keyed SELECT session_key, path, turn_number, vid, lpad(to_hex(session_key), 64, '0'), vid FROM vfs_session_stamps")
    one.execute("VACUUM FULL keyed")
    size = one.execute("SELECT pg_total_relation_size('keyed'), pg_relation_size('keyed')").fetchone()
    say("Postgres", "the same in a fresh table whose every row is keyed by a 64-byte digest and its held vid", f"{round(size[0] / total)} and {round(size[1] / total)}")


def row_values(one: psycopg.Connection) -> None:
    """How many pairs one delete above takes as a row-value IN list on Postgres, each sent and rolled back."""
    answers = {}
    for count in (1_024, 7_000, 8_000):
        pairs = ", ".join(["(%s, %s)"] * count)
        args: list[object] = [0, *[bound for n in range(count) for bound in (77, path_of(n))]]
        one.execute("BEGIN")
        try:
            one.execute(DELETE_ABOVE.format(p="%s", pairs=pairs), args)
            answers[count] = "ran"
        except psycopg.Error as refused:
            answers[count] = f"{refused.sqlstate} {str(refused).splitlines()[0]}"
        one.execute("ROLLBACK")
    say("Postgres", "a delete above with a row-value IN list of 1,024, 7,000 and 8,000 pairs", answers)


def overlap(conninfo: str) -> None:
    """Two flushes of one path whose transactions overlap: turn 5's is open while turn 0's runs."""
    options = "-c search_path=probe_part_5 -c lock_timeout=10000"
    with psycopg.connect(conninfo, options=options, autocommit=True) as setup:
        setup.execute("DELETE FROM vfs_session_stamps WHERE session_key = 91")
    with psycopg.connect(conninfo, options=options) as five, psycopg.connect(conninfo, options=options) as zero:
        five.execute(DELETE_ABOVE.format(p="%s", pairs="(%s, %s)"), (5, 91, "/o.md"))
        five.execute(UPSERT.format(rows=ONE_ROW.format(p="%s")), (91, "/o.md", 5, "v1", None, None))
        gone = zero.execute(DELETE_ABOVE.format(p="%s", pairs="(%s, %s)"), (0, 91, "/o.md")).rowcount
        zero.execute(UPSERT.format(rows=ONE_ROW.format(p="%s")), (91, "/o.md", 0, "v2", None, None))
        five.commit()
        zero.commit()
    with psycopg.connect(conninfo, options=options, autocommit=True) as read:
        rows = [tuple(row) for row in read.execute("SELECT turn_number, vid FROM vfs_session_stamps WHERE session_key = 91 ORDER BY turn_number")]
        current = read.execute(CURRENT.format(p="%s", paths="%s"), (91, "/o.md")).fetchall()
    say("Postgres", "turn 5's flush open with v1, turn 0's flush deletes above 0 and stores v2, five commits, then zero: rows turn 0 deleted, rows left, current", (gone, rows, [tuple(row) for row in current]))


def deadlock(conninfo: str) -> None:
    """Two flushes of one session in two processes, each holding a row the other's delete or upsert names."""
    patient = "-c search_path=probe_part_5 -c lock_timeout=10000 -c deadlock_timeout=200"
    with psycopg.connect(conninfo, options=patient, autocommit=True) as setup:
        setup.execute("DELETE FROM vfs_session_stamps WHERE session_key = 90")
        setup.execute("INSERT INTO vfs_session_stamps VALUES (90, '/p1.md', 5, 'a', NULL, NULL), (90, '/p2.md', 6, 'b', NULL, NULL)")
    with psycopg.connect(conninfo, options=patient) as a, psycopg.connect(conninfo, options=patient) as b:
        a.execute(DELETE_ABOVE.format(p="%s", pairs="(%s, %s)"), (4, 90, "/p1.md"))
        b.execute(DELETE_ABOVE.format(p="%s", pairs="(%s, %s)"), (5, 90, "/p2.md"))
        outcome: dict[str, str] = {}

        def second_of_a() -> None:
            try:
                a.execute(DELETE_ABOVE.format(p="%s", pairs="(%s, %s)"), (4, 90, "/p2.md"))
                outcome["a"] = "ran"
            except psycopg.Error as refused:
                outcome["a"] = f"{type(refused).__name__} {refused.sqlstate}"

        thread = threading.Thread(target=second_of_a)
        thread.start()
        thread.join(timeout=0.5)
        try:
            b.execute(UPSERT.format(rows=ONE_ROW.format(p="%s")), (90, "/p1.md", 5, "c", None, None))
            outcome["b"] = "ran"
        except psycopg.Error as refused:
            outcome["b"] = f"{type(refused).__name__} {refused.sqlstate}"
        thread.join(timeout=15)
        say("Postgres", "flush A deletes above 4 for /p1.md, flush B above 5 for /p2.md, then A above 4 for /p2.md and B upserts /p1.md at 5", outcome)
        a.rollback()
        b.rollback()


# ---------------------------------------------------------------------------
# A keyed change sent twice, filled as the amended guard fills it
# ---------------------------------------------------------------------------


def kinds(result: Any) -> str:
    return "ok" if result.success and not result.errors else "; ".join(f"{error.kind.value} ({error.severity.value})" for error in result.errors)


async def keyed() -> None:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    first = await fs.write(path="/k.md", content="one\n", authority=system)
    shown = first.rows[0].vid
    sent = await fs.write(path="/k.md", content="two\n", if_vid=shown, request_key="req-1", authority=system)
    left = sent.rows[0].vid
    say("dev", "a write with request_key req-1 held to the vid shown", kinds(sent))
    again = await fs.write(path="/k.md", content="two\n", if_vid=left, request_key="req-1", authority=system)
    say("dev", "sent again held to the vid it left, as the reviewed guard fills it", kinds(again))
    again = await fs.write(path="/k.md", content="two\n", if_vid=shown, request_key="req-1", authority=system)
    say("dev", "sent again held to the stamp's held vid, as the amended guard fills it", kinds(again))
    other = await fs.write(path="/k.md", content="three\n", if_vid=left, request_key="req-2", authority=system)
    say("dev", "another key held to the stamp's vid, which the amended guard fills for any other key", kinds(other))
    await fs.write(path="/e.md", content="old\n", authority=system)
    edited = await fs.edit("/e.md", "old", "new", request_key="req-3", authority=system)
    say("dev", "an edit with request_key req-3 sent with no vid, the session holding none", kinds(edited))
    again = await fs.edit("/e.md", "old", "new", request_key="req-3", authority=system)
    say("dev", "sent again with no vid, the stamp's held being null", kinds(again))
    again = await fs.edit("/e.md", "old", "new", if_vid=edited.rows[0].vid, request_key="req-3", authority=system)
    say("dev", "sent again held to the vid it left", kinds(again))
    await moved_deleted_and_copied(fs, system)
    await two_callers(fs)
    await fs.close()


async def moved_deleted_and_copied(fs: AsyncVirtualFileSystem, system: Authority) -> None:
    """A keyed delete, move and copy with replace, each sent again as the stamps the amended guard leaves fill it."""
    made = await fs.write(path="/ma.md", content="a\n", authority=system)
    source = made.rows[0].vid
    moved = await fs.move("/ma.md", "/mb.md", if_vid=source, request_key="mv-1", authority=system)
    say("dev", "a move keyed mv-1 held to the source's vid: its rows", [(str(row.path), str(row.kind), str(row.status)) for row in moved.rows])
    again = await fs.move("/ma.md", "/mb.md", request_key="mv-1", authority=system)
    say("dev", "sent again with nothing at the source, the source's null stamp holding no held vid", kinds(again))
    again = await fs.move("/ma.md", "/mb.md", if_vid=source, request_key="mv-1", authority=system)
    say("dev", "sent again held to the source's held vid, as the source's null stamp now keeps it", kinds(again))
    gone = (await fs.write(path="/md.md", content="d\n", authority=system)).rows[0].vid
    deleted = await fs.delete("/md.md", if_vid=gone, request_key="rm-1", authority=system)
    say("dev", "a delete keyed rm-1 held to the file's vid: its rows", [(str(row.path), str(row.kind), str(row.status)) for row in deleted.rows])
    again = await fs.delete("/md.md", if_vid=gone, request_key="rm-1", authority=system)
    say("dev", "sent again held to the deleted row's held vid", kinds(again))
    await fs.write(path="/ms.md", content="s\n", authority=system)
    target = (await fs.write(path="/mt.md", content="t\n", authority=system)).rows[0].vid
    copied = await fs.copy("/ms.md", "/mt.md", replace=True, if_dest_vid=target, request_key="cp-1", authority=system)
    say("dev", "a copy with replace keyed cp-1 held to the destination's vid", kinds(copied))
    again = await fs.copy("/ms.md", "/mt.md", replace=True, if_dest_vid=copied.rows[0].vid, request_key="cp-1", authority=system)
    say("dev", "sent again held to the vid it left at the destination", kinds(again))
    again = await fs.copy("/ms.md", "/mt.md", replace=True, if_dest_vid=target, request_key="cp-1", authority=system)
    say("dev", "sent again held to the destination's held vid", kinds(again))


async def two_callers(fs: AsyncVirtualFileSystem) -> None:
    """One key sent by two callers: the storage names a kept answer by the caller and the key."""
    ann, bob = Authority.of(Principal("ann")), Authority.of(Principal("bob"))
    say("dev", "request_id_of for ann and for bob with one key: lengths, and whether they differ", (len(request_id_of(ann, "k-1")), len(request_id_of(bob, "k-1")), request_id_of(ann, "k-1") != request_id_of(bob, "k-1")))
    shown = (await fs.write(path="/c.md", content="one\n", authority=ann)).rows[0].vid
    sent = await fs.write(path="/c.md", content="two\n", if_vid=shown, request_key="k-1", authority=ann)
    say("dev", "ann's write keyed k-1 held to the vid shown", kinds(sent))
    left = sent.rows[0].vid
    other = await fs.write(path="/c.md", content="three\n", if_vid=shown, request_key="k-1", authority=bob)
    say("dev", "bob's write with the same key, held to ann's held vid, as a guard matching the key alone fills it", kinds(other))
    other = await fs.write(path="/c.md", content="three\n", if_vid=left, request_key="k-1", authority=bob)
    say("dev", "bob's write with the same key, held to the stamp's vid, as a guard matching caller and key fills it", kinds(other))


# ---------------------------------------------------------------------------
# The trim's order: a keyed kind's rows reach its write sorted by key
# ---------------------------------------------------------------------------


def trim_kind(flushes: list[list[str]], handed: list[list[str]]) -> BehindKind:
    """A kind keyed as STAMP_TRIMS whose write records its rows, takes the eight of lowest seq and puts the rest behind again."""

    async def write_trims(owner: KernelStore, transaction: Any, rows: Sequence[Mapping[str, object]]) -> None:
        handed.append([str(row["id"]) for row in rows])
        ordered = sorted(rows, key=lambda row: int(str(row["seq"])))
        flushes.append([str(row["id"]) for row in ordered[:8]])
        for row in ordered[8:]:
            owner.put_behind(kind, [row], scope=("o", row["id"]))

    kind = BehindKind(name="stamp_trims", write=write_trims, key=("owner_id", "id"))
    return kind


async def trims() -> None:
    """Twelve trim rows put in an order other than their names'; the write takes the eight put first and puts the rest again."""
    names = [f"s{n:02d}" for n in (11, 3, 7, 1, 9, 5, 12, 2, 10, 4, 8, 6)]
    keys = [("o", name) for name in names]
    counter = itertools.count()
    flushes: list[list[str]] = []
    handed: list[list[str]] = []
    store = KernelStore(RecordPlace.in_memory())
    kind = trim_kind(flushes, handed)
    store.register_behind(kind)
    for name in names:
        store.put_behind(kind, [{"owner_id": "o", "id": name, "seq": next(counter)}], scope=("o", name))
    await store.drain()
    after_one = len(store.waiting_behind(kind, keys=keys))
    await store.drain()
    after_two = len(store.waiting_behind(kind, keys=keys))
    say("store", "trim rows put in this order", names)
    say("store", "the order each flush's write was handed its rows", handed)
    say("store", "the eight trimmed in each flush, by the order of put", flushes)
    say("store", "rows waiting after one drain with no scope, after a second, and rows dropped", (after_one, after_two, store.dropped))
    await store.close()
    closing: list[list[str]] = []
    store = KernelStore(RecordPlace.in_memory())
    kind = trim_kind(closing, [])
    store.register_behind(kind)
    for name in names:
        store.put_behind(kind, [{"owner_id": "o", "id": name, "seq": next(counter)}], scope=("o", name))
    await store.close()
    say("store", "the same twelve put and the store closed at once: trimmed in each flush, and rows dropped", (closing, store.dropped))


# ---------------------------------------------------------------------------
# A miniature of the guard's steps 4 and 6 and of decision 9, each keyed verb in its batch form sent twice
# ---------------------------------------------------------------------------


class Miniature:
    """The stamps of one session in a dict, filled by step 4 in one of two orders, and left by decision 9."""

    def __init__(self, fs: AsyncVirtualFileSystem, authority: Authority, *, id_first: bool) -> None:
        self.fs, self.authority, self.id_first = fs, authority, id_first
        self.stamps: dict[str, tuple[str | None, str | None, str | None]] = {}

    async def read(self, path: str) -> None:
        shown = await self.fs.read(path, authority=self.authority)
        for row in shown.rows:
            self.stamps[str(row.path)] = (row.vid, None, None)

    def fill(self, path: str, key: str) -> str | None:
        """Step 4: the vid a path is sent with, or None; as written, a null stamp is sent as written before the id is compared."""
        stamp = self.stamps.get(path)
        if stamp is None:
            return None
        vid, request_id, held = stamp
        same = request_id == request_id_of(self.authority, key)
        if self.id_first:
            return held if same else vid
        if vid is None:
            return None
        return held if same else vid

    def fills(self, paths: Sequence[str], key: str) -> dict[str, str] | None:
        filled = {path: vid for path in paths if (vid := self.fill(path, key)) is not None}
        return filled or None

    def leave(self, rows: Any, key: str, filled: Mapping[str, str] | None, sources: Mapping[str, str | None] = {}) -> None:
        """Decision 9: a stamp for each file row, and a null stamp at each moved source holding the vid filled there."""
        request_id = request_id_of(self.authority, key)
        for row in rows:
            path = str(row.path)
            vid = None if str(row.status) == "deleted" else row.vid
            self.stamps[path] = (vid, request_id, (filled or {}).get(path))
        for source, held in sources.items():
            self.stamps[source] = (None, request_id, held)


async def five_verbs(fs: AsyncVirtualFileSystem, engine: str) -> None:
    """Each keyed verb in its batch form, one path of each batch read first, sent twice in each order of step 4."""
    who = Authority.system()
    for id_first in (False, True):
        tag = "i" if id_first else "w"
        guard = Miniature(fs, who, id_first=id_first)
        for name in ("w1", "w2", "e1", "e2", "d1", "d2", "m1", "m2", "s1", "s2", "t1", "t2"):
            await fs.write(path=f"/{tag}{name}.md", content=f"{name} old\n", authority=who)
        for name in ("w1", "e1", "d1", "m1", "t1"):
            await guard.read(f"/{tag}{name}.md")
        answers = {}
        writes = [f"/{tag}w1.md", f"/{tag}w2.md"]
        for send in (1, 2):
            filled = guard.fills(writes, tag + "kw")
            sent = await fs.write([Entry(path=VPath(p), content="new\n") for p in writes], if_vids=filled, request_key=tag + "kw", authority=who)
            guard.leave(sent.rows, tag + "kw", filled) if send == 1 else None
            answers.setdefault("write(entries)", []).append(kinds(sent))
        edits = [f"/{tag}e1.md", f"/{tag}e2.md"]
        for send in (1, 2):
            filled = guard.fills(edits, tag + "ke")
            sent = await fs.edit(old="old", new="new", paths=edits, if_vids=filled, request_key=tag + "ke", authority=who)
            guard.leave(sent.rows, tag + "ke", filled) if send == 1 else None
            answers.setdefault("edit(paths)", []).append(kinds(sent))
        deletes = [f"/{tag}d1.md", f"/{tag}d2.md"]
        for send in (1, 2):
            filled = guard.fills(deletes, tag + "kd")
            sent = await fs.delete(paths=deletes, if_vids=filled, request_key=tag + "kd", authority=who)
            guard.leave(sent.rows, tag + "kd", filled) if send == 1 else None
            answers.setdefault("delete(paths)", []).append(kinds(sent))
        moves = [(f"/{tag}m1.md", f"/{tag}n1.md"), (f"/{tag}m2.md", f"/{tag}n2.md")]
        for send in (1, 2):
            filled = guard.fills([src for src, _ in moves], tag + "km")
            sent = await fs.move(moves=moves, if_vids=filled, request_key=tag + "km", authority=who)
            if send == 1:
                guard.leave(sent.rows, tag + "km", None, {src: (filled or {}).get(src) for src, _ in moves})
            answers.setdefault("move(moves)", []).append(kinds(sent))
        copies = [(f"/{tag}s1.md", f"/{tag}t1.md"), (f"/{tag}s2.md", f"/{tag}t2.md")]
        for send in (1, 2):
            filled = guard.fills([dest for _, dest in copies], tag + "kc")
            sent = await fs.copy(copies=copies, replace=True, if_dest_vids=filled, request_key=tag + "kc", authority=who)
            guard.leave(sent.rows, tag + "kc", filled) if send == 1 else None
            answers.setdefault("copy(copies, replace=True)", []).append(kinds(sent))
        order = "the request id compared first, whatever the stamp's vid" if id_first else "as step 4 read, a null stamp sent as written first"
        say(engine, f"each keyed batch sent twice, {order}: first send, second send", answers)


async def miniature(conninfo: str) -> None:
    sqlite = AsyncVirtualFileSystem()
    await five_verbs(sqlite, "dev on SQLite")
    await sqlite.close()
    with psycopg.connect(conninfo, autocommit=True) as admin:
        admin.execute("DROP SCHEMA IF EXISTS probe_part_5 CASCADE")
        admin.execute("CREATE SCHEMA probe_part_5")
        try:
            url = "postgresql+asyncpg://postgres@/vfs?host=/var/run/postgresql&port=15419"
            postgres = AsyncVirtualFileSystem(storage=PostgresStorage(url=url, schema="probe_part_5"))
            try:
                await five_verbs(postgres, "dev on Postgres")
            finally:
                await postgres.close()
        finally:
            admin.execute("DROP SCHEMA IF EXISTS probe_part_5 CASCADE")


if __name__ == "__main__":
    print("# Part 5: which stamp is current across turns, a stamp of a removed turn, and a keyed change sent twice\n")
    run_sqlite()
    run_postgres(sys.argv[1])
    asyncio.run(keyed())
    asyncio.run(trims())
    asyncio.run(miniature(sys.argv[1]))
