"""Part 5's statements on ``vfs_session_stamps``, run on SQLite and on Postgres, printed as they ran.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_5_what_the_stamp_statements_do_on_each_engine.py "host=/var/run/postgresql port=15419 user=postgres dbname=vfs"

The one argument is a libpq connection string for a scratch Postgres. The
probe makes and drops a schema of its own there, ``probe_part_5``, and a
SQLite file in a temporary directory. It sends each statement as text,
through ``sqlite3`` and ``psycopg``, and not through the kernel store. It
is not a test: it asserts nothing and is in no gate.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

import psycopg

SQLITE_TABLE = """
CREATE TABLE vfs_session_stamps (
    session_key INTEGER NOT NULL,
    path VARCHAR(1024) NOT NULL,
    turn_number INTEGER NOT NULL,
    vid VARCHAR(20),
    PRIMARY KEY (session_key, path, turn_number)
) WITHOUT ROWID;
"""
SQLITE_TABLE_WITH_ROWID = SQLITE_TABLE.replace("vfs_session_stamps", "stamps_with_rowid").replace(" WITHOUT ROWID", "")

POSTGRES_TABLE = """
CREATE TABLE vfs_session_stamps (
    session_key BIGINT NOT NULL,
    path VARCHAR(1024) COLLATE "C" NOT NULL,
    turn_number BIGINT NOT NULL,
    vid VARCHAR(20),
    PRIMARY KEY (session_key, path, turn_number)
);
"""

# The statements, with {p} where a bind goes: "?" on SQLite and "%s" on Postgres.
UPSERT = (
    "INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid) VALUES {rows} "
    "ON CONFLICT (session_key, path, turn_number) DO UPDATE SET vid = excluded.vid"
)
CURRENT = (
    "SELECT s.path, s.vid FROM vfs_session_stamps s WHERE s.session_key = {p} AND s.path IN ({paths}) "
    "AND s.turn_number = (SELECT max(m.turn_number) FROM vfs_session_stamps m "
    "WHERE m.session_key = s.session_key AND m.path = s.path)"
)
FORGET_BENEATH = (
    "INSERT INTO vfs_session_stamps (session_key, path, turn_number, vid) "
    "SELECT s.session_key, s.path, {p}, NULL FROM vfs_session_stamps s "
    "WHERE s.session_key = {p} AND ({ranges}) AND s.vid IS NOT NULL "
    "AND s.turn_number = (SELECT max(m.turn_number) FROM vfs_session_stamps m "
    "WHERE m.session_key = s.session_key AND m.path = s.path) "
    "ON CONFLICT (session_key, path, turn_number) DO UPDATE SET vid = NULL"
)
ONE_RANGE = "(s.path >= {p} AND s.path < {p})"
REMOVE_CHUNK = (
    "DELETE FROM vfs_session_stamps WHERE (session_key, path, turn_number) IN "
    "(SELECT session_key, path, turn_number FROM vfs_session_stamps WHERE session_key = {p} LIMIT {p})"
)
MEASURE = "SELECT turn_number, count(*), sum({bytes}) FROM vfs_session_stamps WHERE session_key = {p} GROUP BY turn_number"
TRIM_TURNS = "DELETE FROM vfs_session_stamps WHERE session_key = {p} AND turn_number <= {p}"
TRIM_IN_ONE_TURN = (
    "DELETE FROM vfs_session_stamps WHERE (session_key, path, turn_number) IN "
    "(SELECT session_key, path, turn_number FROM vfs_session_stamps "
    "WHERE session_key = {p} AND turn_number = {p} ORDER BY path LIMIT {p})"
)
FROM_A_TURN = "DELETE FROM vfs_session_stamps WHERE session_key = {p} AND turn_number >= {p}"

# Paths around the directory /d, to show what a bytewise range of its subtree holds.
AROUND = ["/d", "/d/a.md", "/d/sub/b.md", "/d/é.md", "/d-other/c.md", "/d.md", "/d0", "/da/e.md", "/c/z.md"]


def say(engine: str, what: str, value: object) -> None:
    print(f"- **{engine}: {what}:** {value}")


def vid(number: int) -> str:
    return f"{number:020x}"


def path_of(number: int) -> str:
    """A path of 61 bytes; the source spec measured a mean of 57."""
    return f"/projects/acme/reports/2026/quarter-3/notes/f{number:07d}.markdown"


# ---------------------------------------------------------------------------
# SQLite
# ---------------------------------------------------------------------------


def run_sqlite() -> None:
    with tempfile.TemporaryDirectory() as directory:
        file = Path(directory) / "probe.db"
        db = sqlite3.connect(file)
        say("SQLite", "version", sqlite3.sqlite_version)
        db.executescript(SQLITE_TABLE)
        two = UPSERT.format(rows="(?, ?, ?, ?), (?, ?, ?, ?)")
        first = db.execute(two, (1, "/a.md", 0, vid(1), 1, "/b.md", 0, vid(2))).rowcount
        again = db.execute(two, (1, "/a.md", 0, vid(3), 1, "/c.md", 0, None)).rowcount
        say("SQLite", "an upsert of two new rows, then of one of them again with a new row whose vid is null, writes", f"{first} and {again} rows")
        say("SQLite", "the rows after", db.execute("SELECT path, turn_number, vid FROM vfs_session_stamps ORDER BY path").fetchall())
        current = CURRENT.format(p="?", paths="?, ?, ?, ?")
        say("SQLite", "the current stamps of four paths, one never stamped", sorted(db.execute(current, (1, "/a.md", "/b.md", "/c.md", "/zz.md")).fetchall()))
        plan = lambda sql, args: "; ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql, args))  # noqa: E731
        say("SQLite", "the plan of the lookup", plan(current, (1, "/a.md", "/b.md", "/c.md", "/zz.md")))

        # A path shown in turn 0 and again in turn 2: the row of the highest turn is current.
        db.execute(UPSERT.format(rows="(?, ?, ?, ?)"), (1, "/a.md", 2, vid(9)))
        say("SQLite", "/a.md after a row of turn 2 is written beside its row of turn 0", db.execute(CURRENT.format(p="?", paths="?"), (1, "/a.md")).fetchall())

        # The subtree of /d as a bytewise range, and the statement that forgets what is beneath it.
        db.executemany("INSERT INTO vfs_session_stamps VALUES (2, ?, 0, ?)", [(p, vid(i)) for i, p in enumerate(AROUND)])
        db.execute("INSERT INTO vfs_session_stamps VALUES (2, '/d/a.md', 1, ?)", (vid(50),))
        db.execute("INSERT INTO vfs_session_stamps VALUES (2, '/d/sub/b.md', 1, NULL)")
        forget = FORGET_BENEATH.format(p="?", ranges=ONE_RANGE.format(p="?"))
        say("SQLite", "the plan of the statement that forgets what is beneath a directory", plan(forget, (3, 2, "/d/", "/d0")))
        wrote = db.execute(forget, (3, 2, "/d/", "/d0")).rowcount
        say("SQLite", "forgetting beneath /d at turn 3 writes", f"{wrote} rows")
        rows = db.execute("SELECT path, turn_number, vid IS NULL FROM vfs_session_stamps WHERE session_key = 2 AND turn_number = 3 ORDER BY path").fetchall()
        say("SQLite", "the rows it wrote, each with a null vid", [row[0] for row in rows if row[2]])
        kept = db.execute("SELECT count(*) FROM vfs_session_stamps WHERE session_key = 2 AND turn_number < 3").fetchone()[0]
        say("SQLite", "rows of earlier turns left as they were", kept)
        same = db.execute(FORGET_BENEATH.format(p="?", ranges=ONE_RANGE.format(p="?")), (3, 2, "/d/", "/d0")).rowcount
        say("SQLite", "the same statement sent again writes", f"{same} rows")
        ranges = " OR ".join(ONE_RANGE.format(p="?") for _ in range(200))
        binds = [0, 2] + [bound for number in range(200) for bound in (f"/x{number}/", f"/x{number}0")]
        say("SQLite", "the statement with 200 ranges runs and writes", f"{db.execute(FORGET_BENEATH.format(p='?', ranges=ranges), binds).rowcount} rows")
        try:
            many = " OR ".join(ONE_RANGE.format(p="?") for _ in range(1_200))
            binds = [0, 2] + [bound for number in range(1_200) for bound in (f"/x{number}/", f"/x{number}0")]
            db.execute(FORGET_BENEATH.format(p="?", ranges=many), binds)
            say("SQLite", "the statement with 1,200 ranges", "ran")
        except sqlite3.Error as refused:
            say("SQLite", "the statement with 1,200 ranges", f"refused: {refused}")

        # Same-turn conflict: a path whose current row is of the turn the forgetting writes.
        db.execute("INSERT INTO vfs_session_stamps VALUES (3, '/e/f.md', 0, ?)", (vid(70),))
        hit = db.execute(forget, (0, 3, "/e/", "/e0")).rowcount
        say("SQLite", "forgetting at the turn the row is of updates it in place", f"{hit} row, now {db.execute('SELECT path, turn_number, vid FROM vfs_session_stamps WHERE session_key = 3').fetchall()}")

        # A session of 12,000 rows, removed a chunk of 5,000 at a time.
        db.executemany("INSERT INTO vfs_session_stamps VALUES (7, ?, ?, ?)", [(path_of(i), i % 3, vid(i)) for i in range(12_000)])
        db.commit()
        measure = MEASURE.format(p="?", bytes="length(CAST(path AS BLOB)) + 256")
        say("SQLite", "the measure of that session, by turn: rows and bytes charged", db.execute(measure, (7,)).fetchall())
        say("SQLite", "the plan of the measure", plan(measure, (7,)))
        say("SQLite", "length of a path of two-byte characters, as characters and as bytes", db.execute("SELECT length('/d/éé.md'), length(CAST('/d/éé.md' AS BLOB))").fetchone())
        say("SQLite", "the plan of the trim inside one turn, in path order", plan(TRIM_IN_ONE_TURN.format(p="?"), (7, 2, 5000)))
        say("SQLite", "the plan of the removal of whole turns", plan(TRIM_TURNS.format(p="?"), (7, 0)))
        say("SQLite", "the plan of a removal from a turn on", plan(FROM_A_TURN.format(p="?"), (7, 2)))
        remove = REMOVE_CHUNK.format(p="?")
        say("SQLite", "the plan of a chunk of the reclaim", plan(remove, (7, 5000)))
        counts = []
        while True:
            counts.append(db.execute(remove, (7, 5000)).rowcount)
            if not counts[-1]:
                break
        say("SQLite", "12,000 rows of one session removed 5,000 at a time", counts)
        say("SQLite", "rows of the other sessions left", db.execute("SELECT count(*) FROM vfs_session_stamps").fetchone()[0])
        db.commit()
        db.close()

        # Bytes a row, with and without a rowid, at 100,000 rows of a 61-byte path.
        for table, script in (("vfs_session_stamps", SQLITE_TABLE), ("stamps_with_rowid", SQLITE_TABLE_WITH_ROWID)):
            sized = Path(directory) / f"{table}.db"
            fresh = sqlite3.connect(sized)
            fresh.executescript(script)
            fresh.executemany(f"INSERT INTO {table} VALUES (?, ?, 0, ?)", [(1 + i // 50, path_of(i), vid(i)) for i in range(100_000)])
            fresh.commit()
            fresh.execute("VACUUM")
            pages, size = fresh.execute("PRAGMA page_count").fetchone()[0], fresh.execute("PRAGMA page_size").fetchone()[0]
            say("SQLite", f"bytes a row of {table} at 100,000 rows of a {len(path_of(0))}-byte path", round(pages * size / 100_000))
            fresh.close()


# ---------------------------------------------------------------------------
# Postgres
# ---------------------------------------------------------------------------


def run_postgres(conninfo: str) -> None:
    with psycopg.connect(conninfo, autocommit=True) as admin:
        say("Postgres", "server", admin.execute("SHOW server_version").fetchone()[0])
        admin.execute("DROP SCHEMA IF EXISTS probe_part_5 CASCADE")
        admin.execute("CREATE SCHEMA probe_part_5")
        options = "-c search_path=probe_part_5 -c lock_timeout=500"
        try:
            with psycopg.connect(conninfo, options=options) as one, psycopg.connect(conninfo, options=options) as two:
                postgres_statements(one, two)
        finally:
            admin.execute("DROP SCHEMA IF EXISTS probe_part_5 CASCADE")


def postgres_statements(one: psycopg.Connection, two: psycopg.Connection) -> None:
    one.execute(POSTGRES_TABLE)
    one.commit()
    pair = UPSERT.format(rows="(%s, %s, %s, %s), (%s, %s, %s, %s)")
    first = one.execute(pair, (1, "/a.md", 0, vid(1), 1, "/b.md", 0, vid(2))).rowcount
    again = one.execute(pair, (1, "/a.md", 0, vid(3), 1, "/c.md", 0, None)).rowcount
    say("Postgres", "an upsert of two new rows, then of one of them again with a new row whose vid is null, writes", f"{first} and {again} rows")
    try:
        one.execute(pair, (1, "/a.md", 0, vid(4), 1, "/a.md", 0, vid(5)))
        say("Postgres", "one statement that names one key twice", "ran")
    except psycopg.Error as refused:
        say("Postgres", "one statement that names one key twice", f"refused: {type(refused).__name__}")
    one.rollback()
    one.execute(pair, (1, "/a.md", 0, vid(3), 1, "/c.md", 0, None))
    one.execute(UPSERT.format(rows="(%s, %s, %s, %s)"), (1, "/b.md", 0, vid(2)))
    one.commit()
    current = CURRENT.format(p="%s", paths="%s, %s, %s, %s")
    say("Postgres", "the current stamps of four paths, one never stamped", sorted(one.execute(current, (1, "/a.md", "/b.md", "/c.md", "/zz.md")).fetchall(), key=str))
    one.execute(UPSERT.format(rows="(%s, %s, %s, %s)"), (1, "/a.md", 2, vid(9)))
    say("Postgres", "/a.md after a row of turn 2 is written beside its row of turn 0", one.execute(CURRENT.format(p="%s", paths="%s"), (1, "/a.md")).fetchall())
    one.commit()

    # Two writers of one stamp row, and a reader beside them.
    single = UPSERT.format(rows="(%s, %s, %s, %s)")
    one.execute(single, (1, "/a.md", 2, vid(11)))
    try:
        two.execute(single, (1, "/a.md", 2, vid(12)))
        waited = "did not wait"
    except psycopg.errors.LockNotAvailable:
        waited = "waited"
    two.rollback()
    say("Postgres", "a second upsert of one stamp row while the first is not committed", waited)
    read = two.execute(CURRENT.format(p="%s", paths="%s"), (1, "/a.md")).fetchall()
    say("Postgres", "a plain read of that stamp meanwhile", f"did not wait, and read {read}")
    two.execute(single, (1, "/zz.md", 0, vid(13)))
    say("Postgres", "an upsert of another path of the same session meanwhile", "did not wait")
    two.rollback()
    one.commit()
    two.execute(single, (1, "/a.md", 2, vid(12)))
    two.commit()
    say("Postgres", "after the first commits, the second lands, and the stamp is the one that committed last", one.execute(CURRENT.format(p="%s", paths="%s"), (1, "/a.md")).fetchall())
    one.commit()

    # The subtree of /d as a bytewise range, and the statement that forgets what is beneath it.
    with one.cursor() as cursor:
        cursor.executemany("INSERT INTO vfs_session_stamps VALUES (2, %s, 0, %s)", [(p, vid(i)) for i, p in enumerate(AROUND)])
    one.execute("INSERT INTO vfs_session_stamps VALUES (2, '/d/a.md', 1, %s)", (vid(50),))
    one.execute("INSERT INTO vfs_session_stamps VALUES (2, '/d/sub/b.md', 1, NULL)")
    forget = FORGET_BENEATH.format(p="%s", ranges=ONE_RANGE.format(p="%s"))
    wrote = one.execute(forget, (3, 2, "/d/", "/d0")).rowcount
    say("Postgres", "forgetting beneath /d at turn 3 writes", f"{wrote} rows")
    rows = one.execute("SELECT path FROM vfs_session_stamps WHERE session_key = 2 AND turn_number = 3 AND vid IS NULL ORDER BY path").fetchall()
    say("Postgres", "the rows it wrote, each with a null vid", [row[0] for row in rows])
    say("Postgres", "rows of earlier turns left as they were", one.execute("SELECT count(*) FROM vfs_session_stamps WHERE session_key = 2 AND turn_number < 3").fetchone()[0])
    say("Postgres", "the same statement sent again writes", f"{one.execute(forget, (3, 2, '/d/', '/d0')).rowcount} rows")
    ranges = " OR ".join(ONE_RANGE.format(p="%s") for _ in range(200))
    binds = [0, 2] + [bound for number in range(200) for bound in (f"/x{number}/", f"/x{number}0")]
    say("Postgres", "the statement with 200 ranges runs and writes", f"{one.execute(FORGET_BENEATH.format(p='%s', ranges=ranges), binds).rowcount} rows")
    one.execute("INSERT INTO vfs_session_stamps VALUES (3, '/e/f.md', 0, %s)", (vid(70),))
    hit = one.execute(forget, (0, 3, "/e/", "/e0")).rowcount
    say("Postgres", "forgetting at the turn the row is of updates it in place", f"{hit} row, now {one.execute('SELECT path, turn_number, vid FROM vfs_session_stamps WHERE session_key = 3').fetchall()}")
    one.commit()

    # Plans at size: 4,000 sessions of 100 rows, and one session of 60,000 rows in three turns.
    one.execute(
        "INSERT INTO vfs_session_stamps SELECT 1000 + s, '/projects/acme/reports/2026/quarter-3/notes/f' || lpad(n::text, 7, '0') || '.markdown', 0, "
        "lpad(to_hex(n), 20, '0') FROM generate_series(1, 4000) s, generate_series(1, 100) n"
    )
    one.execute(
        "INSERT INTO vfs_session_stamps SELECT 7, '/projects/acme/reports/2026/quarter-3/notes/f' || lpad(n::text, 7, '0') || '.markdown', n % 3, "
        "lpad(to_hex(n), 20, '0') FROM generate_series(1, 60000) n"
    )
    one.commit()
    one.autocommit = True
    one.execute("VACUUM ANALYZE vfs_session_stamps")
    one.autocommit = False
    total = one.execute("SELECT count(*) FROM vfs_session_stamps").fetchone()[0]
    size = one.execute("SELECT pg_total_relation_size('vfs_session_stamps'), pg_relation_size('vfs_session_stamps')").fetchone()
    say("Postgres", "rows, and bytes a row of the table with its key's index, and of the table alone", f"{total}, {round(size[0] / total)} and {round(size[1] / total)}")

    def plan(sql: str, args: tuple[object, ...] | list[object]) -> str:
        lines = [row[0].strip() for row in one.execute("EXPLAIN " + sql, args)]
        return "; ".join(line.split("  (cost")[0] for line in lines if "Scan" in line or line.startswith(("->", "Delete", "Insert", "Update", "Limit", "Sort", "HashAggregate", "GroupAggregate", "Nested", "Hash")))

    thousand = [path_of(n) for n in range(1, 1001)]
    lookup = CURRENT.format(p="%s", paths=", ".join(["%s"] * 1000))
    say("Postgres", "the plan of the lookup of 1,000 paths of one session", plan(lookup, [1042, *thousand]))
    found = one.execute(lookup, [1042, *thousand]).fetchall()
    say("Postgres", "rows the lookup of 1,000 paths returns for a session that holds 100 of them", len(found))
    ten = [path_of(n) for n in range(1, 10_001)]
    lookup_ten = CURRENT.format(p="%s", paths=", ".join(["%s"] * 10_000))
    say("Postgres", "the lookup of 10,000 paths of the session of 60,000 rows returns, in one statement", f"{len(one.execute(lookup_ten, [7, *ten]).fetchall())} rows")
    say("Postgres", "the plan of that lookup", plan(lookup_ten, [7, *ten]))
    say("Postgres", "the plan of the statement that forgets what is beneath a directory", plan(forget, (3, 7, "/projects/acme/", "/projects/acme0")))
    measure = MEASURE.format(p="%s", bytes="octet_length(path) + 256")
    say("Postgres", "the measure of the session of 60,000 rows, by turn: rows and bytes charged", one.execute(measure, (7,)).fetchall())
    say("Postgres", "the plan of the measure", plan(measure, (7,)))
    say("Postgres", "length of a path of two-byte characters, as characters and as bytes", one.execute("SELECT length('/d/éé.md'), octet_length('/d/éé.md')").fetchone())
    say("Postgres", "the plan of the trim inside one turn, in path order", plan(TRIM_IN_ONE_TURN.format(p="%s"), (7, 2, 5000)))
    say("Postgres", "the plan of the removal of whole turns", plan(TRIM_TURNS.format(p="%s"), (7, 0)))
    say("Postgres", "the plan of a removal from a turn on", plan(FROM_A_TURN.format(p="%s"), (7, 2)))
    remove = REMOVE_CHUNK.format(p="%s")
    say("Postgres", "the plan of a chunk of the reclaim", plan(remove, (7, 5000)))
    counts = []
    while True:
        counts.append(one.execute(remove, (7, 25_000)).rowcount)
        if not counts[-1]:
            break
    say("Postgres", "60,000 rows of one session removed 25,000 at a time", counts)
    say("Postgres", "rows of the other sessions left", one.execute("SELECT count(*) FROM vfs_session_stamps").fetchone()[0])
    one.commit()

    # A chunk of the reclaim and an upsert into the same session at once.
    one.execute(single, (1042, path_of(1), 0, vid(99)))
    try:
        two.execute(remove, (1042, 5000))
        waited = "did not wait"
    except psycopg.errors.LockNotAvailable:
        waited = "waited"
    two.rollback()
    one.rollback()
    say("Postgres", "a chunk of the reclaim of a session while an upsert of one of its rows is not committed", waited)


if __name__ == "__main__":
    print("# Part 5: what the statements on `vfs_session_stamps` do on each engine\n")
    run_sqlite()
    run_postgres(sys.argv[1])
