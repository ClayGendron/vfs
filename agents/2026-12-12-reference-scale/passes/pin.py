"""Reclaim proof on two connections. Run after recover.py on its private database."""

from __future__ import annotations

import json
import sys
from contextlib import closing

import psycopg
from leaf import Store


def pin(db):
    # One reserved key per live generation, derived from the immutable manifest.
    if db.pg:
        if not db.one("select pg_try_advisory_xact_lock_shared(424242)"):
            return False
        try:
            db.sql("lock table prev in access share mode nowait")
        except psycopg.errors.UndefinedTable:
            return False
    return True


def retire(db):
    db.sql("begin")
    if db.pg:
        if not db.one("select pg_try_advisory_xact_lock(424242)"):
            db.sql("rollback")
            return False
        db.sql("lock table prev in access exclusive mode nowait")
    db.sql("drop table prev")
    return True


def race(db, reader, scenario):
    db.sql("create table prev as select * from next_part where p=1")
    db.sql("update progress set live=0")
    reader.sql("begin isolation level repeatable read" if db.pg else "begin")
    assert reader.one("select live from progress") == 0
    if scenario == "pinned":
        assert pin(reader)
    db.sql("update progress set live=1")
    retired = retire(db)
    deferred = not retired
    assert deferred == (db.pg and scenario == "pinned")
    if retired and scenario == "gone":
        db.sql("commit")
    ok = scenario == "pinned" or pin(reader)
    if ok:
        assert reader.one("select count(*) from prev") > 0
    reader.sql("rollback")
    if deferred:
        assert retire(db)
    if scenario != "gone":
        db.sql("commit")
    if not ok:
        reader.sql("begin")
        assert reader.one("select live from progress") == 1
        assert reader.one("select count(*) from next_part where p=1") > 0
        reader.sql("commit")
    assert ok == (not db.pg or scenario == "pinned")
    return int(deferred), int(not ok)


def run(target):
    with closing(Store(target)) as db, closing(Store(target)) as reader:
        if db.pg:
            for connection in (db, reader):
                connection.sql("set lock_timeout='100ms'")
        for scenario in ("pinned", "dropping", "gone"):
            results = [race(db, reader, scenario) for _ in range(8)]
            print(
                json.dumps(
                    dict(
                        engine="pg" if db.pg else "sqlite",
                        scenario=scenario,
                        answered=len(results),
                        retire_deferred=sum(d for d, r in results),
                        retries=sum(r for d, r in results),
                    )
                )
            )


if __name__ == "__main__":
    run(sys.argv[1])
