"""A scan ``grep`` on SQLite over a text body planted as bytes that are not UTF-8.

Run: ``uv run python <this file>``. Prints what each call returns or raises: a grep scoped away from the
planted file, one whose scan reaches it, and a ``read`` of the planted file for comparison.
"""

from __future__ import annotations

import asyncio
import tempfile
import traceback

from sqlalchemy import text

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

PLANT = (
    "UPDATE vfs_content SET content = CAST(:data AS TEXT) "
    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = :path)"
)


async def main() -> None:
    folder = tempfile.mkdtemp()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/probe.db")
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=Authority.system())
    assert (await fs.write(path="/ok/a.txt", content="needle here", parents=True)).success
    assert (await fs.write(path="/bad/b.txt", content="needle there", parents=True)).success
    async with storage._host.session_factory() as session:
        await session.execute(text(PLANT), {"data": b"needle \xff", "path": "/bad/b.txt"})
        await session.commit()
    for label, call in (
        ("grep scoped to /ok", lambda: fs.grep("needle", paths=("/ok",), allow_scan=True)),
        ("grep over /", lambda: fs.grep("needle", allow_scan=True)),
        ("grep over / counting", lambda: fs.grep("needle", allow_scan=True, output_mode="count")),
        ("grep over / files", lambda: fs.grep("needle", allow_scan=True, output_mode="files")),
        ("read /bad/b.txt", lambda: fs.read(path=Path("/bad/b.txt"))),
    ):
        try:
            result = await call()
            print(
                label,
                "->",
                result.success,
                [str(row.path) for row in result.observations],
                [(e.kind, e.message[:80]) for e in result.errors],
            )
        except Exception as exc:  # noqa: BLE001
            frame = traceback.extract_tb(exc.__traceback__)[-1]
            print(label, "-> raised", type(exc).__name__, f"at {frame.filename.split('src/')[-1]}:{frame.lineno}")
    await storage.close()


asyncio.run(main())
