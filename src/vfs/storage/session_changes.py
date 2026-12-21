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
    entries, paths, members = await storage.find_entries(
        entries=[(entry_id, 2)], paths=["/a.md"]
    )

The record names a session by its life alone, 26 characters that are
never given to another session, so a row that outlives its session is
read by nothing. ``stands`` is the confirm: the storage awaits it inside
the change's transaction, before the change's body, and a change whose
session is no longer stored is refused there with nothing changed.

A rewind that puts files back reads the record, then reads where each
entry stands (:class:`EntryNow`, :class:`PathNow`, :class:`Beneath`),
and its own changes are recorded like any other, each row carrying in
``undoes`` the row it closed. The kernel sets :data:`REWIND_UNDOES`
around each of a rewind's calls, with :func:`rewind_undoes`.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal, NamedTuple

from vfs.storage.protocol import SupportsTraits

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Mapping

    from vfs.paths import Path
    from vfs.result_errors import ResultError
    from vfs.vid import Vid

LIFE_POINT: Final = "vfs.session_life:"
"""What a life's advisory key is made from, before the life: a change asks it shared and an ending takes it whole."""

CONFIRM_DEADLINE: Final = 2.0
"""The seconds one confirm's read of the kernel store may take; it is one try, and a late one refuses its change.

Two seconds sits above a CPython generation-2 garbage-collection pause in a
process carrying SQLAlchemy and Pydantic (measured at 137 to 580 ms) while still
failing fast when the kernel store stops answering instead of holding the
mount's write transaction for the store's full retry ladder.
"""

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

NO_UNDOES: Final[Mapping[str, int]] = MappingProxyType({})
"""The marks of a change that undoes nothing: every change but a step of a rewind."""

REWIND_UNDOES: ContextVar[Mapping[str, int]] = ContextVar("vfs_rewind_undoes", default=NO_UNDOES)
"""For one call of a rewind, the row each entry's change closes, by entry id; empty everywhere else."""

# ---------------------------------------------------------------------------
# What a storage is told
# ---------------------------------------------------------------------------


class Filing(NamedTuple):
    """What a change is recorded under: the session's life, the turn's number, and the confirm.

    ``stands`` answers ``None`` while the session of this life is
    stored, and otherwise the refusal the change is answered with. The
    kernel builds it; a storage awaits it and reads nothing else of the
    session. ``undoes`` is empty but for a step of a rewind: there it
    names, by entry id, the row of the record the step closes, written
    into the row the step makes for that entry.
    """

    life: str
    turn_number: int
    stands: Callable[[], Awaitable[ResultError | None]]
    undoes: Mapping[str, int] = NO_UNDOES


@contextmanager
def rewind_undoes(marks: Mapping[str, int]) -> Generator[None]:
    """Set :data:`REWIND_UNDOES` to *marks* for one call of a rewind, and put it back however the call ends."""
    token = REWIND_UNDOES.set(marks)
    try:
        yield
    finally:
        REWIND_UNDOES.reset(token)


class VersionReadTarget(NamedTuple):
    """One body a storage is asked for: the entry at *path* as it was at *version*.

    A target that carries *entry_id* names that entry itself, live or
    deleted, and *path* is then only the path its answer is reported
    at. It is judged as a read of the entry's own row.
    """

    path: Path
    version: int
    columns: frozenset[str] | None = None
    verify: bool = True
    entry_id: str | None = None


# ---------------------------------------------------------------------------
# What a storage answers
# ---------------------------------------------------------------------------


class SessionChange(NamedTuple):
    """One row of the record: what was done to one entry, and what the entry was before.

    ``id`` orders the rows of one mount. ``path`` is the entry's path
    after the change, as the storage holds it, and for a delete or a
    destroy the path it held. An edge is named by ``entry_id``, its
    source, with ``target_id`` and ``edge_type``, and has no version.
    On a ``restored`` row, ``target_id`` is the root of the delete set
    the entry left, where that root is another entry.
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
    undoes: int | None = None


class ChangeCursor(NamedTuple):
    """Where a page of the record ended: the turn and the ``id`` of its last row."""

    turn_number: int
    id: int


class ChangePage(NamedTuple):
    """One page of a life's record, newest first; ``cursor`` is where the next begins, or ``None`` at the end."""

    rows: tuple[SessionChange, ...]
    cursor: ChangeCursor | None


class EntryNow(NamedTuple):
    """Where one entry stands, live or deleted, as a rewind's plan reads it.

    ``path`` is the path the row stands at, as the storage holds it.
    ``before_vid`` is the vid of this entry at the version asked.
    ``buried_by`` and ``set_root`` are of a deleted row: the entry id of
    the deleted row next in front of it at its path, whoever may list
    that row, or ``None`` when it is the newest there; and the entry id
    of the root of its trash set. ``live_children`` is of a live
    directory: the live entries directly beneath it.
    """

    entry_id: str
    path: str
    kind: str
    version: int
    vid: Vid
    before_vid: Vid
    deleted: bool
    buried_by: str | None
    set_root: str | None
    live_children: int


class PathNow(NamedTuple):
    """The live entry at one path, with its vid, or ``None`` twice where the caller may list none there."""

    path: str
    entry_id: str | None
    vid: Vid | None


class Beneath(NamedTuple):
    """One entry that goes with a directory when it is deleted: beneath it live, or a member of its trash set."""

    entry_id: str
    path: str
    kind: str
    version: int
    vid: Vid


# ---------------------------------------------------------------------------
# The trait
# ---------------------------------------------------------------------------


def records_changes(storage: object) -> bool:
    """Whether ``storage`` declares the ``session_changes`` trait as ``recorded``, and so takes a filing."""
    return isinstance(storage, SupportsTraits) and storage.traits().get("session_changes") == "recorded"
