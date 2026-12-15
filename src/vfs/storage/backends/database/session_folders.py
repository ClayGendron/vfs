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

from sqlalchemy import case, delete, false, select, true, update

from vfs.authority import EVERYONE_NAME
from vfs.models.edge import EXTRACTED_PROVENANCE
from vfs.models.links import LINK_EDGE_TYPE
from vfs.paths import TMP_ROOT
from vfs.storage.backends.database.descent import subtree_filter, tombstone_side
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.serialized import point_row
from vfs.storage.protocol import NO_LIFE

if TYPE_CHECKING:
    from collections.abc import Sequence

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
    """The life that live row carries, ``NO_LIFE`` when it carries none."""
    occupied: bool
    """Whether any row, live or deleted, stands at or beneath the path."""
    sealed: bool
    """Whether everyone's posture is stored at ``/tmp``."""


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


async def folder_life(session: AsyncSession, entry: Table, folder: str) -> str | None:
    """The life of the live row at *folder*, in one read: ``None`` for no live row, ``NO_LIFE`` for a row with none."""
    found = await point_row(session, entry, folder, LIFE_COLUMN)
    return None if found is None else found["external_id"] or NO_LIFE


async def folder_state(session: AsyncSession, tables: VFSTables, profile: DialectProfile, folder: str) -> FolderState:
    """Read what stands at *folder*: at most three bounded reads, each of one row.

    A row found beneath the path after no live folder was found may be
    a folder a rival's make committed between the two reads, so the
    folder's own row is read once more before the path is called
    occupied by deleted rows.
    """
    entry, grants = tables.entry, tables.grants
    found = await point_row(session, entry, folder, LIFE_COLUMN)
    if found is None:
        within = select(entry.c.entry_id).where(subtree_filter(entry, folder, profile)).limit(1)
        if (await session.execute(within)).first() is not None:
            found = await point_row(session, entry, folder, LIFE_COLUMN)
            if found is None:
                return FolderState(live=False, life=None, occupied=True, sealed=True)
    if found is not None:
        return FolderState(live=True, life=found["external_id"] or NO_LIFE, occupied=True, sealed=True)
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


async def stamp_crossed(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
    *,
    into_tmp: bool,
) -> None:
    """Stamp the rows a move or a restore landed on the other side of ``/tmp`` from where they stood.

    A move rewrites a path and nothing else, and the chunk pass judges
    a row once, so each row is handed back to the pass: ``chunked`` is
    cleared, ``encoded`` is stamped as a delete stamps it, and the
    fingerprint of its chunks and links is cleared with its epoch, so
    the pass splits a row that left ``/tmp`` and never keeps chunk
    rows it does not have. A row landed beneath ``/tmp`` is also made
    ``NOT indexable``, and its chunk rows and the out-edges extracted
    from its body are deleted, since no pass will parse it there again.
    One update, and into ``/tmp`` two deletes, for each membership
    chunk of the rows landed.
    """
    entry, chunks, edges = tables.entry, tables.chunks, tables.edges
    stamp: dict[str, object] = {
        "chunked": False,
        "encoded": case((entry.c.kind == "directory", true()), else_=false()),
        "chunk_source_hash": None,
        "chunk_generation": None,
        "link_source_hash": None,
        "link_generation": None,
        "indexed_epoch": None,
    }
    if into_tmp:
        stamp["indexable"] = False
    extracted = (edges.c.edge_type == LINK_EDGE_TYPE) & (edges.c.provenance == EXTRACTED_PROVENANCE)
    for ids in chunked(list(entry_ids), membership_budget):
        await session.execute(update(entry).where(membership(entry.c.entry_id, ids, profile)).values(**stamp))
        if into_tmp:
            await session.execute(delete(chunks).where(membership(chunks.c.entry_id, ids, profile)))
            await session.execute(delete(edges).where(membership(edges.c.source_id, ids, profile), extracted))
