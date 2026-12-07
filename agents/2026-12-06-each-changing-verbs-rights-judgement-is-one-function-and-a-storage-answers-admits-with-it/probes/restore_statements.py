"""Count the statements one restore issues over 1, 10 and 100 targets of three kinds, and how many come before its first write.

Run from a checkout with its environment: uv run python <this file>. Each case is a fresh SQLite file under posture
``none``. The kinds: deleted files a caller holding ``read_write`` may restore; deleted files a caller with no grant
may not see; deleted directories, each holding one file, a caller holding ``read_write`` may restore. The caller's
rights are cached by one ``stat`` first. A restore's rights plan is every read before its first write, less the one
serialization read; a refused restore writes nothing, so all of its statements are reads.
"""

from __future__ import annotations

import asyncio
import tempfile
from contextlib import contextmanager
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Observation, Principal
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Iterator

_QUIET = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA")
_WRITES = ("INSERT", "UPDATE", "DELETE")


@contextmanager
def counted(storage: SQLiteStorage) -> Iterator[list[str]]:
    seen: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        head = statement.lstrip().upper()
        if not head.startswith(_QUIET) and not head.startswith("ANALYZE") and "sqlite_stat" not in statement:
            seen.append(head.split()[0])

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def case(kind: str, size: int) -> str:
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=FilePath(folder) / "probe.db", posture="none")
        fs = AsyncVirtualFileSystem(storage=storage)
        system = Authority.system()
        writer = Authority.of(Principal("writer"))
        scout = Authority.of(Principal("scout"))
        assert (await fs.mkdir("/work", authority=system)).success
        assert (await fs.grant("/work", "writer", "read_write", authority=system)).success
        targets: list[str] = []
        for i in range(size):
            if kind == "directory":
                assert (await fs.write(path=f"/work/d{i}/x.md", content="x", parents=True, authority=system)).success
                targets.append(f"/work/d{i}")
            else:
                assert (await fs.write(path=f"/work/f{i}.md", content="x", authority=system)).success
                targets.append(f"/work/f{i}.md")
        for target in targets:
            assert (await fs.delete(target, authority=system)).success
        who = scout if kind == "hidden file" else writer
        await fs.stat("/work", authority=who)
        with counted(storage) as seen:
            result = await fs.restore(observations=[Observation(path=t) for t in targets], authority=who)
        await fs.close()
    first_write = next((i for i, head in enumerate(seen) if head.startswith(_WRITES)), len(seen))
    outcome = "success" if result.success else f"{len(result.errors)} refusals"
    return f"{kind:<14} {size:>4} targets: {len(seen):>5} statements, {first_write:>5} before the first write; {outcome}"


async def main() -> None:
    for kind in ("visible file", "hidden file", "directory"):
        for size in (1, 10, 100):
            print(await case(kind, size))


asyncio.run(main())
