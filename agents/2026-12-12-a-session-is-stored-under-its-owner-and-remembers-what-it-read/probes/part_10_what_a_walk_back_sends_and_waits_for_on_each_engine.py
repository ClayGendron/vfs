"""Part 10's facts: what a walk that puts a session's files back sends, how long each step batch holds what, and what waits.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py

It runs on a SQLite file in a temporary directory and on the scratch Postgres 16, in a schema of its
own that it drops. Four sections, each on both engines:

1. What the verbs on ``dev`` do with the moves a walk back needs: a move onto a path a delete left,
   a restore by path when two deleted rows stand at it, a write of the same body with another bit,
   a read of an earlier version, and a delete with ``cascade=False`` of a directory that holds only
   deleted rows.
2. A walk back of 10,000 entries through the public verbs, as the system authority: the plan's one
   read of the entries by id, the read of 10,000 earlier bodies through the storage's version seam,
   then batches of 1,000 writes, deletes and restores held to vids, and moves in one batch of 1,000
   and then batches of 25, each batch's statements counted and its time printed. Times are
   research, never asserted.
3. What waits while one batch of 10,000 deletes runs: a read, a stat, a write and a move of other
   files, and on Postgres the locks not granted, sampled from ``pg_locks``.
4. Statements of the part on stand-in tables: the paged read of a life's record with the column
   ``undoes``, and two shapes that move a kept stamp to the vid a put-back file now has: one
   ``UPDATE ... FROM (VALUES ...)`` statement, and a read of the current stamps by path followed by
   one keyed ``UPDATE`` sent with many parameter sets.

It is not a test: it asserts only its own set-up and is in no gate.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import time
from pathlib import Path as FilePath
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.paths import resolve_path
from vfs.storage.backends.database.version_reads import VersionReadTarget
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
URL = "postgresql+psycopg://postgres@/vfs?host=/var/run/postgresql&port=15419"
SCHEMA = "part_10_walk"
N = 10_000
BATCH = 1_000
MOVE_BATCH = 25
SKIP = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA", "SET ", "SHOW ", "select pg_", "SELECT pg_")


class Counter:
    """Statements sent on one engine, leaving out the transaction's own and the session settings."""

    def __init__(self) -> None:
        self.count = 0
        self.texts: list[str] = []

    def __call__(self, conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        head = statement.lstrip()
        if head.startswith(SKIP):
            return
        self.count += 1
        self.texts.append(head.split("\n", 1)[0][:90])

    def take(self) -> tuple[int, list[str]]:
        count, texts = self.count, self.texts
        self.count, self.texts = 0, []
        return count, texts


def say(what: str, value: object) -> None:
    print(f"- **{what}:** {value}")


def told(outcome: Any) -> str:
    if not outcome.success:
        return "refused: " + "; ".join(f"{e.kind.value} at {e.path}" for e in outcome.errors)
    return ", ".join(f"`{r.path}` {r.status} v{getattr(r, 'version', None)}" for r in outcome.rows[:3]) + (
        f" and {len(outcome.rows) - 3} more" if len(outcome.rows) > 3 else ""
    )


def kinds(statements: list[str]) -> str:
    seen: dict[str, int] = {}
    for line in statements:
        word = " ".join(line.split()[:3])
        seen[word] = seen.get(word, 0) + 1
    return "; ".join(f"{n} x `{w}`" for w, n in seen.items())


async def make(engine_name: str, folder: str) -> tuple[AsyncVirtualFileSystem, Any, str]:
    if engine_name == "Postgres 16":
        admin = create_async_engine(URL)
        async with admin.begin() as c:
            await c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await admin.dispose()
        storage: Any = PostgresStorage(url=URL, schema=SCHEMA)
        prefix = f"{SCHEMA}."
    else:
        storage = SQLiteStorage(path=FilePath(folder) / "walk.db")
        prefix = ""
    return AsyncVirtualFileSystem(storage=storage), storage, prefix


async def drop(engine_name: str) -> None:
    if engine_name == "Postgres 16":
        admin = create_async_engine(URL)
        async with admin.begin() as c:
            await c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await admin.dispose()


# ---------------------------------------------------------------------------
# 1. What the verbs on dev do with the moves a walk back needs
# ---------------------------------------------------------------------------


async def facts(fs: AsyncVirtualFileSystem) -> None:
    print("\n### 1. What the verbs do with the moves a walk back needs\n")
    await fs.write(path="/a/doc.md", content="first body\n", parents=True, authority=SYSTEM)
    say("the session moves `/a/doc.md` to `/a/doc.bak`", told(await fs.move("/a/doc.md", "/a/doc.bak", authority=SYSTEM)))
    say("then writes a new `/a/doc.md`", told(await fs.write(path="/a/doc.md", content="new body\n", authority=SYSTEM)))
    new = (await fs.stat("/a/doc.md", authority=SYSTEM)).rows[0]
    say(
        "the walk deletes the new file where it stands, held to its vid",
        told(await fs.delete("/a/doc.md", if_vid=new.vid, authority=SYSTEM)),
    )
    old = (await fs.stat("/a/doc.bak", authority=SYSTEM)).rows[0]
    say(
        "then moves the first back onto the path the delete left, held to its vid",
        told(await fs.move("/a/doc.bak", "/a/doc.md", if_vid=old.vid, authority=SYSTEM)),
    )
    body = (await fs.read("/a/doc.md", authority=SYSTEM)).rows[0]
    say("`/a/doc.md` then reads", repr(body.content))

    print()
    await fs.write(path="/b/f.md", content="E1 body\n", parents=True, authority=SYSTEM)
    say("the session deletes `/b/f.md` (entry E1)", told(await fs.delete("/b/f.md", authority=SYSTEM)))
    e1 = (await fs.stat("/.vfs/trash/b/f.md", authority=SYSTEM)).rows[0]
    say("the trash view shows E1's deleted row at", f"v{e1.version}")
    say("then writes `/b/f.md` again (entry E2)", told(await fs.write(path="/b/f.md", content="E2 body\n", authority=SYSTEM)))
    e2 = (await fs.stat("/b/f.md", authority=SYSTEM)).rows[0]
    say("the walk deletes E2 where it stands", told(await fs.delete("/b/f.md", if_vid=e2.vid, authority=SYSTEM)))
    say(
        "then restores `/b/f.md` held to E1's deleted vid",
        told(await fs.restore("/b/f.md", if_vid=e1.vid, authority=SYSTEM)),
    )
    say("restored with no vid, it brings back", told(await fs.restore("/b/f.md", authority=SYSTEM)))
    say("and reads", repr((await fs.read("/b/f.md", authority=SYSTEM)).rows[0].content))

    print()
    await fs.write(path="/c/f.md", content="E1 body\n", parents=True, authority=SYSTEM)
    await fs.delete("/c/f.md", authority=SYSTEM)
    e1 = (await fs.stat("/.vfs/trash/c/f.md", authority=SYSTEM)).rows[0]
    await fs.write(path="/c/f.md", content="E2 body\n", authority=SYSTEM)
    e2 = (await fs.stat("/c/f.md", authority=SYSTEM)).rows[0]
    say(
        "the same, with E2 first moved to a holding name beside it",
        told(await fs.move("/c/f.md", "/c/f.md.vfs-rewound-7", if_vid=e2.vid, authority=SYSTEM)),
    )
    held = (await fs.stat("/c/f.md.vfs-rewound-7", authority=SYSTEM)).rows[0]
    say("and deleted there", told(await fs.delete("/c/f.md.vfs-rewound-7", if_vid=held.vid, authority=SYSTEM)))
    say("then `/b/f.md`'s twin restored held to E1's vid", told(await fs.restore("/c/f.md", if_vid=e1.vid, authority=SYSTEM)))
    say("and reads", repr((await fs.read("/c/f.md", authority=SYSTEM)).rows[0].content))

    print()
    await fs.write(path="/d/run.sh", content="echo hi\n", parents=True, authority=SYSTEM)
    await fs.chmod("/d/run.sh", executable=True, authority=SYSTEM)
    now = (await fs.stat("/d/run.sh", authority=SYSTEM)).rows[0]
    put = await fs.write(
        entries=[Entry(path="/d/run.sh", content="echo hi\n", executable=False)],
        if_vids={"/d/run.sh": now.vid},
        authority=SYSTEM,
    )
    after = (await fs.stat("/d/run.sh", authority=SYSTEM)).rows[0]
    say(
        "a write of the same body with the bit cleared, held to the vid after a `chmod`",
        f"{told(put)}; the file is then at v{after.version}, executable {after.executable}",
    )
    same = await fs.write(
        entries=[Entry(path="/d/run.sh", content="echo hi\n", executable=False)],
        if_vids={"/d/run.sh": after.vid},
        authority=SYSTEM,
    )
    say("the same write sent again", told(same))

    print()
    await fs.write(path="/e/g.md", content="v1 body\n", parents=True, authority=SYSTEM)
    await fs.write(path="/e/g.md", content="v2 body\n", authority=SYSTEM)
    await fs.edit("/e/g.md", "v2", "v3", authority=SYSTEM)
    say("`read(version=1)` of a file now at v3", repr((await fs.read("/e/g.md", version=1, authority=SYSTEM)).rows[0].content))
    say("`read(version=2)`", repr((await fs.read("/e/g.md", version=2, authority=SYSTEM)).rows[0].content))

    print()
    await fs.mkdir("/made", authority=SYSTEM)
    await fs.write(path="/made/x.md", content="x\n", authority=SYSTEM)
    await fs.delete("/made/x.md", authority=SYSTEM)
    say(
        "a delete with `cascade=False` of a directory that holds only a deleted row",
        told(await fs.delete("/made", cascade=False, authority=SYSTEM)),
    )
    await fs.mkdir("/made2", authority=SYSTEM)
    await fs.write(path="/made2/y.md", content="y\n", authority=SYSTEM)
    say(
        "the same of a directory that holds a live file",
        told(await fs.delete("/made2", cascade=False, authority=SYSTEM)),
    )


# ---------------------------------------------------------------------------
# 2. A walk back of 10,000 entries through the public verbs
# ---------------------------------------------------------------------------


async def timed_batches(label: str, counter: Counter, calls: list[Any], size: int = BATCH) -> None:
    times: list[float] = []
    statements: list[int] = []
    failed = 0
    texts: list[str] = []
    for make_call in calls:
        counter.take()
        start = time.perf_counter()
        outcome = await make_call()
        times.append((time.perf_counter() - start) * 1000)
        count, sent = counter.take()
        statements.append(count)
        texts = sent
        failed += 0 if outcome.success else 1
    say(
        label,
        f"{len(calls)} batches of {size}, {failed} refused; statements a batch {min(statements)} to {max(statements)}; "
        f"ms a batch {min(times):.0f} to {max(times):.0f}, {sum(times):.0f} in all",
    )
    say(f"{label}, the statements of the last batch", kinds(texts))


async def walk(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, pg: bool) -> None:
    print(f"\n### 2. A walk back of {N:,} entries through the public verbs\n")
    paths = [f"/w/f{i:05}.md" for i in range(N)]
    await fs.mkdir("/w", authority=SYSTEM)
    start = time.perf_counter()
    await fs.write(entries=[Entry(path=p, content=f"before {i}\n") for i, p in enumerate(paths)], authority=SYSTEM)
    say("the files as they were before the turn, one batch write", f"{(time.perf_counter() - start) * 1000:.0f} ms")
    await fs.write(entries=[Entry(path=p, content=f"after {i}\n") for i, p in enumerate(paths)], authority=SYSTEM)
    counter = Counter()
    event.listen(storage.engine.sync_engine, "before_cursor_execute", counter)

    async with storage.engine.connect() as c:
        ids = [r[0] for r in (await c.execute(text(f"SELECT entry_id FROM {prefix}vfs_entries WHERE path > '/w/' AND path < '/w0'"))).all()]
    counter.take()
    plan_read = (
        f"SELECT entry_id, path, kind, version, deleted_at, content_hash FROM {prefix}vfs_entries "
        f"WHERE entry_id IN ({', '.join(':i' + str(k) for k in range(len(ids)))})"
    )
    binds = {f"i{k}": v for k, v in enumerate(ids)}
    async with storage.engine.connect() as c:
        start = time.perf_counter()
        rows = (await c.execute(text(plan_read), binds)).all()
        took = (time.perf_counter() - start) * 1000
        if pg:
            plan = (await c.execute(text("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) " + plan_read), binds)).all()
        else:
            plan = (await c.execute(text("EXPLAIN QUERY PLAN " + plan_read), binds)).all()
    say(f"the plan's read of the {len(ids):,} entries by id, one statement of {len(ids):,} binds", f"{len(rows):,} rows in {took:.0f} ms")
    lines = [str(p[-1] if not pg else p[0]) for p in plan]
    say("its plan", " / ".join(line.strip()[:160] for line in lines[:4]))
    few = plan_read.split(" WHERE ")[0] + " WHERE entry_id IN (" + ", ".join(":i" + str(k) for k in range(100)) + ")"
    async with storage.engine.connect() as c:
        if pg:
            plan = (await c.execute(text("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) " + few), binds)).all()
        else:
            plan = (await c.execute(text("EXPLAIN QUERY PLAN " + few), binds)).all()
    say("the same read of 100 ids, its plan", " / ".join(str(p[-1] if not pg else p[0]).strip()[:160] for p in plan[:4]))

    counter.take()
    start = time.perf_counter()
    bodies = await storage._read_versions(targets=[VersionReadTarget(resolve_path(p).path, 1) for p in paths], authority=SYSTEM)
    took = (time.perf_counter() - start) * 1000
    count, sent = counter.take()
    say(
        f"the read of {N:,} earlier bodies through the storage's version seam, one call",
        f"{len(bodies.rows):,} rows, success {bodies.success}, {count} statements in {took:.0f} ms: {kinds(sent)}",
    )
    first = bodies.rows[0]
    say("its first row", f"`{first.path}` v{first.version} {first.content!r}")

    stat = await fs.stat(paths=paths, authority=SYSTEM)
    vids = {str(r.path): r.vid for r in stat.rows}

    def write_back(chunk: list[str]) -> Any:
        return lambda: fs.write(
            entries=[Entry(path=p, content=f"before {int(p[4:9])}\n") for p in chunk],
            if_vids={p: vids[p] for p in chunk},
            authority=SYSTEM,
        )

    chunks = [paths[i : i + BATCH] for i in range(0, N, BATCH)]
    await timed_batches("a body put back: `write(entries=, if_vids=)`", counter, [write_back(c) for c in chunks])
    versions = await fs.versions(paths[0], authority=SYSTEM)
    say("the first file's versions after it", f"{len(versions.rows)} rows; it reads {(await fs.read(paths[0], authority=SYSTEM)).rows[0].content!r}")

    made = [f"/m/n{i:05}.md" for i in range(N)]
    await fs.mkdir("/m", authority=SYSTEM)
    await fs.write(entries=[Entry(path=p, content="made\n") for p in made], authority=SYSTEM)
    stat = await fs.stat(paths=made, authority=SYSTEM)
    made_vids = {str(r.path): r.vid for r in stat.rows}
    made_chunks = [made[i : i + BATCH] for i in range(0, N, BATCH)]
    await timed_batches(
        "a made file deleted: `delete(paths=, if_vids=)`",
        counter,
        [lambda c=c: fs.delete(paths=c, if_vids={p: made_vids[p] for p in c}, authority=SYSTEM) for c in made_chunks],
    )
    trash = await fs.stat(paths=[f"/.vfs/trash{p}" for p in made], authority=SYSTEM)
    dead = {str(r.path).removeprefix("/.vfs/trash"): r.vid for r in trash.rows}
    say("the trash view's vids of the deleted rows, one batch stat", f"{len(dead):,} rows")
    await timed_batches(
        "a deleted file restored: `restore(paths=, if_vids=)`",
        counter,
        [lambda c=c: fs.restore(paths=c, if_vids={p: dead[p] for p in c}, authority=SYSTEM) for c in made_chunks],
    )
    stat = await fs.stat(paths=made, authority=SYSTEM)
    moved_vids = {str(r.path): r.vid for r in stat.rows}
    await fs.mkdir("/back", authority=SYSTEM)
    def move_back(c: list[str]) -> Any:
        return lambda: fs.move(moves=[(p, "/back/" + p[3:]) for p in c], if_vids={p: moved_vids[p] for p in c}, authority=SYSTEM)

    await timed_batches("a moved file moved back: `move(moves=, if_vids=)`", counter, [move_back(made[:BATCH])])
    small = [made[i : i + MOVE_BATCH] for i in range(BATCH, N, MOVE_BATCH)]
    await timed_batches("the rest moved back in small batches", counter, [move_back(c) for c in small], MOVE_BATCH)
    event.remove(storage.engine.sync_engine, "before_cursor_execute", counter)


# ---------------------------------------------------------------------------
# 3. What waits while one batch of 10,000 deletes runs
# ---------------------------------------------------------------------------


async def waits(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, pg: bool, sqlite_file: str | None) -> None:
    print(f"\n### 3. What waits while one batch of {N:,} deletes runs\n")
    paths = [f"/z/q{i:05}.md" for i in range(N)]
    await fs.mkdir("/z", authority=SYSTEM)
    await fs.write(entries=[Entry(path=p, content="z\n") for p in paths], authority=SYSTEM)
    await fs.write(path="/other/r.md", content="r\n", parents=True, authority=SYSTEM)
    await fs.write(path="/other/m.md", content="m\n", authority=SYSTEM)
    begun = time.perf_counter()
    ended_at: list[float] = []

    async def the_batch() -> Any:
        outcome = await fs.delete(paths=paths, authority=SYSTEM)
        ended_at.append((time.perf_counter() - begun) * 1000)
        return outcome

    batch = asyncio.create_task(the_batch())
    await asyncio.sleep(0.15)
    finished: dict[str, float] = {}
    samples: list[str] = []

    async def timed(name: str, coro: Any) -> None:
        outcome = await coro
        finished[name] = (time.perf_counter() - begun) * 1000
        finished[name + " ok"] = 1.0 if outcome.success else 0.0
        if not outcome.success:
            finished[name + " kind"] = outcome.errors[0].kind.value  # type: ignore[assignment]

    async def sample() -> None:
        if not pg:
            return
        admin = create_async_engine(URL)
        async with admin.connect() as c:
            for _ in range(6):
                got = (
                    await c.execute(
                        text(
                            "SELECT l.locktype, l.mode, left(a.query, 60) FROM pg_locks l JOIN pg_stat_activity a "
                            "ON a.pid = l.pid WHERE NOT l.granted"
                        )
                    )
                ).all()
                samples.append("; ".join(f"{r[0]} {r[1]} by `{r[2].strip()}`" for r in got) or "none")
                await asyncio.sleep(0.05)
        await admin.dispose()

    raw_read = ""
    if sqlite_file is not None:
        con = sqlite3.connect(sqlite_file, timeout=0.2)
        start = time.perf_counter()
        n = con.execute("SELECT count(*) FROM vfs_entries WHERE path > '/z/' AND path < '/z0' AND deleted_at IS NULL").fetchone()[0]
        raw_read = f"a plain read on another connection returned {n:,} live rows in {(time.perf_counter() - start) * 1000:.1f} ms"
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute("ROLLBACK")
            raw_write = "a writer that waits 200 ms began"
        except sqlite3.OperationalError as exc:
            raw_write = f"a writer that waits 200 ms was refused: {exc}"
        con.close()
        say("on another connection while the batch ran", f"{raw_read}; {raw_write}")
    await asyncio.gather(
        timed("read of another file", fs.read("/other/r.md", authority=SYSTEM)),
        timed("stat of another file", fs.stat("/other/r.md", authority=SYSTEM)),
        timed("write of another file", fs.write(path="/other/r.md", content="r2\n", authority=SYSTEM)),
        timed("move of another file", fs.move("/other/m.md", "/other/m2.md", authority=SYSTEM)),
        sample(),
    )
    outcome = await batch
    ended = ended_at[0]
    say("the batch", f"success {outcome.success}, ended at {ended:.0f} ms")
    for name in ("read of another file", "stat of another file", "write of another file", "move of another file"):
        ok = "answered" if finished.get(name + " ok") else f"refused {finished.get(name + ' kind')}"
        say(name, f"{ok} at {finished[name]:.0f} ms, {'before' if finished[name] < ended else 'after'} the batch ended")
    if pg:
        say("locks not granted, sampled every 50 ms from 150 ms", " | ".join(samples))


# ---------------------------------------------------------------------------
# 4. Two statements of the part on stand-in tables
# ---------------------------------------------------------------------------


async def standins(storage: Any, prefix: str, pg: bool) -> None:
    print("\n### 4. The record's paged read with `undoes`, and the stamp moved to a put-back vid\n")
    big = "BIGINT" if pg else "INTEGER"
    ident = "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    coll = ' COLLATE "C"' if pg else ""
    async with storage.engine.begin() as c:
        await c.execute(
            text(
                f"CREATE TABLE {prefix}p10_changes (id {ident}, life VARCHAR(26){coll} NOT NULL, turn_number {big} NOT NULL, "
                f"what VARCHAR(16) NOT NULL, entry_id VARCHAR(26) NOT NULL, path VARCHAR(1024) NOT NULL, "
                f"version_before {big}, version_after {big}, undoes {big})"
            )
        )
        await c.execute(text(f"CREATE INDEX {'' if pg else prefix}ix_p10_life ON {prefix}p10_changes (life, turn_number, id)"))
        rows = []
        for life, count in (("other", 100_000), ("ours", N)):
            for i in range(count):
                rows.append({"l": life, "t": 1 + i * 6 // count, "e": f"{i:026d}", "p": f"/w/f{i:05}.md"})
        for i in range(0, len(rows), 5_000):
            await c.execute(
                text(
                    f"INSERT INTO {prefix}p10_changes (life, turn_number, what, entry_id, path, version_before, version_after) "
                    "VALUES (:l, :t, 'written', :e, :p, 1, 2)"
                ),
                rows[i : i + 5_000],
            )
        if pg:
            await c.execute(text(f"ANALYZE {prefix}p10_changes"))
    page = (
        f"SELECT id, turn_number, what, entry_id, path, version_before, version_after, undoes FROM {prefix}p10_changes "
        "WHERE life = :l AND turn_number >= :n {keyset} ORDER BY turn_number DESC, id DESC LIMIT 5001"
    )
    statements = 0
    got = 0
    cursor: tuple[int, int] | None = None
    start = time.perf_counter()
    async with storage.engine.connect() as c:
        while True:
            keyset = "" if cursor is None else "AND (turn_number, id) < (:t, :i)"
            binds: dict[str, Any] = {"l": "ours", "n": 2}
            if cursor is not None:
                binds |= {"t": cursor[0], "i": cursor[1]}
            found = (await c.execute(text(page.format(keyset=keyset)), binds)).all()
            statements += 1
            got += min(len(found), 5000)
            if len(found) <= 5000:
                break
            cursor = (found[4999][1], found[4999][0])
        took = (time.perf_counter() - start) * 1000
        explain = "EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) " if pg else "EXPLAIN QUERY PLAN "
        plan = (await c.execute(text(explain + page.format(keyset="AND (turn_number, id) < (:t, :i)")), {"l": "ours", "n": 2, "t": 5, "i": 10**9})).all()
    say("the turns from 2 on of a life of 10,000 rows among 110,000, pages of 5,000", f"{got:,} rows in {statements} statements, {took:.0f} ms")
    say("a later page's plan", " / ".join(str(p[0] if pg else p[-1]).strip()[:160] for p in plan[:6]))

    async with storage.engine.begin() as c:
        await c.execute(
            text(
                f"CREATE TABLE {prefix}p10_stamps (session_key {big} NOT NULL, path VARCHAR(1024){coll} NOT NULL, turn_number {big} NOT NULL, "
                "vid VARCHAR(20), request_key VARCHAR(255), held VARCHAR(20), PRIMARY KEY (session_key, path, turn_number))"
                + ("" if pg else " WITHOUT ROWID")
            )
        )
        stamps = []
        for session in (1, 2):
            for i in range(50_000):
                stamps.append({"k": session, "p": f"/w/f{i:05}.md", "t": 1 + (i % 3), "v": f"old{i:017d}"})
        for i in range(0, len(stamps), 5_000):
            await c.execute(text(f"INSERT INTO {prefix}p10_stamps (session_key, path, turn_number, vid) VALUES (:k, :p, :t, :v)"), stamps[i : i + 5_000])
        await c.execute(text(f"UPDATE {prefix}p10_stamps SET vid = 'other' WHERE session_key = 1 AND path = '/w/f00001.md'"))
        if pg:
            await c.execute(text(f"ANALYZE {prefix}p10_stamps"))
    swaps = [(f"/w/f{i:05}.md", f"old{i:017d}", f"new{i:017d}") for i in range(N)]
    values = ", ".join(f"(:p{k}, :o{k}, :n{k})" for k in range(len(swaps)))
    binds = {"k": 1}
    for k, (p, o, n) in enumerate(swaps):
        binds |= {f"p{k}": p, f"o{k}": o, f"n{k}": n}
    refresh = (
        f"WITH v(path, old, new) AS (VALUES {values}) "
        f"UPDATE {prefix}p10_stamps AS s SET vid = v.new, request_key = NULL, held = NULL FROM v "
        "WHERE s.session_key = :k AND s.path = v.path AND s.vid = v.old "
        f"AND s.turn_number = (SELECT max(m.turn_number) FROM {prefix}p10_stamps m WHERE m.session_key = s.session_key AND m.path = s.path)"
    )
    async with storage.engine.begin() as c:
        start = time.perf_counter()
        changed = (await c.execute(text(refresh), binds)).rowcount
        took = (time.perf_counter() - start) * 1000
        explain = "EXPLAIN (COSTS OFF) " if pg else "EXPLAIN QUERY PLAN "
        plan = (await c.execute(text(explain + refresh), binds)).all()
        others = (await c.execute(text(f"SELECT count(*) FROM {prefix}p10_stamps WHERE session_key = 2 AND vid LIKE 'new%'"))).scalar_one()
        kept = (await c.execute(text(f"SELECT vid FROM {prefix}p10_stamps WHERE session_key = 1 AND path = '/w/f00001.md'"))).scalar_one()
    say(
        f"one statement of {1 + 3 * len(swaps):,} binds moves the kept stamps of {N:,} put-back paths",
        f"{others_note(changed)} in {took:.0f} ms; another session's rows changed {others}; a path whose stamp held another vid kept `{kept}`",
    )
    say("its plan", " / ".join(str(p[0] if pg else p[-1]).strip()[:160] for p in plan[:8]))

    chunk = 8_000
    current = (
        f"SELECT s.path, s.turn_number, s.vid FROM {prefix}p10_stamps s WHERE s.session_key = :k AND s.path IN ({{marks}}) "
        f"AND s.turn_number = (SELECT max(m.turn_number) FROM {prefix}p10_stamps m WHERE m.session_key = s.session_key AND m.path = s.path)"
    )
    keyed = (
        f"UPDATE {prefix}p10_stamps SET vid = :new, request_key = NULL, held = NULL "
        "WHERE session_key = :k AND path = :p AND turn_number = :t AND vid = :old"
    )
    wanted = {p: (o, n) for p, o, n in swaps}
    async with storage.engine.begin() as c:
        await c.execute(text(f"UPDATE {prefix}p10_stamps SET vid = 'old' || substr(vid, 4) WHERE session_key = 1 AND vid LIKE 'new%'"))
        start = time.perf_counter()
        found: list[Any] = []
        statements = 0
        for i in range(0, len(swaps), chunk):
            part = [p for p, _, _ in swaps[i : i + chunk]]
            sql = current.format(marks=", ".join(f":p{k}" for k in range(len(part))))
            found += (await c.execute(text(sql), {"k": 1} | {f"p{k}": p for k, p in enumerate(part)})).all()
            statements += 1
        read_ms = (time.perf_counter() - start) * 1000
        sets = [{"k": 1, "p": p, "t": t, "old": v, "new": wanted[p][1]} for p, t, v in found if wanted[p][0] == v]
        start = time.perf_counter()
        await c.execute(text(keyed), sets)
        write_ms = (time.perf_counter() - start) * 1000
        explain = "EXPLAIN (COSTS OFF) " if pg else "EXPLAIN QUERY PLAN "
        sql = current.format(marks=", ".join(f":p{k}" for k in range(100)))
        plan = (await c.execute(text(explain + sql), {"k": 1} | {f"p{k}": swaps[k][0] for k in range(100)})).all()
        moved = (await c.execute(text(f"SELECT count(*) FROM {prefix}p10_stamps WHERE session_key = 1 AND vid LIKE 'new%'"))).scalar_one()
        kept = (await c.execute(text(f"SELECT vid FROM {prefix}p10_stamps WHERE session_key = 1 AND path = '/w/f00001.md'"))).scalar_one()
    say(
        f"the current stamps of {N:,} paths read in chunks of {chunk:,}, then one keyed update sent with {len(sets):,} parameter sets",
        f"{len(found):,} rows read in {statements} statements, {read_ms:.0f} ms; {moved:,} stamps moved in {write_ms:.0f} ms; "
        f"a path whose stamp held another vid kept `{kept}`",
    )
    say("the read's plan for 100 paths", " / ".join(str(p[0] if pg else p[-1]).strip()[:160] for p in plan[:4]))


def others_note(changed: int) -> str:
    return "the driver reports no row count" if changed < 0 else f"{changed:,} rows changed"


async def run(engine_name: str) -> None:
    pg = engine_name == "Postgres 16"
    print(f"\n## {engine_name}\n")
    with tempfile.TemporaryDirectory() as folder:
        fs, storage, prefix = await make(engine_name, folder)
        try:
            await facts(fs)
            await walk(fs, storage, prefix, pg)
            await waits(fs, storage, prefix, pg, None if pg else str(FilePath(folder) / "walk.db"))
            await standins(storage, prefix, pg)
        finally:
            await fs.close()
            await drop(engine_name)


async def main() -> None:
    print("# Part 10's probe: what a walk back sends and waits for, on each engine")
    for engine_name in ("SQLite file", "Postgres 16"):
        await run(engine_name)


if __name__ == "__main__":
    asyncio.run(main())
