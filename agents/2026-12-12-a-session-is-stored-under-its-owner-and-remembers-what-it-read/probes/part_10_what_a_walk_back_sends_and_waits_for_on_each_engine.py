"""Part 10's facts: what a walk that puts a session's files back sends, how long each step batch holds what, and what waits.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_10_what_a_walk_back_sends_and_waits_for_on_each_engine.py

It runs on a SQLite file in a temporary directory and on the scratch Postgres 16, in a schema of its
own that it drops. Sixteen sections, each on both engines:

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

5. The order inside one ``delete(cascade=False)`` batch of a made directory and its files, the
   directory before and after them, held to the vid read before the batch and not held.
6. A directory the session restored: the members of its trash set read by the set's root before the
   restore, another caller's file made beneath it after, the range read of its live subtree by
   ``ix_vfs_entries_live_path``, and one ``delete(cascade=True)`` that names the directory and every
   live entry beneath it, each held to the vid read: served when nothing changed, refused when another
   caller made a file in a subdirectory or wrote a member after the read, and its statements for a
   subtree of 1,010 entries.
7. A restore and a move back into a directory another caller deleted.
8. An entry the session made and then removed: deleted as the root of its own set, deleted as a
   member of a directory's set, destroyed at its trash path, and what a restore of it meets.
9. A walk stopped by a race: a batch refused by a stale vid, the batch before it undone held to the
   vids it answered, the same undo when another caller wrote one of its files first, as one batch and
   one step a call, and the undo of a delete, a restore and a move.
10. Batches at the declared sizes, 250 entries and 10 moves, four of each, counted and timed.
11. A restore with ``to`` and a restore of a member directory: the rows of the set read by its root
    alone and by its root with the member directory's path range, what each restore brings back, a
    step that deletes at the restored path against a move back to where the deleted row stood followed
    by the delete there, the versions of the entries beneath across the move, and one held move back of
    a restored directory of 1,010 entries, counted and timed.
12. An undo step refused because an entry left before it stands at its path, and a restored
    directory's delete held to the vids read with its list against vids read after another caller
    wrote beneath it.
13. The undo of an entry the walk stepped twice, a holding name, a restore with ``to`` and a file
    moved and then written: each undo step held to the vid the walk's step on it answered, and to
    the vid the undo's step before it on the same entry answered.
14. The reads a restore's notes rest on: a member directory's entries by its set's root and its
    path range, with the read's plan as the table stands, with 10,000 more deleted rows in other
    sets, and after ``ANALYZE``; and how many rows of a set name the root itself.
15. The notes of 200 member directories of two sets, beside 10,000 deleted rows of other sets after
    ``ANALYZE``: one read a directory, one join of ``(root, low, high)`` values with a root in each
    row, the same join on the ``LIKE`` patterns of the generic floor, and on Postgres the values
    joined ``LATERAL`` to a select fenced by an ``OFFSET``; statements, rows and plans, and the
    restore of the 200 compared with the rows read.
16. Run alone, by passing ``16``, in a schema and a file of its own, for its size: on ``vfs_entries`` as
    the models build it, filled through the verbs with one deleted set of 20,400 member directories
    of 10 files beside 4,000 small sets and 50,000 live files, after ``ANALYZE``: the notes read of
    200 and of 10,000 member directories and ``restore(paths=)`` of as many, timed, on
    ``ix_vfs_entries_trash_root`` as declared, and again on an index on ``(trash_root_id, path)``
    partial on ``trash_root_id IS NOT NULL`` in its place, with the plans of every shape of read
    of a set by its root and, on Postgres, the sizes of that index whole and partial.

It is not a test: it asserts only its own set-up and is in no gate.
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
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


async def vid_of(fs: AsyncVirtualFileSystem, path: str) -> Any:
    return (await fs.stat(path, authority=SYSTEM)).rows[0].vid


async def live(fs: AsyncVirtualFileSystem, path: str) -> bool:
    return (await fs.stat(path, authority=SYSTEM)).success


async def body(fs: AsyncVirtualFileSystem, path: str) -> str:
    return (await fs.read(path, authority=SYSTEM)).rows[0].content


async def subtree(storage: Any, prefix: str, root: str) -> list[tuple[str, str]]:
    """The live entries beneath *root*: one range read of the live-path index, as the plan's read would be."""
    sql = text(
        f"SELECT path, entry_id FROM {prefix}vfs_entries WHERE deleted_at IS NULL AND path > :lo AND path < :hi ORDER BY path"
    )
    async with storage.engine.connect() as c:
        rows = (await c.execute(sql, {"lo": root + "/", "hi": root + "0"})).all()
    return [(str(r[0]), str(r[1])) for r in rows]


async def explain(storage: Any, prefix: str, pg: bool, sql: str, params: dict[str, Any]) -> str:
    head = "EXPLAIN " if pg else "EXPLAIN QUERY PLAN "
    async with storage.engine.connect() as c:
        plan = (await c.execute(text(head + sql), params)).all()
    return " / ".join(str(p[0] if pg else p[-1]).strip()[:120] for p in plan[:3])


async def sets_of(storage: Any, prefix: str, paths: list[str]) -> str:
    """Each named row's deleted state and the root of its trash set: whether it is its own root."""
    sql = text(f"SELECT path, entry_id, deleted_at IS NOT NULL, trash_root_id FROM {prefix}vfs_entries WHERE path = :p ORDER BY id")
    out = []
    async with storage.engine.connect() as c:
        for p in paths:
            for r in (await c.execute(sql, {"p": p})).all():
                state = "live" if not r[2] else ("deleted, root of its own set" if r[3] == r[1] else "deleted, a member of another root's set")
                out.append(f"`{p}` {state}")
    return "; ".join(out) or "no row"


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


# ---------------------------------------------------------------------------
# 5. The order of one delete batch, and a made directory held to its vid
# ---------------------------------------------------------------------------


async def batch_order(fs: AsyncVirtualFileSystem) -> None:
    print("\n### 5. The order inside one delete batch, and a made directory held to its vid\n")
    for root, order, hold in (("/p1", "the files, then the directory", True), ("/p2", "the directory, then the files", True), ("/p3", "the files, then the directory", False)):
        await fs.write(entries=[Entry(path=f"{root}/a", content="a\n"), Entry(path=f"{root}/b", content="b\n")], parents=True, authority=SYSTEM)
        st = await fs.stat(paths=[root, f"{root}/a", f"{root}/b"], authority=SYSTEM)
        vids = {str(r.path): r.vid for r in st.rows}
        paths = [f"{root}/b", f"{root}/a", root] if order.startswith("the files") else [root, f"{root}/b", f"{root}/a"]
        held = {p: vids[p] for p in paths if hold or p != root}
        r = await fs.delete(paths=paths, cascade=False, if_vids=held, authority=SYSTEM)
        say(f"`delete(cascade=False)` of {order}, the directory {'held to the vid read before the batch' if hold else 'not held'}", told(r))


# ---------------------------------------------------------------------------
# 6. A directory the session restored: the members, the range read, and one delete that names them all
# ---------------------------------------------------------------------------


async def restored_directory(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, pg: bool, counter: Counter) -> None:
    print("\n### 6. A directory the session restored, another caller's entry beneath it, and one delete held to every vid beneath\n")
    files = ["/r/d/g.txt", "/r/d/sub/f1.txt", "/r/d/sub/f2.txt", "/r/d/sub/deep/f3.txt"]
    await fs.write(entries=[Entry(path=p, content=f"{p}\n") for p in files], parents=True, authority=SYSTEM)
    await fs.delete("/r/d", authority=SYSTEM)
    members_sql = (
        f"SELECT m.entry_id, m.path, m.kind, m.version FROM {prefix}vfs_entries m "
        f"JOIN {prefix}vfs_entries r ON m.trash_root_id = r.entry_id WHERE r.path = :p AND r.deleted_at IS NOT NULL AND m.entry_id <> r.entry_id"
    )
    async with storage.engine.connect() as c:
        counter.take()[0]
        members = (await c.execute(text(members_sql), {"p": "/r/d"})).all()
        sent = counter.take()[0]
        root_id = (await c.execute(text(f"SELECT entry_id FROM {prefix}vfs_entries WHERE path = '/r/d'"))).scalar_one()
    say("the members of `/r/d`'s trash set, read before the restore by the set's root", f"{len(members)} rows in {sent} statement")
    say("its plan", await explain(storage, prefix, pg, f"SELECT entry_id, path, kind, version FROM {prefix}vfs_entries WHERE trash_root_id = :r", {"r": str(root_id)}))
    say("the session restores `/r/d`", told(await fs.restore("/r/d", authority=SYSTEM)))
    say("the members' versions after the restore", ", ".join(f"`{m[1]}` v{m[3]}" for m in members))
    await fs.write(path="/r/d/sub/deep/other.txt", content="another caller's\n", authority=SYSTEM)
    say("another caller writes `/r/d/sub/deep/other.txt`; `/r/d`'s version then", (await fs.stat("/r/d", authority=SYSTEM)).rows[0].version)
    counter.take()[0]
    beneath = await subtree(storage, prefix, "/r/d")
    sent = counter.take()[0]
    known = {str(m[0]) for m in members}
    strangers = [p for p, e in beneath if e not in known]
    say("the range read of `/r/d`'s live subtree", f"{len(beneath)} entries in {sent} statement; not among the restore's members: {strangers}")
    say("its plan", await explain(storage, prefix, pg, f"SELECT path, entry_id FROM {prefix}vfs_entries WHERE deleted_at IS NULL AND path > :lo AND path < :hi ORDER BY path", {"lo": "/r/d/", "hi": "/r/d0"}))

    # The clean case: one delete naming the directory and every live entry beneath it, each held to the vid read.
    await fs.write(entries=[Entry(path=p.replace("/r/", "/s/"), content=f"{p}\n") for p in files], parents=True, authority=SYSTEM)
    await fs.delete("/s/d", authority=SYSTEM)
    await fs.restore("/s/d", authority=SYSTEM)
    names = ["/s/d", *[p for p, _ in await subtree(storage, prefix, "/s/d")]]
    vids = {str(r.path): r.vid for r in (await fs.stat(paths=names, authority=SYSTEM)).rows}
    counter.take()[0]
    r = await fs.delete(paths=names, cascade=True, if_vids=vids, authority=SYSTEM)
    say(f"one `delete(cascade=True)` naming `/s/d` and its {len(names) - 1} live entries, each held to the vid read, nothing changed since", f"{told(r)}; {counter.take()[0]} statements")
    back = await fs.restore("/s/d", authority=SYSTEM)
    say("a restore of `/s/d` then brings back", f"{told(back)}; `/s/d/sub/deep/f3.txt` live: {await live(fs, '/s/d/sub/deep/f3.txt')}")

    # The race: the vids are read, then another caller writes beneath a subdirectory or writes a member.
    for label, rival in (
        ("makes `/s/d/sub/deep/late.txt`", lambda: fs.write(path="/s/d/sub/deep/late.txt", content="late\n", authority=SYSTEM)),
        ("writes the member `/s/d/sub/f1.txt`", lambda: fs.write(path="/s/d/sub/f1.txt", content="theirs\n", authority=SYSTEM)),
    ):
        names = ["/s/d", *[p for p, _ in await subtree(storage, prefix, "/s/d")]]
        vids = {str(r.path): r.vid for r in (await fs.stat(paths=names, authority=SYSTEM)).rows}
        await rival()
        r = await fs.delete(paths=names, cascade=True, if_vids=vids, authority=SYSTEM)
        say(f"the vids read, then another caller {label}; the same delete", f"{told(r)}; `/s/d` live: {await live(fs, '/s/d')}")
        if "late" in label:
            await fs.delete("/s/d/sub/deep/late.txt", authority=SYSTEM)

    # A batch of 1,000 entries beneath one restored directory, named and held in one delete.
    await fs.write(entries=[Entry(path=f"/big/d/s{i % 10}/f{i:04}.txt", content="x\n") for i in range(1000)], parents=True, authority=SYSTEM)
    await fs.delete("/big/d", authority=SYSTEM)
    await fs.restore("/big/d", authority=SYSTEM)
    counter.take()[0]
    names = ["/big/d", *[p for p, _ in await subtree(storage, prefix, "/big/d")]]
    read_sent = counter.take()[0]
    vids = {str(r.path): r.vid for r in (await fs.stat(paths=names, authority=SYSTEM)).rows}
    counter.take()[0]
    t = time.perf_counter()
    r = await fs.delete(paths=names, cascade=True, if_vids=vids, authority=SYSTEM)
    ms = (time.perf_counter() - t) * 1000
    say(f"one delete naming `/big/d` and its {len(names) - 1} live entries, each held", f"{told(r)}; the range read {read_sent} statement, the delete {counter.take()[0]} statements, {ms:.0f} ms")


# ---------------------------------------------------------------------------
# 7. A restore and a move back whose parent another caller deleted
# ---------------------------------------------------------------------------


async def parents_gone(fs: AsyncVirtualFileSystem) -> None:
    print("\n### 7. A restore and a move back into a directory another caller deleted\n")
    await fs.write(path="/a7/x.txt", content="x\n", parents=True, authority=SYSTEM)
    await fs.write(path="/a7/keep.txt", content="k\n", authority=SYSTEM)
    await fs.delete("/a7/x.txt", authority=SYSTEM)
    await fs.delete("/a7", authority=SYSTEM)
    v = await vid_of(fs, "/.vfs/trash/a7/x.txt")
    say("the session deleted `/a7/x.txt`, another caller then `/a7`; a restore held to the session's deleted row", told(await fs.restore("/a7/x.txt", if_vid=v, authority=SYSTEM)))
    await fs.write(path="/b7/y.txt", content="y\n", parents=True, authority=SYSTEM)
    await fs.mkdir("/c7", authority=SYSTEM)
    await fs.move("/b7/y.txt", "/c7/y.txt", authority=SYSTEM)
    await fs.delete("/b7", authority=SYSTEM)
    v = await vid_of(fs, "/c7/y.txt")
    say("the session moved `/b7/y.txt` to `/c7/y.txt`, another caller deleted `/b7`; the move back held to its vid", told(await fs.move("/c7/y.txt", "/b7/y.txt", if_vid=v, authority=SYSTEM)))
    say("`/b7` as a stat of its path answers", "live" if await live(fs, "/b7") else "not found")


# ---------------------------------------------------------------------------
# 8. An entry the session made and then removed
# ---------------------------------------------------------------------------


async def made_and_removed(fs: AsyncVirtualFileSystem, storage: Any, prefix: str) -> None:
    print("\n### 8. An entry the session made and then removed\n")
    await fs.write(path="/m8/tmp.txt", content="scratch\n", parents=True, authority=SYSTEM)
    await fs.delete("/m8/tmp.txt", authority=SYSTEM)
    say("made, then deleted", await sets_of(storage, prefix, ["/m8/tmp.txt"]))
    e1 = await vid_of(fs, "/.vfs/trash/m8/tmp.txt")
    await fs.write(path="/m8/tmp.txt", content="another caller's\n", authority=SYSTEM)
    say("a step-by-step undo's restore of it, held to its deleted vid, while another caller's file is live there", told(await fs.restore("/m8/tmp.txt", if_vid=e1, authority=SYSTEM)))
    await fs.delete("/m8/tmp.txt", authority=SYSTEM)
    say("the same after another caller deleted its file there", told(await fs.restore("/m8/tmp.txt", if_vid=e1, authority=SYSTEM)))
    await fs.write(path="/m8/s2.txt", content="scratch\n", authority=SYSTEM)
    await fs.delete("/m8/s2.txt", authority=SYSTEM)
    say("made, deleted, then destroyed at its trash path, as the retention pass destroys beneath /tmp", told(await fs.destroy("/.vfs/trash/m8/s2.txt", authority=SYSTEM)))
    say("its rows then", await sets_of(storage, prefix, ["/m8/s2.txt"]))
    await fs.write(path="/n8/old.txt", content="was there\n", parents=True, authority=SYSTEM)
    await fs.write(path="/n8/made.txt", content="the session's\n", authority=SYSTEM)
    await fs.delete("/n8", authority=SYSTEM)
    say("a file made in a directory that is then deleted whole", await sets_of(storage, prefix, ["/n8/made.txt"]))
    await fs.restore("/n8", authority=SYSTEM)
    say("after a restore of the directory, the made file is live again", await live(fs, "/n8/made.txt"))


# ---------------------------------------------------------------------------
# 9. A walk stopped by a race, and the batches it sent undone, each held to the vid its own step answered
# ---------------------------------------------------------------------------


async def compensation(fs: AsyncVirtualFileSystem) -> None:
    print("\n### 9. A walk stopped by a race, and its sent batches undone held to the vids they answered\n")
    paths = [f"/c9/f{i}.txt" for i in range(6)]
    await fs.write(entries=[Entry(path=p, content=f"before {p}\n") for p in paths], parents=True, authority=SYSTEM)
    await fs.write(entries=[Entry(path=p, content=f"session {p}\n") for p in paths], authority=SYSTEM)
    vids = {str(r.path): r.vid for r in (await fs.stat(paths=paths, authority=SYSTEM)).rows}
    first = await fs.write(entries=[Entry(path=p, content=f"before {p}\n") for p in paths[:3]], if_vids={p: vids[p] for p in paths[:3]}, authority=SYSTEM)
    say("the walk's first batch puts three bodies back", told(first))
    await fs.write(path=paths[4], content="another caller's\n", authority=SYSTEM)
    second = await fs.write(entries=[Entry(path=p, content=f"before {p}\n") for p in paths[3:]], if_vids={p: vids[p] for p in paths[3:]}, authority=SYSTEM)
    say("another caller writes `/c9/f4.txt`; the second batch", f"{told(second)}; `/c9/f3.txt` reads {await body(fs, paths[3])!r}")
    answered = {str(r.path): r.vid for r in first.rows}
    back = await fs.write(entries=[Entry(path=p, content=f"session {p}\n") for p in paths[:3]], if_vids={p: answered[p] for p in paths[:3]}, authority=SYSTEM)
    say("the first batch undone, the session's bodies held to the vids it answered", f"{told(back)}; `/c9/f0.txt` reads {await body(fs, paths[0])!r}")

    # A further race on the undo: one file of the sent batch is written by another caller before the undo.
    first = await fs.write(entries=[Entry(path=p, content=f"before {p}\n") for p in paths[:3]], if_vids={p: r.vid for p, r in zip(paths[:3], back.rows, strict=True)}, authority=SYSTEM)
    answered = {str(r.path): r.vid for r in first.rows}
    await fs.write(path=paths[1], content="another caller's again\n", authority=SYSTEM)
    undo = await fs.write(entries=[Entry(path=p, content=f"session {p}\n") for p in paths[:3]], if_vids={p: answered[p] for p in paths[:3]}, authority=SYSTEM)
    say("a batch put back, then another caller writes `/c9/f1.txt`, then its undo as one batch", told(undo))
    one_by_one = [await fs.write(path=p, content=f"session {p}\n", if_vid=answered[p], authority=SYSTEM) for p in paths[:3]]
    say("the same undo sent one step a call", " | ".join(told(o) for o in one_by_one))

    # The other verbs' undo: a delete undone by a restore, a restore by a delete, a move by a move.
    await fs.write(entries=[Entry(path=f"/c9/m{i}.txt", content="made\n") for i in range(2)], authority=SYSTEM)
    mv = {str(r.path): r.vid for r in (await fs.stat(paths=["/c9/m0.txt", "/c9/m1.txt"], authority=SYSTEM)).rows}
    gone = await fs.delete(paths=["/c9/m0.txt", "/c9/m1.txt"], if_vids=mv, authority=SYSTEM)
    trashed = (await fs.stat(paths=["/.vfs/trash/c9/m0.txt", "/.vfs/trash/c9/m1.txt"], authority=SYSTEM)).rows
    trash = {str(r.path).removeprefix("/.vfs/trash"): r for r in trashed}
    say("the walk's delete answers", told(gone))
    say("the trash view of the rows it left", ", ".join(f"`{r.path}` v{r.version}" for r in trashed))
    say("the delete's answered vids equal the trash view's", all(r.vid == trash[str(r.path)].vid for r in gone.rows))
    tried = await fs.restore(paths=["/c9/m0.txt", "/c9/m1.txt"], if_vids={str(r.path): r.vid for r in gone.rows}, authority=SYSTEM)
    say("its undo, a restore held to the vids the delete answered", told(tried))
    came = await fs.restore(paths=["/c9/m0.txt", "/c9/m1.txt"], if_vids={p: r.vid for p, r in trash.items()}, authority=SYSTEM)
    say("its undo, a restore held to the trash view's vids, read by one stat of the trash paths", told(came))
    again = await fs.delete(paths=["/c9/m0.txt", "/c9/m1.txt"], if_vids={str(r.path): r.vid for r in came.rows}, authority=SYSTEM)
    say("a restore's undo, a delete held to the vids the restore answered", told(again))
    await fs.write(path="/c9/x.txt", content="x\n", authority=SYSTEM)
    moved = await fs.move("/c9/x.txt", "/c9/y.txt", if_vid=await vid_of(fs, "/c9/x.txt"), authority=SYSTEM)
    say("a move back", told(moved))
    say("undone by a move held to the vid it answered", told(await fs.move("/c9/y.txt", "/c9/x.txt", if_vid=moved.rows[0].vid, authority=SYSTEM)))


# ---------------------------------------------------------------------------
# 10. The holds at the declared batch sizes, 250 and 10
# ---------------------------------------------------------------------------


async def holds(fs: AsyncVirtualFileSystem, counter: Counter) -> None:
    print("\n### 10. Batches at the declared sizes, 250 entries and 10 moves, four of each\n")
    paths = [f"/h10/f{i:04}.md" for i in range(1000)]
    await fs.write(entries=[Entry(path=p, content=f"before {p}\n") for p in paths], parents=True, authority=SYSTEM)
    await fs.write(entries=[Entry(path=p, content=f"after {p}\n") for p in paths], authority=SYSTEM)

    async def run(label: str, calls: list[Any]) -> None:
        ms, st, bad = [], [], 0
        for call in calls:
            counter.take()[0]
            t = time.perf_counter()
            o = await call()
            ms.append((time.perf_counter() - t) * 1000)
            st.append(counter.take()[0])
            bad += 0 if o.success else 1
        say(label, f"{min(st)} to {max(st)} statements, {min(ms):.0f} to {max(ms):.0f} ms, {bad} refused")

    chunks = [paths[i : i + 250] for i in range(0, 1000, 250)]
    vids = {str(r.path): r.vid for r in (await fs.stat(paths=paths, authority=SYSTEM)).rows}
    await run("`write` of 250 bodies held to vids", [lambda c=c: fs.write(entries=[Entry(path=p, content=f"before {p}\n") for p in c], if_vids={p: vids[p] for p in c}, authority=SYSTEM) for c in chunks])
    vids = {str(r.path): r.vid for r in (await fs.stat(paths=paths, authority=SYSTEM)).rows}
    await run("`delete` of 250 held", [lambda c=c: fs.delete(paths=c, if_vids={p: vids[p] for p in c}, authority=SYSTEM) for c in chunks])
    dead = {str(r.path).removeprefix("/.vfs/trash"): r.vid for r in (await fs.stat(paths=[f"/.vfs/trash{p}" for p in paths], authority=SYSTEM)).rows}
    await run("`restore` of 250 held", [lambda c=c: fs.restore(paths=c, if_vids={p: dead[p] for p in c}, authority=SYSTEM) for c in chunks])
    vids = {str(r.path): r.vid for r in (await fs.stat(paths=paths, authority=SYSTEM)).rows}
    await fs.mkdir("/h10b", authority=SYSTEM)
    small = [paths[i : i + 10] for i in range(0, 40, 10)]
    await run("`move` of 10 held", [lambda c=c: fs.move(moves=[(p, "/h10b/" + p[5:]) for p in c], if_vids={p: vids[p] for p in c}, authority=SYSTEM) for c in small])


# ---------------------------------------------------------------------------
# 11. The three ways a restore brings entries back beneath a directory, and the undo of each
# ---------------------------------------------------------------------------


async def rows_under(storage: Any, prefix: str, root: str) -> list[tuple[str, int, bool, str, str | None]]:
    """Every row at *root* or beneath it, live or deleted: path, version, deleted, entry id, set root."""
    sql = text(
        f"SELECT path, version, deleted_at IS NOT NULL, entry_id, trash_root_id FROM {prefix}vfs_entries "
        "WHERE path = :p OR (path > :lo AND path < :hi) ORDER BY path, id"
    )
    async with storage.engine.connect() as c:
        rows = (await c.execute(sql, {"p": root, "lo": root + "/", "hi": root + "0"})).all()
    return [(str(r[0]), int(r[1]), bool(r[2]), str(r[3]), None if r[4] is None else str(r[4])) for r in rows]


def shown(rows: list[tuple[str, int, bool, str, str | None]], names: dict[str, str]) -> str:
    out = []
    for path, version, deleted, entry_id, root in rows:
        name = names.setdefault(entry_id, f"e{len(names)}")
        where = "deleted" if deleted else "live"
        set_of = "" if root is None else f" in the set of {names.setdefault(root, f'e{len(names)}')}"
        out.append(f"`{path}` {name} v{version} {where}{set_of}")
    return "; ".join(out)


async def members_by(storage: Any, prefix: str, root: str, under: str | None) -> list[str]:
    """The rows of the trash set whose deleted root stands at *root*, by the root alone or with a directory's path range."""
    sql = (
        f"SELECT m.path FROM {prefix}vfs_entries m JOIN {prefix}vfs_entries r ON m.trash_root_id = r.entry_id "
        "WHERE r.path = :root AND r.deleted_at IS NOT NULL AND m.deleted_at IS NOT NULL"
    )
    params: dict[str, Any] = {"root": root}
    if under is not None:
        sql += " AND (m.path = :p OR (m.path > :lo AND m.path < :hi))"
        params.update({"p": under, "lo": under + "/", "hi": under + "0"})
    async with storage.engine.connect() as c:
        return sorted(str(r[0]) for r in (await c.execute(text(sql + " ORDER BY m.path"), params)).all())


async def other_restores(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, counter: Counter) -> None:
    print("\n### 11. A restore with `to` and a restore of a member directory: what each brings back, and the walk's step for each\n")
    names: dict[str, str] = {}
    await fs.write(entries=[Entry(path=p, content="y\n") for p in ("/k/e/g1", "/k/e/s/g2")], parents=True, authority=SYSTEM)
    await fs.delete("/k/e", authority=SYSTEM)
    before = await members_by(storage, prefix, "/k/e", None)
    say("`/k/e` deleted whole; its set's rows by its root", before)
    r = await fs.restore("/k/e", to="/k/e2", authority=SYSTEM)
    say("the session restores it with `to=\"/k/e2\"`", told(r))
    say("rows then", shown(await rows_under(storage, prefix, "/k/e") + await rows_under(storage, prefix, "/k/e2"), names))
    after = sorted(p.replace("/k/e/", "/k/e2/", 1) for p in before if p != "/k/e")
    beneath = [p for p, _ in await subtree(storage, prefix, "/k/e2")]
    say("the members read before it, at their paths after it, equal the live entries beneath `/k/e2`", after == beneath)
    await fs.write(entries=[Entry(path=p, content="y\n") for p in ("/k/f/g1", "/k/f/s/g2")], parents=True, authority=SYSTEM)
    await fs.delete("/k/f", authority=SYSTEM)
    await fs.restore("/k/f", to="/k/f2", authority=SYSTEM)
    wrong = await fs.delete("/k/f2", if_vid=await vid_of(fs, "/k/f2"), authority=SYSTEM)
    say("the same done at `/k/f`; a step that deletes at the restored path `/k/f2`", f"{told(wrong)}; trash at `/k/f2`: {await live(fs, '/.vfs/trash/k/f2')}, at `/k/f`: {await live(fs, '/.vfs/trash/k/f')}")
    say("a restore by `/k/f`, where it was deleted, then", told(await fs.restore("/k/f", authority=SYSTEM)))
    v = await vid_of(fs, "/k/e2")
    moved = await fs.move("/k/e2", "/k/e", if_vid=v, authority=SYSTEM)
    say("the walk's step for `/k/e2`: first a move from `/k/e2` back to the path the deleted row stood at, held to its vid", told(moved))
    say("rows then", shown(await rows_under(storage, prefix, "/k/e"), names))
    listed = ["/k/e", *[p for p, _ in await subtree(storage, prefix, "/k/e")]]
    vids = {str(x.path): x.vid for x in (await fs.stat(paths=listed, authority=SYSTEM)).rows}
    gone = await fs.delete(paths=listed, cascade=True, if_vids=vids, authority=SYSTEM)
    say("then the delete at `/k/e` naming it and every entry beneath, each held", told(gone))
    say("a restore by `/k/e` then brings back", f"{told(await fs.restore('/k/e', authority=SYSTEM))}; `/k/e/s/g2` live: {await live(fs, '/k/e/s/g2')}")

    names = {}
    await fs.write(entries=[Entry(path=p, content="x\n") for p in ("/k/d/s/f1", "/k/d/s/f2", "/k/d/g")], parents=True, authority=SYSTEM)
    await fs.delete("/k/d", authority=SYSTEM)
    await fs.mkdir("/k/d", authority=SYSTEM)
    say("`/k/d` deleted whole and a new `/k/d` made; the set's rows by its root alone", await members_by(storage, prefix, "/k/d", None))
    say("by its root and the range of `/k/d/s`", await members_by(storage, prefix, "/k/d", "/k/d/s"))
    r = await fs.restore("/k/d/s", authority=SYSTEM)
    say("the session restores the member directory `/k/d/s`", told(r))
    say("rows then", shown(await rows_under(storage, prefix, "/k/d"), names))
    listed = ["/k/d/s", *[p for p, _ in await subtree(storage, prefix, "/k/d/s")]]
    vids = {str(x.path): x.vid for x in (await fs.stat(paths=listed, authority=SYSTEM)).rows}
    gone = await fs.delete(paths=listed, cascade=True, if_vids=vids, authority=SYSTEM)
    say("the walk's step for it, a delete naming `/k/d/s` and what came back beneath it, each held", told(gone))
    say("rows then", shown(await rows_under(storage, prefix, "/k/d"), names))

    # A restored directory of 1,010 entries moved back to where its deleted row stood, in one held move.
    await fs.write(entries=[Entry(path=f"/bm/d/s{i % 10}/f{i:04}.txt", content="x\n") for i in range(1000)], parents=True, authority=SYSTEM)
    await fs.delete("/bm/d", authority=SYSTEM)
    await fs.restore("/bm/d", to="/bm/e", authority=SYSTEM)
    v = await vid_of(fs, "/bm/e")
    counter.take()
    t = time.perf_counter()
    r = await fs.move("/bm/e", "/bm/d", if_vid=v, authority=SYSTEM)
    ms = (time.perf_counter() - t) * 1000
    say("a directory of 1,010 entries restored with `to`, moved back in one held move", f"{told(r)}; {counter.take()[0]} statements, {ms:.0f} ms")


# ---------------------------------------------------------------------------
# 12. An undo blocked by an entry left before it, and which vids hold a restored directory's delete
# ---------------------------------------------------------------------------


async def undo_in_the_way(fs: AsyncVirtualFileSystem, storage: Any, prefix: str) -> None:
    print("\n### 12. An undo step blocked by an entry left before it, and the vids that hold a restored directory's delete\n")
    await fs.write(path="/y/p.txt", content="A\n", parents=True, authority=SYSTEM)
    await fs.move("/y/p.txt", "/y/q.txt", authority=SYSTEM)
    await fs.write(path="/y/p.txt", content="M, made by the session\n", authority=SYSTEM)
    deleted = await fs.delete("/y/p.txt", if_vid=await vid_of(fs, "/y/p.txt"), authority=SYSTEM)
    moved = await fs.move("/y/q.txt", "/y/p.txt", if_vid=await vid_of(fs, "/y/q.txt"), authority=SYSTEM)
    say("the session moved A from `/y/p.txt` to `/y/q.txt` and made M at `/y/p.txt`; the walk deletes M and moves A back", f"{told(deleted)} | {told(moved)}")
    await fs.write(path="/y/p.txt", content="another caller's edit of A\n", authority=SYSTEM)
    r = await fs.move("/y/p.txt", "/y/q.txt", if_vid=moved.rows[0].vid, authority=SYSTEM)
    say("another caller edits A; the undo's move of A, held to the vid the walk's move answered", told(r))
    r = await fs.restore("/y/p.txt", if_vid=await vid_of(fs, "/.vfs/trash/y/p.txt"), authority=SYSTEM)
    say("the undo's restore of M, held to its trash row's vid, though nobody changed M", told(r))

    files = ["/w/d/a.txt", "/w/d/s/b.txt", "/w/d/s/t/c.txt"]
    for label, vids_after in (("read with the list, before the write", False), ("read after the write", True)):
        await fs.write(entries=[Entry(path=p, content="x\n") for p in files], parents=True, authority=SYSTEM)
        await fs.delete("/w/d", authority=SYSTEM)
        await fs.restore("/w/d", authority=SYSTEM)
        listed = ["/w/d", *[p for p, _ in await subtree(storage, prefix, "/w/d")]]
        vids = {str(x.path): x.vid for x in (await fs.stat(paths=listed, authority=SYSTEM)).rows}
        await fs.write(path="/w/d/s/t/new.txt", content="another caller's\n", authority=SYSTEM)
        if vids_after:
            vids = {str(x.path): x.vid for x in (await fs.stat(paths=listed, authority=SYSTEM)).rows}
        r = await fs.delete(paths=listed, cascade=True, if_vids=vids, authority=SYSTEM)
        say(f"the list of `/w/d`'s entries read, another caller writes `/w/d/s/t/new.txt`, and the delete names the list held to vids {label}", f"{told(r)}; `new.txt` live: {await live(fs, '/w/d/s/t/new.txt')}")
        if not r.success:
            await fs.delete("/w/d", authority=SYSTEM)
        await fs.destroy("/.vfs/trash/w/d", authority=SYSTEM)


# ---------------------------------------------------------------------------
# 13. The undo of an entry the walk stepped twice, held step by step
# ---------------------------------------------------------------------------


async def stepped_twice(fs: AsyncVirtualFileSystem) -> None:
    print("\n### 13. The undo of an entry the walk stepped twice: each step held to the walk's answer, or to the undo's step before it\n")

    # A made file under a holding name: the walk moves it aside and deletes it there.
    await fs.write(path="/u13/m.txt", content="made\n", parents=True, authority=SYSTEM)
    hold = "/u13/m.txt.vfs-rewound-7"
    aside = await fs.move("/u13/m.txt", hold, if_vid=await vid_of(fs, "/u13/m.txt"), authority=SYSTEM)
    gone = await fs.delete(hold, if_vid=aside.rows[0].vid, authority=SYSTEM)
    say("a holding name: the walk's move aside and delete there", f"{told(aside)} | {told(gone)}")
    back = await fs.restore(hold, if_vid=await vid_of(fs, "/.vfs/trash" + hold), authority=SYSTEM)
    say("the undo's restore, held to the trash row's vid", told(back))
    say("the undo's move back, held to the vid the walk's move answered", told(await fs.move(hold, "/u13/m.txt", if_vid=aside.rows[0].vid, authority=SYSTEM)))
    say("the same, held to the vid the undo's restore answered", told(await fs.move(hold, "/u13/m.txt", if_vid=back.rows[0].vid, authority=SYSTEM)))

    # A directory restored with `to`: the walk moves it back and deletes it there.
    await fs.write(entries=[Entry(path=p, content="y\n") for p in ("/u13/e/g1", "/u13/e/s/g2")], parents=True, authority=SYSTEM)
    await fs.delete("/u13/e", authority=SYSTEM)
    await fs.restore("/u13/e", to="/u13/e2", authority=SYSTEM)
    moved = await fs.move("/u13/e2", "/u13/e", if_vid=await vid_of(fs, "/u13/e2"), authority=SYSTEM)
    listed = ["/u13/e", "/u13/e/g1", "/u13/e/s", "/u13/e/s/g2"]
    vids = {str(x.path): x.vid for x in (await fs.stat(paths=listed, authority=SYSTEM)).rows}
    gone = await fs.delete(paths=listed, cascade=True, if_vids=vids, authority=SYSTEM)
    say("a restore with `to`: the walk's move back and delete there", f"{told(moved)} | {told(gone)}")
    back = await fs.restore("/u13/e", if_vid=await vid_of(fs, "/.vfs/trash/u13/e"), authority=SYSTEM)
    say("the undo's restore, held to the trash row's vid", told(back))
    say("the undo's move to `/u13/e2`, held to the vid the walk's move answered", told(await fs.move("/u13/e", "/u13/e2", if_vid=moved.rows[0].vid, authority=SYSTEM)))
    r = await fs.move("/u13/e", "/u13/e2", if_vid=back.rows[0].vid, authority=SYSTEM)
    say("the same, held to the vid the undo's restore answered", f"{told(r)}; `/u13/e2/s/g2` live: {await live(fs, '/u13/e2/s/g2')}")

    # A file the session moved and then wrote: the walk writes its body back, then moves it back.
    await fs.write(path="/u13/x.txt", content="before\n", authority=SYSTEM)
    await fs.move("/u13/x.txt", "/u13/y.txt", authority=SYSTEM)
    await fs.write(path="/u13/y.txt", content="the session's\n", authority=SYSTEM)
    wrote = await fs.write(path="/u13/y.txt", content="before\n", if_vid=await vid_of(fs, "/u13/y.txt"), authority=SYSTEM)
    moved = await fs.move("/u13/y.txt", "/u13/x.txt", if_vid=wrote.rows[0].vid, authority=SYSTEM)
    say("a file moved and then written: the walk's write and move back", f"{told(wrote)} | {told(moved)}")
    again = await fs.move("/u13/x.txt", "/u13/y.txt", if_vid=moved.rows[0].vid, authority=SYSTEM)
    say("the undo's move, held to the vid the walk's move answered", told(again))
    say("the undo's write, held to the vid the walk's write answered", told(await fs.write(path="/u13/y.txt", content="the session's\n", if_vid=wrote.rows[0].vid, authority=SYSTEM)))
    r = await fs.write(path="/u13/y.txt", content="the session's\n", if_vid=again.rows[0].vid, authority=SYSTEM)
    say("the same, held to the vid the undo's move answered", f"{told(r)}; reads {await body(fs, '/u13/y.txt')!r}")


# ---------------------------------------------------------------------------
# 14. The reads a restore's notes rest on: a member directory's range, and the root in its own set
# ---------------------------------------------------------------------------


async def note_reads(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, pg: bool) -> None:
    print("\n### 14. The reads a restore's notes rest on: a member directory's entries, and the root in its own set\n")
    await fs.write(entries=[Entry(path=f"/n14/d/s{i % 10}/f{i:04}.txt", content="x\n") for i in range(1000)], parents=True, authority=SYSTEM)
    await fs.delete("/n14/d", authority=SYSTEM)
    async with storage.engine.connect() as c:
        root = (await c.execute(text(f"SELECT entry_id FROM {prefix}vfs_entries WHERE path = '/n14/d' AND deleted_at IS NOT NULL"))).scalar_one()
        in_set = (await c.execute(text(f"SELECT count(*) FROM {prefix}vfs_entries WHERE trash_root_id = :r"), {"r": root})).scalar_one()
        roots = (await c.execute(text(f"SELECT count(*) FROM {prefix}vfs_entries WHERE trash_root_id = :r AND entry_id = trash_root_id"), {"r": root})).scalar_one()
        sql = (
            f"SELECT entry_id, path, kind, version FROM {prefix}vfs_entries WHERE trash_root_id = :r "
            "AND path > :lo AND path < :hi AND deleted_at IS NOT NULL"
        )
        binds = {"r": root, "lo": "/n14/d/s3/", "hi": "/n14/d/s30"}
        beneath = len((await c.execute(text(sql), binds)).all())
    say("`/n14/d` deleted whole with 1,010 entries; rows read by its set's root", f"{in_set}, of which the root itself {roots}")
    say("a member directory's read, by the root and the range of `/n14/d/s3`", f"{beneath} rows")
    say("its plan on this mount's table as it stands", await explain(storage, prefix, pg, sql, binds))
    for k in range(5):
        await fs.write(entries=[Entry(path=f"/o14/{k}/f{i:04}.txt", content="x\n") for i in range(2000)], parents=True, authority=SYSTEM)
        await fs.delete(f"/o14/{k}", authority=SYSTEM)
    say("its plan with 10,000 more deleted rows in five other sets", await explain(storage, prefix, pg, sql, binds))
    async with storage.engine.begin() as c:
        await c.execute(text("ANALYZE"))
    say("and after `ANALYZE`", await explain(storage, prefix, pg, sql, binds))


# ---------------------------------------------------------------------------
# 15. The notes of many member directories: one read a directory against one join a chunk
# ---------------------------------------------------------------------------


async def member_reads(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, pg: bool, counter: Counter) -> None:
    print("\n### 15. The notes of 200 member directories of two sets: one read a directory, and one join of their values a chunk\n")
    for root in ("/q15/a", "/q15/b"):
        await fs.write(entries=[Entry(path=f"{root}/d{j:03}/f{i:02}.txt", content="x\n") for j in range(100) for i in range(25)], parents=True, authority=SYSTEM)
        await fs.delete(root, authority=SYSTEM)
        await fs.mkdir(root, authority=SYSTEM)
    for k in range(5):
        await fs.write(entries=[Entry(path=f"/q15/o{k}/f{i:04}.txt", content="x\n") for i in range(2000)], parents=True, authority=SYSTEM)
        await fs.delete(f"/q15/o{k}", authority=SYSTEM)
    async with storage.engine.begin() as c:
        await c.execute(text("ANALYZE"))
        roots = {p: (await c.execute(text(f"SELECT entry_id FROM {prefix}vfs_entries WHERE path = :p AND deleted_at IS NOT NULL"), {"p": p})).scalar_one() for p in ("/q15/a", "/q15/b")}
    dirs = [(roots[root], f"{root}/d{j:03}") for root in ("/q15/a", "/q15/b") for j in range(100)]
    t = f"{prefix}vfs_entries"
    cols = "e.entry_id, e.path, e.kind, e.version"
    one = f"SELECT {cols} FROM {t} e WHERE e.trash_root_id = :r AND e.path > :lo AND e.path < :hi AND e.deleted_at IS NOT NULL"
    vals = ", ".join(f"(:r{i}, :lo{i}, :hi{i})" for i in range(len(dirs)))
    join = f"WITH v(root, lo, hi) AS (VALUES {vals}) SELECT {cols} FROM v JOIN {t} e ON e.trash_root_id = v.root AND e.path > v.lo AND e.path < v.hi AND e.deleted_at IS NOT NULL"
    binds: dict[str, Any] = {}
    for i, (r, d) in enumerate(dirs):
        binds.update({f"r{i}": r, f"lo{i}": d + "/", f"hi{i}": d + "0"})
    pvals = ", ".join(f"(:r{i}, :pat{i})" for i in range(len(dirs)))
    like = f"WITH v(root, pat) AS (VALUES {pvals}) SELECT {cols} FROM v JOIN {t} e ON e.trash_root_id = v.root AND e.path LIKE v.pat ESCAPE '\\' AND e.deleted_at IS NOT NULL"
    lateral = (
        f"WITH v(root, lo, hi) AS (VALUES {vals}) SELECT m.* FROM v CROSS JOIN LATERAL (SELECT {cols} FROM {t} e "
        "WHERE e.trash_root_id = v.root AND e.path > v.lo AND e.path < v.hi AND e.deleted_at IS NOT NULL OFFSET :zero) AS m"
    )
    pbinds: dict[str, Any] = {}
    for i, (r, d) in enumerate(dirs):
        pbinds.update({f"r{i}": r, f"pat{i}": d.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"})
    results: dict[str, set[str]] = {}
    async with storage.engine.connect() as c:
        for label, run in (
            ("one read a directory", [(one, {"r": r, "lo": d + "/", "hi": d + "0"}) for r, d in dirs]),
            ("one join of `(root, low, high)` values, a root in each row", [(join, binds)]),
            ("the same join on `LIKE` patterns, the generic floor's form", [(like, pbinds)]),
            *([("the same values joined `LATERAL` to a select fenced by an `OFFSET` bound to 0", [(lateral, {**binds, "zero": 0})])] if pg else []),
        ):
            counter.take()
            start = time.perf_counter()
            got: set[str] = set()
            for sql, b in run:
                got.update(str(row[1]) for row in (await c.execute(text(sql), b)).all())
            ms = (time.perf_counter() - start) * 1000
            results[label] = got
            say(label, f"{len(got)} rows, {counter.take()[0]} statements, {ms:.0f} ms")
    say("every form returns the same rows", len({frozenset(v) for v in results.values()}) == 1)
    say("the join's plan", await full_plan(storage, pg, join, binds))
    say("the `LIKE` join's plan", await full_plan(storage, pg, like, pbinds))
    if pg:
        say("the `LATERAL` join's plan", await full_plan(storage, pg, lateral, {**binds, "zero": 0}))
    counter.take()
    r = await fs.restore(paths=[d for _, d in dirs], authority=SYSTEM)
    sent = counter.take()[0]
    back = {p for root in ("/q15/a", "/q15/b") for p, _ in await subtree(storage, prefix, root) if p.count("/") == 4}
    say("`restore(paths=)` of the 200 member directories", f"{'served' if r.success else told(r)} in {sent} statements; the files it brought back equal the rows read: {back == results['one read a directory']}")


async def full_plan(storage: Any, pg: bool, sql: str, params: dict[str, Any]) -> str:
    """Every line of a statement's plan, where ``explain`` keeps three."""
    head = "EXPLAIN " if pg else "EXPLAIN QUERY PLAN "
    async with storage.engine.connect() as c:
        plan = (await c.execute(text(head + sql), params)).all()
    return " / ".join(str(p[0] if pg else p[-1]).strip()[:110] for p in plan)


# ---------------------------------------------------------------------------
# 16. The index a member directory's read needs, on the real table at a large set
# ---------------------------------------------------------------------------

INDEX_SCHEMA = "part_10_index"
OLD_INDEX = "ix_vfs_entries_trash_root"
NEW_INDEX = "ix_vfs_entries_trash_root_path"


async def make_index_mount(engine_name: str, folder: str) -> tuple[AsyncVirtualFileSystem, Any, str]:
    """A mount of its own, so that section 16 can run beside the others on the same server."""
    if engine_name == "Postgres 16":
        admin = create_async_engine(URL)
        async with admin.begin() as c:
            await c.execute(text(f"DROP SCHEMA IF EXISTS {INDEX_SCHEMA} CASCADE"))
        await admin.dispose()
        storage: Any = PostgresStorage(url=URL, schema=INDEX_SCHEMA)
        return AsyncVirtualFileSystem(storage=storage), storage, f"{INDEX_SCHEMA}."
    storage = SQLiteStorage(path=FilePath(folder) / "index.db")
    return AsyncVirtualFileSystem(storage=storage), storage, ""


async def big_index(engine_name: str, dirs: int, files: int, small: int, live_rows: int, sizes: tuple[int, int]) -> None:
    pg = engine_name == "Postgres 16"
    print(f"\n## {engine_name}, section 16\n")
    print("### 16. The index a member directory's read needs, on `vfs_entries` itself, at one large set beside many small ones\n")
    with tempfile.TemporaryDirectory() as folder:
        fs, storage, prefix = await make_index_mount(engine_name, folder)
        counter = Counter()
        event.listen(storage.engine.sync_engine, "before_cursor_execute", counter)
        try:
            await index_body(fs, storage, prefix, pg, counter, dirs, files, small, live_rows, sizes)
        finally:
            event.remove(storage.engine.sync_engine, "before_cursor_execute", counter)
            await fs.close()
            if pg:
                admin = create_async_engine(URL)
                async with admin.begin() as c:
                    await c.execute(text(f"DROP SCHEMA IF EXISTS {INDEX_SCHEMA} CASCADE"))
                await admin.dispose()


async def index_body(fs: AsyncVirtualFileSystem, storage: Any, prefix: str, pg: bool, counter: Counter, dirs: int, files: int, small: int, live_rows: int, sizes: tuple[int, int]) -> None:
    t = f"{prefix}vfs_entries"
    start = time.perf_counter()
    big = [f"/L/d{j:05}/f{i}.txt" for j in range(dirs) for i in range(files)]
    for k in range(0, len(big), 10_000):
        await fs.write(entries=[Entry(path=p, content="x\n") for p in big[k : k + 10_000]], parents=True, authority=SYSTEM)
    others = [f"/s/{k:04}/f{i}.txt" for k in range(small) for i in range(4)]
    for k in range(0, len(others), 10_000):
        await fs.write(entries=[Entry(path=p, content="x\n") for p in others[k : k + 10_000]], parents=True, authority=SYSTEM)
    lives = [f"/live/{k // 1000:03}/f{k % 1000:03}.txt" for k in range(live_rows)]
    for k in range(0, len(lives), 10_000):
        await fs.write(entries=[Entry(path=p, content="x\n") for p in lives[k : k + 10_000]], parents=True, authority=SYSTEM)
    await fs.delete("/L", authority=SYSTEM)
    await fs.mkdir("/L", authority=SYSTEM)
    for k in range(small):
        await fs.delete(f"/s/{k:04}", authority=SYSTEM)
    async with storage.engine.begin() as c:
        await c.execute(text("ANALYZE"))
        total = (await c.execute(text(f"SELECT count(*), sum(CASE WHEN deleted_at IS NOT NULL THEN 1 ELSE 0 END) FROM {t}"))).one()
        root = (await c.execute(text(f"SELECT entry_id FROM {t} WHERE path = '/L' AND deleted_at IS NOT NULL"))).scalar_one()
        one = (await c.execute(text(f"SELECT entry_id FROM {t} WHERE path = '/s/0000' AND deleted_at IS NOT NULL"))).scalar_one()
        in_set = (await c.execute(text(f"SELECT count(*) FROM {t} WHERE trash_root_id = :r"), {"r": root})).scalar_one()
    say("the table, built through the verbs", f"{total[0]:,} rows, {total[1]:,} deleted; the large set {in_set:,} rows, {dirs:,} member directories of {files} files; {small:,} small sets of 5 rows; {(time.perf_counter() - start):.0f} s to build")

    cols = "e.entry_id, e.path, e.kind, e.version"
    member = [f"/L/d{j:05}" for j in range(dirs)]

    def notes_read(chosen: list[str]) -> tuple[str, dict[str, Any]]:
        vals = ", ".join(f"(:r{i}, :lo{i}, :hi{i})" for i in range(len(chosen)))
        binds: dict[str, Any] = {}
        for i, d in enumerate(chosen):
            binds.update({f"r{i}": root, f"lo{i}": d + "/", f"hi{i}": d + "0"})
        if pg:
            sql = (
                f"WITH v(root, lo, hi) AS (VALUES {vals}) SELECT m.* FROM v CROSS JOIN LATERAL (SELECT {cols} FROM {t} e "
                "WHERE e.trash_root_id = v.root AND e.path > v.lo AND e.path < v.hi AND e.deleted_at IS NOT NULL OFFSET :zero) AS m"
            )
            binds["zero"] = 0
        else:
            sql = f"WITH v(root, lo, hi) AS (VALUES {vals}) SELECT {cols} FROM v JOIN {t} e ON e.trash_root_id = v.root AND e.path > v.lo AND e.path < v.hi AND e.deleted_at IS NOT NULL"
        return sql, binds

    async def timed_read(label: str, chosen: list[str]) -> None:
        sql, binds = notes_read(chosen)
        async with storage.engine.connect() as c:
            if pg:
                await c.execute(text("SET statement_timeout = '300s'"))
            t0 = time.perf_counter()
            try:
                n = len((await c.execute(text(sql), binds)).all())
                say(label, f"{n:,} rows, {(time.perf_counter() - t0) * 1000:,.0f} ms")
            except Exception as exc:  # noqa: BLE001 - a deadline is the finding
                say(label, f"stopped after {(time.perf_counter() - t0):.0f} s: {type(exc).__name__}")
        say("its plan", await full_plan(storage, pg, *notes_read(chosen[:3])))

    async def timed_restore(label: str, chosen: list[str]) -> None:
        counter.take()
        t0 = time.perf_counter()
        try:
            r = await asyncio.wait_for(fs.restore(paths=chosen, authority=SYSTEM), timeout=600)
            ok = "served" if r.success else told(r)
            say(label, f"{ok}, {counter.take()[0]} statements, {(time.perf_counter() - t0) * 1000:,.0f} ms")
        except TimeoutError:
            say(label, f"stopped after {(time.perf_counter() - t0):.0f} s")

    small_n, large_n = sizes
    print("\n**With `ix_vfs_entries_trash_root (trash_root_id)`, as the models declare it:**\n")
    await timed_read(f"the notes read of {small_n:,} member directories", member[:small_n])
    await timed_read(f"the notes read of {large_n:,} member directories", member[:large_n])
    await timed_restore(f"`restore(paths=)` of {small_n:,} member directories", member[:small_n])
    await timed_restore(f"`restore(paths=)` of {large_n:,} more", member[small_n : small_n + large_n])
    rest = member[small_n + large_n :]

    async with storage.engine.begin() as c:
        await c.execute(text(f"DROP INDEX {prefix}{OLD_INDEX}"))
        if pg:
            await c.execute(text(f"CREATE INDEX ix_whole ON {t} (trash_root_id, path)"))
        await c.execute(text(f"CREATE INDEX {NEW_INDEX} ON {t} (trash_root_id, path) WHERE trash_root_id IS NOT NULL"))
        await c.execute(text("ANALYZE"))
        if pg:
            sizes_now = (await c.execute(text(
                f"SELECT pg_relation_size('{prefix}ix_whole'), pg_relation_size('{prefix}{NEW_INDEX}'), pg_relation_size('{t}')"
            ))).one()
            await c.execute(text(f"DROP INDEX {prefix}ix_whole"))
            say("the index's size on Postgres", f"whole {sizes_now[0] / 1e6:.1f} MB, partial on `trash_root_id IS NOT NULL` {sizes_now[1] / 1e6:.1f} MB, the table {sizes_now[2] / 1e6:.1f} MB")
        left = (await c.execute(text(f"SELECT count(*) FROM {t} WHERE trash_root_id = :r"), {"r": root})).scalar_one()
    print(f"\n**With `{NEW_INDEX} (trash_root_id, path) WHERE trash_root_id IS NOT NULL` in its place; the large set now {left:,} rows:**\n")
    await timed_read(f"the notes read of {small_n:,} member directories", rest[:small_n])
    await timed_read(f"the notes read of {large_n:,} member directories", rest[:large_n])
    shapes = {
        "the large set by its root (`destroy_plan`, `destroy_rows`)": (f"SELECT entry_id FROM {t} WHERE trash_root_id = :r", {"r": root}),
        "a small set by its root": (f"SELECT entry_id FROM {t} WHERE trash_root_id = :r", {"r": one}),
        "sets by a list of roots (`_restore_sets`, `destroy_expired_roots`), the large and a small": (f"SELECT entry_id FROM {t} WHERE trash_root_id IN (:r, :r2)", {"r": root, "r2": one}),
        "sets by a list of roots, a small one twice": (f"SELECT entry_id FROM {t} WHERE trash_root_id IN (:r, :r2)", {"r": one, "r2": one}),
        "members joined to their roots (`destroy_plan`)": (f"SELECT e.entry_id FROM {t} e JOIN {t} r ON e.trash_root_id = r.entry_id WHERE r.path = '/L' AND r.deleted_at IS NOT NULL", {}),
        "a set's rows beneath a path (`_plan_moved_restore`, `_restore_member_subtrees`, `subtrees`)": (
            f"SELECT entry_id FROM {t} WHERE trash_root_id = :r AND path > :lo AND path < :hi AND deleted_at IS NOT NULL", {"r": root, "lo": rest[0] + "/", "hi": rest[0] + "0"}),
    }
    for label, (sql, b) in shapes.items():
        say(f"plan of {label}", await full_plan(storage, pg, sql, b))
    await timed_restore(f"`restore(paths=)` of {small_n:,} member directories", rest[:small_n])
    await timed_restore(f"`restore(paths=)` of {large_n:,} more", rest[small_n : small_n + large_n])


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
            counter = Counter()
            event.listen(storage.engine.sync_engine, "before_cursor_execute", counter)
            await batch_order(fs)
            await restored_directory(fs, storage, prefix, pg, counter)
            await parents_gone(fs)
            await made_and_removed(fs, storage, prefix)
            await compensation(fs)
            await holds(fs, counter)
            await other_restores(fs, storage, prefix, counter)
            await undo_in_the_way(fs, storage, prefix)
            await stepped_twice(fs)
            await note_reads(fs, storage, prefix, pg)
            await member_reads(fs, storage, prefix, pg, counter)
            event.remove(storage.engine.sync_engine, "before_cursor_execute", counter)
        finally:
            await fs.close()
            await drop(engine_name)


async def main() -> None:
    print("# Part 10's probe: what a walk back sends and waits for, on each engine")
    for engine_name in ("SQLite file", "Postgres 16"):
        if sys.argv[1:] == ["16"]:
            await big_index(engine_name, 20_400, 10, 4_000, 50_000, (200, 10_000))
        else:
            await run(engine_name)


if __name__ == "__main__":
    asyncio.run(main())
