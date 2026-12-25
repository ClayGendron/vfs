"""What first touch answers today over a store of another format or a damaged one, and who may be judged on it."""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as FsPath

from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.authority import Authority, Principal
from vfs.models.rows import SCHEMA_FORMAT_VERSION

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
REBUILT = (
    "CREATE TABLE m AS SELECT * FROM vfs_meta",
    "DROP TABLE vfs_meta",
    "ALTER TABLE m RENAME TO vfs_meta",
)
DAMAGE: dict[str, tuple[str, ...]] = {
    "one newer": (f"UPDATE vfs_meta SET schema_format_version = {SCHEMA_FORMAT_VERSION + 1}",),
    "one older": (f"UPDATE vfs_meta SET schema_format_version = {SCHEMA_FORMAT_VERSION - 1}",),
    "the text 'abc'": ("UPDATE vfs_meta SET schema_format_version = 'abc'",),
    "the text '45'": ("UPDATE vfs_meta SET schema_format_version = '45'",),
    "45.5": ("UPDATE vfs_meta SET schema_format_version = 45.5",),
    "a blob": ("UPDATE vfs_meta SET schema_format_version = x'00'",),
    "zero": ("UPDATE vfs_meta SET schema_format_version = 0",),
    "minus one": ("UPDATE vfs_meta SET schema_format_version = -1",),
    "null, the table rebuilt": (*REBUILT, "UPDATE vfs_meta SET schema_format_version = NULL"),
    "two rows, the table rebuilt": (*REBUILT, "INSERT INTO vfs_meta SELECT * FROM vfs_meta"),
    "no row, every other row there": ("DELETE FROM vfs_meta",),
    "no row, only a file left": (
        "DELETE FROM vfs_meta",
        "DELETE FROM vfs_index_state",
        "DELETE FROM vfs_lock",
        "DELETE FROM vfs_grants",
        "DELETE FROM vfs_rights_history",
        "DELETE FROM vfs_principal_revisions",
        "DELETE FROM vfs_entries WHERE path = '/'",
    ),
    "no row, and an entries table of another shape": (
        "DELETE FROM vfs_meta",
        "ALTER TABLE vfs_entries RENAME COLUMN everyone_level TO other",
    ),
    "no row, no entries table": ("DELETE FROM vfs_meta", "DROP TABLE vfs_entries"),
    "no number column": (*REBUILT, "ALTER TABLE vfs_meta DROP COLUMN schema_format_version"),
}


def shown(errors: list) -> str:
    return "; ".join(f"{e.kind.value} retryable={e.retryable} data={e.data}\n  {e.message[:230]}" for e in errors)


async def damaged(folder: str, name: str, statements: tuple[str, ...]) -> FsPath:
    file = FsPath(folder) / f"{abs(hash(name))}.db"
    storage = SQLiteStorage(path=str(file))
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/a.txt", content="a", authority=SYSTEM)).success
    await fs.close()
    with sqlite3.connect(file) as conn:
        for statement in statements:
            conn.execute(statement)
    conn.close()
    return file


async def main() -> None:
    print("# What a store of another format answers today\n\nSQLite, a file.\n\n## First touch\n")
    with tempfile.TemporaryDirectory() as folder:
        for name, statements in DAMAGE.items():
            file = await damaged(folder, name, statements)
            storage = SQLiteStorage(path=str(file))
            try:
                outcome = await storage.first_touch()
                print(f"- {name}: success={outcome.success} {shown(outcome.errors)}")
            except Exception as exc:
                print(f"- {name}: RAISED {type(exc).__name__}: {str(exc)[:160]}")
            await storage.close()

        print("\n## Who is judged where a store is older\n")
        old = DAMAGE["one older"]
        root = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(await damaged(folder, "root", old))))
        for label, who in (("the system actor", SYSTEM), ("ada", ADA), ("no authority", None)):
            try:
                answer = await root.install_extensions("/", authority=who)
                print(f"- the root is older, {label} calls install_extensions('/'): success={answer.success}")
            except Exception as exc:
                errors = getattr(exc, "errors", [])
                print(f"- the root is older, {label}: {type(exc).__name__}: {exc}\n  {shown(errors)}")
        try:
            await root.add_mount(SQLiteStorage(path=str(FsPath(folder) / "new.db")), "/data", authority=SYSTEM)
            print("- the root is older: add_mount at /data succeeds")
        except Exception as exc:
            print(f"- the root is older: add_mount raises {type(exc).__name__}: {exc}")
        await root.close()

        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(FsPath(folder) / "fine.db")))
        child = SQLiteStorage(path=str(await damaged(folder, "child", old)))
        await fs.add_mount(child, "/data", authority=SYSTEM)
        print("- a mounted store is older: add_mount succeeds")
        answer = await fs.install_extensions("/data", authority=ADA)
        print(f"- ada, judged by the root, calls install_extensions('/data'): success={answer.success}")
        answer = await fs.read("/data/a.txt", authority=ADA)
        print(f"- ada reads /data/a.txt: {shown(answer.errors)}")
        await fs.close()


asyncio.run(main())
