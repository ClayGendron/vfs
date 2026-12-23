"""The recommended protocol in SQL, run by concurrent threads on a real engine, every reader checking the invariant.

    uv run python <this directory>/stress.py postgres 4000
    uv run python <this directory>/stress.py sqlite 4000
    uv run python <this directory>/stress.py postgres 4000 1 unguarded     # the mutant, which must be caught

The numbers are how many calls run in all and how many seeds. A reader opens one snapshot, reads the registry, the segments, the other
two sides, and then the entries themselves, and compares. Writers run at READ COMMITTED on Postgres and under
BEGIN IMMEDIATE on SQLite. Prototype tables, one document an entry; no vfs code is imported.
"""

from __future__ import annotations

import itertools
import random
import sqlite3
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import psycopg

FILES = 24
URL = "postgresql://vfs:vfs@localhost:15419/spike_05"
SCHEMA = """
CREATE TABLE e (id INTEGER PRIMARY KEY, version INTEGER NOT NULL, body TEXT NOT NULL, deleted INTEGER NOT NULL,
                indexed_epoch INTEGER, index_stamp BIGINT NOT NULL);
CREATE INDEX ix_e_home ON e (indexed_epoch);
CREATE TABLE fresh (entry INTEGER, stamp BIGINT, body TEXT, PRIMARY KEY (entry, stamp));
CREATE TABLE docs (epoch INTEGER, entry INTEGER, body TEXT, PRIMARY KEY (epoch, entry));
CREATE TABLE registry (epoch INTEGER PRIMARY KEY, state TEXT NOT NULL, is_base INTEGER NOT NULL, owner TEXT NOT NULL);
CREATE TABLE lease (which TEXT PRIMARY KEY, holder TEXT);
"""


class Retry(Exception):
    """A guard missed or a lease was taken: the transaction is rolled back."""


class Postgres:
    name, lock, skip = "postgres", " FOR UPDATE", " FOR UPDATE SKIP LOCKED"

    def connect(self):
        return psycopg.connect(URL)

    def begin(self, c, write: bool) -> None:
        c.isolation_level = psycopg.IsolationLevel.READ_COMMITTED if write else psycopg.IsolationLevel.REPEATABLE_READ

    def run(self, c, sql, args=()):
        return c.execute(sql.replace("?", "%s"), args)

    def setup(self, c) -> None:
        c.execute("DROP TABLE IF EXISTS e, fresh, docs, registry, lease")
        c.execute("DROP SEQUENCE IF EXISTS epochs")
        c.execute("CREATE SEQUENCE epochs START 2")
        c.execute(SCHEMA)

    def epoch(self, c) -> int:
        return c.execute("SELECT nextval('epochs')").fetchone()[0]

    retryable = (psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected)


class Sqlite:
    name, lock, skip = "sqlite", "", ""

    def __init__(self):
        self.path = Path(tempfile.mkdtemp()) / "stress.db"

    def connect(self):
        c = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        for pragma in ("busy_timeout = 5000", "synchronous = FULL", "journal_mode = WAL"):
            c.execute(f"PRAGMA {pragma}")
        return c

    def begin(self, c, write: bool) -> None:
        c.execute("BEGIN IMMEDIATE" if write else "BEGIN")

    def run(self, c, sql, args=()):
        return c.execute(sql, args)

    def setup(self, c) -> None:
        c.executescript(SCHEMA + "CREATE TABLE epochs (n INTEGER PRIMARY KEY AUTOINCREMENT); INSERT INTO epochs VALUES (1);")
        c.execute("BEGIN")

    def epoch(self, c) -> int:  # inside the caller's own writer transaction
        return c.execute("INSERT INTO epochs DEFAULT VALUES RETURNING n").fetchone()[0]

    retryable = (sqlite3.OperationalError,)


class Run:
    def __init__(self, engine, calls: int, seed: int, unguarded: bool = False):
        self.unguarded = unguarded  # the mutant: a flip lands whatever the entry holds now
        self.engine, self.calls = engine, itertools.count()
        self.total, self.seed = calls, seed
        self.count, self.bad, self.stamps = Counter(), [], itertools.count(10)

    def tx(self, c, write, body):
        """*body* in one transaction, run again on a missed guard or a retryable refusal."""
        for _ in range(50):
            self.engine.begin(c, write)
            try:
                out = body(lambda sql, *args: self.engine.run(c, sql, args))
                c.commit()
                return out
            except Retry:
                c.rollback()
                self.count["guard redrives"] += 1
            except self.engine.retryable as exc:
                c.rollback()
                self.count[f"engine retries: {type(exc).__name__}"] += 1
        self.count["gave up"] += 1
        return None

    # the calls

    def write(self, c, rng):
        e, body, stamp = rng.randrange(FILES), f"w{rng.random()}", next(self.stamps)
        big, text_only = rng.random() < 0.1, rng.random() < 0.1

        def body_of(q):
            version = q("SELECT version FROM e WHERE id = ?", e).fetchone()[0]
            guard = "id = ? AND version = ? AND deleted = 0"
            sets = "version = version + ?, body = ?, indexed_epoch = ?, index_stamp = ?"
            args = (0 if text_only else 1, body, None if big else 0, stamp, e, version)
            if q(f"UPDATE e SET {sets} WHERE {guard}", *args).rowcount != 1:
                return
            q("DELETE FROM fresh WHERE entry = ?", e)
            if not big:
                q("INSERT INTO fresh VALUES (?, ?, ?)", e, stamp, body)

        self.tx(c, True, body_of)

    def batch(self, c, rng):
        picked, stamp = sorted(rng.sample(range(FILES), 8)), next(self.stamps)

        def body_of(q):
            n = self.engine.epoch(c)
            for e in picked:
                version = q("SELECT version FROM e WHERE id = ?", e).fetchone()[0]
                sets = "version = version + 1, body = ?, indexed_epoch = ?, index_stamp = ?"
                guard = "id = ? AND version = ? AND deleted = 0"
                if q(f"UPDATE e SET {sets} WHERE {guard}", f"b{n}-{e}", n, stamp, e, version).rowcount != 1:
                    continue
                q("DELETE FROM fresh WHERE entry = ?", e)
                q("INSERT INTO docs VALUES (?, ?, ?)", n, e, f"b{n}-{e}")
            q("INSERT INTO registry VALUES (?, 'sealed', 0, 'batch')", n)

        self.tx(c, True, body_of)

    def delete(self, c, rng):
        e = rng.randrange(FILES)
        self.tx(c, True, lambda q: q("UPDATE e SET deleted = 1, indexed_epoch = NULL WHERE id = ? AND deleted = 0", e))

    def restore(self, c, rng):
        self.tx(c, True, lambda q: q("UPDATE e SET deleted = 0 WHERE id = ? AND deleted = 1", rng.randrange(FILES)))

    def claim(self, c, which, token, steal) -> bool:
        def body_of(q):
            free = "" if steal else " AND holder IS NULL"
            if q(f"UPDATE lease SET holder = ? WHERE which = ?{free}", token, which).rowcount != 1:
                return False
            return True

        if not self.tx(c, True, body_of):
            return False
        # A commit of its own: every fenced transaction locks the lease's row last.
        self.tx(c, True, lambda q: (
            q("UPDATE registry SET state = 'sealed' WHERE state = 'open' AND owner = ?", which),
            self.fence(q, which, token)))  # fmt: skip
        return True

    def fence(self, q, which, token):
        if q("UPDATE lease SET holder = holder WHERE which = ? AND holder = ?", which, token).rowcount != 1:
            raise LookupError(f"{which} lease taken")

    def refresh(self, c, rng):
        token = f"r{next(self.stamps)}"
        if not self.claim(c, "refresh", token, rng.random() < 0.1):
            self.count["lease held"] += 1
            return
        todo = [x for (x,) in self.tx(c, False, lambda q: q(
            "SELECT id FROM e WHERE indexed_epoch IS NULL AND deleted = 0").fetchall())]  # fmt: skip
        for e in todo:
            stamp = next(self.stamps)

            def derive(q, e=e, stamp=stamp):
                row = q(f"SELECT body FROM e WHERE id = ? AND indexed_epoch IS NULL AND deleted = 0{self.engine.lock}", e)
                if (row := row.fetchone()) is None:
                    return
                q("UPDATE e SET indexed_epoch = 0, index_stamp = ? WHERE id = ?", stamp, e)
                q("INSERT INTO fresh VALUES (?, ?, ?)", e, stamp, row[0])
                self.fence(q, "refresh", token)

            self.tx(c, True, derive)
        own = "f.entry = e.id AND e.indexed_epoch = 0 AND e.index_stamp = f.stamp AND e.deleted = 0"
        picks = self.tx(c, False, lambda q: q(f"SELECT f.entry, f.stamp, f.body FROM fresh f JOIN e ON {own}").fetchall())

        def build(q):
            n = self.engine.epoch(c)
            for e, _, body in picks:
                q("INSERT INTO docs VALUES (?, ?, ?)", n, e, body)
            q("INSERT INTO registry VALUES (?, 'open', 0, 'refresh')", n)
            return n

        n = self.tx(c, True, build) if picks else None
        time.sleep(rng.random() * 0.004)  # widens the window between the build and the flips
        for low in range(0, len(picks), 5):

            def flip(q, slice_=picks[low : low + 5]):
                landed = 0
                for e, stamp, _ in slice_:
                    held = f"SELECT id FROM e WHERE id = ? AND (index_stamp = ? AND indexed_epoch = 0 OR ?){self.engine.skip}"
                    landed += q(f"UPDATE e SET indexed_epoch = ? WHERE id IN ({held})", n, e, stamp, self.unguarded).rowcount
                self.fence(q, "refresh", token)
                return landed

            landed = self.tx(c, True, flip) or 0
            self.count["flips"] += landed
            self.count["flips missed"] += len(picks[low : low + 5]) - landed
        if picks:
            self.tx(c, True, lambda q: (q("UPDATE registry SET state = 'sealed' WHERE epoch = ?", n),
                                        self.fence(q, "refresh", token)))  # fmt: skip
        dead = self.tx(c, False, lambda q: q(
            f"SELECT f.entry, f.stamp FROM fresh f WHERE NOT EXISTS (SELECT 1 FROM e WHERE {own})").fetchall())  # fmt: skip
        for e, stamp in dead:
            self.tx(c, True, lambda q, e=e, stamp=stamp: q("DELETE FROM fresh WHERE entry = ? AND stamp = ?", e, stamp))
        self.count["swept"] += len(dead)
        self.release(c, "refresh", token)

    def release(self, c, which, token):
        self.tx(c, True, lambda q: q("UPDATE lease SET holder = NULL WHERE which = ? AND holder = ?", which, token))

    def rebuild(self, c, rng):
        token = f"b{next(self.stamps)}"
        if not self.claim(c, "rebuild", token, rng.random() < 0.1):
            self.count["lease held"] += 1
            return
        folds = [x for (x,) in self.tx(c, False, lambda q: q(
            "SELECT epoch FROM registry WHERE state = 'sealed'").fetchall())]  # fmt: skip
        docs = []
        for low in range(0, FILES, 6):  # each slice on a snapshot of its own
            docs += self.tx(c, False, lambda q, low=low: self.held(q, folds, low, low + 6))

        def publish(q):
            n = self.engine.epoch(c)
            for e, body in docs:
                q("INSERT INTO docs VALUES (?, ?, ?)", n, e, body)
            for x in folds:
                if q("UPDATE registry SET state = 'folded', is_base = 0 WHERE epoch = ? AND state = 'sealed'", x).rowcount != 1:
                    raise LookupError("a folded segment is gone")
            q("INSERT INTO registry VALUES (?, 'sealed', 1, 'rebuild')", n)
            self.fence(q, "rebuild", token)

        self.tx(c, True, publish)
        self.tx(c, True, lambda q: (
            q("DELETE FROM docs WHERE epoch IN (SELECT epoch FROM registry WHERE state = 'folded')"),
            q("DELETE FROM registry WHERE state = 'folded'")))  # fmt: skip
        self.release(c, "rebuild", token)

    @staticmethod
    def held(q, epochs, low=0, high=FILES):
        """The documents of *epochs* that are their entry's own: the segment is the one its home resolves to."""
        rows = q("SELECT epoch, is_base FROM registry WHERE state <> 'folded'").fetchall()
        live, base = {n for n, _ in rows}, next(n for n, is_base in rows if is_base)
        found = q("SELECT d.epoch, d.entry, d.body, e.indexed_epoch FROM docs d JOIN e ON e.id = d.entry "
                  "WHERE e.deleted = 0 AND e.indexed_epoch > 0 AND e.id >= ? AND e.id < ?", low, high).fetchall()  # fmt: skip
        return [(e, body) for n, e, body, home in found if n in epochs and n == (home if home in live else base)]

    def read(self, c, rng):
        def body_of(q):
            live = {n for (n,) in q("SELECT epoch FROM registry WHERE state <> 'folded'").fetchall()}
            hits = self.held(q, live)
            hits += q("SELECT f.entry, f.body FROM fresh f JOIN e ON e.id = f.entry AND e.index_stamp = f.stamp "
                      "WHERE e.indexed_epoch = 0 AND e.deleted = 0 "
                      "UNION ALL SELECT id, body FROM e WHERE indexed_epoch IS NULL AND deleted = 0").fetchall()  # fmt: skip
            return sorted(map(tuple, hits)), sorted(map(tuple, q("SELECT id, body FROM e WHERE deleted = 0").fetchall()))

        hits, want = self.tx(c, False, body_of)
        if hits != want:
            self.bad.append((sorted(set(want) - set(hits)), sorted(set(hits) - set(want)), len(hits), len(want)))

    # the run

    def worker(self, k: int) -> None:
        rng, c = random.Random(self.seed * 1000 + k), self.engine.connect()
        kinds = ("write", "batch", "delete", "restore", "refresh", "rebuild", "read")
        while next(self.calls) < self.total and not self.bad:
            kind = rng.choices(kinds, (30, 5, 4, 6, 8, 5, 30))[0]
            try:
                getattr(self, kind)(c, rng)
                self.count[kind] += 1
            except LookupError as exc:
                c.rollback()
                self.count[f"stopped: {exc}"[:32]] += 1
        c.close()

    def go(self) -> None:
        c = self.engine.connect()
        self.engine.setup(c)
        for e in range(FILES):
            self.engine.run(c, "INSERT INTO e VALUES (?, 1, ?, 0, 1, 1)", (e, f"a{e}"))
            self.engine.run(c, "INSERT INTO docs VALUES (1, ?, ?)", (e, f"a{e}"))
        self.engine.run(c, "INSERT INTO registry VALUES (1, 'sealed', 1, 'rebuild')")
        self.engine.run(c, "INSERT INTO lease VALUES ('refresh', NULL), ('rebuild', NULL)")
        c.commit()
        threads = [threading.Thread(target=self.worker, args=(k,)) for k in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.read(c, None)
        rng = random.Random(0)
        for which in ("refresh", "rebuild"):
            self.release_any(c, which)
        self.refresh(c, rng)
        self.rebuild(c, rng)
        left = [self.engine.run(c, f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("fresh", "registry")]
        c.rollback()
        c.close()
        print(self.engine.name, "seed", self.seed, "VIOLATED" if self.bad else "holds", self.bad[:2])
        print("  ", dict(self.count.most_common()))
        print("   after a quiet refresh and rebuild: fresh rows, segments =", left)

    def release_any(self, c, which):
        self.tx(c, True, lambda q: q("UPDATE lease SET holder = NULL WHERE which = ?", which))


if __name__ == "__main__":
    engine = {"postgres": Postgres, "sqlite": Sqlite}[sys.argv[1]]
    for seed in range(int(sys.argv[3]) if len(sys.argv) > 3 else 1):
        Run(engine(), int(sys.argv[2]), seed, unguarded=sys.argv[4:] == ["unguarded"]).go()
