"""A bytes file whose rendering is not UTF-8, read on SQLite with ``content`` and ``data`` projected.

Run: ``uv run python <this file>``. With ``content`` alone the read serves the row without its
text and one warning; with ``data`` beside it the whole batch raises pydantic's ``ValidationError``.
Run again on 2026-12-04 after the check decodes every rendering: both projections serve both rows and
one ``vfs.unavailable`` warning, and nothing raises.
"""

from __future__ import annotations

import asyncio
import tempfile

from sqlalchemy import text, update

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.models import Observation
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

RENDERING = (
    "INSERT INTO vfs_content (entry_id, created_at, content) "
    "SELECT entry_id, created_at, CAST(:r AS TEXT) FROM vfs_entries WHERE path = '/b.bin'"
)


async def main() -> None:
    folder = tempfile.mkdtemp()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/probe.db")
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=Authority.system())
    assert (await fs.write(path="/ok.txt", content="fine")).success
    assert (await fs.write(path="/b.bin", data=b"\x00bytes")).success
    async with storage._host.session_factory() as session:
        await session.execute(text(RENDERING), {"r": b"caf\xff"})
        entry = storage._host.tables.entry
        await session.execute(update(entry).where(entry.c.path == "/b.bin").values(render_status="ok"))
        await session.commit()
    batch = [Observation(path=Path("/ok.txt")), Observation(path=Path("/b.bin"))]
    for columns in (frozenset({"path", "content"}), frozenset({"path", "content", "data"})):
        try:
            result = await fs.read(observations=batch, columns=columns)
            print(sorted(columns), [row.path for row in result.observations], [e.kind for e in result.errors])
        except Exception as exc:  # noqa: BLE001
            print(sorted(columns), "raised", type(exc).__name__)
    await storage.close()


asyncio.run(main())
