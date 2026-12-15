"""The mode verb for ``DatabaseStorage``: ``chmod`` sets and clears a file's executable bit.

The bit is one boolean column of the entries row. ``chmod`` locks the
live rows at its targets, judges them on the ladder, and then sets the
bit, one more version and ``updated_at`` on each row whose bit differs,
in one ``UPDATE`` for each membership chunk. It mints no version row,
since it replaces no body; it adds nothing to a parent's version, since
no child was made, removed or renamed; and it clears no index stamp, so
no index pass visits a file for it. A row that already holds the bit is
reported ``unchanged`` and written by no statement, so a ``chmod`` sent
twice changes nothing the second time.

    await chmod_rows(session, tables, profile, budget, targets=[Path("/s.sh")], executable=True, gate=gate, mint=mint)
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, cast

from sqlalchemy import update

from vfs.models import CONTENT_KINDS, Change
from vfs.models.rows import vid_at
from vfs.results import ErrorKind, ResultError, Rows, classified, refused, wrong_kind
from vfs.storage.backends.database.descent import hinted, tombstone_side
from vfs.storage.backends.database.dialects import StaleSnapshot, chunked
from vfs.storage.backends.database.membership import locked_lookup, membership
from vfs.storage.backends.database.seams import seam
from vfs.storage.backends.database.session_changes import ChangeNote, notes_of

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from sqlalchemy import Column, Table
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import VFSTables
    from vfs.paths import Path
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.vid import VidMint

# The columns the lock reads: identity, what the ladder judges, and the bit the update compares.
_LOCKED_COLUMNS: Final[tuple[str, ...]] = (
    "entry_id",
    "path",
    "kind",
    "version",
    "executable",
    "owner_id",
    "everyone_level",
)


# ---------------------------------------------------------------------------
# The verb
# ---------------------------------------------------------------------------


async def chmod_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    targets: Sequence[Path],
    executable: bool,
    gate: Callable[[AsyncSession], Awaitable[list[ResultError]]],
    mint: VidMint,
) -> Rows[Change]:
    """Set every target's executable bit to *executable*, or refuse the whole call.

    The live rows at the targets are locked first, in sorted chunks, so
    rival lockers lock in one order, and *gate* then judges the locked
    rows as ``edit`` judges a file, the owner floor included. A target
    the lock did not find is ``not_found``, with the trashed hint where
    a deleted row stands: for a named caller the ladder has already said
    so, and for the system actor, whose ladder reads nothing, this step
    does. A directory is ``wrong_kind``. One refusal refuses every
    target, and nothing is written.

    A locked row the update does not return raises
    :class:`StaleSnapshot`, and the call runs again from its first statement.
    """
    entry = tables.entry
    locked = await _lock(session, entry, profile, membership_budget, targets)
    if refusals := await gate(session):
        return refused("chmod", *refusals)
    ordered = list(dict.fromkeys(targets))
    errors: list[ResultError] = [classified(ErrorKind.not_found, t) for t in ordered if str(t) not in locked]
    errors += [wrong_kind(row["kind"], t) for t in ordered if (row := locked.get(str(t))) and _is_directory(row)]
    if errors:
        return refused("chmod", *await hinted(session, entry, errors, profile, membership_budget))
    # The window between the lock and the update; tests stage a rival or move the caller's rights here.
    await seam("chmod:before-update")
    changing = sorted(row["entry_id"] for row in locked.values() if row["executable"] != executable)
    landed = await _set_bits(session, entry, profile, membership_budget, changing, executable)
    rows: list[Change] = []
    notes = notes_of(session)
    for target in ordered:
        row = locked[str(target)]
        version = landed.get(row["entry_id"], row["version"])
        if notes is not None and row["entry_id"] in landed:
            notes.append(
                ChangeNote(
                    "mode",
                    row["kind"],
                    row["entry_id"],
                    str(target),
                    version_before=row["version"],
                    version_after=version,
                    executable_before=bool(row["executable"]),
                )
            )
        rows.append(
            Change(
                path=target,
                kind=row["kind"],
                executable=executable,
                version=version,
                vid=vid_at(mint, row["entry_id"], version),
                status="updated" if row["entry_id"] in landed else "unchanged",
            )
        )
    return Rows[Change](ops=("chmod",), rows=rows)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _lock(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, targets: Sequence[Path]
) -> dict[str, RowMapping]:
    """The live row at each target, locked to the transaction's end, keyed by path."""
    columns: list[Column[Any]] = [entry.c[name] for name in _LOCKED_COLUMNS]
    locked: dict[str, RowMapping] = {}
    for chunk in chunked(sorted({str(target) for target in targets}), membership_budget):
        stmt = locked_lookup(entry.c.path, chunk, columns, profile).where(tombstone_side(entry, trashed=False))
        locked.update({mapping["path"]: mapping for mapping in (await session.execute(stmt)).mappings()})
    return locked


async def _set_bits(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[str],
    executable: bool,
) -> dict[str, int]:
    """Set the bit on each row of *entry_ids*, one more version and the time; the version each row now holds."""
    now = datetime.now(UTC)
    landed: dict[str, int] = {}
    for chunk in chunked(list(entry_ids), membership_budget):
        stmt = (
            update(entry)
            .where(membership(entry.c.entry_id, chunk, profile), tombstone_side(entry, trashed=False))
            .values(executable=executable, version=entry.c.version + 1, updated_at=now)
            .returning(entry.c.entry_id, entry.c.version)
        )
        result = cast("CursorResult[Any]", await session.execute(stmt))
        landed.update({row.entry_id: row.version for row in result})
    if missed := len(entry_ids) - len(landed):
        raise StaleSnapshot(f"{missed} locked row(s) left the live side before their executable bit was set")
    return landed


def _is_directory(row: RowMapping) -> bool:
    """Whether the locked row is a directory, which carries no executable bit."""
    return row["kind"] not in CONTENT_KINDS
