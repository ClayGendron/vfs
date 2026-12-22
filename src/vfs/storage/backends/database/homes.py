"""A caller's home beneath ``/home``: which call needs it, the check in the call's transaction, and the make.

A root storage that keeps homes makes a caller's home the first time
that caller writes beneath it, and seals ``/home`` before any caller but
the system makes a path at or beneath it. The write's own transaction
only checks, first of all and before the write is judged:

    wanted = home_wanted(authority, destinations, itself=op == "mkdir")
    await require_home(session, host, wanted)   # raises HomeNotReadyError

``HomeNotReadyError`` rolls the whole transaction back, claim and filing
with it; the storage then seals ``/home``, makes the home, each in a
transaction of its own, and runs the call again. A make raises the
version of the one row at ``/home``, so inside the write it would hold
every other caller's first write until the write's last body was stored.
A home so made stays where the call is then refused. A proof of the call
(``admits``) makes nothing: its read session judges as though the home
stood, by :func:`assume_home`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from sqlalchemy import select
from ulid import ULID

from vfs.authority import EVERYONE_NAME, home_of
from vfs.paths import HOME_ROOT, Path, address_of
from vfs.storage.backends.database.descent import ASSUMED_KEY, rows_by_path, tombstone_side
from vfs.storage.backends.database.labels import label_of, posture_rows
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


class HomeNotReadyError(Exception):
    """A call found no posture at ``/home``, or its caller's home not made; its transaction is rolled back whole.

    ``sealed`` says whether ``/home`` had its posture, so that the home alone was missing.
    The storage catches it and never raises it to a caller.
    """

    def __init__(self, *, sealed: bool) -> None:
        super().__init__(HOME_ROOT)
        self.sealed = sealed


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
# The check and the make
# ---------------------------------------------------------------------------


async def require_home(session: AsyncSession, host: EngineHost, wanted: WantedHome | None) -> None:
    """Raise :class:`HomeNotReadyError` unless what *wanted* needs of ``/home`` is there; write nothing."""
    if wanted is None:
        return
    stands = await _home_stands(session, host, wanted)
    if wanted.path is not None and not stands:
        raise HomeNotReadyError(sealed=True)


async def make_home(session: AsyncSession, host: EngineHost, wanted: WantedHome) -> Rows[Change] | None:
    """Make *wanted*'s home, for a call that names one: ``None`` for a home that stands, else the make.

    With no posture at ``/home``, :class:`HomeNotReadyError` is raised.
    The home is made by ``mkdir_rows``, with ``exist_ok`` and no parents,
    by the caller's own authority so the row is the caller's, and
    unjudged, since the caller may not create at ``/home``. A ``mkdir``
    of the home itself runs it as the call's own change; for any other
    call the storage runs it alone, in a transaction before the call's.
    """
    if await _home_stands(session, host, wanted):
        return None
    assert wanted.path is not None, "a call that names no home makes none"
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


async def _home_stands(session: AsyncSession, host: EngineHost, wanted: WantedHome) -> bool:
    """Whether a live row stands at *wanted*'s home, beneath a sealed ``/home``.

    One statement reads, each by its key, the posture row at ``/home``
    and the home's live row. With no posture, :class:`HomeNotReadyError`
    is raised, whether or not the home stands: a directory a host made
    there first is as open as its root until ``/home`` is sealed.
    """
    entry, grants = host.tables.entry, host.tables.grants
    posture = select(grants.c.level).where(grants.c.path_prefix == HOME_ROOT, grants.c.principal_id == EVERYONE_NAME)
    home = select(entry.c.entry_id).where(entry.c.path == wanted.path, tombstone_side(entry, trashed=False))
    read = select(posture.scalar_subquery().label("posture"), home.scalar_subquery().label("home"))
    found = (await session.execute(read)).one()
    if found.posture is None:
        raise HomeNotReadyError(sealed=False)
    return found.home is not None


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
