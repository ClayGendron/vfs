"""Probe E: the posture transaction written as multi-row statements cut by the storage's budgets.

Probe C wrote each posture with the single verb's own statements, five or six a posture. This sketch
writes the same rows with one statement a table a chunk, and checks the stored rows, the labels and
what a caller holds against the single verb run a posture at a time on a second database.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
import tempfile
import time
from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import delete, insert

sys.path.insert(0, ".")

from tests.support.statements import recorded  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import EVERYONE_NAME, Principal  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.results import Grant, Grants  # noqa: E402
from vfs.storage.backends.database import seams  # noqa: E402
from vfs.storage.backends.database.dialects import chunked, rows_per_statement  # noqa: E402
from vfs.storage.backends.database.membership import membership  # noqa: E402
from vfs.storage.backends.database.revision import stamp_principals  # noqa: E402
from vfs.storage.grants import LEVEL_RANK, level_at  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))


class Sketch(SQLiteStorage):
    async def set_postures(self, postures: Mapping[str, str]) -> Grants:
        host = self._host
        tables, profile = host.tables, host.profile
        wanted = dict(sorted(postures.items()))

        async def body(session, gate, who, revision) -> Grants:
            del gate
            paths = list(wanted)
            await stamp_principals(session, tables, [EVERYONE_NAME], revision)
            marks = [{"path_prefix": path, "revision": revision, "cursor": None} for path in paths]
            now = datetime.now(UTC)
            rows = [
                {"principal_id": EVERYONE_NAME, "path_prefix": path, "level": level, "granted_by": who.actor.sub,
                 "granted_at": now, "revision": revision}
                for path, level in wanted.items()
            ]
            for chunk in chunked(paths, host.membership_budget):
                await session.execute(delete(tables.relabels).where(membership(tables.relabels.c.path_prefix, chunk, profile)))
                await session.execute(
                    delete(tables.grants).where(
                        tables.grants.c.principal_id == EVERYONE_NAME, membership(tables.grants.c.path_prefix, chunk, profile)
                    )
                )
            for chunk in chunked(marks, rows_per_statement(host.parameter_budget, marks)):
                await session.execute(insert(tables.relabels), list(chunk))
            for chunk in chunked(rows, rows_per_statement(host.parameter_budget, rows)):
                await session.execute(insert(tables.grants), list(chunk))
            await seams.seam("posture:after-stamp")
            return Grants(ops=("set_posture",), grants=tuple(Grant.model_validate(row) for row in rows))

        landed = await self._grant_write("set_posture", SYSTEM, body)
        if not landed.success:
            return landed
        return await self._settled(landed)


def rows(database: str, sql: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


def stored(database: str) -> dict[str, str]:
    return dict(rows(database, "SELECT path_prefix, level FROM vfs_grants WHERE principal_id = '*' ORDER BY path_prefix"))


def labels(database: str) -> list[tuple]:
    return rows(database, "SELECT path, everyone_level FROM vfs_entries ORDER BY path, id")


def labels_agree(database: str) -> bool:
    postures = stored(database)
    return all(label == LEVEL_RANK[level_at(postures, path)] for path, label in labels(database))


async def seeded(folder: str, name: str, files: int) -> tuple[Sketch, str]:
    database = os.path.join(folder, name)
    storage = Sketch(path=database)
    entries = [Entry(path=f"/bulk/d{i % 50}/f{i}.md", content=f"{i}\n", kind="file") for i in range(files)]
    for start in range(0, len(entries), 5000):
        await storage.write(entries=entries[start : start + 5000], parents=True, authority=SYSTEM)
    return storage, database


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-e-")
    print("budgets on SQLite: parameter", Sketch(path=os.path.join(folder, "b.db"))._host.parameter_budget)

    change = {"/": "read", "/bulk/d1": "read_write", "/bulk/d2": "none", "/bulk/d3/f3.md": "list", "/not/there": "add"}

    print("\n1. The sketch against the single verb, the same five postures over 500 files")
    together, db_together = await seeded(folder, "together.db", 500)
    one_by_one, db_single = await seeded(folder, "single.db", 500)
    seen = recorded(together)
    answer = await together.set_postures(change)
    begins = [i for i, s in enumerate(seen) if s.startswith("BEGIN")]
    first = seen[begins[0] : begins[1]]
    print("  sketch: success", answer.success, "relabel", answer.relabel)
    print("  sketch: the posture transaction is", len(first), "statements:", [s.split()[0] for s in first])
    print("  sketch: all statements", len(seen), "transactions", len(begins))
    seen_single = recorded(one_by_one)
    for path, level in change.items():
        await one_by_one.set_posture(path=Path(path), posture=level, authority=SYSTEM)
    print("  single verb, five calls: statements", len(seen_single), "transactions", sum(1 for s in seen_single if s.startswith("BEGIN")))
    print("  stored rows equal:", stored(db_together) == stored(db_single), stored(db_together))
    print("  labels equal:", labels(db_together) == labels(db_single), " labels agree with the rows:", labels_agree(db_together))
    print("  marks left:", rows(db_together, "SELECT count(*) FROM vfs_relabels")[0][0])
    fs_a, fs_b = AsyncVirtualFileSystem(storage=together), AsyncVirtualFileSystem(storage=one_by_one)
    same = True
    for path in ("/bulk/d1/f1.md", "/bulk/d2/f2.md", "/bulk/d3/f3.md", "/bulk/d4/f4.md"):
        for fs in (fs_a, fs_b):
            pass
        a = ((await fs_a.read(path, authority=LOCAL)).success, (await fs_a.write(path=path, content="w\n", authority=LOCAL)).success)
        b = ((await fs_b.read(path, authority=LOCAL)).success, (await fs_b.write(path=path, content="w\n", authority=LOCAL)).success)
        same = same and a == b
        print(f"  local_mcp at {path}: read, write = {a}")
    print("  the two databases answer alike:", same)

    print("\n2. A second write that changes a level again, with a mark already cleared")
    again = await together.set_postures({"/bulk/d2": "read", "/": "none"})
    print("  success", again.success, "relabel", again.relabel, " labels agree:", labels_agree(db_together))

    print("\n3. A caller reads while the relabels are pending: the new postures are in force at the commit")
    probe: list[str] = []

    async def after_commit() -> None:
        seams.clear("relabel:after-chunk")
        pending = rows(db_together, "SELECT count(*) FROM vfs_relabels")[0][0]
        read = await fs_a.read("/bulk/d1/f1.md", authority=LOCAL)
        hidden = await fs_a.read("/bulk/d4/f4.md", authority=LOCAL)
        probe.append(f"marks pending {pending}; read under /bulk/d1 {read.success}; read under /bulk/d4 {hidden.success}")

    seams.install("relabel:after-chunk", after_commit)
    await together.set_postures({"/": "read", "/bulk/d1": "none", "/bulk/d4": "read", "/bulk/d5": "list"})
    seams.clear("relabel:after-chunk")
    await together.set_postures({"/": "none", "/bulk/d1": "read", "/bulk/d4": "none"})
    seams.install("relabel:after-chunk", after_commit)
    await together.set_postures({"/": "read", "/bulk/d1": "none", "/bulk/d4": "read"})
    seams.clear("relabel:after-chunk")
    for line in probe:
        print(" ", line)
    await fs_a.close()
    await fs_b.close()

    print("\n4. Statements of the posture transaction against the number of postures, 10,000 files")
    storage, database = await seeded(folder, "large.db", 10_000)
    for count in (1, 3, 20, 1_000, 5_000):
        want = {f"/bulk/d{i % 50}/f{i}.md": ("read", "list")[i % 2] for i in range(count)} if count > 3 else dict(list(change.items())[:count])
        seen = recorded(storage)
        start = time.perf_counter()
        answer = await storage.set_postures(want)
        took = time.perf_counter() - start
        begins = [i for i, s in enumerate(seen) if s.startswith("BEGIN")]
        first = seen[begins[0] : begins[1]]
        print(f"  {count:>5} postures: the posture transaction {len(first):>3} statements; in all {len(seen):>6} statements, "
              f"{len(begins):>5} transactions, {took:6.2f} s; relabel {answer.relabel}; labels agree {labels_agree(database)}")
    await storage.close()


asyncio.run(main())
