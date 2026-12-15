"""What a storage is told of a session's change, what it answers of the record, and who keeps the record.

A change made through a session is recorded on the mount it changed, in
the change's own transaction: one row for each entry it changed, under
the session's life and the turn. The kernel tells a storage which
session and turn by one value, a :class:`Filing`, handed as the keyword
``filing`` of each changing method, and a storage that keeps the record
declares the trait ``session_changes`` as ``recorded``::

    filing = Filing(life, turn_number, stands)
    await storage.write(entries=entries, filing=filing)
    page = await storage.session_changes(life=life, from_turn=3)

The record names a session by its life alone, 26 characters that are
never given to another session, so a row that outlives its session is
read by nothing. ``stands`` is the confirm: the storage awaits it inside
the change's transaction, before the change's body, and a change whose
session is no longer stored is refused there with nothing changed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, NamedTuple

from vfs.storage.protocol import SupportsTraits

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.result_errors import ResultError

LIFE_POINT: Final = "vfs.session_life:"
"""What a life's advisory key is made from, before the life: a change asks it shared and an ending takes it whole."""

CONFIRM_DEADLINE: Final = 0.1
"""The seconds one confirm's read of the kernel store may take; it is one try, and a late one refuses its change."""

CHANGES_PAGE: Final = 500
"""The rows a page of the record holds when its caller names no limit."""

CHANGES_PAGE_MAX: Final = 5_000
"""The most rows one page of the record may hold."""

END_CHUNK: Final = 5_000
"""The most rows one transaction of an ending removes, so its locks are held for a commit of that many."""

ChangeWhat = Literal[
    "made",
    "written",
    "moved",
    "deleted",
    "restored",
    "restored_with",
    "mode",
    "destroyed",
    "edge_made",
    "edge_changed",
    "edge_removed",
]
"""What a recorded change did to its entry, or to an edge from it."""

# ---------------------------------------------------------------------------
# What a storage is told
# ---------------------------------------------------------------------------


class Filing(NamedTuple):
    """What a change is recorded under: the session's life, the turn's number, and the confirm.

    ``stands`` answers ``None`` while the session of this life is
    stored, and otherwise the refusal the change is answered with. The
    kernel builds it; a storage awaits it and reads nothing else of the
    session.
    """

    life: str
    turn_number: int
    stands: Callable[[], Awaitable[ResultError | None]]


# ---------------------------------------------------------------------------
# What a storage answers
# ---------------------------------------------------------------------------


class SessionChange(NamedTuple):
    """One row of the record: what was done to one entry, and what the entry was before.

    ``id`` orders the rows of one mount. ``path`` is the entry's path
    after the change, as the storage holds it, and for a delete or a
    destroy the path it held. An edge is named by ``entry_id``, its
    source, with ``target_id`` and ``edge_type``, and has no version.
    """

    id: int
    turn_number: int
    call_id: str | None
    what: ChangeWhat
    kind: str
    entry_id: str
    path: str
    path_before: str | None
    version_before: int | None
    version_after: int | None
    mime_before: str | None
    executable_before: bool | None
    target_id: str | None
    edge_type: str | None
    weight_before: float | None
    distance_before: float | None
    provenance_before: str | None
    context_before: str | None


class ChangeCursor(NamedTuple):
    """Where a page of the record ended: the turn and the ``id`` of its last row."""

    turn_number: int
    id: int


class ChangePage(NamedTuple):
    """One page of a life's record, newest first; ``cursor`` is where the next begins, or ``None`` at the end."""

    rows: tuple[SessionChange, ...]
    cursor: ChangeCursor | None


# ---------------------------------------------------------------------------
# The trait
# ---------------------------------------------------------------------------


def records_changes(storage: object) -> bool:
    """Whether ``storage`` declares the ``session_changes`` trait as ``recorded``, and so takes a filing."""
    return isinstance(storage, SupportsTraits) and storage.traits().get("session_changes") == "recorded"
