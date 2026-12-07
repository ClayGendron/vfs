"""The answers: what comes back from every VFS operation.

``envelope`` defines ``Outcome``, the envelope every answer shares, with
``Rows``, an answer of rows, and ``ResultError``; ``kinds`` is the error
vocabulary; ``render`` and ``projection`` shape answers for output;
``execution`` defines ``Run``, what ``cli`` and ``exec`` return, and
``ranking`` defines ``Ranking``, what ``search`` returns.

:data:`ANSWERS` names the type each verb answers with, and :func:`refused`
builds a verb's refusal as an empty answer of that type:

    refused("read", classified(ErrorKind.not_found, path=path))
"""

from typing import Any, Final, Literal, TypeVar, overload

from vfs.models import Change, EdgeChange, EntryRow, GrepHit, Observation
from vfs.results.envelope import (
    Outcome,
    ResultError,
    Rows,
    already_exists,
    classified,
    stale_vid,
    validation_message,
    wrong_kind,
)
from vfs.results.execution import Run
from vfs.results.kinds import (
    KIND_CONTRACTS,
    ErrorKind,
    KindContract,
    RetryClass,
    Severity,
    kind_family,
)
from vfs.results.ranking import Ranking

__all__ = [
    "ANSWERS",
    "KIND_CONTRACTS",
    "ErrorKind",
    "KindContract",
    "Outcome",
    "Ranking",
    "ResultError",
    "RetryClass",
    "Rows",
    "Run",
    "Severity",
    "already_exists",
    "classified",
    "kind_family",
    "refused",
    "stale_vid",
    "validation_message",
    "wrong_kind",
]

A = TypeVar("A", bound=Outcome)
"""The answer a helper that serves several verbs is handed as a type and returns."""

ANSWERS: Final[dict[str, type[Outcome]]] = {
    "read": Rows[EntryRow],
    "stat": Rows[EntryRow],
    "ls": Rows[EntryRow],
    "tree": Rows[EntryRow],
    "glob": Rows[EntryRow],
    "grep": Rows[GrepHit],
    "search": Ranking,
    "traverse": Rows[Observation],
    "write": Rows[Change],
    "edit": Rows[Change],
    "chmod": Rows[Change],
    "delete": Rows[Change],
    "restore": Rows[Change],
    "destroy": Rows[Change],
    "mkdir": Rows[Change],
    "move": Rows[Change],
    "copy": Rows[Change],
    "mkedge": Rows[EdgeChange],
    "rmedge": Rows[EdgeChange],
    "grant": Rows[Observation],
    "revoke": Rows[Observation],
    "grants": Rows[Observation],
    "set_posture": Rows[Observation],
    "add_member": Rows[Observation],
    "remove_member": Rows[Observation],
    "exec": Run,
    "cli": Run,
    "rebuild": Rows[Observation],
    "refresh": Rows[Observation],
    "install_extensions": Rows[Observation],
    "holds": Rows[Observation],
}
"""The type each verb answers with: every routed op, the fronts, and the methods that are no routed verb.

Listed, never derived. A payload or a stored answer of a verb is read by
``ANSWERS[op].from_payload``, since the type names the row: read as an
unparametrized ``Rows``, a row comes back holding its path alone."""

# ---------------------------------------------------------------------------
# A verb's refusal
# ---------------------------------------------------------------------------


@overload
def refused(op: Literal["cli", "exec"], *errors: ResultError) -> Run: ...


@overload
def refused(op: Literal["read", "stat", "ls", "tree", "glob"], *errors: ResultError) -> Rows[EntryRow]: ...


@overload
def refused(
    op: Literal["write", "edit", "chmod", "delete", "restore", "destroy", "mkdir", "move", "copy"],
    *errors: ResultError,
) -> Rows[Change]: ...


@overload
def refused(op: Literal["mkedge", "rmedge"], *errors: ResultError) -> Rows[EdgeChange]: ...


@overload
def refused(op: Literal["grep"], *errors: ResultError) -> Rows[GrepHit]: ...


@overload
def refused(op: Literal["search"], *errors: ResultError) -> Ranking: ...


@overload
def refused(op: str, *errors: ResultError, answer: type[A]) -> A: ...


@overload
def refused(op: str, *errors: ResultError) -> Rows[Any]: ...


def refused(op: str, *errors: ResultError, answer: type[Outcome] | None = None) -> Outcome:
    """An empty answer of the type *op* answers with, holding *errors*: the refusal of a verb.

    The type is ``ANSWERS[op]``, so an *op* the table does not name raises
    ``KeyError``. A helper that serves several verbs passes the type it
    was handed as *answer*, and the refusal is built as that type.
    """
    made = answer if answer is not None else ANSWERS[op]
    return made(ops=(op,), errors=list(errors))
