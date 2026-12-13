"""Rights history — one append-only row per committed rights change, in the change's own transaction.

Every committed change to ``vfs_grants`` or ``vfs_memberships`` — a grant,
a revoke, a posture change, a membership added or removed, and first touch —
adds one row to ``vfs_rights_history`` and one row per authority subject to
``vfs_rights_history_subjects`` inside the same transaction. No statement of
vfs updates or removes a history row, and a call that changes no row or rolls
back writes none. Replaying ``vfs_rights_history`` in ``(revision, ordinal)``
order reconstructs the two rights tables exactly.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, NamedTuple

from sqlalchemy import insert, select

from vfs.authority import EVERYONE_NAME, Authority
from vfs.call_ids import current_call_id
from vfs.paths import ROOT
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.failures import plain

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.storage.grants import Posture

RightsVerb = Literal["grant", "revoke", "set_posture", "add_member", "remove_member", "first_touch"]
"""The six actions recorded in ``vfs_rights_history.verb``."""


class RightsChange(NamedTuple):
    """The change-specific middle columns of one ``vfs_rights_history`` row."""

    verb: RightsVerb
    path_prefix: str | None
    principal_id: str
    group_id: str | None
    level: str | None
    previous_level: str | None
    previous_revision: int | None


class PriorGrant(NamedTuple):
    """The level and revision of the grant row a change is replacing or removing."""

    level: str
    revision: int


def who_columns(authority: Authority, *, from_call: bool = True) -> dict[str, object]:
    """Build the five caller-attribution columns shared by rights and trash history rows."""
    source = authority.source_identity
    return {
        "actor": plain(authority.actor.sub),
        "actor_kind": plain(authority.actor.kind),
        "provenance": plain(authority.provenance),
        "source_identity": None if source is None else plain(source),
        "call_id": current_call_id() if from_call else None,
    }


def who_subject_rows(key: Mapping[str, object], authority: Authority) -> list[dict[str, object]]:
    """Build one history-subjects row per distinct subject of *authority*, stamped with *key*."""
    return [{**key, "principal_id": plain(name)} for name in authority.subject_names]


def history_row(
    change: RightsChange,
    authority: Authority,
    revision: int,
    now: datetime,
    *,
    ordinal: int = 0,
    from_call: bool = True,
) -> dict[str, object]:
    """Build one fifteen-column ``vfs_rights_history`` row for *change* made by *authority* at *revision*."""
    return {
        "revision": revision,
        "ordinal": ordinal,
        "changed_at": now,
        "verb": plain(change.verb),
        "path_prefix": None if change.path_prefix is None else plain(change.path_prefix),
        "principal_id": plain(change.principal_id),
        "group_id": None if change.group_id is None else plain(change.group_id),
        "level": None if change.level is None else plain(change.level),
        "previous_level": None if change.previous_level is None else plain(change.previous_level),
        "previous_revision": change.previous_revision,
        **who_columns(authority, from_call=from_call),
    }


def subject_rows(revision: int, ordinal: int, authority: Authority) -> list[dict[str, object]]:
    """Build one ``vfs_rights_history_subjects`` row per subject of *authority*; empty under the system actor."""
    return who_subject_rows({"revision": revision, "ordinal": ordinal}, authority)


async def record(
    session: AsyncSession,
    tables: VFSTables,
    row: Mapping[str, object],
    subjects: Sequence[Mapping[str, object]],
) -> None:
    """Append one history row and its subject rows inside the caller's open transaction."""
    await session.execute(insert(tables.rights_history).values(**row))
    await bulk_insert(session, tables.rights_history_subjects, subjects)


async def record_change(
    session: AsyncSession,
    tables: VFSTables,
    change: RightsChange,
    authority: Authority,
    revision: int,
    now: datetime,
) -> None:
    """Build and append the one history row of *change* at *revision*, ordinal 0, with its subject rows."""
    await record(session, tables, history_row(change, authority, revision, now), subject_rows(revision, 0, authority))


def first_touch_row(posture: Posture, now: datetime) -> dict[str, object]:
    """Build the revision-0 ``vfs_rights_history`` row planted beside the root posture on first touch."""
    change = RightsChange(
        verb="first_touch",
        path_prefix=str(ROOT),
        principal_id=EVERYONE_NAME,
        group_id=None,
        level=posture,
        previous_level=None,
        previous_revision=None,
    )
    return history_row(change, Authority.system(), 0, now, from_call=False)


async def prior_grant(session: AsyncSession, tables: VFSTables, principal: str, path_prefix: str) -> PriorGrant | None:
    """Read the existing ``level`` and ``revision`` for *(principal, path_prefix)* under the admin lock."""
    grants = tables.grants
    stmt = select(grants.c.level, grants.c.revision).where(
        grants.c.principal_id == principal,
        grants.c.path_prefix == path_prefix,
    )
    found = (await session.execute(stmt)).one_or_none()
    if found is None:
        return None
    return PriorGrant(level=str(found.level), revision=int(found.revision))
