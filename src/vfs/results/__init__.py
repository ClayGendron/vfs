"""The answers: what comes back from every VFS operation.

``envelope`` defines ``Outcome``, the envelope every answer shares, with
``Rows``, an answer of rows, and ``ResultError``; ``kinds`` is the error
vocabulary; ``render`` and ``projection`` shape answers for output;
``execution`` defines ``Run``, what ``cli`` and ``exec`` return,
``ranking`` defines ``Ranking``, what ``search`` returns, ``graph``
defines ``Graph``, what ``traverse`` returns, ``grants`` defines
``Grants`` and ``Rungs``, what the rights verbs and ``rungs_at`` return,
and ``maintenance`` defines ``Maintenance``, what an index pass returns.

:data:`ANSWERS` names the type each verb answers with, and :func:`refused`
builds a verb's refusal as an empty answer of that type:

    refused("read", classified(ErrorKind.not_found, path=path))
"""

from typing import Any, Final, Literal, TypeVar, overload

from vfs.models import Change, EdgeChange, EntryRow, GrepHit
from vfs.results.envelope import (
    Outcome,
    ResultError,
    Rows,
    already_exists,
    changed_since_read,
    classified,
    stale_vid,
    validation_message,
    wrong_kind,
)
from vfs.results.execution import Run, SavedBlock, SavedStream
from vfs.results.grants import Grant, Grants, Membership, RelabelReport, Rungs
from vfs.results.graph import Graph
from vfs.results.kinds import (
    KIND_CONTRACTS,
    ErrorKind,
    KindContract,
    RetryClass,
    Severity,
    kind_family,
)
from vfs.results.maintenance import EmbeddingReport, Maintenance, RenderingReport, RetentionReport
from vfs.results.ranking import Ranking
from vfs.results.versions import HISTORY_BATCH_PAGE_ROWS, HISTORY_PAGE_ROWS, Versions

__all__ = [
    "ANSWERS",
    "HISTORY_BATCH_PAGE_ROWS",
    "HISTORY_PAGE_ROWS",
    "KIND_CONTRACTS",
    "EmbeddingReport",
    "ErrorKind",
    "Grant",
    "Grants",
    "Graph",
    "KindContract",
    "Maintenance",
    "Membership",
    "Outcome",
    "Ranking",
    "RelabelReport",
    "RenderingReport",
    "ResultError",
    "RetentionReport",
    "RetryClass",
    "Rows",
    "Run",
    "Rungs",
    "SavedBlock",
    "SavedStream",
    "Severity",
    "Versions",
    "already_exists",
    "changed_since_read",
    "classified",
    "kind_family",
    "refused",
    "stale_vid",
    "validation_message",
    "wrong_kind",
]

A = TypeVar("A", bound=Outcome)
"""The answer a helper that serves several verbs is handed as a type and returns."""

# ---------------------------------------------------------------------------
# The type each verb answers with
# ---------------------------------------------------------------------------

ANSWERS: Final[dict[str, type[Outcome]]] = {
    "read": Rows[EntryRow],
    "stat": Rows[EntryRow],
    "versions": Versions,
    "ls": Rows[EntryRow],
    "tree": Rows[EntryRow],
    "glob": Rows[EntryRow],
    "grep": Rows[GrepHit],
    "search": Ranking,
    "traverse": Graph,
    "write": Rows[Change],
    "edit": Rows[Change],
    "chmod": Rows[Change],
    "delete": Rows[Change],
    "restore": Rows[Change],
    "destroy": Rows[Change],
    "accept_body": Rows[Change],
    "mkdir": Rows[Change],
    "move": Rows[Change],
    "copy": Rows[Change],
    "mkedge": Rows[EdgeChange],
    "rmedge": Rows[EdgeChange],
    "grant": Grants,
    "revoke": Grants,
    "grants": Grants,
    "set_posture": Grants,
    "add_member": Grants,
    "remove_member": Grants,
    "exec": Run,
    "cli": Run,
    "rebuild": Maintenance,
    "refresh": Maintenance,
    "install_extensions": Outcome,
    "holds": Outcome,
    "admits": Outcome,
}
"""The type each verb answers with: every routed op, the fronts, and the methods that are no routed verb.

Listed, never derived. A payload or a stored answer of a verb is read by
``ANSWERS[op].from_payload``, since the type names the row: read as an
unparametrized ``Rows``, a row comes back holding its path alone. The
unrouted methods that say only whether they failed answer the bare ``Outcome``.
``rungs_at`` is omitted here because it is asked only in process and its
:class:`Rungs` answer is never stored or sent on the wire; build its refusal
with ``refused(RUNGS_AT, error, answer=Rungs)``."""

# ---------------------------------------------------------------------------
# A verb's refusal
# ---------------------------------------------------------------------------


@overload
def refused(op: Literal["cli", "exec"], *errors: ResultError) -> Run: ...


@overload
def refused(op: Literal["read", "stat", "ls", "tree", "glob"], *errors: ResultError) -> Rows[EntryRow]: ...


@overload
def refused(
    op: Literal["write", "edit", "chmod", "delete", "restore", "destroy", "accept_body", "mkdir", "move", "copy"],
    *errors: ResultError,
) -> Rows[Change]: ...


@overload
def refused(op: Literal["mkedge", "rmedge"], *errors: ResultError) -> Rows[EdgeChange]: ...


@overload
def refused(op: Literal["grep"], *errors: ResultError) -> Rows[GrepHit]: ...


@overload
def refused(op: Literal["search"], *errors: ResultError) -> Ranking: ...


@overload
def refused(op: Literal["traverse"], *errors: ResultError) -> Graph: ...


@overload
def refused(
    op: Literal["grant", "revoke", "grants", "set_posture", "add_member", "remove_member"], *errors: ResultError
) -> Grants: ...


@overload
def refused(op: Literal["rebuild", "refresh"], *errors: ResultError) -> Maintenance: ...


@overload
def refused(op: Literal["install_extensions", "holds", "admits"], *errors: ResultError) -> Outcome: ...


@overload
def refused(op: str, *errors: ResultError, answer: type[A]) -> A: ...


@overload
def refused(op: str, *errors: ResultError) -> Outcome: ...


def refused(op: str, *errors: ResultError, answer: type[Outcome] | None = None) -> Outcome:
    """An empty answer of the type *op* answers with, holding *errors*: the refusal of a verb.

    A call that names its verb in the source is typed by that name, and
    its type is ``ANSWERS[op]``. A helper that serves several verbs holds
    its verb as a value, which names no type: it passes the type it was
    handed as *answer*, and the refusal is built as that type. A call that
    does neither is typed as the envelope alone, though the answer it
    builds is still ``ANSWERS[op]``.
    """
    made = answer if answer is not None else ANSWERS[op]
    return made(ops=(op,), errors=list(errors))


def as_answer(result: Outcome, answer: type[A]) -> A:
    """Return *result*, which must be an answer of the type *answer*; ``TypeError`` names the two types otherwise.

    A helper that holds its verb as a value is handed the verb's type
    beside it, and no annotation ties the two. Where such a helper takes
    an answer from a call typed by the verb's name alone, this is the
    check that the answer is of the type it was handed.
    """
    if not isinstance(result, answer):
        msg = f"expected an answer of {answer.__name__}, and got one of {type(result).__name__}"
        raise TypeError(msg)
    return result
