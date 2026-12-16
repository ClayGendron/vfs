"""VFS exception hierarchy and the boundary raise adapter.

The answer is the only failure channel inside the mount tree — no
filesystem node ever raises these.  A caller who wants exceptions (an
ETL script populating the filesystem, where a silent failure reads as
"okay, it worked") opts in **once, at the call boundary**, via
:func:`raise_if_failed` or a raising client facade.  The original
answer is attached to the exception as ``.result`` so callers can
inspect partial successes in batch operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs.results.kinds import ErrorKind, kind_family

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.results import A, Outcome, ResultError


class VFSError(Exception):
    """Base exception for all VFS errors."""

    def __init__(self, message: str, result: Outcome | None = None) -> None:
        super().__init__(message)
        self.result = result


class NotFoundError(VFSError):
    """A path does not exist or is not the expected kind."""


class MountError(VFSError, ValueError):
    """Administration of a :term:`mount` failed — ``add_mount``/``remove_mount``.

    ``str()`` stays the prose (and ``ValueError`` keeps string-matching
    callers working); the structured evidence rides on ``errors`` — the
    ``ResultError`` list from the attached mkdir/rmdir result.
    """

    @property
    def errors(self) -> list[ResultError]:
        return list(self.result.errors) if self.result is not None else []


class UnauthenticatedError(VFSError):
    """No authority reached the router — the caller has not said who it is."""


class WriteConflictError(VFSError):
    """Write rejected — file exists with if_absent=True, or target is invalid."""


class ValidationError(VFSError):
    """Invalid arguments, patterns, or missing configuration."""


class GraphError(VFSError):
    """A graph algorithm failed."""


class SchemaMismatchError(VFSError):
    """The live database schema does not match the in-memory table definitions."""


# Kind → exception class, keyed by the kind's resolved family. An unmapped
# family (``unavailable``/``timeout``/``cancelled``/``internal``) or a kind
# with no known prefix falls back to the base ``VFSError``.
_KIND_TO_EXC: dict[ErrorKind, type[VFSError]] = {
    ErrorKind.not_found: NotFoundError,
    ErrorKind.wrong_kind: NotFoundError,
    ErrorKind.exists: WriteConflictError,
    ErrorKind.not_empty: WriteConflictError,
    ErrorKind.conflict: WriteConflictError,
    ErrorKind.changed: WriteConflictError,
    ErrorKind.cross_mount: WriteConflictError,
    ErrorKind.unauthenticated: UnauthenticatedError,
    ErrorKind.permission_denied: WriteConflictError,
    ErrorKind.policy_denied: WriteConflictError,
    ErrorKind.read_only: WriteConflictError,
    ErrorKind.invalid: ValidationError,
    ErrorKind.syntax: ValidationError,
    ErrorKind.unsupported: ValidationError,
    ErrorKind.unrecognized: ValidationError,
}


def exception_for_kind(kind: ErrorKind | str) -> type[VFSError]:
    """Return the exception class for a structured error *kind*.

    Dispatches through :func:`kind_family` — no message inspection — so an
    unknown child kind from a newer peer degrades to its known parent's
    class before falling back to base ``VFSError``.  A kind with no known
    prefix raises as base ``VFSError``, never a narrower class that would
    misstate an unknown failure.
    """
    family = kind_family(kind)
    if family is None:
        return VFSError
    return _KIND_TO_EXC.get(family, VFSError)


def raise_lone_or_group(excs: Sequence[Exception], group_message: str) -> None:
    """The one raise policy for collected failures: a lone error raises bare.

    A single failure keeps its natural type and traceback — ``except
    SomeError`` still works — and an ``ExceptionGroup`` appears only when
    there is genuinely more than one failure to report.  An empty
    collection raises nothing, so gather-style callers apply this
    unconditionally after draining a settled batch.
    """
    match list(excs):
        case []:
            return
        case [lone]:
            raise lone
        case many:
            raise ExceptionGroup(group_message, many)


def raise_if_failed(result: A) -> A:
    """Boundary adapter: turn a failed answer into its kind-mapped exception.

    The router never raises; callers who want loud failures wrap their calls
    (or use a raising client facade, which applies this to every verb).  A
    successful result passes through, so the call composes inline::

        entry = raise_if_failed(await fs.read("/a.txt")).one()

    Only **fatal** entries raise — success is derived, so a failed result
    always carries at least one, and warnings/info (loss on record,
    coverage notes) never become exceptions.  Each fatal entry raises as
    its kind's exception with the full result attached; multiple raise as
    an ``ExceptionGroup`` so a fan-out failure reports every downed
    terminal, not just the first.
    """
    if not result.success:
        raise_lone_or_group(
            [exception_for_kind(e.kind)(e.message, result) for e in result.failures], "multiple VFS errors"
        )
    return result
