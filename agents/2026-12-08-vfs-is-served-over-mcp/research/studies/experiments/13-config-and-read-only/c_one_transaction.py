"""Probe C: several postures written in one writer transaction, against one call a posture.

A sketch of the operation the spec decides, built on the storage's own seams and on
`rights.set_posture`, to count its statements and to see what a caller sees meanwhile.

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

sys.path.insert(0, ".")

from tests.support.statements import recorded  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import Principal  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.results import Grants  # noqa: E402
from vfs.storage.backends.database import rights, seams  # noqa: E402
from vfs.storage.grants import LEVEL_RANK, level_at, tree_key  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))


class Sketch(SQLiteStorage):
    """SQLiteStorage with the one operation under study."""

    async def set_postures(self, postures: Mapping[str, str]) -> Grants:
        host = self._host
        ordered = sorted(postures.items(), key=lambda item: tree_key(item[0]))

        async def body(session, gate, who, revision) -> Grants:
            written = []
            for path, posture in ordered:
                one = await rights.set_posture(
                    session, host.tables, host.profile, host.membership_budget, gate,
                    path=Path(path), posture=posture, authority=who, revision=revision,
                )
                if not one.success:
                    return one
                written.extend(one.grants or ())
            return Grants(ops=("set_posture",), grants=tuple(written))

        landed = await self._grant_write("set_posture", SYSTEM, body)
        if not landed.success or not ordered:
            return landed
        return await self._settled(landed)


def rows(database: str, sql: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


def stored(database: str) -> dict[str, str]:
    return dict(rows(database, "SELECT path_prefix, level FROM vfs_grants WHERE principal_id = '*' ORDER BY path_prefix"))


def labels_agree(database: str) -> bool:
    postures = stored(database)
    return all(
        label == LEVEL_RANK[level_at(postures, path)]
        for path, label in rows(database, "SELECT path, everyone_level FROM vfs_entries")
    )


async def seeded(folder: str, name: str, files: int = 3) -> tuple[Sketch, str]:
    database = os.path.join(folder, name)
    storage = Sketch(path=database)
    entries = [
        Entry(path="/policies/mfa.md", content="a\n", kind="file"),
        Entry(path="/policies/passwords.md", content="b\n", kind="file"),
        Entry(path="/runbooks/reset-mfa.md", content="c\n", kind="file"),
    ]
    entries += [Entry(path=f"/bulk/d{i % 50}/f{i}.md", content=f"{i}\n", kind="file") for i in range(max(0, files - 3))]
    for start in range(0, len(entries), 5000):
        await storage.write(entries=entries[start : start + 5000], parents=True, authority=SYSTEM)
    return storage, database


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-c-")

    print("1. The tutorial's change, one call a posture: / -> read, then /runbooks -> read_write")
    storage, database = await seeded(folder, "one-by-one.db")
    fs = AsyncVirtualFileSystem(storage=storage)
    seen = recorded(storage)
    await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)
    between = await fs.write(path="/runbooks/reset-mfa.md", content="x\n", authority=LOCAL)
    print("  between the two calls, a write under /runbooks:", between.success, [e.kind.value for e in between.errors])
    seen.clear()
    await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)
    await storage.set_posture(path=Path("/runbooks"), posture="read_write", authority=SYSTEM)
    print("  statements for two calls:", len(seen), " transactions:", sum(1 for s in seen if s.startswith("BEGIN")),
          " mutations:", len(seen.mutations()))
    await fs.close()

    print("\n2. The same change in one transaction")
    storage, database = await seeded(folder, "together.db")
    fs = AsyncVirtualFileSystem(storage=storage)
    seen = recorded(storage)
    observed: list[tuple[str, object]] = []

    async def rival() -> None:
        # The posture write is open, its locks taken: what does another connection read, and can a caller read?
        seams.clear("posture:after-stamp")
        observed.append(("posture rows seen by a second connection", stored(database)))
        read = await fs.read("/policies/mfa.md", authority=LOCAL)
        observed.append(("a read by local_mcp while the write is open", read.success))

    seams.install("posture:after-stamp", rival)
    answer = await storage.set_postures({"/": "read", "/runbooks": "read_write"})
    seams.clear("posture:after-stamp")
    for label, value in observed:
        print(f"  {label}: {value}")
    print("  success:", answer.success, " relabel:", answer.relabel)
    begins = [i for i, s in enumerate(seen) if s.startswith("BEGIN")]
    print("  statements:", len(seen), " transactions:", len(begins), " mutations:", len(seen.mutations()))
    print("  stored:", stored(database), " labels agree with the rows:", labels_agree(database))
    print("  write under /policies as local_mcp:", (await fs.write(path="/policies/passwords.md", content="x\n", authority=LOCAL)).success)
    print("  write under /runbooks as local_mcp:", (await fs.write(path="/runbooks/reset-mfa.md", content="x\n", authority=LOCAL)).success)

    print("\n3. A failure at the second posture leaves the first unwritten")
    before = stored(database)

    class Boom(RuntimeError):
        pass

    calls = 0

    async def fail_second() -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise Boom("staged")

    seams.install("posture:after-stamp", fail_second)
    try:
        await storage.set_postures({"/": "none", "/runbooks": "none"})
        print("  no failure raised")
    except Boom:
        print("  the staged failure was raised")
    seams.clear("posture:after-stamp")
    print("  stored unchanged:", stored(database) == before, " marks left:", rows(database, "SELECT count(*) FROM vfs_relabels")[0][0])

    print("\n4. An empty difference issues nothing")
    seen.clear()
    await storage.set_postures({})
    print("  statements for an empty mapping through the sketch:", len(seen), "(the spec's apply does not call it at all)")

    print("\n5. Statements against the number of postures written, three files in the folder")
    for count in (1, 2, 4, 8, 16):
        want = {f"/policies/p{i}": "read" for i in range(count)}
        seen.clear()
        await storage.set_postures(want)
        begins = [i for i, s in enumerate(seen) if s.startswith("BEGIN")]
        first = seen[begins[0] : begins[1]]
        print(f"  {count:>3} postures: {len(seen):>4} statements, {len(begins):>3} transactions, the posture transaction {len(first)}")
    await fs.close()

    print("\n6. Time, not asserted anywhere: postures over 10,000 files")
    storage, database = await seeded(folder, "large.db", files=10_000)
    for count, level in ((1, "read"), (50, "list"), (1_000, "read")):
        if count == 1:
            want = {"/": level}
        elif count == 50:
            want = {f"/bulk/d{i}": level for i in range(50)}
        else:
            want = {f"/bulk/d{i % 50}/f{i}.md": level for i in range(1_000)}
        seen = recorded(storage)
        start = time.perf_counter()
        answer = await storage.set_postures(want)
        took = time.perf_counter() - start
        begins = [i for i, s in enumerate(seen) if s.startswith("BEGIN")]
        first_len = (begins[1] - begins[0]) if len(begins) > 1 else len(seen)
        print(f"  {count:>5} postures: {took:6.2f} s, {len(seen):>6} statements, {len(begins):>5} transactions, "
              f"the posture transaction {first_len} statements, relabel {answer.relabel}")
        print("    labels agree with the rows:", labels_agree(database))
    await storage.close()


asyncio.run(main())
