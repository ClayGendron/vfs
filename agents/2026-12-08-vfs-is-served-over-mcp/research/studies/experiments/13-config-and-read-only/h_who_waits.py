"""Probe H: on SQLite, which calls return while the posture transaction is open, and how long it is open.

The posture transaction of probe E is stopped at the storage's own seam after its last statement and
before its commit. Calls are made on the same storage, each given one second. A call that has not
returned by then is recorded as waiting and is left to finish after the commit.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from collections.abc import Mapping
from datetime import UTC, datetime

from sqlalchemy import delete, event, insert

sys.path.insert(0, ".")

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import EVERYONE_NAME, Principal  # noqa: E402
from vfs.results import Grant, Grants  # noqa: E402
from vfs.storage.backends.database import seams  # noqa: E402
from vfs.storage.backends.database.dialects import chunked, rows_per_statement  # noqa: E402
from vfs.storage.backends.database.membership import membership  # noqa: E402
from vfs.storage.backends.database.revision import stamp_principals  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))
ANON = Authority.anonymous()


class Sketch(SQLiteStorage):
    async def set_postures(self, postures: Mapping[str, str]) -> Grants:
        host = self._host
        tables, profile = host.tables, host.profile
        wanted = dict(sorted(postures.items()))

        async def body(session, gate, who, revision) -> Grants:
            del gate
            paths = list(wanted)
            await stamp_principals(session, tables, [EVERYONE_NAME], revision)
            now = datetime.now(UTC)
            marks = [{"path_prefix": path, "revision": revision, "cursor": None} for path in paths]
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
            await seams.seam("posture:open")
            return Grants(ops=("set_posture",), grants=tuple(Grant.model_validate(row) for row in rows))

        landed = await self._grant_write("set_posture", SYSTEM, body)
        return landed if not landed.success else await self._settled(landed)


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-h-")
    storage = Sketch(path=os.path.join(folder, "storage.db"))
    entries = [Entry(path=f"/docs/d{i % 20}/f{i}.md", content=f"needle number {i}\n", kind="file") for i in range(2_000)]
    await storage.write(entries=entries, parents=True, authority=SYSTEM)
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.grant("/docs", "ada", "read_write", authority=SYSTEM)
    ada = Authority.of(Principal("ada", kind="user"))

    calls = {
        "read, system": lambda: fs.read("/docs/d1/f1.md", authority=SYSTEM),
        "read, a granted caller": lambda: fs.read("/docs/d1/f1.md", authority=ada),
        "read, a caller with the posture only": lambda: fs.read("/docs/d1/f1.md", authority=LOCAL),
        "read, anonymous": lambda: fs.read("/docs/d1/f1.md", authority=ANON),
        "ls, the posture only": lambda: fs.ls(path="/docs", authority=LOCAL),
        "glob, the posture only": lambda: fs.glob("/docs/d1/*.md", authority=LOCAL),
        "grep, the posture only": lambda: fs.grep("needle number 77", authority=LOCAL),
        "search, the posture only": lambda: fs.search("needle", authority=LOCAL),
        "grants, the posture only": lambda: fs.grants("/docs", authority=LOCAL),
        "edit an existing file, the posture only": lambda: fs.write(path="/docs/d1/f1.md", content="changed\n", authority=LOCAL),
        "create a file, the posture only": lambda: fs.write(path="/docs/d1/new.md", content="new\n", authority=LOCAL),
        "create a file, system on the storage (the pass)": lambda: storage.write(entries=[Entry(path="/docs/d1/disk.md", content="d\n", kind="file")], authority=SYSTEM),
        "grant, system": lambda: fs.grant("/docs/d2", "bob", "read", authority=SYSTEM),
    }
    found: dict[str, str] = {}
    late: list[asyncio.Task] = []

    async def while_open() -> None:
        seams.clear("posture:open")
        for name, call in calls.items():
            task = asyncio.ensure_future(call())
            done, _ = await asyncio.wait({task}, timeout=1.0)
            if done:
                found[name] = "returns" if task.result().success else f"returns refused {[e.kind.value for e in task.result().errors]}"
            else:
                found[name] = "waits"
                late.append(task)

    seams.install("posture:open", while_open)
    answer = await storage.set_postures({"/": "read", "/docs/d3": "none"})
    print("the posture write:", answer.success, answer.relabel)
    finished = await asyncio.gather(*late)
    print("\nwhile the posture transaction is open, uncommitted:")
    for name, what in found.items():
        print(f"  {name}: {what}")
    print("\nthe calls that waited, once it committed:", [(o.success, [e.kind.value for e in o.errors]) for o in finished])

    print("\nhow long the posture transaction is open, from its BEGIN to its COMMIT (a clock, for the cost section only):")
    engine = storage._host.engine.sync_engine
    opened: list[float] = []
    spans: list[float] = []

    @event.listens_for(engine, "begin")
    def on_begin(conn) -> None:
        opened.append(time.perf_counter())

    @event.listens_for(engine, "commit")
    def on_commit(conn) -> None:
        if opened:
            spans.append(time.perf_counter() - opened.pop())

    for count in (2, 20, 1_000, 5_000):
        want = {f"/docs/d{i % 20}/f{i}.md": ("list", "read")[i % 2] for i in range(count)}
        opened.clear()
        spans.clear()
        await storage.set_postures(want)
        print(f"  {count:>5} postures: the first transaction, which writes the rows, {spans[0] * 1000:8.1f} ms; "
              f"the longest relabel transaction {max(spans[1:]) * 1000:6.1f} ms; {len(spans)} transactions")
    await fs.close()


asyncio.run(main())
