"""Probe D: the ordering mark-with-the-row, file, record, with a stop at each step, and the repair that follows.

Run from the checkout: uv run python <this file>

A sketch of the design, not the build. A subclass of SQLiteStorage commits a mark with each changed row, then
brings the file on the disk to what the row holds, then writes its record and clears the mark in one commit.
A stop is an exception raised at a named point; "the next start" sweeps .vfs/tmp and settles the marks. After
each stop it prints what the mark, the row, the file and the record hold, runs the repair, prints them again,
and counts the files a second repair writes.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import tempfile
from contextvars import ContextVar

from sqlalchemy import BigInteger, Boolean, Column, MetaData, String, Table, delete, insert, select

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import Outcome
from vfs.storage.backends.sqlite import SQLiteStorage

WHO = Authority.of(Principal("ada"))
SYSTEM = Authority.system()
META = MetaData()
MARKS = Table("probe_pending", META, Column("path", String(1024), primary_key=True), sqlite_with_rowid=False)
RECORDS = Table(
    "probe_files",
    META,
    Column("path", String(1024), primary_key=True),
    Column("size", BigInteger),
    Column("mtime_ns", BigInteger),
    Column("inode", BigInteger),
    Column("executable", Boolean),
    Column("content_hash", String(64)),
    sqlite_with_rowid=False,
)
OWED: ContextVar[bool] = ContextVar("owed", default=False)
PREFIX = ".vfs-tmp-"


class Stop(Exception):
    """The process stopped here."""


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class Local(SQLiteStorage):
    def __init__(self, folder: str) -> None:
        self.folder = folder
        self.staging = os.path.join(folder, ".vfs", "tmp")
        os.makedirs(self.staging, exist_ok=True)
        super().__init__(path=os.path.join(folder, ".vfs", "storage.db"))
        self.stop_at: str | None = None
        self.before_rename = None
        self.files_written = 0
        self.files_removed = 0
        self.notes: list[str] = []

    def disk(self, path: str) -> str:
        return os.path.join(self.folder, path.lstrip("/"))

    def point(self, name: str) -> None:
        if self.stop_at == name:
            raise Stop(name)

    async def _mutate(self, op, fn, options, answer, keyed=None):
        if not OWED.get():
            return await super()._mutate(op, fn, options, answer, keyed)

        async def marked(session):
            result = await fn(session)
            if result.success:
                paths = [{"path": str(r.path)} for r in result.rows if r.status in ("created", "updated", "deleted")]
                if paths:
                    await session.execute(insert(MARKS).prefix_with("OR REPLACE"), paths)
            return result

        return await super()._mutate(op, marked, options, answer, keyed)

    async def write(self, **kwargs):
        token = OWED.set(True)
        try:
            answer = await super().write(**kwargs)
        finally:
            OWED.reset(token)
        if answer.success:
            self.point("after the commit")
            await self.settle()
        return answer

    async def delete(self, **kwargs):
        token = OWED.set(True)
        try:
            answer = await super().delete(**kwargs)
        finally:
            OWED.reset(token)
        if answer.success:
            self.point("after the commit")
            await self.settle()
        return answer

    async def settle(self) -> None:
        """Bring the file of every marked path to what its row holds, then record it and clear the mark."""
        marked = [row[0] for row in await self._rows("settle", lambda s: _all(s, select(MARKS.c.path)))]
        if not marked:
            return
        records = {r.path: r for r in await self._rows("settle", lambda s: _all(s, select(RECORDS).where(RECORDS.c.path.in_(marked))))}
        rows = {str(r.path): r for r in (await self.read(paths=[Path(p) for p in marked], authority=SYSTEM)).rows}
        done: list[dict] = []
        gone: list[str] = []
        for path in marked:
            target, record, row = self.disk(path), records.get(path), rows.get(path)
            try:
                found = os.lstat(target)
            except FileNotFoundError:
                found = None
            as_recorded = (found is None and record is None) or (
                found is not None and record is not None and (found.st_size, found.st_mtime_ns, found.st_ino) == (record.size, record.mtime_ns, record.inode)
            )
            if not as_recorded and found is not None:
                with open(target, "rb") as handle:
                    body = handle.read()
                if row is not None and sha(body) == row.content_hash:
                    self.notes.append(f"{path}: the file already holds the row's body; the record is written, no file")
                else:
                    await SQLiteStorage.write(self, entries=[Entry(path=path, content=body.decode())], authority=SYSTEM)
                    self.notes.append(f"{path}: the file was changed by another writer; it is kept and brought in")
                done.append(_record(path, found, sha(body)))
            elif row is None:
                if found is not None:
                    os.unlink(target)
                    self.files_removed += 1
                gone.append(path)
            elif record is not None and record.content_hash == row.content_hash:
                done.append(_record(path, found, row.content_hash))
            else:
                taken = self.replace(target, (row.content or "").encode())
                if taken is None:
                    continue
                done.append(_record(path, taken, row.content_hash))
        self.point("after the files")

        async def finish(session) -> Outcome:
            await session.execute(delete(RECORDS).where(RECORDS.c.path.in_(gone + [d["path"] for d in done])))
            if done:
                await session.execute(insert(RECORDS), done)
            await session.execute(delete(MARKS).where(MARKS.c.path.in_(gone + [d["path"] for d in done])))
            return Outcome(ops=("settle",))

        await self._execute_maintenance("settle", finish, Outcome)

    def replace(self, target: str, body: bytes) -> os.stat_result | None:
        temporary = os.path.join(self.staging, f"{PREFIX}{os.getpid()}-{self.files_written}")
        try:
            before = os.lstat(target)
        except FileNotFoundError:
            before = None
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        try:
            os.write(descriptor, body)
            os.fsync(descriptor)
            taken = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        self.point("after the temporary file")
        if self.before_rename is not None:
            self.before_rename(target)
        try:
            again = os.lstat(target)
        except FileNotFoundError:
            again = None
        if (again is None) != (before is None) or (again and before and (again.st_mtime_ns, again.st_ino, again.st_size) != (before.st_mtime_ns, before.st_ino, before.st_size)):
            os.unlink(temporary)
            self.notes.append("the target changed while the file was staged; nothing was renamed, and the mark stays")
            return None
        os.replace(temporary, target)
        self.files_written += 1
        return taken

    def sweep(self) -> int:
        names = os.listdir(self.staging)
        for name in names:
            os.unlink(os.path.join(self.staging, name))
        return len(names)


async def _all(session, statement):
    return (await session.execute(statement)).all()


def _record(path: str, st: os.stat_result, content_hash: str) -> dict:
    return {"path": path, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "inode": st.st_ino, "executable": bool(st.st_mode & 0o100), "content_hash": content_hash}


async def state(storage: Local, path: str) -> str:
    marks = await storage._rows("state", lambda s: _all(s, select(MARKS.c.path).where(MARKS.c.path == path)))
    record = await storage._rows("state", lambda s: _all(s, select(RECORDS.c.content_hash).where(RECORDS.c.path == path)))
    row = (await SQLiteStorage.read(storage, path=Path(path), authority=SYSTEM)).rows
    target = storage.disk(path)
    file = sha(open(target, "rb").read())[:6] if os.path.exists(target) else "none"
    return (
        f"mark={'yes' if marks else 'no'} row={row[0].content_hash[:6] if row else 'none'} file={file} "
        f"record={record[0][0][:6] if record else 'none'} temporary files={len(os.listdir(storage.staging))}"
    )


async def restart(storage: Local, path: str, label: str) -> None:
    """What the next start does: sweep the staging directory, then settle the marks. Then settle once more."""
    print(f"  after the stop:   {await state(storage, path)}")
    storage.stop_at, storage.before_rename, storage.notes = None, None, []
    swept = storage.sweep()
    before = storage.files_written, storage.files_removed
    await storage.settle()
    changed = storage.files_written - before[0], storage.files_removed - before[1]
    print(f"  after the repair: {await state(storage, path)}; swept {swept}, files written {changed[0]}, removed {changed[1]}")
    for note in storage.notes:
        print(f"    {note}")
    before = storage.files_written, storage.files_removed
    await storage.settle()
    print(f"  a second repair:  files written {storage.files_written - before[0]}, removed {storage.files_removed - before[1]}")


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        storage = Local(folder)
        await SQLiteStorage.write(storage, entries=[Entry(path="/warm.txt", content="warm")], authority=SYSTEM)

        async def tables(session) -> Outcome:
            await (await session.connection()).run_sync(META.create_all)
            return Outcome(ops=("settle",))

        await storage._execute_maintenance("settle", tables, Outcome)
        print(f"v1={sha(b'one')[:6]} v2={sha(b'two')[:6]} v3={sha(b'three')[:6]} another writer's={sha(b'by hand')[:6]}")

        print("# 0 no stop: write v1, then v2")
        await storage.write(entries=[Entry(path="/a.txt", content="one")], authority=WHO)
        await storage.write(entries=[Entry(path="/a.txt", content="two")], authority=WHO)
        print(f"  {await state(storage, '/a.txt')}; files written {storage.files_written}")

        for point in ("after the commit", "after the temporary file", "after the files"):
            print(f"# a write of v3 over v2, stopped {point}")
            await storage.write(entries=[Entry(path="/a.txt", content="two")], authority=WHO)
            storage.stop_at = point
            try:
                await storage.write(entries=[Entry(path="/a.txt", content="three")], authority=WHO)
            except Stop:
                pass
            await restart(storage, "/a.txt", point)
            await storage.write(entries=[Entry(path="/a.txt", content="two")], authority=WHO)

        print("# a write of v3 over v2, stopped after the commit, and another writer saves the file before the repair")
        storage.stop_at = "after the commit"
        try:
            await storage.write(entries=[Entry(path="/a.txt", content="three")], authority=WHO)
        except Stop:
            pass
        with open(storage.disk("/a.txt"), "w") as handle:
            handle.write("by hand")
        await restart(storage, "/a.txt", "both")
        versions = await storage._rows("v", lambda s: _all(s, select(storage._host.tables.versions)))
        print(f"    version rows kept in the database: {len(versions)}")

        print("# a write of v3, and another writer saves the file between the last look and the rename")
        await storage.write(entries=[Entry(path="/b.txt", content="two")], authority=WHO)

        def rival(target: str) -> None:
            with open(target, "w") as handle:
                handle.write("by hand")

        storage.before_rename = rival
        storage.notes = []
        answer = await storage.write(entries=[Entry(path="/b.txt", content="three")], authority=WHO)
        print(f"  the call answered success={answer.success}; {storage.notes}")
        await restart(storage, "/b.txt", "window")

        print("# a delete, stopped after the commit")
        await storage.write(entries=[Entry(path="/c.txt", content="two")], authority=WHO)
        storage.stop_at = "after the commit"
        try:
            await storage.delete(path=Path("/c.txt"), authority=WHO)
        except Stop:
            pass
        await restart(storage, "/c.txt", "delete")

        print("# a write of a new file, stopped after the commit")
        storage.stop_at = "after the commit"
        try:
            await storage.write(entries=[Entry(path="/d.txt", content="one")], authority=WHO)
        except Stop:
            pass
        await restart(storage, "/d.txt", "create")
        await storage.close()


asyncio.run(main())
