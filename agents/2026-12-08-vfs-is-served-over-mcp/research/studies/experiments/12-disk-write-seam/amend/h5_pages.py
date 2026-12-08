"""Probe H5: the live paths below many directories, read one directory at a time or together, counted.

Run from the checkout: uv run python <this file>

A SQLiteStorage of the live tree is filled through its own `write`: 10,000 directories `/r/dNNNNN` of one file
each, a sibling file `/r/dNNNNN.txt` beside each (rows that sort between two directories' ranges and belong to
none), and one directory `/big` of 4,001 files. The rows are live, as they are once a restore's, copy's or move's
body has run. Three forms of the read are run on the storage's own engine and counted by a cursor listener:

- one directory at a time: the spec's form before the amendment, one ordered range select a page of 2,000 a
  directory, each page judged on its own;
- together (UNION ALL), the form the fix takes: the directories sorted, any below another dropped, cut into
  chunks of `arm_budget(profile, parameter_budget, 2)` ranges, one ordered arm a range joined by UNION ALL under
  one ORDER BY path LIMIT 2,000, keyed on the last path read, as `_least_inside` joins its seeks
  (`src/vfs/storage/backends/database/authorized.py:456-477`);
- together (OR), the review's form: the directories sorted, any below another dropped, cut into chunks of
  `arm_budget(profile, parameter_budget, 2)` ranges, the ranges of a chunk joined by OR in one ordered select of
  2,000 rows keyed on the last path read; the paths gathered into pages of 2,000 across directories and chunks,
  each full page judged once (a "hop" here is a page handed to the judge; no thread is used).

The work SQLite does is counted as virtual-machine steps through a progress handler on a second, plain
connection to the same file, every 1,000 steps. No clock is read.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as OsPath

from sqlalchemy import event, text

from vfs.authority import Authority
from vfs.models import Entry
from vfs.storage.backends.database.dialects import arm_budget, chunked, membership_budget
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
PAGE = 2_000
ONE = "SELECT path, kind FROM vfs_entries WHERE path > :after AND path >= :lo AND path < :hi AND deleted_at IS NULL ORDER BY path LIMIT :page"


def together_sql(arms: int) -> str:
    ranges = " OR ".join(f"(path > :lo{n} AND path < :hi{n})" for n in range(arms))
    return f"SELECT path, kind FROM vfs_entries WHERE deleted_at IS NULL AND path > :after AND ({ranges}) ORDER BY path LIMIT :page"


def merged_sql(arms: int) -> str:
    one = "SELECT path, kind FROM vfs_entries WHERE deleted_at IS NULL AND path > :after AND path > :lo{n} AND path < :hi{n}"
    return " UNION ALL ".join(one.format(n=n) for n in range(arms)) + " ORDER BY path LIMIT :page"


def outermost(directories: list[str]) -> list[str]:
    kept: list[str] = []
    for d in sorted(directories):
        if not kept or not d.startswith(kept[-1] + "/"):
            kept.append(d)
    return kept


class Count:
    def __init__(self, storage: SQLiteStorage) -> None:
        self.selects = 0
        event.listen(storage.engine.sync_engine, "before_cursor_execute", self._on)

    def _on(self, _c, _cur, statement, *_rest) -> None:
        if statement.lstrip().upper().startswith("SELECT PATH, KIND FROM VFS_ENTRIES"):
            self.selects += 1


async def one_at_a_time(storage, count, directories):
    count.selects, hops, paths, largest = 0, 0, 0, 0
    async with storage.engine.connect() as conn:
        for d in directories:
            after = ""
            while True:
                rows = (await conn.execute(text(ONE), {"after": after, "lo": d + "/", "hi": d + "0", "page": PAGE})).all()
                if rows:
                    hops += 1
                    paths += len(rows)
                    largest = max(largest, len(rows))
                    after = rows[-1][0]
                if len(rows) < PAGE:
                    break
    return count.selects, hops, paths, largest


async def together(storage, count, directories, arms, build=None):
    build = build or merged_sql
    count.selects, hops, paths, largest, buffer = 0, 0, 0, 0, []

    def judge(page):
        nonlocal hops, paths, largest
        hops += 1
        paths += len(page)
        largest = max(largest, len(page))

    async with storage.engine.connect() as conn:
        for chunk in chunked(outermost(directories), arms):
            params = {f"lo{n}": d + "/" for n, d in enumerate(chunk)} | {f"hi{n}": d + "0" for n, d in enumerate(chunk)}
            after = ""
            while True:
                rows = (await conn.execute(text(build(len(chunk))), {**params, "after": after, "page": PAGE})).all()
                buffer.extend(rows)
                while len(buffer) >= PAGE:
                    judge(buffer[:PAGE])
                    buffer = buffer[PAGE:]
                if len(rows) < PAGE:
                    break
                after = rows[-1][0]
        if buffer:
            judge(buffer)
    return count.selects, hops, paths, largest


def vm_steps(conn: sqlite3.Connection, sql: str, params: dict) -> tuple[int, int]:
    steps = 0

    def tick() -> int:
        nonlocal steps
        steps += 1
        return 0

    conn.set_progress_handler(tick, 1_000)
    rows = conn.execute(sql, params).fetchall()
    conn.set_progress_handler(None, 0)
    return steps * 1_000, len(rows)


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = str(OsPath(tmp) / "storage.db")
        storage = SQLiteStorage(path=db)
        host = storage._host
        arms = arm_budget(host.profile, host.parameter_budget, 2)
        print(f"dialect={host.profile.name} parameter_budget={host.parameter_budget} "
              f"membership_budget={membership_budget(host.profile, host.parameter_budget)} "
              f"expression_depth_budget={host.profile.expression_depth_budget} arm_budget(.., 2)={arms}")
        batch = [Entry(path=f"/r/d{i:05d}/f.txt", content=f"{i}\n") for i in range(10_000)]
        batch += [Entry(path=f"/r/d{i:05d}.txt", content=f"s{i}\n") for i in range(10_000)]
        batch += [Entry(path=f"/big/f{i:05d}.txt", content=f"b{i}\n") for i in range(4_001)]
        r = await storage.write(entries=batch, parents=True, authority=SYSTEM)
        print(f"filled: success={r.success} rows answered={len(r.rows)}")
        count = Count(storage)
        dirs = [f"/r/d{i:05d}" for i in range(10_000)]
        print("== selects, pages judged (hops), paths, largest page ==")
        for label, ds in (("1 directory of 1 file", dirs[:1]), ("100 directories of 1 file", dirs[:100]),
                          ("10,000 directories of 1 file", dirs), ("1 directory of 4,001 files", ["/big"]),
                          ("10,000 directories of 1 file and /big", dirs + ["/big"])):
            a = await one_at_a_time(storage, count, ds)
            b = await together(storage, count, ds, arms)
            c = await together(storage, count, ds, arms, together_sql)
            print(f"{label}: one at a time selects={a[0]} hops={a[1]} paths={a[2]} largest={a[3]}; "
                  f"together (UNION ALL) selects={b[0]} hops={b[1]} paths={b[2]} largest={b[3]}; "
                  f"together (OR) selects={c[0]} hops={c[1]} paths={c[2]}")
        print("== the plan SQLite chooses ==")
        conn = sqlite3.connect(db)
        for name, build in (("OR", together_sql), ("UNION ALL", merged_sql)):
            for n in (1, arms):
                params = {f"lo{k}": dirs[k] + "/" for k in range(n)} | {f"hi{k}": dirs[k] + "0" for k in range(n)}
                plan = conn.execute("EXPLAIN QUERY PLAN " + build(n), {**params, "after": "", "page": PAGE}).fetchall()
                shown = sorted({row[-1] for row in plan})
                print(f"together ({name}), {n} arm(s): {shown}")
        plan = conn.execute("EXPLAIN QUERY PLAN " + ONE, {"after": "", "lo": "/big/", "hi": "/big0", "page": PAGE}).fetchall()
        print(f"one at a time: {sorted({row[-1] for row in plan})}")
        print("== work, in SQLite virtual-machine steps (counted every 1,000), one connection, statements prepared once before ==")
        chunk = dirs[:arms]
        params = {f"lo{k}": d + "/" for k, d in enumerate(chunk)} | {f"hi{k}": d + "0" for k, d in enumerate(chunk)}
        args = {**params, "after": "", "page": PAGE}
        for name, build in (("OR", together_sql), ("UNION ALL", merged_sql)):
            vm_steps(conn, build(arms), args)
            steps, rows = vm_steps(conn, build(arms), args)
            print(f"together ({name}), one select of {arms} ranges of 1 file each, 24,001 rows in the table: rows={rows} steps~{steps}")
        total = 0
        for d in chunk:
            vm_steps(conn, ONE, {"after": "", "lo": d + "/", "hi": d + "0", "page": PAGE})
            s, _ = vm_steps(conn, ONE, {"after": "", "lo": d + "/", "hi": d + "0", "page": PAGE})
            total += s
        print(f"one at a time, the same {arms} directories: steps~{total} (a select under 1,000 steps counts 0)")
        big = dict(params)
        big["lo0"], big["hi0"] = "/big/", "/big0"
        for after in ("", "/big/f01999.txt", "/big/f03999.txt"):
            steps, rows = vm_steps(conn, merged_sql(arms), {**big, "after": after, "page": PAGE})
            print(f"together (UNION ALL), {arms} ranges, /big first with 199 of 1 file, after={after!r}: rows={rows} steps~{steps}")
        conn.close()
        print("== an OR chain past the arm budget ==")
        for n in (900, 1_100):
            params = {f"lo{k}": dirs[k] + "/" for k in range(n)} | {f"hi{k}": dirs[k] + "0" for k in range(n)}
            try:
                async with storage.engine.connect() as c:
                    got = len((await c.execute(text(together_sql(n)), {**params, "after": "", "page": PAGE})).all())
                print(f"{n} ranges in one select: rows={got}")
            except Exception as exc:  # the probe reports the engine's refusal
                print(f"{n} ranges in one select: refused: {type(exc).__name__}: {str(exc).splitlines()[0][:120]}")
        await storage.engine.dispose()


asyncio.run(main())
