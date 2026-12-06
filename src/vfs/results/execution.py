"""What a program returns: :class:`ExecResult`, the exit status of a refusal, and the lift onto it.

``exec`` runs the thing at a path and answers with what it printed and how
it exited. Every answer of the verb is an ``ExecResult``, refusals
included, so a caller reads ``exit_code`` without asking what came back:

    answer = fs.exec("/tools/geocode", ["--q", "Paris"])
    answer.stdout, answer.stderr, answer.exit_code      # ("48.85 2.35\\n", "", 0)
"""

from __future__ import annotations

from typing import Final

from pydantic import Field

from vfs.result_errors import ErrorKind, kind_family
from vfs.results.envelope import Result
from vfs.results.projection import validate_projection
from vfs.results.render import render_errors

NOT_RUN: Final = 126
"""The status of a thing found and not run: refused for rights, unsupported, closed or unavailable."""

# The status of a refusal by its kind; a kind's children take its status unless named here.
_EXIT_STATUS: Final[dict[str, int]] = {
    ErrorKind.invalid: 2,
    ErrorKind.not_found: 127,
    ErrorKind.timeout: 124,
    ErrorKind.cancelled: 130,
    ErrorKind.authority_budget: NOT_RUN,
    ErrorKind.budget_exhausted: 137,
}

# The fields an ExecResult holds of its own, which a plain result's extras may not stand in for.
_OWN_FIELDS: Final = frozenset({"stdout", "stderr", "exit_code"})

# ---------------------------------------------------------------------------
# What a program returns
# ---------------------------------------------------------------------------


class ExecResult(Result):
    """What ``exec`` returns: a :class:`Result` with what the thing printed and its exit status.

    ``success`` keeps the envelope's meaning, no fatal error, which here
    says the thing was run; ``exit_code`` says how it fared. A program that
    ran and exited 1 is ``success=True`` with ``exit_code=1``, as
    ``subprocess.run`` keeps a program's exit apart from the call's own
    failure. A refusal made before anything ran carries the status its
    error's kind names, as :func:`exit_status` says, and empty streams.
    The streams are text, decoded as UTF-8 with invalid bytes replaced.
    The exit status is an integer from 0 to 255, as a shell's ``$?`` is;
    a storage that builds one outside that range raises ``ValidationError``.
    """

    ops: tuple[str, ...] = ("exec",)
    """Always ``("exec",)`` for an answer of the verb."""
    stdout: str = ""
    """What the thing wrote to standard output."""
    stderr: str = ""
    """What the thing wrote to standard error."""
    exit_code: int = Field(0, ge=0, le=255)
    """The exit status: 0 when the thing succeeded, and the status of the refusal when it did not run."""

    def to_str(self, *, projection: tuple[str, ...] | list[str] | None = None) -> str:
        """The standard output, then the standard error, then the facts after a blank line.

        A bad *projection* raises, as on any result.
        """
        validate_projection(projection)
        facts = render_errors(self.errors)
        printed = self.stdout + self.stderr
        return f"{printed}\n{facts}" if facts else printed


# ---------------------------------------------------------------------------
# The exit status of a refusal, and the lift
# ---------------------------------------------------------------------------


def exit_status(kind: ErrorKind | str) -> int:
    """The exit status of a refusal of *kind*, read from the kind and its dotted parents.

    ``invalid`` and its children answer 2, a usage error; ``not_found`` 127,
    nothing found at the path; ``timeout`` 124; ``cancelled`` 130;
    ``budget_exhausted.authority`` 126, since the caller's rights could not
    be resolved and nothing ran; ``budget_exhausted`` and its other children
    137, a budget that ended the run. Every other kind, an unknown one
    included, answers 126: found and not run.
    """
    value = str(kind_family(kind) or kind)
    while True:
        status = _EXIT_STATUS.get(value)
        if status is not None:
            return status
        if "." not in value:
            return NOT_RUN
        value = value.rsplit(".", 1)[0]


def exec_result(result: Result) -> ExecResult:
    """The answer of ``exec`` for *result*: the one lift every face and the router share.

    An ``ExecResult`` is returned unchanged, unless it failed with status 0:
    a failed call never reports 0, so its status is then read from its first
    fatal error. Any other result becomes an ``ExecResult`` with the same
    ``ops``, rows, errors, listing key and extras. A result whose own type
    declares fields named ``stdout``, ``stderr`` or ``exit_code``, as a
    :class:`~vfs.shell.LineResult` does, keeps them, so a storage's streams
    and status reach the caller; its other own fields are not carried, and
    a status outside 0 to 255 raises ``ValidationError``, a fault in the
    storage. A plain result has empty streams. Either way the status is 0
    when the call succeeded with none carried, and the first fatal error's
    status when it failed with none or 0. Extras named like the three
    fields are dropped: an extra is no field of the answer's own type.
    """
    if isinstance(result, ExecResult):
        if result.success or result.exit_code != 0:
            return result
        return result.model_copy(update={"exit_code": _failed_status(result)})
    declared = type(result).model_fields
    own = {name: getattr(result, name) for name in _OWN_FIELDS if name in declared}
    if not result.success and not own.get("exit_code"):
        own["exit_code"] = _failed_status(result)
    extras = {name: value for name, value in (result.model_extra or {}).items() if name not in _OWN_FIELDS}
    return ExecResult(
        ops=result.ops,
        observations=result.observations,
        errors=result.errors,
        next_after=result.next_after,
        **own,
        **extras,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _failed_status(result: Result) -> int:
    """The status of the first fatal error of a failed *result*."""
    fatal = next(error for error in result.errors if error.is_fatal)
    return exit_status(fatal.kind)
