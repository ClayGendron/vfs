"""What each rights verb, and each trash verb, leaves in a SQLite mount today.

Run from the repository with the built environment:
    uv run --project <checkout> python <this file> <scratch directory>

It prints the grant and membership rows, the mount's revision and the commits each call makes,
and whether any table holds the name of the caller of a delete, a restore or a destroy.
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
from pathlib import Path as FilePath

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.sqlite import SQLiteStorage

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice-granter"))
CAROL = Authority.of(Principal("carol-deleter"))


def rows(db: FilePath, sql: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(db) as connection:
        return connection.execute(sql).fetchall()


def revision(db: FilePath) -> int:
    return int(rows(db, "SELECT grant_revision FROM vfs_meta")[0][0])


def grants(db: FilePath) -> list[tuple[object, ...]]:
    return rows(db, "SELECT principal_id, path_prefix, level, granted_by, revision FROM vfs_grants ORDER BY id")


async def main(scratch: FilePath) -> None:
    db = scratch / "probe.sqlite"
    db.unlink(missing_ok=True)
    storage = SQLiteStorage(path=db)
    commits: list[str] = []
    event.listen(storage._host.engine.sync_engine, "commit", lambda conn: commits.append("commit"))

    async def call(label: str, coro: object) -> None:
        before_rev, before_commits = revision(db), len(commits)
        result = await coro  # type: ignore[misc]
        kinds = [(e.kind, e.severity) for e in result.errors]
        print(f"{label}: success={result.success} errors={kinds} commits={len(commits) - before_commits} "
              f"revision {before_rev}->{revision(db)}")

    assert (await storage.first_touch()).success
    print("after first touch, grants:", grants(db))
    for directory in ("/eng", "/pub"):
        assert (await storage.mkdir(path=Path(directory), authority=SYSTEM)).success
    entries = [Entry(path=Path(f"/eng/f{n:04}.md"), content=f"body {n}") for n in range(2500)]
    written = await storage.write(entries=entries, authority=SYSTEM)
    assert written.success, written.errors[:2]

    print("\n-- 1. a grant made again at another level")
    await call("system grants alice read_write on /eng", storage.grant(
        path=Path("/eng"), principal="alice-granter", level="read_write", authority=SYSTEM))
    await call("system grants bob read on /eng", storage.grant(
        path=Path("/eng"), principal="bob", level="read", authority=SYSTEM))
    print("grants:", grants(db))
    await call("alice grants bob contribute on /eng", storage.grant(
        path=Path("/eng"), principal="bob", level="contribute", authority=ALICE))
    print("grants:", grants(db))
    await call("alice grants bob contribute again", storage.grant(
        path=Path("/eng"), principal="bob", level="contribute", authority=ALICE))
    print("grants:", grants(db))

    print("\n-- 2. a posture change over 2,500 rows")
    await call("system sets posture list on /eng", storage.set_posture(
        path=Path("/eng"), posture="list", authority=SYSTEM))
    print("grants:", grants(db))
    print("relabels pending:", rows(db, "SELECT * FROM vfs_relabels"))
    await call("system sets posture read on /eng", storage.set_posture(
        path=Path("/eng"), posture="read", authority=SYSTEM))
    print("grants:", grants(db))
    print("the transactions of one posture change, each with the writes it sent:")
    traced: list[list[str]] = []
    sync = storage._host.engine.sync_engine

    def begun(conn: object) -> None:
        traced.append([])

    def sent(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
        words = statement.split()
        if words and words[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
            target = words[2] if words[0].upper() in {"INSERT", "DELETE"} else words[1]
            if traced:
                traced[-1].append(f"{words[0].upper()} {target}")

    event.listen(sync, "begin", begun)
    event.listen(sync, "before_cursor_execute", sent)
    await call("system sets posture contribute on /eng", storage.set_posture(
        path=Path("/eng"), posture="contribute", authority=SYSTEM))
    event.remove(sync, "begin", begun)
    event.remove(sync, "before_cursor_execute", sent)
    for number, writes in enumerate(traced, 1):
        print(f"   transaction {number}: {writes}")

    print("\n-- 3. calls that change nothing")
    await call("revoke of a grant nobody holds", storage.revoke(
        path=Path("/eng"), principal="nobody", authority=SYSTEM))
    await call("add_member", storage.add_member(group="group:eng", member="bob", authority=SYSTEM))
    await call("add_member again", storage.add_member(group="group:eng", member="bob", authority=SYSTEM))
    print("memberships:", rows(db, "SELECT principal_id, group_id, granted_by FROM vfs_memberships"))
    await call("remove_member", storage.remove_member(group="group:eng", member="bob", authority=SYSTEM))
    await call("remove_member again", storage.remove_member(group="group:eng", member="bob", authority=SYSTEM))
    await call("a refused grant", storage.grant(
        path=Path("/eng"), principal="carol-deleter", level="read", authority=CAROL))
    await call("revoke bob", storage.revoke(path=Path("/eng"), principal="bob", authority=ALICE))
    print("grants:", grants(db))

    print("\n-- 4. delete, restore and destroy")
    target = Path("/pub/x.md")
    assert (await storage.write(entries=[Entry(path=target, content="x")], authority=SYSTEM)).success
    for label, coro in (
        ("delete", storage.delete(path=target, authority=CAROL)),
        ("restore", storage.restore(path=target, authority=CAROL)),
        ("delete again", storage.delete(path=target, authority=CAROL)),
        ("destroy", storage.destroy(path=Path("/.vfs/trash/pub/x.md"), authority=CAROL)),
    ):
        await call(f"carol {label}", coro)
        with sqlite3.connect(db) as connection:
            tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            named = []
            for table in tables:
                columns = [r[1] for r in connection.execute(f'PRAGMA table_info("{table}")')]
                for column in columns:
                    sql = f'SELECT count(*) FROM "{table}" WHERE CAST("{column}" AS TEXT) LIKE ?'
                    if connection.execute(sql, ("%carol-deleter%",)).fetchone()[0]:
                        named.append(f"{table}.{column}")
        print(f"   columns that name carol after the {label}: {named}")
    await storage.close()


if __name__ == "__main__":
    asyncio.run(main(FilePath(sys.argv[1])))
