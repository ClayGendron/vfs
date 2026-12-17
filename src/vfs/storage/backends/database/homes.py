"""A caller's home beneath ``/home``: which call makes it, and the make in the call's own transaction.

A root storage that keeps homes makes a caller's home the first time
that caller writes beneath it. The make runs first in the write's own
transaction, before the write is judged:

    wanted = home_wanted(authority, destinations, itself=op == "mkdir")
    if wanted is not None:
        made = await make_home(session, host, wanted)   # raises UnsealedHomeError on an unsealed /home

``UnsealedHomeError`` rolls the whole transaction back, claim and filing
with it; the storage then seals ``/home`` in transactions of its own and
runs the call again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from sqlalchemy import select

from vfs.authority import EVERYONE_NAME, home_of
from vfs.paths import HOME_ROOT, Path, address_of
from vfs.storage.backends.database.serialized import point_row
from vfs.storage.backends.database.session_changes import NOTES_KEY
from vfs.storage.backends.database.writes import mkdir_rows

if TYPE_CHECKING:
    from collections.abc import Iterable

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
    """A home a call would make: its path, the caller it is made for, and whether the call names the home itself."""

    path: str
    authority: Authority
    itself: bool


# ---------------------------------------------------------------------------
# Which call makes a home
# ---------------------------------------------------------------------------


def home_wanted(
    keeps_homes: bool, authority: Authority, destinations: Iterable[str], *, itself: bool = False
) -> WantedHome | None:
    """The home a call of *authority* to *destinations* would make, or ``None`` for a call that makes none.

    A call makes its caller's home where the storage keeps homes, the
    caller has one, and a destination lies strictly beneath it; with
    *itself*, which a ``mkdir`` alone passes, a destination that is the
    home's own path makes it too. One call makes at most one home,
    whatever the number of its destinations. A trash path is read as the
    live path it addresses.
    """
    home = home_of(authority) if keeps_homes else None
    if home is None:
        return None
    beneath = home + "/"
    named = False
    for destination in destinations:
        live = address_of(destination).stored
        if live.startswith(beneath):
            return WantedHome(home, authority, itself=False)
        named = named or live == home
    return WantedHome(home, authority, itself=True) if itself and named else None


# ---------------------------------------------------------------------------
# The make
# ---------------------------------------------------------------------------


async def make_home(session: AsyncSession, host: EngineHost, wanted: WantedHome | None) -> Rows[Change] | None:
    """Make *wanted*'s home in the call's transaction: ``None`` for no home wanted or one that stands, else the make.

    One point read by key of the home's row; where a live row stands
    nothing more is done. Where none stands, one read of the posture row
    at ``/home``: with none, :class:`UnsealedHomeError` is raised. Otherwise
    the home is made by ``mkdir_rows``, with ``exist_ok`` and no parents,
    by the caller's own authority so the row is the caller's, and
    unjudged, since the caller may not create at ``/home``. A make on the
    way to a deeper path files no change of a session; a ``mkdir`` of
    the home itself is the call's own change and is filed as one.
    """
    if wanted is None:
        return None
    entry, grants = host.tables.entry, host.tables.grants
    if await point_row(session, entry, wanted.path, ("entry_id",)) is not None:
        return None
    posture = select(grants.c.level).where(grants.c.path_prefix == HOME_ROOT, grants.c.principal_id == EVERYONE_NAME)
    if (await session.execute(posture)).first() is None:
        raise UnsealedHomeError(wanted.path)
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
