"""Probe A: what one changing verb does on SQLiteStorage, and what a subclass can see and when.

Run from the checkout: uv run python <this file>
Counts statements and commits on the storage's own engine, prints the Change rows each verb answers
with, and reads the stored rows behind a delete, a restore, a move and a copy.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as OsPath

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.storage.backends.database import seams
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.sqlite import SQLiteStorage

WHO = Authority.of(Principal("ada"))


class Counter:
    def __init__(self, storage: SQLiteStorage) -> None:
        self.statements = 0
        self.commits = 0
        self.begins = 0
        self.mutation_commits = 0
        seams.install("mutate:before-commit", self._mutation_commit)
        sync = storage.engine.sync_engine
        event.listen(sync, "before_cursor_execute", self._statement)
        event.listen(sync, "commit", self._commit)
        event.listen(sync, "begin", self._begin)

    def _statement(self, _c, _cur, statement, *_rest) -> None:
        self.statements += 1

    def _commit(self, _c) -> None:
        self.commits += 1

    def _begin(self, _c) -> None:
        self.begins += 1

    async def _mutation_commit(self) -> None:
        self.mutation_commits += 1

    def take(self) -> str:
        out = f"statements={self.statements} mutation_commits={self.mutation_commits}"
        self.statements = self.commits = self.begins = self.mutation_commits = 0
        return out


class Seen(SQLiteStorage):
    """A subclass that only records what an override of a verb is handed, before and after the commit."""

    log: list[str] = []

    async def write(self, **kwargs):
        entries = kwargs["entries"]
        Seen.log.append(f"before super().write: {len(entries)} entries, body in hand={entries[0].content is not None}")
        result = await super().write(**kwargs)
        row = result.rows[0] if result.rows else None
        Seen.log.append(
            f"after super().write: success={result.success} rows={len(result.rows)} "
            f"first={None if row is None else (row.status, row.version, sorted(row.populated))} "
            f"errors={[e.kind.value if hasattr(e.kind, 'value') else e.kind for e in result.errors]}"
        )
        return result

    async def edit(self, **kwargs):
        result = await super().edit(**kwargs)
        row = result.rows[0] if result.rows else None
        Seen.log.append(
            f"after super().edit: success={result.success} "
            f"row fields={None if row is None else sorted(row.populated)} content on row={None if row is None else row.content}"
        )
        return result


def show(label: str, result, counter: Counter) -> None:
    kinds = [str(e.kind) for e in result.errors]
    rows = [
        (str(r.path), r.status, r.version, r.kind, (r.content_hash or "")[:8], r.executable)
        for r in result.rows[:4]
    ]
    print(f"{label}: success={result.success} {counter.take()} rows={len(result.rows)} {rows} errors={kinds}")


def stored(db: str, sql: str) -> list[tuple]:
    with sqlite3.connect(db) as conn:
        return conn.execute(sql).fetchall()


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = str(OsPath(tmp) / "storage.db")
        storage = Seen(path=db)
        fs = AsyncVirtualFileSystem(storage=storage)
        counter = Counter(storage)
        await fs.write(path="/warm.txt", content="warm", authority=WHO)
        counter.take()
        Seen.log.clear()

        print("== single-file verbs ==")
        created = await fs.write(path="/a.txt", content="one\n", authority=WHO)
        show("write create", created, counter)
        vid1 = created.rows[0].vid
        updated = await fs.write(path="/a.txt", content="two\n", authority=WHO)
        show("write overwrite", updated, counter)
        same = await fs.write(path="/a.txt", content="two\n", authority=WHO)
        show("write same body", same, counter)
        stale = await fs.write(path="/a.txt", content="three\n", if_vid=vid1, authority=WHO)
        show("write stale if_vid", stale, counter)
        print("   conflict data:", {k: str(v)[:12] for k, v in (stale.errors[0].data or {}).items()})
        edited = await fs.edit("/a.txt", old="two", new="TWO", authority=WHO)
        show("edit", edited, counter)
        chmod = await fs.chmod("/a.txt", executable=True, authority=WHO)
        show("chmod +x", chmod, counter)
        made = await fs.mkdir("/d", authority=WHO)
        show("mkdir", made, counter)
        moved = await fs.move("/a.txt", "/d/b.txt", authority=WHO)
        show("move", moved, counter)
        copied = await fs.copy("/d/b.txt", "/d/c.txt", authority=WHO)
        show("copy", copied, counter)
        print("   rows after move+copy (path, entry_id tail, version, executable):")
        for row in stored(db, "SELECT path, substr(entry_id,-6), version, executable FROM vfs_entries WHERE path LIKE '/d/%' ORDER BY path"):
            print("    ", row)
        deleted = await fs.delete("/d/b.txt", authority=WHO)
        show("delete", deleted, counter)
        print("   deleted row kept:", stored(db, "SELECT e.path, e.deleted_at IS NOT NULL, e.name_generation <> 0, e.executable, length(c.content) FROM vfs_entries e JOIN vfs_content c ON c.entry_id = e.entry_id WHERE e.path = '/d/b.txt'"))
        print("   version rows kept for it:", stored(db, "SELECT v.version_number, v.size_bytes FROM vfs_versions v JOIN vfs_entries e ON e.entry_id = v.entry_id WHERE e.path = '/d/b.txt' ORDER BY 1"))
        trash = await fs.read("/.vfs/trash/d/b.txt", authority=WHO)
        print("   read through the trash view:", trash.success, [r.content for r in trash.rows])
        restored = await fs.restore("/d/b.txt", authority=WHO)
        show("restore", restored, counter)
        print("   restored row:", stored(db, "SELECT path, deleted_at IS NULL, version, executable FROM vfs_entries WHERE path = '/d/b.txt'"))

        await fs.write([Entry(path=f"/tree/sub/f{i}.txt", content=f"{i}\n") for i in range(3)], parents=True, authority=WHO)
        counter.take()
        show("move a directory of 3 files", await fs.move("/tree", "/tree2", authority=WHO), counter)
        show("copy a directory of 3 files", await fs.copy("/tree2", "/tree3", authority=WHO), counter)
        show("delete a directory of 3 files", await fs.delete("/tree3", authority=WHO), counter)
        show("restore a directory of 3 files", await fs.restore("/tree3", authority=WHO), counter)

        print("== what an override of write/edit is handed ==")
        for line in Seen.log:
            print("  ", line)
        Seen.log.clear()

        print("== a request key sent twice ==")
        first = await fs.write(path="/k.txt", content="keyed\n", request_key="key-1", authority=WHO)
        show("keyed first", first, counter)
        second = await fs.write(path="/k.txt", content="keyed\n", request_key="key-1", authority=WHO)
        show("keyed resend", second, counter)
        for line in Seen.log:
            print("  ", line)
        Seen.log.clear()

        print("== a retry after a stale snapshot ==")
        calls = {"n": 0}

        async def rival() -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise StaleSnapshot("staged by the probe")

        with seams.installed("write:before-apply", rival):
            retried = await fs.write(path="/r.txt", content="retried\n", authority=WHO)
        show("write retried once", retried, counter)
        print(f"   body of the transaction ran {calls['n']} times; the override saw:")
        for line in Seen.log:
            print("  ", line)
        Seen.log.clear()

        print("== a 10,000-entry batch ==")
        batch = [Entry(path=f"/batch/d{i % 100:02d}/f{i:05d}.txt", content=f"file {i}\n") for i in range(10_000)]
        big = await fs.write(batch, parents=True, authority=WHO)
        show("write 10,000 creates", big, counter)
        batch2 = [Entry(path=f"/batch/d{i % 100:02d}/f{i:05d}.txt", content=f"file {i} v2\n") for i in range(10_000)]
        big2 = await fs.write(batch2, authority=WHO)
        show("write 10,000 overwrites", big2, counter)
        bad = [*batch2[:9_999], Entry(path="/batch/d00/f00000.txt/under-a-file.txt", content="x")]
        refused = await fs.write(bad, authority=WHO)
        show("write 9,999 good + 1 bad", refused, counter)
        gone = await fs.delete("/batch", authority=WHO)
        show("delete the directory of 10,000", gone, counter)
        back = await fs.restore("/batch", authority=WHO)
        show("restore it", back, counter)
        print("   traits:", dict(storage.traits()))
        await fs.close()


asyncio.run(main())
