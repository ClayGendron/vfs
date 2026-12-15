"""What a folder's make reads before it writes: the rows at its path and the posture at ``/tmp``.

A session's folder is the directory ``/tmp/<owner's segment>/<id>`` of
a kernel's root storage. Its make writes only where nothing stands, so
it first reads three facts in the transaction that will write:

    state = await folder_state(session, tables, profile, "/tmp/ann/s1")
    if state.live:        # a folder stands: answer state.life, write nothing
    elif state.occupied:  # deleted rows stand at or beneath: write nothing
    elif not state.sealed:  # /tmp has no posture yet: seal it first

The delete of a folder by its life and its purge in slices are the
trash's, in :mod:`vfs.storage.backends.database.trash`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, NamedTuple

from sqlalchemy import select, update

from vfs.authority import EVERYONE_NAME
from vfs.paths import TMP_ROOT
from vfs.storage.backends.database.descent import subtree_filter, tombstone_side
from vfs.storage.backends.database.serialized import point_row

if TYPE_CHECKING:
    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile


LIFE_COLUMN: Final = ("external_id",)
"""The one column a read of a folder's life selects."""


class FolderState(NamedTuple):
    """What stands where a folder would be made."""

    live: bool
    """Whether a live row stands at the folder's path."""
    life: str | None
    """The life that live row carries."""
    occupied: bool
    """Whether any row, live or deleted, stands at or beneath the path."""
    sealed: bool
    """Whether everyone's posture is stored at ``/tmp``."""


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


async def folder_life(session: AsyncSession, entry: Table, folder: str) -> str | None:
    """The life of the live row at *folder*, in one read; ``None`` when no live row stands there or it carries none."""
    found = await point_row(session, entry, folder, LIFE_COLUMN)
    return None if found is None else found["external_id"]


async def folder_state(session: AsyncSession, tables: VFSTables, profile: DialectProfile, folder: str) -> FolderState:
    """Read what stands at *folder*: at most three bounded reads, each of one row."""
    entry, grants = tables.entry, tables.grants
    found = await point_row(session, entry, folder, LIFE_COLUMN)
    if found is not None:
        return FolderState(live=True, life=found["external_id"], occupied=True, sealed=True)
    within = select(entry.c.entry_id).where(subtree_filter(entry, folder, profile)).limit(1)
    if (await session.execute(within)).first() is not None:
        return FolderState(live=False, life=None, occupied=True, sealed=True)
    posture = select(grants.c.level).where(grants.c.path_prefix == TMP_ROOT, grants.c.principal_id == EVERYONE_NAME)
    sealed = (await session.execute(posture)).first() is not None
    return FolderState(live=False, life=None, occupied=False, sealed=sealed)


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------


async def claim_folder(session: AsyncSession, entry: Table, folder: str, life: str) -> None:
    """Write *life* on the live row at *folder* where it carries none, so a rival's life is never overwritten."""
    unclaimed = (entry.c.path == folder) & tombstone_side(entry, trashed=False) & entry.c.external_id.is_(None)
    await session.execute(update(entry).where(unclaimed).values(external_id=life))
