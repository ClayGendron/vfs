"""What a delete, a restore, a destroy and a replacing move leave in a SQLite mount today.

Run from the repository root:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_4_what_a_trash_change_leaves_today.py``

After each call the probe prints the rows of ``vfs_entries`` under ``/w`` with their tombstone columns, read
with ``sqlite3``. At the end it searches every text column of every table of the mount for the name of the
caller who made the trash changes.
"""

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path as FilePath

sys.path.insert(0, ".")

from tests.support.database_helpers import _url
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
DELETER = Authority.of(Principal("dora-the-deleter"))


def entries(database: sqlite3.Connection) -> str:
    rows = database.execute(
        "SELECT path, kind, owner_id, version, deleted_at IS NOT NULL, hex(entry_id) = hex(trash_root_id) "
        "FROM vfs_entries WHERE path LIKE '/w%' ORDER BY path, id"
    ).fetchall()
    lines = [
        f"   {path} {kind} owner={owner} v{version} deleted={bool(deleted)} own_root={bool(root) if deleted else '-'}"
        for path, kind, owner, version, deleted, root in rows
    ]
    return "\n".join(lines)


def tables_naming(database: sqlite3.Connection, name: str) -> list[str]:
    found = []
    tables = database.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'vfs_%'")
    for (table,) in tables.fetchall():
        for column in database.execute(f"PRAGMA table_info({table})").fetchall():
            hit = database.execute(f"SELECT count(*) FROM {table} WHERE CAST({column[1]} AS TEXT) = ?", (name,))
            if hit.fetchone()[0]:
                found.append(f"{table}.{column[1]}")
    return found


async def main() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        url = _url(FilePath(scratch))
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=url))
        for path in ("/w/a.md", "/w/b.md", "/w/dir/c.md", "/w/dir/d.md"):
            assert (await fs.write(path=path, content=path, parents=True, authority=ALICE)).success
        database = sqlite3.connect(url.split("///", 1)[1])
        print("four files written by alice:")
        print(entries(database))

        async def step(label: str, call: object) -> None:
            answer = await call  # type: ignore[misc]
            kinds = [f"{error.kind.value}/{error.severity.value}" for error in answer.errors]
            rows = [str(getattr(row, "path", row)) for row in getattr(answer, "rows", [])]
            print(f"{label}: success={answer.success} errors={kinds} rows={rows}")
            print(entries(database))

        await step("dora deletes /w/a.md", fs.delete(path="/w/a.md", authority=DELETER))
        await step("dora restores /w/a.md", fs.restore(path="/w/a.md", authority=DELETER))
        await step("dora deletes /w/a.md again", fs.delete(path="/w/a.md", authority=DELETER))
        await step("dora deletes /w/dir with what is beneath it", fs.delete(path="/w/dir", authority=DELETER))
        await step(
            "dora moves /w/b.md onto nothing, then alice writes /w/b.md again",
            fs.move(src="/w/b.md", dest="/w/moved.md", authority=DELETER),
        )
        assert (await fs.write(path="/w/b.md", content="second", authority=ALICE)).success
        await step(
            "dora moves /w/moved.md onto the live /w/b.md, replacing it",
            fs.move(src="/w/moved.md", dest="/w/b.md", replace=True, authority=DELETER),
        )
        await step("dora destroys /.vfs/trash/w/a.md", fs.destroy(path="/.vfs/trash/w/a.md", authority=DELETER))
        await step("dora destroys at the trash's head (retention)", fs.destroy(path="/.vfs/trash", authority=DELETER))
        print(f"tables and columns that hold the name 'dora-the-deleter': {tables_naming(database, 'dora-the-deleter')}")
        print(f"tables and columns that hold the name 'alice': {tables_naming(database, 'alice')}")
        await fs.close()


asyncio.run(main())
