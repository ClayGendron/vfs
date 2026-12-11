"""What a program returns: :class:`Run`, the exit status of a refusal, and the lift onto it.

``cli`` runs a line of the shell and ``exec`` runs the thing at a path. Each
answers with what was printed and how it exited, as a ``Run``, refusals
included, so a caller reads ``exit_code`` without asking what came back:

    answer = fs.exec("/tools/geocode", ["--q", "Paris"])
    answer.stdout, answer.stderr, answer.exit_code      # ("48.85 2.35\\n", "", 0)
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Final, NamedTuple, NoReturn, Self, cast

from pydantic import Field, field_validator

from vfs.result_errors import ErrorKind, Severity, kind_family
from vfs.results.envelope import Outcome
from vfs.results.projection import validate_projection
from vfs.results.render import fit_output

if TYPE_CHECKING:
    from vfs.result_errors import ResultError

NOT_RUN: Final = 126
"""The status of a thing found and not run: refused for rights, unsupported, closed or unavailable."""

LINE_HINT: Final = "narrow the command or redirect it to a file"
"""The hint of the marker that ends the cut text of a shell line."""

# What ``Run.merge`` raises with: the envelope's merge would answer a run with empty streams.
_NO_MERGE: Final = "a Run is not merged: one program ran, and its output is not joined"

# The status of a refusal by its kind; a kind's children take its status unless named here.
_EXIT_STATUS: Final[dict[str, int]] = {
    ErrorKind.invalid: 2,
    ErrorKind.not_found: 127,
    ErrorKind.timeout: 124,
    ErrorKind.cancelled: 130,
    ErrorKind.authority_budget: NOT_RUN,
    ErrorKind.budget_exhausted: 137,
}

# The fields a Run holds of its own, which another answer's extras may not stand in for.
_OWN_FIELDS: Final = frozenset({"stdout", "stderr", "exit_code", "statuses", "fuel_used"})

# ---------------------------------------------------------------------------
# What a program returns
# ---------------------------------------------------------------------------


class Run(Outcome):
    """What ``cli`` and ``exec`` return: what was printed, and how it exited.

    ``success`` keeps the envelope's meaning, no fatal error, which here
    says the line or the thing was run as written; ``exit_code`` says how
    it fared. A program that ran and exited 1 is ``success=True`` with
    ``exit_code=1``, as ``subprocess.run`` keeps a program's exit apart
    from the call's own failure. For a line, a command that exits non-zero
    or a verb vfs refused inside it leaves ``success`` true:
    ``cat f 2>/dev/null || touch f`` is a line working as written. The
    call fails when the line did not parse, holds a refused construct, or
    a budget, the deadline or a cancel ended it, and when the thing at a
    path was not run. The errors are the classified facts: why it did not
    run to its end, and, as warnings, each distinct thing vfs refused
    inside a line.

    A ``Run`` holds no rows and has no length: what a program found is in
    what it printed. The streams are text, decoded as UTF-8 with invalid
    bytes replaced. The exit status is an integer from 0 to 255, as a
    shell's ``$?`` is; one outside that range raises ``ValidationError``.
    Boolean values are rejected for ``exit_code``, ``fuel_used``, and
    elements of ``statuses`` rather than coerced to ``0`` or ``1``.

    :meth:`from_payload` fails closed on any malformed field: quarantined
    envelope fields carry error severity so ``success`` becomes ``False``,
    and every failed ``Run`` reconstructed from a payload carries a
    non-zero ``exit_code`` lifted from its errors.
    """

    _envelope_quarantine_severity: ClassVar[Severity] = Severity.error

    stdout: str = ""
    """What was written to standard output."""
    stderr: str = ""
    """What was written to standard error."""
    exit_code: int = Field(0, ge=0, le=255)
    """``$?``: the last command's status, or the status of the refusal when nothing ran. For a line, 2 when it
    could not run as written, 124 when its deadline passed, 130 when it was cancelled and 137 when a budget ended it."""
    statuses: tuple[tuple[int, ...], ...] = ()
    """``PIPESTATUS`` after each pipeline of a line's top level that set it, in order: ``((1, 0),)`` for
    ``cat /nope | wc -l``. A pipeline inside a loop, a function or a compound command adds no entry
    of its own, so the tuple is bounded by the line's text. A pipeline that did not run, a function
    definition and a compound command that ran no pipeline set none and add no entry. Empty for ``exec``."""
    fuel_used: int = 0
    """The instructions a line executed inside the machine's module, a function of the line and its replies.
    0 for ``exec``."""

    @field_validator("exit_code", "fuel_used", mode="before")
    @classmethod
    def _reject_bool_int(cls, value: Any) -> Any:
        if isinstance(value, bool):
            msg = "boolean is not a valid integer"
            raise ValueError(msg)
        return value

    @field_validator("statuses", mode="before")
    @classmethod
    def _reject_bool_statuses(cls, value: Any) -> Any:
        if isinstance(value, Iterable) and not isinstance(value, (str, bytes, bytearray, Mapping)):
            normalized: list[Any] = []
            for pipeline in value:
                if isinstance(pipeline, Iterable) and not isinstance(pipeline, (str, bytes, bytearray, Mapping)):
                    inner = list(pipeline)
                    if any(isinstance(code, bool) for code in inner):
                        msg = "boolean is not a valid integer"
                        raise ValueError(msg)
                    normalized.append(inner)
                else:
                    normalized.append(pipeline)
            return normalized
        return value

    @classmethod
    def _after_from_payload(cls, result: Any) -> Self:
        return cast("Self", run_of(result))

    @classmethod
    def merge(cls, results: Iterable[Outcome], *, op: str | None = None) -> NoReturn:
        """Raise ``TypeError``: a ``Run`` has no merge, and so no fan-out merge either.

        One program ran, on one mount, and what it printed and how it exited
        are its answer; the streams and statuses of two runs do not join into
        one. :meth:`Outcome.merge` still joins the envelopes of runs.
        """
        raise TypeError(_NO_MERGE)

    def to_str(
        self,
        *,
        projection: tuple[str, ...] | list[str] | None = None,
        budget: int | None = None,
        max_errors: int | None = None,
    ) -> str:
        """The standard output, then the standard error, then the facts after a blank line.

        It prints what bash prints: no word for an empty answer and no
        mark on a directory. A bad *projection* raises, as on any answer.
        Under a line that did not parse, two more lines follow the facts:
        the source line around the place, then a ``^`` under it, as
        :func:`caret_lines` draws them; a budget never cuts them.

        *budget* keeps the printed lines that fit, each whole with its
        newline, then one marker line,
        ``[output truncated: N characters removed, R rows remaining; <hint>]``,
        then every fact. A row of the marker is one printed line, as
        ``head`` and ``wc -l`` count them, and a last line printed without
        its newline counts too. The hint of a ``cli`` line says to narrow
        the command or redirect it to a file, and ``exec`` gives none. The
        text is never longer than the unbudgeted text, and it is at most
        *budget* whenever the marker and the facts fit. The facts are never
        cut, and they grow with the distinct failures. When *max_errors* is
        given and the errors outnumber it, they print rolled up as
        :meth:`to_payload` rolls them, at most two lines for each kind.
        ``stdout``, ``stderr`` and the errors of the run are unchanged.
        """
        validate_projection(projection)
        return fit_run(self, budget=budget, max_errors=max_errors).text


# ---------------------------------------------------------------------------
# What a run's text shows
# ---------------------------------------------------------------------------


class FittedRun(NamedTuple):
    """What :func:`fit_run` drew of a run: its text, the head of each stream the text shows, and what it left out."""

    text: str
    """The text :meth:`Run.to_str` returns for the same budget and error budget."""
    stdout: str
    """The head of ``stdout`` the text shows: all of it when nothing was cut."""
    stderr: str
    """The head of ``stderr`` the text shows, empty unless all of ``stdout`` is shown."""
    characters_removed: int
    """The characters of the joined streams the text leaves out, as its marker counts them: 0 when nothing was cut."""
    rows_remaining: int
    """The printed lines the text leaves out, as its marker counts them: 0 when nothing was cut."""
    hint: str | None
    """The hint the marker of a cut text gives: :data:`LINE_HINT` for ``cli``, and ``None`` for ``exec``."""


def fit_run(run: Run, *, budget: int | None, max_errors: int | None) -> FittedRun:
    """:meth:`Run.to_str`'s text, with the head of each stream it shows and the counts of what it left out.

    The text keeps a head of ``stdout + stderr``, whole printed lines, so
    the head is split where ``stdout`` ends: a line that joins the last of
    ``stdout`` to the first of ``stderr`` is shown in both or in neither.
    The errors are rolled as *max_errors* rolls them in ``to_str``.
    """
    errors = run._errors_rolled_beyond(max_errors).errors
    hint = LINE_HINT if run.op == "cli" else None
    output = run.stdout + run.stderr
    block = next((lines for lines in map(caret_lines, run.errors) if lines is not None), None)
    if block is not None and budget is not None:
        budget = max(0, budget - len(block) - 1)
    fitted = fit_output(output, errors, budget=budget, hint=hint)
    text = fitted.text if block is None else f"{fitted.text}\n{block}"
    stdout = run.stdout[: fitted.shown]
    stderr = run.stderr[: max(0, fitted.shown - len(run.stdout))]
    return FittedRun(text, stdout, stderr, len(output) - fitted.shown, fitted.rows_remaining, hint)


CARET_WINDOW: Final = 80
"""Characters of a source line kept as ``text`` around a syntax error's place; a longer line is
cut to this many with the place inside them."""


def with_caret(source: str, fields: dict[str, Any]) -> dict[str, Any]:
    """``fields`` of a start failure, and for one with an ``offset``, the ``text`` of its line around
    the place (at most :data:`CARET_WINDOW` characters) and the ``caret`` index inside it."""
    offset = fields.get("offset")
    if type(offset) is not int:
        return fields
    encoded = source.encode()
    start = encoded.rfind(b"\n", 0, offset) + 1
    end = encoded.find(b"\n", offset)
    line = encoded[start : len(encoded) if end < 0 else end].decode(errors="replace")
    index = len(encoded[start:offset].decode(errors="replace"))
    first = max(0, min(index - CARET_WINDOW // 2, len(line) - CARET_WINDOW))
    return {**fields, "text": line[first : first + CARET_WINDOW], "caret": index - first}


def caret_lines(fact: ResultError) -> str | None:
    """The two lines that show where a line did not parse: ``data["text"]``, then a ``^`` under
    ``data["caret"]``; ``None`` for a fact without both.

    A control character but a tab is shown as its ``\\xNN`` escape, and a format character as its
    ``\\uNNNN`` escape, so the text cannot move the cursor of whoever reads it or reorder the line.
    Under the caret, a tab stays a tab and an escape counts as many columns as it is long, so a
    terminal that expands tabs puts the ``^`` under the place; a double-width character counts one.
    """
    data = fact.data or {}
    text, caret = data.get("text"), data.get("caret")
    if not isinstance(text, str) or type(caret) is not int:
        return None
    shown = "".join(map(_shown, text))
    prefix = "".join("\t" if char == "\t" else " " * len(_shown(char)) for char in text[:caret])
    return f"{shown}\n{prefix}^"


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


def run_of(answer: Outcome) -> Run:
    """The answer of ``exec`` for *answer*: the one lift every face and the router share.

    A ``Run`` is returned unchanged, unless it failed with status 0: a
    failed call never reports 0, so its status is then read from its first
    fatal error. Any other answer becomes a ``Run`` with the same ``ops``,
    errors and extras; its rows, if it held any, are not carried, since a
    ``Run`` holds none. An answer whose own type declares a field named as
    one of a ``Run``'s keeps it, so a storage's streams and status reach
    the caller, and a status outside 0 to 255 raises ``ValidationError``,
    a fault in the storage. A plain answer has empty streams. Either way
    the status is 0 when the call succeeded with none carried, and the
    first fatal error's status when it failed with none or 0. Extras named
    like those fields are dropped: an extra is no field of the answer's
    own type.
    """
    if isinstance(answer, Run):
        if answer.success or answer.exit_code != 0:
            return answer
        return answer.model_copy(update={"exit_code": _failed_status(answer)})
    declared = type(answer).model_fields
    own = {name: getattr(answer, name) for name in _OWN_FIELDS if name in declared}
    if not answer.success and not own.get("exit_code"):
        own["exit_code"] = _failed_status(answer)
    extras = {name: value for name, value in (answer.model_extra or {}).items() if name not in _OWN_FIELDS}
    return Run(ops=answer.ops, errors=answer.errors, **own, **extras)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _shown(char: str) -> str:
    """``char`` as the caret's text shows it: a control character but a tab, or a format character
    such as a bidirectional override, as its escape, so the text cannot reorder a terminal's display."""
    category = unicodedata.category(char)
    if char != "\t" and category == "Cc":
        return f"\\x{ord(char):02x}"
    if category == "Cf":
        return f"\\u{ord(char):04x}" if ord(char) <= 0xFFFF else f"\\U{ord(char):08x}"
    return char


def _failed_status(answer: Outcome) -> int:
    """The status of the first fatal error of a failed *answer*."""
    fatal = next(error for error in answer.errors if error.is_fatal)
    return exit_status(fatal.kind)
