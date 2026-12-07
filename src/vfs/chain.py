"""The judge of rows a call already holds: which of them the glob gates admit.

The router's root probe stats the roots a ``glob`` names and holds
their rows. Those rows are judged here, against the call's gates, with
no path resolved and no storage reached.

    kept, completed = await judge_in_hand(gates, rows, deadline)

The judging runs on the process pool under a wall, and a judging that
reaches it returns the rows it finished and says it did not complete.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from vfs.models import Row
from vfs.offload import judge_rows, offload_pool
from vfs.paths import extract_extension

if TYPE_CHECKING:
    from vfs.deadline import Deadline
    from vfs.pattern_matching import GlobGates

# The row a caller holds: judged by its path alone, and handed back as it came.
R = TypeVar("R", bound=Row)

# ---------------------------------------------------------------------------
# Judge, then admit
# ---------------------------------------------------------------------------


async def judge_in_hand(gates: GlobGates, rows: list[R], deadline: Deadline) -> tuple[list[R], bool]:
    """The rows in hand *gates* admit, judged in one hop on the process pool; and whether all were judged.

    Rows keep their order and duplicates, and no meta rule applies:
    what a caller holds is never hidden. With no rows, or no pattern
    to judge, no hop is made and *deadline* is not read.
    """
    if not rows or not gates.has_patterns:
        return [row for row in rows if gates.admits(0, extract_extension(row.path))], True
    judged = [(str(row.path), row.path.name) for row in rows]
    verdicts, completed = await judge_rows(offload_pool(), gates, judged, deadline=deadline)
    kept = [
        row for row, verdict in zip(rows, verdicts, strict=True) if gates.admits(verdict, extract_extension(row.path))
    ]
    return kept, completed
