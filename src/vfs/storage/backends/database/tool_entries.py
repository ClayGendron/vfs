"""The entries of tools in a root storage: the read of what is stored, the guard of a write, and the mark.

A process that starts reads the stored hash of every tool it registers in
one statement a budget slice, and writes the manuals that differ through
the write builder as the system, then marks them:

    refusals = tool_refusals(texts, keeps_tools=host.keeps_tools)     # before any statement
    entries, refusals = tool_entries(texts)                           # or why a text is refused
    stored = await read_stored_tools(session, entry, profile, budget, paths)
    await mark_tools(session, entry, profile, budget, paths)          # after write_rows, in its transaction

No caller's verb reaches any of them; the mark is a column no answer shows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import ValidationError
from sqlalchemy import update

from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, classified, validation_message
from vfs.storage.backends.database.descent import rows_by_path, tombstone_side
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership
from vfs.storage.protocol import TOOL_HEADS, StoredTool

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.protocol import ToolText


# ---------------------------------------------------------------------------
# The guard of a write of tools
# ---------------------------------------------------------------------------


def tool_refusals(texts: Sequence[ToolText], *, keeps_tools: bool) -> list[ResultError]:
    """Why a write of *texts* is refused whole: the storage keeps no tools, or a path is not strictly beneath a head.

    Judged on the paths alone, before any statement, so a marked row never stands where the cap does not hold.
    """
    if not keeps_tools:
        return [classified(ErrorKind.invalid, detail="this storage keeps no tools: keep_tools was never called")]
    return [
        classified(ErrorKind.invalid, detail=f"a tool's entry stands strictly beneath /bin or /mcp, not at {text.path}")
        for text in texts
        if not beneath_a_head(text.path)
    ]


def tool_entries(texts: Sequence[ToolText]) -> tuple[list[Entry], list[ResultError]]:
    """Each text as the executable file entry the write builder writes, and why each text ``Entry`` refuses is refused.

    Called once the paths are judged, before any statement: a text with a NUL or a lone surrogate,
    which a connected server's reply can carry, refuses the write whole, ``vfs.invalid``.
    """
    entries: list[Entry] = []
    refusals: list[ResultError] = []
    for text in texts:
        path = Path(text.path)
        try:
            entries.append(Entry(path=path, content=text.text, executable=True))
        except ValidationError as exc:
            refusals.append(classified(ErrorKind.invalid, path, detail=validation_message(exc)))
    return entries, refusals


def beneath_a_head(path: str) -> bool:
    """Whether *path* is a valid path, already normal, that stands strictly beneath one of the heads."""
    try:
        normal = str(Path(path))
    except ValueError:
        return False
    return normal == path and any(path.startswith(head + "/") for head in TOOL_HEADS)


# ---------------------------------------------------------------------------
# The read of stored tools and the mark
# ---------------------------------------------------------------------------


async def read_stored_tools(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, paths: Iterable[str]
) -> dict[str, StoredTool]:
    """The kind, hash, executable bit and mark of the live row at each of *paths*; one select a budget slice.

    Judges no rights and reads no body; a path with no live row is absent from the answer.
    """
    columns = [entry.c.path, entry.c.kind, entry.c.content_hash, entry.c.executable, entry.c.tool]
    found = await rows_by_path(session, entry, paths, columns, profile, membership_budget, side="live")
    return {
        path: StoredTool(
            kind=row["kind"],
            content_hash=row["content_hash"],
            executable=bool(row["executable"]),
            tool=bool(row["tool"]),
        )
        for path, row in found.items()
    }


async def mark_tools(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, paths: Iterable[str]
) -> None:
    """Set the mark on the live unmarked row at each of *paths*; one update a budget slice, no version.

    A rival's update of the same rows that committed first leaves this one nothing to change, since
    each statement rereads ``tool = false`` after the row's lock is released.
    """
    for chunk in chunked(sorted(set(paths)), membership_budget):
        await session.execute(
            update(entry)
            .where(
                membership(entry.c.path, chunk, profile),
                tombstone_side(entry, trashed=False),
                entry.c.tool.is_(False),
            )
            .values(tool=True)
        )
