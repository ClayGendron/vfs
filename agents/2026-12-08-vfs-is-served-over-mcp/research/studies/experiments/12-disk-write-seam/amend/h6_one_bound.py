"""Probe H6: decision 20's read below many directories with one lower bound an arm, counted in SQLite steps.

Run from the checkout: uv run python <this file>

The table and its indexes are the tree's own: `build_vfs_tables()` and `metadata.create_all` on a SQLite file
(`src/vfs/models/rows.py:412-520`; the live-path index `ix_vfs_entries_live_path` on `path` where
`deleted_at IS NULL` is line 501). Rows are inserted with plain `executemany` for speed; every NOT NULL column
is given a value the tree's own writes give.

The statement is built with SQLAlchemy Core, as the build would build it, and run on the same file:

    ranges = normalise((d + "/", d + "0") for d in directories)   # the tree's own merge, src/vfs/storage/grants.py
    for each chunk of arm_budget(profile, parameter_budget, 2) ranges:
        after = ""
        repeat:
            arms = [(max(after, lo), hi) for lo, hi in chunk if hi > after]
            if no arm is left: the chunk is done
            SELECT path, kind FROM vfs_entries WHERE deleted_at IS NULL AND path > :lo_n AND path < :hi_n
              UNION ALL ... ORDER BY path LIMIT 2000
            fewer than 2,000 rows: the chunk is done; else after = the last path read

The work is SQLite's virtual-machine steps, counted exactly by a progress handler called every step on the
engine's own connection, warmed first so no step is the schema load. No clock is read. The same cases run on a
second database that holds 300,000 more live rows and 100,000 more deleted rows outside every directory read,
so a step count that grows with the table shows as a difference between the two columns.

The paths each case should answer come from a plain Python filter over every live row of the layout, a path
kept when one of its own ancestors is a directory of the call; it shares no step with the merge it checks. A
third, small database holds `/a`, `/a-b` and `/a/x` and the rows below them: `-` sorts below `/`, so `/a-b` falls
between `/a` and `/a/x`, and the case is run both with `normalise` and with the earlier drop that compared each
directory only with the last one kept.

For comparison, the arm as decision 20 stated it before (`path > :after AND path > :directory || '/' AND path <
:directory || '0'`) is run for three cases, counted every 1,000 steps.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path as OsPath

from sqlalchemy import create_engine, literal_column, select, union_all

from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import arm_budget, membership_budget
from vfs.storage.backends.database.dialects import SQLITE as PROFILE  # noqa: E402
from vfs.storage.grants import normalise

PAGE = 2_000
PARAMETER_BUDGET = 32_700
CHUNK = arm_budget(PROFILE, PARAMETER_BUDGET, 2)
SIZES = (1, 1, 2, 1, 3, 1, 1, 5, 1, 2)


def layout(grown: bool) -> tuple[list[tuple[str, str]], list[str]]:
    """The live rows (path, kind) and the deleted paths of one database."""
    live: list[tuple[str, str]] = []
    gone: list[str] = []

    def directory(path: str) -> None:
        live.append((path, "directory"))

    def file(path: str) -> None:
        live.append((path, "file"))

    directory("/a")
    for i in range(100_000):
        file(f"/a/f{i:06d}.md")
    directory("/a/sub")
    for i in range(5):
        file(f"/a/sub/s{i}.md")
    directory("/big")
    for i in range(100_000):
        file(f"/big/f{i:06d}.md")
    directory("/big/s")
    for i in range(3):
        file(f"/big/s/x{i}.md")
    for i in range(10_000):
        gone.append(f"/big/g{i:05d}.md")
    directory("/d")
    for n in range(12_000):
        d = f"/d/d{n:05d}"
        directory(d)
        file(d + ".md")
        for i in range(SIZES[n % len(SIZES)]):
            file(f"{d}/f{i}.md")
        if n % 100 == 0:
            directory(d + "/sub")
            file(d + "/sub/a.md")
            file(d + "/sub/b.md")
    directory("/m")
    for i in range(4_001):
        file(f"/m/f{i:05d}.md")
    directory("/z")
    for i in range(10_000):
        file(f"/z/f{i:05d}.md")
    if grown:
        for i in range(200_000):
            file(f"/a/h{i:06d}.md")
        directory("/c")
        for i in range(100_000):
            file(f"/c/f{i:06d}.md")
        for i in range(100_000):
            gone.append(f"/c/g{i:06d}.md")
    live.sort()
    return live, gone


def nested_layout() -> tuple[list[tuple[str, str]], list[str]]:
    """`/a`, a sibling `/a-b` that sorts between `/a` and `/a/`, and `/a/x` below `/a`, with rows below each."""
    live = [
        ("/a", "directory"), ("/a/f.md", "file"), ("/a/x", "directory"), ("/a/x/y", "directory"),
        ("/a/x/y/z.md", "file"), ("/a-b", "directory"), ("/a-b/g.md", "file"), ("/a.b", "file"),
        ("/a0", "directory"), ("/a0/h.md", "file"),
    ]
    return sorted(live), []


def build(path: str, grown: bool | None) -> tuple[object, list[tuple[str, str]], int]:
    tables = build_vfs_tables()
    engine = create_engine(f"sqlite:///{path}")
    tables.metadata.create_all(engine)
    live, gone = nested_layout() if grown is None else layout(grown)
    raw = sqlite3.connect(path)
    insert = (
        "INSERT INTO vfs_entries (entry_id, path, name, kind, lines, size_bytes, executable, chunked, encoded,"
        " indexable, source, everyone_level, name_generation, deleted_at, trash_root_id)"
        " VALUES (?, ?, ?, ?, 0, 0, 0, 0, 0, 0, 'text', 0, ?, ?, ?)"
    )
    serial = 0

    def rows():
        nonlocal serial
        for p, kind in live:
            serial += 1
            yield (serial.to_bytes(16, "big"), p, p.rsplit("/", 1)[1], kind, 0, None, None)
        for p in gone:
            serial += 1
            key = serial.to_bytes(16, "big")
            yield (key, p, p.rsplit("/", 1)[1], "file", serial, "2026-12-01 00:00:00.000000", key)

    with raw:
        raw.executemany(insert, rows())
    raw.close()
    return engine, live, len(gone)


def ranges(directories: list[str]) -> list[tuple[str, str]]:
    """Decision 20's merge: each directory's range `(d + '/', d + '0')`, merged by the tree's `normalise`."""
    return list(normalise((d + "/", d + "0") for d in directories))


def last_kept_only(directories: list[str]) -> list[tuple[str, str]]:
    """The drop the probe used before: each directory compared with the last one kept, and no other."""
    kept: list[str] = []
    for d in sorted(directories):
        if not kept or not d.startswith(kept[-1] + "/"):
            kept.append(d)
    return [(d + "/", d + "0") for d in kept]


def expected(live: list[tuple[str, str]], directories: list[str]) -> list[str]:
    """Every live path one of whose ancestors is one of *directories*: a filter over all rows, no merge, no SQL."""
    wanted = {d + "/" for d in directories}
    out: list[str] = []
    for p, _ in live:
        if any(p[: i + 1] in wanted for i, ch in enumerate(p) if ch == "/" and i > 0):
            out.append(p)
    return sorted(out)


class Counter:
    def __init__(self, connection: sqlite3.Connection, every: int) -> None:
        self.connection = connection
        self.every = every
        self.ticks = 0

    def tick(self) -> int:
        self.ticks += 1
        return 0

    def __enter__(self) -> Counter:
        self.ticks = 0
        self.connection.set_progress_handler(self.tick, self.every)
        return self

    def __exit__(self, *exc: object) -> None:
        self.connection.set_progress_handler(None, 0)

    @property
    def steps(self) -> int:
        return self.ticks * self.every


def statement(entry, arms: list[tuple[str, str]]):
    selects = [
        select(entry.c.path, entry.c.kind).where(entry.c.deleted_at.is_(None), entry.c.path > lo, entry.c.path < hi)
        for lo, hi in arms
    ]
    return union_all(*selects).order_by(literal_column("path")).limit(PAGE)


def read_below(conn, raw: sqlite3.Connection, entry, directories: list[str], *, drop_passed: bool = True, merge=ranges):
    """Decision 20's read as the spec states it; answers (paths, selects, steps, most steps in one select, arms)."""
    paths: list[str] = []
    selects = steps = most = arms_sent = 0
    merged = merge(directories)
    for start in range(0, len(merged), CHUNK):
        chunk = merged[start : start + CHUNK]
        after = ""
        while True:
            arms = [(max(after, lo), hi) for lo, hi in chunk if not drop_passed or hi > after]
            if not arms:
                break
            with Counter(raw, 1) as counted:
                rows = conn.execute(statement(entry, arms)).all()
            selects += 1
            arms_sent += len(arms)
            steps += counted.steps
            most = max(most, counted.steps)
            paths.extend(r.path for r in rows)
            if len(rows) < PAGE:
                break
            after = rows[-1].path
    return paths, selects, steps, most, arms_sent


TWO_BOUNDS = "SELECT path, kind FROM vfs_entries WHERE deleted_at IS NULL AND path > :after AND path > :d{n} || '/' AND path < :d{n} || '0'"


def two_bound_first_page(raw: sqlite3.Connection, directories: list[str]) -> tuple[int, int]:
    """The first page of decision 20's arm as stated before, `after = ''`, counted every 1,000 steps."""
    chunk = [lo[:-1] for lo, _ in ranges(directories)[:CHUNK]]
    sql = " UNION ALL ".join(TWO_BOUNDS.format(n=n) for n in range(len(chunk))) + " ORDER BY path LIMIT 2000"
    params = {"after": ""} | {f"d{n}": d for n, d in enumerate(chunk)}
    with Counter(raw, 1_000) as counted:
        got = raw.execute(sql, params).fetchall()
    return counted.steps, len(got)


def plan(raw: sqlite3.Connection, entry, conn, arms: list[tuple[str, str]]) -> list[str]:
    compiled = statement(entry, arms).compile(conn.engine)
    params = compiled.construct_params()
    positional = [params[k] for k in compiled.positiontup]
    return [row[-1] for row in raw.execute("EXPLAIN QUERY PLAN " + str(compiled), positional)]


def cases() -> list[tuple[str, list[str], bool]]:
    small = [f"/d/d{n:05d}" for n in range(12_000)]
    return [
        ("(a) 1 directory, /d/d05007", ["/d/d05007"], True),
        ("(b) 200 directories in one chunk, /d/d00000 to /d/d00199", small[:200], True),
        ("(c) 10,000 directories, /d/d00000 to /d/d09999", small[:10_000], True),
        ("(d) /big, 100,004 live rows below (/big/s and its 3 files among them) and 10,000 deleted, paged to its end", ["/big"], True),
        ("(e) /m of 4,001 rows then 199 small directories after it in one chunk", ["/m"] + small[:199], True),
        ("(e2) /big then 199 small directories after it in one chunk", ["/big"] + small[:199], True),
        ("(f) /a/sub of 5 rows, wholly before the key from page 2 on, and /m; arm left out", ["/a/sub", "/m"], True),
        ("(f) the same, the passed arm kept with lo = the key", ["/a/sub", "/m"], False),
        ("(g) a directory and one below it, /d/d00100 and /d/d00100/sub", ["/d/d00100", "/d/d00100/sub"], True),
    ]


def main() -> None:
    print(f"sqlite {sqlite3.sqlite_version}; python {sys.version.split()[0]}")
    print(
        f"profile {PROFILE.name}: membership_budget={membership_budget(PROFILE, PARAMETER_BUDGET)}"
        f" arm_budget(.., 2)={CHUNK} arm_budget(.., 3)={arm_budget(PROFILE, PARAMETER_BUDGET, 3)}"
    )
    with tempfile.TemporaryDirectory() as scratch:
        results: dict[str, dict[bool, tuple]] = {}
        for grown in (False, True):
            path = os.path.join(scratch, f"{'grown' if grown else 'base'}.db")
            engine, live, n_gone = build(path, grown)
            entry = build_vfs_tables().entry
            n_dirs = sum(1 for _, k in live if k == "directory")
            print(f"\n== database {'grown' if grown else 'base'}: {len(live):,} live rows, {n_dirs:,} directories, {n_gone:,} deleted rows ==")
            for analysed in (False, True):
                with engine.connect() as conn:
                    if analysed:
                        conn.exec_driver_sql("ANALYZE")
                        conn.commit()
                    raw = conn.connection.driver_connection
                    raw.execute("SELECT count(*) FROM sqlite_master").fetchall()
                    print(f"-- {'after ANALYZE' if analysed else 'no planner statistics'}")
                    print("plan, 1 arm:", plan(raw, entry, conn, [("/d/d05007/", "/d/d050070")]))
                    two_hundred = [(f"/d/d{n:05d}/", f"/d/d{n:05d}0") for n in range(200)]
                    shown = plan(raw, entry, conn, two_hundred)
                    print(f"plan, 200 arms: {len(shown)} lines; distinct: {sorted(set(shown))}")
                    for name, directories, drop in cases():
                        paths, selects, steps, most, arms_sent = read_below(conn, raw, entry, directories, drop_passed=drop)
                        want = expected(live, directories)
                        exact = paths == want
                        once = len(paths) == len(set(paths))
                        ordered = paths == sorted(paths)
                        results.setdefault(f"{name} [{analysed}]", {})[grown] = (steps, selects)
                        print(
                            f"{name}: rows={len(paths):,} selects={selects} arms sent={arms_sent:,} pages judged="
                            f"{-(-len(paths) // PAGE)} steps={steps:,} most in one select={most:,}"
                            f" steps/(rows+arms)={steps / max(1, len(paths) + arms_sent):.1f}"
                            f" exact={exact} each once={once} in order={ordered}"
                        )
                    if analysed:
                        print("-- the arm as decision 20 stated it before, first page, after = '' (counted every 1,000 steps)")
                        for name, directories in (
                            ("(a) 1 directory, /d/d05007", ["/d/d05007"]),
                            ("(b) 200 directories, /d/d00000 to /d/d00199", [f"/d/d{n:05d}" for n in range(200)]),
                            ("(d) /big, first page", ["/big"]),
                        ):
                            s, got = two_bound_first_page(raw, directories)
                            print(f"two bounds {name}: rows={got:,} steps~{s:,}")
            engine.dispose()
        path = os.path.join(scratch, "nested.db")
        engine, live, _ = build(path, None)
        entry = build_vfs_tables().entry
        directories = ["/a", "/a-b", "/a/x"]
        print(f"\n== database nested: {', '.join(p for p, _ in live)} ==")
        print(f"ranges by normalise: {ranges(directories)}; by the last kept only: {last_kept_only(directories)}")
        with engine.connect() as conn:
            raw = conn.connection.driver_connection
            raw.execute("SELECT count(*) FROM sqlite_master").fetchall()
            want = expected(live, directories)
            for label, merge in (("normalise", ranges), ("the last kept only", last_kept_only)):
                paths, selects, steps, most, arms_sent = read_below(conn, raw, entry, directories, merge=merge)
                print(
                    f"(h) /a, /a-b, /a/x in one call, merged by {label}: rows={len(paths)} expected={len(want)}"
                    f" selects={selects} arms sent={arms_sent} steps={steps:,} most in one select={most:,} duplicates={len(paths) - len(set(paths))}"
                    f" exact={paths == want} each once={len(paths) == len(set(paths))} in order={paths == sorted(paths)}"
                )
        engine.dispose()
        print("\n== the same case on both databases: steps base -> grown (selects) ==")
        for name, by in results.items():
            (sb, qb), (sg, qg) = by[False], by[True]
            print(f"{name}: {sb:,} -> {sg:,} (difference {sg - sb:+,}); selects {qb} -> {qg}")


if __name__ == "__main__":
    main()
