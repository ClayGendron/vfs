"""Probe A: can a subclass of SQLiteStorage commit a mark of its own with a verb's change, and what does it see?

Run from the checkout: uv run python <this file>

A subclass overrides the one runner that commits, wraps the body it is handed, and inserts one row a changed
path into a side table on the same session, before the commit. A context variable set by the verb override
says which calls owe disk work; a call made past the override (as a pass over the folder would make it) sets none.
Counted on the storage's own engine: statements, and commits at the `mutate:before-commit` seam. The probe
never removes a mark, so "marked for the first time" is empty for a path an earlier call marked; the count
"on the mark table" says whether the call wrote one.
"""

from __future__ import annotations

import asyncio
import tempfile
from contextvars import ContextVar
from pathlib import Path as OsPath

from sqlalchemy import Column, MetaData, String, Table, event, insert, text

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.dialects import StaleSnapshot, chunked
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation

WHO = Authority.of(Principal("ada"))
SYSTEM = Authority.system()
MARKS = Table("probe_marks", MetaData(), Column("path", String(1024), primary_key=True), sqlite_with_rowid=False)
OWED: ContextVar[list[str] | None] = ContextVar("owed", default=None)
CHANGED = ("created", "updated", "deleted")


class Marked(SQLiteStorage):
    """Writes one mark a changed path inside the verb's own transaction."""

    wrapped_runs = 0

    async def _mutate(self, op, fn, options, answer, keyed=None):
        extra = OWED.get()
        if extra is None:
            return await super()._mutate(op, fn, options, answer, keyed)

        async def marked(session):
            Marked.wrapped_runs += 1
            result = await fn(session)
            if result.success:
                paths = sorted({str(r.path) for r in result.rows if r.status in CHANGED} | set(extra))
                for chunk in chunked(paths, 32_000):
                    await session.execute(insert(MARKS).prefix_with("OR REPLACE"), [{"path": p} for p in chunk])
            return result

        return await super()._mutate(op, marked, options, answer, keyed)

    async def write(self, **kwargs):
        token = OWED.set([])
        try:
            return await super().write(**kwargs)
        finally:
            OWED.reset(token)

    async def edit(self, **kwargs):
        token = OWED.set([])
        try:
            return await super().edit(**kwargs)
        finally:
            OWED.reset(token)

    async def delete(self, **kwargs):
        token = OWED.set([])
        try:
            return await super().delete(**kwargs)
        finally:
            OWED.reset(token)

    async def move(self, **kwargs):
        token = OWED.set([str(pair.src) for pair in kwargs["operations"]])
        try:
            return await super().move(**kwargs)
        finally:
            OWED.reset(token)


class Counter:
    def __init__(self, storage: SQLiteStorage) -> None:
        self.statements: list[str] = []
        self.commits = 0
        seams.install("mutate:before-commit", self._commit)
        event.listen(storage.engine.sync_engine, "before_cursor_execute", self._statement)

    def _statement(self, _c, _cur, statement, *_rest) -> None:
        self.statements.append(statement)

    async def _commit(self) -> None:
        self.commits += 1

    def take(self) -> str:
        marks = sum(1 for s in self.statements if "probe_marks" in s)
        out = f"statements={len(self.statements)} (on the mark table {marks}) commits={self.commits}"
        self.statements, self.commits = [], 0
        return out


SEEN: set[str] = set()


async def marks(storage: SQLiteStorage) -> list[str]:
    """The marks committed since the last look. Marks are never removed here, so a path marked twice shows once."""
    async with storage.engine.connect() as conn:
        found = {row[0] for row in await conn.execute(text("SELECT path FROM probe_marks"))}
    new = sorted(found - SEEN)
    SEEN.update(found)
    return new


async def show(label: str, result, counter: Counter, storage: SQLiteStorage) -> None:
    kinds = [str(e.kind) for e in result.errors]
    rows = [(str(r.path), r.status, r.kind) for r in result.rows[:6]]
    took = counter.take()
    found = await marks(storage)
    counter.take()
    shown = found if len(found) <= 6 else f"{len(found)} marks"
    print(f"{label}: success={result.success} {took} rows={len(result.rows)} {rows} errors={kinds}")
    print(f"    paths marked for the first time by it: {shown}")


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = str(OsPath(tmp) / "storage.db")
        storage = Marked(path=db)
        await storage.write(entries=[Entry(path="/warm.txt", content="warm")], authority=WHO)
        async with storage.engine.begin() as conn:
            await conn.run_sync(MARKS.metadata.create_all)
        counter = Counter(storage)
        await marks(storage)
        counter.take()

        print("== a mark is committed with the change, and only with a change ==")
        r = await storage.write(entries=[Entry(path="/a.txt", content="one\n")], authority=WHO)
        await show("write, a new file", r, counter, storage)
        r = await storage.write(entries=[Entry(path="/a.txt", content="two\n")], authority=WHO)
        await show("write, an overwrite", r, counter, storage)
        r = await storage.write(entries=[Entry(path="/a.txt", content="two\n")], authority=WHO)
        await show("write, the body it holds", r, counter, storage)
        r = await storage.write(entries=[Entry(path="/a.txt", content="x")], if_vids={Path("/a.txt"): "000000000000"}, authority=WHO)
        await show("write, a stale if_vid", r, counter, storage)
        r = await storage.write(entries=[Entry(path="/p/q/deep.txt", content="deep\n")], parents=True, authority=WHO)
        await show("write with parents, two directories missing", r, counter, storage)
        r = await storage.edit(path=Path("/a.txt"), edits=[EditOperation(old="two", new="TWO")], authority=WHO)
        await show("edit", r, counter, storage)
        r = await storage.move(operations=[ResolvedPair(Path("/a.txt"), Path("/p/b.txt"))], authority=WHO)
        await show("move of a file (the source comes from the arguments)", r, counter, storage)
        r = await storage.delete(path=Path("/p"), authority=WHO)
        await show("delete of a directory of 2 files and 1 directory", r, counter, storage)

        print("== a request key sent twice, and a retried attempt ==")
        entry = Entry(path="/k.txt", content="keyed\n")
        r = await storage.write(entries=[entry], request_key="key-000000000001", authority=WHO)
        await show("keyed, first", r, counter, storage)
        r = await storage.write(entries=[entry], request_key="key-000000000001", authority=WHO)
        await show("keyed, sent again", r, counter, storage)

        fired = False

        async def stale() -> None:
            nonlocal fired
            if not fired:
                fired = True
                raise StaleSnapshot("probe")

        Marked.wrapped_runs = 0
        with seams.installed("write:before-apply", stale):
            r = await storage.write(entries=[Entry(path="/r.txt", content="retry\n")], authority=WHO)
        print(f"    the wrapped body ran {Marked.wrapped_runs} times")
        await show("write retried once", r, counter, storage)

        print("== a call made past the override, as the pass over the folder makes it ==")
        r = await SQLiteStorage.write(storage, entries=[Entry(path="/from-disk.txt", content="disk\n")], authority=SYSTEM)
        await show("SQLiteStorage.write(storage, ...) by the system actor", r, counter, storage)

        print("== a batch of 10,000 ==")
        batch = [Entry(path=f"/batch/d{i % 100:02d}/f{i:05d}.txt", content=f"file {i}\n" * 20) for i in range(10_000)]
        r = await storage.write(entries=batch, parents=True, authority=WHO)
        await show("write 10,000 new files", r, counter, storage)
        batch = [Entry(path=f"/batch/d{i % 100:02d}/f{i:05d}.txt", content=f"FILE {i}\n" * 20) for i in range(10_000)]
        r = await storage.write(entries=batch, authority=WHO)
        await show("write 10,000 overwrites", r, counter, storage)

        print("== reading bodies back after the commit ==")
        r = await storage.read(path=Path("/k.txt"), authority=SYSTEM)
        print(f"read of one file: {counter.take()} content={r.rows[0].content!r} hash={r.rows[0].content_hash[:8]}")
        paths = [Path(f"/batch/d{i % 100:02d}/f{i:05d}.txt") for i in range(10_000)]
        r = await storage.read(paths=paths, authority=SYSTEM)
        size = sum(len(row.content or "") for row in r.rows)
        print(f"read of 10,000 files by path: {counter.take()} rows={len(r.rows)} characters={size}")
        r = await storage.stat(paths=paths, authority=SYSTEM)
        row = r.rows[0]
        print(f"stat of 10,000 files by path: {counter.take()} rows={len(r.rows)} fields={sorted(row.populated)}")
        seen, after, pages = 0, None, 0
        while True:
            page = await storage.tree(path=Path("/batch"), after=after, limit=2_000, authority=SYSTEM)
            pages += 1
            seen += len(page.rows)
            after = page.next_after
            if after is None:
                break
        print(f"tree of the directory in pages of 2,000: {counter.take()} pages={pages} rows={seen} fields={sorted(page.rows[0].populated)}")
        await storage.close()


asyncio.run(main())
