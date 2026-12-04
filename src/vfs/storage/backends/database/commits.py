"""The commit of a mutation, guarded so that a commit whose outcome is unknown is never run twice.

Every mutation commits through :func:`commit`, between the seams
``mutate:before-commit`` and ``mutate:after-commit``. A failure there
leaves the change wholly in the store or wholly absent, and nothing on
the failed connection says which. The guard tells the two cases apart.
A refusal the engine asks to have retried, on a connection nobody
reported lost, means the engine rolled the transaction back, so it is
raised as it was and the retry runs the call again from its first read.
Every other driver or transport failure is raised as
:class:`CommitInDoubt`, which the retry does not catch: the call ends
after one attempt, and the classifier answers it
``vfs.unavailable.in_doubt``, not retryable, so the caller reads the
affected entries before it sends the call again.

The guard catches only the driver's errors and the transport's. A
refusal SQLAlchemy raises itself, such as a cancelled attempt's refused
commit, and a cancellation pass through it untouched. A successful
commit sends the commit and nothing else: a seam with no handler is one
dictionary lookup.

    await commit(session, host.profile, host.engine.dialect)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.exc import DBAPIError

from vfs.storage.backends.database.dialects import driver_origin, is_disconnect, is_retryable
from vfs.storage.backends.database.seams import seam

if TYPE_CHECKING:
    from sqlalchemy.engine import Dialect
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.storage.backends.database.dialects import DialectProfile

# ---------------------------------------------------------------------------
# The in-doubt signal
# ---------------------------------------------------------------------------


class CommitInDoubt(Exception):  # noqa: N818 — a control-flow signal, not an error condition
    """A commit failed without the engine saying whether the transaction landed.

    Raised from the failure that left the commit, so the driver's error
    stays on the chain as the cause. ``context`` is that error's own text,
    which the classifier shows the caller as the detail.
    """

    def __init__(self, context: str) -> None:
        super().__init__(context)
        self.context = context


# ---------------------------------------------------------------------------
# The guarded commit
# ---------------------------------------------------------------------------


async def commit(session: AsyncSession, profile: DialectProfile, dialect: Dialect) -> None:
    """Commit *session*'s transaction, raising :class:`CommitInDoubt` when the outcome is unknown.

    A ``DBAPIError`` whose code is in *profile*'s retryable sets, on a
    connection that SQLAlchemy and *dialect* both leave alive, is raised
    as it is, for the retry to run the call again. A retryable code on a
    connection reported lost is in doubt, since the commit may have
    reached the engine before the loss.
    """
    try:
        await seam("mutate:before-commit")
        await session.commit()
        await seam("mutate:after-commit")
    except (DBAPIError, OSError) as exc:
        if isinstance(exc, DBAPIError) and is_retryable(profile, exc) and not is_disconnect(dialect, exc):
            raise
        raise CommitInDoubt(str(driver_origin(exc))) from exc
