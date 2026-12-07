"""Count the statements of a one-file write, and of its rights gate run alone in a read session.

Run from a checkout with its environment: uv run python <this file>. It makes a SQLite file in a
temporary directory, writes as the system authority and as a named caller whose rights are cached,
and then runs the write's gate, as ``admits`` would, with no write after it.
"""

from __future__ import annotations

import asyncio
import tempfile
from contextlib import contextmanager
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal, Result
from vfs.ops import VERB_RUNGS
from vfs.paths import Path
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.ext.asyncio import AsyncSession

_QUIET = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA")


@contextmanager
def counted(storage: SQLiteStorage) -> Iterator[list[str]]:
    seen: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        quiet = statement.lstrip().upper().startswith(_QUIET)
        statistics = statement.lstrip().upper().startswith("ANALYZE") or "sqlite_stat" in statement
        if not quiet and not statistics:
            seen.append(statement.split()[0].upper())

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=FilePath(folder) / "probe.db", posture="none")
        fs = AsyncVirtualFileSystem(storage=storage)
        system = Authority.system()
        scout = Authority.of(Principal("scout"))
        assert (await fs.mkdir("/work", authority=system)).success
        assert (await fs.grant("/work", "scout", "read_write", authority=system)).success
        warm = await fs.write(path="/work/warm.md", content="warm", authority=scout)
        assert warm.success, warm.error_message
        for label, who in (("system", system), ("named, cached", scout)):
            with counted(storage) as seen:
                result = await fs.write(path="/work/a.md", content=f"by {label}", authority=who)
            assert result.success, result.error_message
            print(f"write of one file as {label}: {len(seen)} statements {seen}")

        async def gate(session: AsyncSession) -> Result:
            checks = await storage._gate(session, scout, VERB_RUNGS["write"])
            assert not isinstance(checks, Exception)
            refused = await checks.targets(session, [Path("/work/b.md")], "upsert", parents=False)
            return Result(ops=("write",), errors=list(refused))

        with counted(storage) as seen:
            answer = await storage._execute("write", gate)
        print(f"the write's gate alone in a read session: {len(seen)} statements {seen}; success {answer.success}")
        for size in (10, 1_000, 10_000):
            rows = [Path(f"/work/many/{i}.md") for i in range(size)]

            async def many(session: AsyncSession, rows: list[Path] = rows) -> Result:
                checks = await storage._gate(session, scout, VERB_RUNGS["write"])
                assert not isinstance(checks, Exception)
                refused = await checks.targets(session, rows, "upsert", parents=True)
                return Result(ops=("write",), errors=list(refused))

            with counted(storage) as seen:
                answer = await storage._execute("write", many)
            print(f"the gate alone over {size:,} new paths beneath a missing folder: {len(seen)} statements; "
                  f"success {answer.success}")
        await fs.close()


asyncio.run(main())
