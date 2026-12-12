"""Kill a staged writer, deny a stale lease and challenge reclaim from old and fresh snapshots."""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import psycopg
from leaf import WIDTH, Fold, Store, build, cold, daily

PAGES = 6


def run(target, exe):
    with closing(Store(target)) as db:
        cold(db, PAGES * WIDTH)
        # Another process dies with the third leaf inserted but its cursor uncommitted.
        command = [
            sys.executable,
            str(Path(__file__).with_name("leaf.py")),
            target,
            "fold",
            str(PAGES * WIDTH),
            "--crash",
            "3",
            "--exe",
            exe,
        ]
        child = subprocess.run(command, timeout=90, check=False)
        assert child.returncode == 42
        assert db.one("select done from progress") == 2
        assert db.one("select max(p) from next_part") == 2
        assert not db.one("select live from progress")
        assert db.checkpoint(3, "next", {b"bad": b"bad"}, fence=0) == 0
        assert db.one("select max(p) from next_part") == 2
        with closing(Fold(exe)) as kernel:
            daily(db, kernel, PAGES * WIDTH, None)
        for p in range(1, PAGES + 1):
            truth = [
                (i, 0 if i % 100 == 0 else 2 if i % 10 == 0 else 1) for i in range((p - 1) * WIDTH + 1, p * WIDTH + 1)
            ]
            assert db.get("next", p) == build(truth)[0]
        assert db.one("select live from progress") == 1
        print(
            json.dumps(
                dict(
                    engine="pg" if db.pg else "sqlite",
                    dead=child.returncode,
                    kept=2,
                    replayed=1,
                    checked=PAGES,
                    stale_published=0,
                )
            ),
            flush=True,
        )
        with closing(Store(target)) as reader, closing(Store(target)) as writer:
            if db.pg:
                for connection in (db, reader, writer):
                    connection.sql("set lock_timeout='100ms'")
            challenge(db, reader, writer)
            reclaim(db, reader, writer)


def while_held(reader, writer):
    assert reader.one("select count(*) from next_part where p=1") > 0
    try:
        writer.sql("update source set ver=ver+1 where i=1")
    except sqlite3.OperationalError as exc:
        assert exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
        return 1
    return 0


def challenge(db, reader, writer):
    blocked = {}
    for name, stmt in (
        ("staging", "insert into base_part values(0,'x','x')"),
        ("publish", "update progress set live=2"),
        ("stamping", "update source set changed=0 where i=1"),
    ):
        db.sql("begin")
        db.sql(stmt)
        try:
            blocked[name] = while_held(reader, writer)
        except psycopg.errors.LockNotAvailable:
            # The same row is the positive control on Postgres.
            assert name == "stamping"
            blocked[name] = 1
        db.sql("rollback")
    assert list(blocked.values()) == ([0, 0, 1] if db.pg else [1, 1, 1])
    print(json.dumps({"reads_completed": 3, "writes_blocked": blocked}), flush=True)


def size(db):
    if db.pg:
        return db.one("select pg_database_size(current_database())")
    return db.one("pragma page_count") * db.one("pragma page_size")


def reclaim(db, reader, writer):
    # An epoch reader that already resolved its name but has not fetched a single posting.
    db.sql("update progress set live=0")
    reader.sql("begin isolation level repeatable read" if db.pg else "begin")
    assert reader.one("select live from progress") == 0
    db.sql("update progress set live=1")
    db.sql("drop table base_part")
    try:
        reader.one("select count(*) from base_part")
        bad_name = False
    except psycopg.errors.UndefinedTable:
        bad_name = True
    reader.sql("rollback")
    assert bad_name == db.pg
    results = []
    before = size(db)
    for _ in range(6):
        db.sql("create table retired as select * from next_part")
        db.sql("create index by_key on retired(k,p)")
        reader.sql("begin")
        count = reader.one("select count(*) from retired")
        deferred = 0
        if db.pg:
            db.sql("begin")
            try:
                db.sql("lock table retired in access exclusive mode nowait")
            except psycopg.errors.LockNotAvailable:
                deferred = 1
            db.sql("rollback")
            assert deferred
        reader.sql("commit")
        db.sql("begin")
        t = time.monotonic()
        if db.pg:
            db.sql("lock table retired in access exclusive mode nowait")
        db.sql("drop table retired")
        elapsed = round((time.monotonic() - t) * 1000, 3)
        blocked = while_held(reader, writer)
        assert blocked == int(not db.pg)
        db.sql("commit")
        if not db.pg:
            db.sql("pragma wal_checkpoint(truncate)").fetchall()
        results.append(
            dict(retired=count, ddl_ms=elapsed, deferred=deferred, fresh_read=1, write_blocked=blocked, size=size(db))
        )
    print(
        json.dumps(
            dict(engine="pg" if db.pg else "sqlite", missing_after_pointer=bad_name, start_bytes=before, cycles=results)
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--exe", default="../fold")
    args = parser.parse_args()
    run(args.target, args.exe)
