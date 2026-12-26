"""A storage closed and started again, for a test that asks what a restart keeps."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage


async def started_again(storage: DatabaseStorage) -> None:
    """Close *storage* and start it again: a file keeps its rows, a private in-memory database does not."""
    await storage.close()
    assert (await storage.first_touch()).success is True
