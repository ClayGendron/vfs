"""A caller's home beneath ``/home``: which call makes it, and the make in the call's own transaction.

A root storage that keeps homes makes a caller's home the first time
that caller writes beneath it, and seals ``/home`` before any caller but
the system makes a path at or beneath it. Both run first in the write's
own transaction, before the write is judged:

    wanted = home_wanted(authority, destinations, itself=op == "mkdir")
    if wanted is not None:
        made = await make_home(session, host, wanted)   # raises UnsealedHomeError on an unsealed /home

``UnsealedHomeError`` rolls the whole transaction back, claim and filing
with it; the storage then seals ``/home`` in transactions of its own and
runs the call again. A proof of the call (``admits``) makes nothing: its
read session judges as though the home stood, by :func:`assume_home`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from sqlalchemy import select
from ulid import ULID

from vfs.authority import EVERYONE_NAME, home_of
from vfs.paths import HOME_ROOT, Path, address_of
from vfs.storage.backends.database.descent import ASSUMED_KEY, rows_by_path, tombstone_side
from vfs.storage.backends.database.labels import label_of, posture_rows
from vfs.storage.backends.database.session_changes import NOTES_KEY
from vfs.storage.backends.database.writes import mkdir_rows
from vfs.storage.grants import ancestors_and_self

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models import Change
    from vfs.results import Rows
    from vfs.storage.backends.database.engine import EngineHost


class UnsealedHomeError(Exception):
    """The try of a home's make found no posture at ``/home``; its transaction is rolled back whole.

    The storage catches it and never raises it to a caller.
    """


class WantedHome(NamedTuple):
    """What a call at or beneath ``/home`` needs before it is judged: ``/home`` sealed, and the home it would make.

    ``path`` is the caller's own home, or ``None`` for a call that makes none and needs the seal alone.
    ``itself`` says the call names the home itself.
    """

    path: str | None
    authority: Authority
    itself: bool


# ---------------------------------------------------------------------------
# Which call makes a home
# ---------------------------------------------------------------------------


def home_wanted(
    keeps_homes: bool, authority: Authority, destinations: Iterable[str], *, itself: bool = False
) -> WantedHome | None:
    """What a call of *authority* to *destinations* needs of ``/home``, or ``None`` for a call that needs nothing.

    A call makes its caller's home where the storage keeps homes, the
    caller has one, and a destination lies strictly beneath it; with
    *itself*, which a ``mkdir`` alone passes, a destination that is the
    home's own path makes it too. One call makes at most one home,
    whatever the number of its destinations. Any other call of a caller
    but the system to a path at or beneath ``/home`` makes no home and
    needs ``/home`` sealed, or on an open root it could take another
    caller's home before that caller writes. A trash path is read as the
    live path it addresses.
    """
    if not keeps_homes or authority.is_system:
        return None
    home = home_of(authority)
    reached = named = False
    for destination in destinations:
        live = address_of(destination).stored
        if home is not None and live.startswith(home + "/"):
            return WantedHome(home, authority, itself=False)
        named = named or live == home
        reached = reached or live == HOME_ROOT or live.startswith(HOME_ROOT + "/")
    if itself and named:
        return WantedHome(home, authority, itself=True)
    return WantedHome(None, authority, itself=False) if reached else None


# ---------------------------------------------------------------------------
# The make
# ---------------------------------------------------------------------------


async def make_home(session: AsyncSession, host: EngineHost, wanted: WantedHome | None) -> Rows[Change] | None:
    """Make *wanted*'s home in the call's transaction: ``None`` for no home wanted or one that stands, else the make.

    One statement reads, each by its key, the posture row at ``/home``
    and the home's live row. With no posture, :class:`UnsealedHomeError`
    is raised, whether or not the home stands: a directory a host made
    there first is as open as its root until ``/home`` is sealed. Where
    the home stands, or the call makes none, nothing more is done.
    Otherwise it is made by ``mkdir_rows``, with ``exist_ok`` and no parents,
    by the caller's own authority so the row is the caller's, and
    unjudged, since the caller may not create at ``/home``. A make on the
    way to a deeper path files no change of a session; a ``mkdir`` of
    the home itself is the call's own change and is filed as one.
    """
    if wanted is None:
        return None
    entry, grants = host.tables.entry, host.tables.grants
    posture = select(grants.c.level).where(grants.c.path_prefix == HOME_ROOT, grants.c.principal_id == EVERYONE_NAME)
    home = select(entry.c.entry_id).where(entry.c.path == wanted.path, tombstone_side(entry, trashed=False))
    read = select(posture.scalar_subquery().label("posture"), home.scalar_subquery().label("home"))
    stands = (await session.execute(read)).one()
    if stands.posture is None:
        raise UnsealedHomeError(HOME_ROOT)
    if wanted.path is None or stands.home is not None:
        return None
    notes = None if wanted.itself else session.info.pop(NOTES_KEY, None)
    try:
        return await mkdir_rows(
            session,
            host.tables,
            host.profile,
            host.parameter_budget,
            host.membership_budget,
            path=Path._brand(wanted.path),
            parents=False,
            exist_ok=True,
            authority=wanted.authority,
            mint=host.mint,
        )
    finally:
        if notes is not None:
            session.info[NOTES_KEY] = notes


# ---------------------------------------------------------------------------
# The proof
# ---------------------------------------------------------------------------


async def assume_home(session: AsyncSession, host: EngineHost, wanted: WantedHome | None) -> WantedHome | None:
    """Let a proof's read session judge as though *wanted*'s home stood: *wanted* where none stands, else ``None``.

    Nothing is written. Where no live row stands at the home, the session
    holds one there, owned by the caller and labelled as the make would
    label it, and one at ``/home`` owned by no one where that is missing
    too and unsealed, as the seal makes it; every live read by path in
    the session answers them (:data:`ASSUMED_KEY`). Where ``/home`` is
    sealed and missing the make fails, so nothing is assumed and the
    call is judged as it stands. For a call that makes no home, ``/home``
    alone is assumed, sealed, where it is missing and unsealed. One read
    of the two rows and one of the postures on the home's chain,
    whatever the call's size.
    """
    if wanted is None:
        return None
    entry, tables, profile, budget = host.tables.entry, host.tables, host.profile, host.membership_budget
    home = wanted.path or HOME_ROOT
    standing = await rows_by_path(session, entry, [HOME_ROOT, home], [entry.c.path], profile, budget, side="live")
    if home in standing:
        return None
    postures = await posture_rows(session, tables, profile, budget, ancestors_and_self(home))
    if HOME_ROOT not in standing and HOME_ROOT in postures:
        return None
    postures.setdefault(HOME_ROOT, "none")
    assumed: dict[str, Mapping[str, object]] = {}
    if wanted.path is not None:
        assumed[home] = _assumed(entry, home, wanted.authority.owner_subject, label_of(postures, home))
    if HOME_ROOT not in standing:
        assumed[HOME_ROOT] = _assumed(entry, HOME_ROOT, None, label_of(postures, HOME_ROOT))
    session.info[ASSUMED_KEY] = assumed
    return wanted


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _assumed(entry: Table, path: str, owner: str | None, level: int) -> dict[str, object]:
    """A live directory row at *path*, every column of *entry* present, as a proof assumes it stands."""
    return {column.key: None for column in entry.c} | {
        "entry_id": str(ULID()),
        "path": path,
        "name": Path._brand(path).name,
        "kind": "directory",
        "owner_id": owner,
        "everyone_level": level,
    }
