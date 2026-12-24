"""What a program returns: :class:`Run`, the exit status of a refusal, and the lift onto it.

``cli`` runs a line of the shell and ``exec`` runs the thing at a path. Each
answers with what was printed and how it exited, as a ``Run``, refusals
included, so a caller reads ``exit_code`` without asking what came back:

    answer = fs.exec("/tools/geocode", ["--q", "Paris"])
    answer.stdout, answer.stderr, answer.exit_code      # ("48.85 2.35\\n", "", 0)
"""

from __future__ import annotations

import shlex
import unicodedata
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Final, Literal, NamedTuple, NoReturn, Self, cast

from pydantic import BaseModel, Field, field_validator

from vfs.result_errors import ErrorKind, Severity, kind_family
from vfs.results.cut import RENDER_CHARACTER_BUDGET, checked_budget
from vfs.results.envelope import Outcome
from vfs.results.projection import validate_projection
from vfs.results.render import output_marker, printed_line_count, render_errors, whole_lines_within

if TYPE_CHECKING:
    from vfs.result_errors import ResultError

NOT_RUN: Final = 126
"""The status of a thing found and not run: refused for rights, unsupported, closed or unavailable."""

REPLY_CHARACTERS: Final = RENDER_CHARACTER_BUDGET
"""The characters of its two streams a ``cli`` or an ``exec`` through a :term:`session` returns, markers included."""

LINE_HINT: Final = "nothing was saved: narrow the command or redirect it to a file"
"""The hint of the marker that ends a cut stream of a shell line, where no stream of the reply was saved."""

EXEC_HINT: Final = "nothing was saved"
"""The hint of the marker that ends a cut stream of an ``exec``, where no stream of the reply was saved."""
_NARROW: Final = "narrow the command or redirect it to a file"

Stream = Literal["stdout", "stderr"]
"""One of the two streams of a :class:`Run`."""
STREAMS: Final[tuple[Stream, ...]] = ("stdout", "stderr")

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


class SavedStream(BaseModel, frozen=True):
    """One stream of a ``cli`` or an ``exec`` that the :term:`kernel` cut and saved whole in a :term:`session folder`.

    The reply holds the stream's first whole lines and one marker line.
    ``tail -n <rows_remaining> <path>`` prints exactly the rows the reply
    left out.
    """

    stream: Literal["stdout", "stderr"]
    """Which stream the file holds: ``stdout`` or ``stderr``."""
    path: str
    """The whole path of the file, from ``/``, as a verb takes it and not quoted for a shell."""
    characters_removed: int
    """The characters of the stream the reply left out, as its marker counts them."""
    rows_remaining: int
    """The printed lines of the stream the reply left out, as its marker counts them."""


class SavedBlock(BaseModel, frozen=True):
    """One binary block of a connected server tool's reply saved in a :term:`session folder`.

    The stream prints one line naming the media type, byte count, and path,
    while ``Run.saved`` carries the kernel's own record outside the text so a
    peer's text block cannot forge a saved file entry.
    """

    index: int
    """The 0-based position of the block in the reply's ``content`` list."""
    media_type: str
    """The validated media type of the block, or ``application/octet-stream``."""
    bytes: int
    """The decoded byte size of the saved block."""
    path: str
    """The whole path of the file, from ``/``, as a verb takes it and not quoted for a shell."""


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
    """What was written to standard output. Through a :term:`session`, when the stream passed its share of
    the reply, its first whole lines and one marker line; the whole is the file ``saved`` names."""
    stderr: str = ""
    """What was written to standard error, cut through a :term:`session` as ``stdout`` is."""
    saved: tuple[SavedStream | SavedBlock, ...] = ()
    """The files the :term:`kernel` saved in the :term:`session folder` for this reply: cut streams
    (:class:`SavedStream`, standard output first) followed by any binary blocks (:class:`SavedBlock`)
    saved from connected server tool replies in execution order. Only the kernel sets it."""
    exit_code: int = Field(0, ge=0, le=255)
    """``$?``: the last command's status, or the status of the refusal when nothing ran. For a line, 2 when it
    could not run as written, 124 when its deadline passed, 130 when it was cancelled and 137 when a budget ended it."""
    statuses: tuple[tuple[int, ...], ...] = ()
    """``PIPESTATUS`` after each top-level pipeline of a ``cli`` line or a stored script run through ``exec``,
    in order: ``((1, 0),)`` for ``cat /nope | wc -l``. A pipeline inside a loop, a function or a compound
    command adds no entry of its own, so the tuple is bounded by the source text. A pipeline that did not run,
    a function definition and a compound command that ran no pipeline set none and add no entry. Empty for
    ``exec`` of a tool or a storage that reports none."""
    fuel_used: int = 0
    """The instructions a ``cli`` line or a stored script run through ``exec`` executed inside the machine's
    module, a function of the source and its replies, and those of a program that ``exec`` ran and that ended by
    itself. A line does not count its programs'. 0 for ``exec`` of a tool or a storage that reports none."""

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

        *budget* is shared by the two streams. A stream of at most half
        of it is kept whole and the other takes the rest; when both are
        longer than half, each takes half. A stream past its share keeps
        its first printed lines that fit, each whole with its newline,
        then one marker line,
        ``[output truncated: N characters removed, R rows remaining; <hint>]``.
        So a cut text holds one marker for each cut stream, and a short
        standard error is shown whole beside a long standard output. A
        row of the marker is one printed line, as ``head`` and ``wc -l``
        count them, and a last line printed without its newline counts
        too. The hint names the file that holds the whole stream where
        ``saved`` names one, and its counts are then of that file, so
        ``tail -n R`` of it prints the rest. Where nothing was saved the
        hint says so, and for a ``cli`` line it says to narrow the
        command or redirect it to a file. The text is never longer than
        the unbudgeted text, and it is at most *budget* whenever the
        markers and the facts fit. The facts are never cut, and they
        grow with the distinct failures. When *max_errors* is given and
        the errors outnumber it, they print rolled up as
        :meth:`to_payload` rolls them, at most two lines for each kind.
        ``stdout``, ``stderr`` and the errors of the run are unchanged.
        """
        validate_projection(projection)
        return fit_run(self, budget=budget, max_errors=max_errors).text


class ExecStreams(NamedTuple):
    """Internal ``exec`` return value: ordered byte writes, the :class:`Run`, and saved blocks."""

    writes: tuple[tuple[int, bytes], ...]
    """Ordered ``(stream, bytes)`` writes (``1`` stdout, ``2`` stderr) preserved without decoding."""
    run: Run
    """The normalized :class:`Run` carrying exit status, decoded text streams, and classified errors."""
    saved: tuple[SavedBlock, ...] = ()
    """Binary blocks saved by the kernel during this ``exec`` call, in execution order."""


def writes_from_run(run: Run) -> tuple[tuple[int, bytes], ...]:
    """Encode *run*'s text streams into ordered ``(stream, bytes)`` writes, standard output first."""
    writes: list[tuple[int, bytes]] = []
    if run.stdout:
        writes.append((1, run.stdout.encode("utf-8", errors="replace")))
    if run.stderr:
        writes.append((2, run.stderr.encode("utf-8", errors="replace")))
    return tuple(writes)


# ---------------------------------------------------------------------------
# What a run's text shows
# ---------------------------------------------------------------------------


class StreamCut(NamedTuple):
    """The cut of one stream of a reply: the head kept, the marker that ends it, and what the marker counts."""

    stream: Stream
    """The stream that was cut."""
    head: str
    """The first whole lines kept."""
    characters_removed: int
    """The marker's N: the characters left out of the whole stream, or of the whole saved stream."""
    rows_remaining: int
    """The marker's R: the printed lines left out, counted as ``characters_removed`` is."""
    marker: str
    """The marker line, without its newline."""


class FittedRun(NamedTuple):
    """What :func:`fit_run` drew of a run: its text, the head of each stream the text shows, and what it left out."""

    text: str
    """The text :meth:`Run.to_str` returns for the same budget and error budget."""
    stdout: str
    """The head of ``stdout`` the text shows: all of it when it was not cut."""
    stderr: str
    """The head of ``stderr`` the text shows: all of it when it was not cut."""
    characters_removed: int
    """The characters the text leaves out, the sum of its cuts' counts: 0 when nothing was cut."""
    rows_remaining: int
    """The printed lines the text leaves out, the sum of its cuts' counts: 0 when nothing was cut."""
    hint: str | None
    """The one hint that stands for the whole reply, as :func:`run_hint` words it."""
    cuts: tuple[StreamCut, ...] = ()
    """The cut of each stream the text cut, standard output first."""


def fit_run(run: Run, *, budget: int | None, max_errors: int | None) -> FittedRun:
    """:meth:`Run.to_str`'s text, with the head of each stream it shows and the counts of what it left out.

    The facts and the caret block are kept whole, and the two streams
    share what the budget leaves after them, by :func:`reply_cut`. A
    stream within its share is never cut. A stream ``run.saved`` names
    is cut less its last line, the marker the :term:`kernel` drew, and
    its new marker counts against the whole saved file. The errors are
    rolled as *max_errors* rolls them in ``to_str``.
    """
    limit = checked_budget(budget)
    facts = render_errors(run._errors_rolled_beyond(max_errors).errors)
    tail = f"\n{facts}" if facts else ""
    block = next((lines for lines in map(caret_lines, run.errors) if lines is not None), None)
    after = "" if block is None else f"\n{block}"
    hint = run_hint(run)
    whole = f"{run.stdout}{run.stderr}{tail}"
    if limit is None or len(whole) <= limit - len(after):
        return FittedRun(f"{whole}{after}", run.stdout, run.stderr, 0, 0, hint)
    cuts = reply_cut(run, budget=max(0, limit - len(after) - len(tail)), hints=_hints(run))
    shown = {cut.stream: cut for cut in cuts}
    out, err = (_drawn(shown[stream]) if stream in shown else getattr(run, stream) for stream in STREAMS)
    heads = [shown[stream].head if stream in shown else getattr(run, stream) for stream in STREAMS]
    removed = sum(cut.characters_removed for cut in cuts)
    remaining = sum(cut.rows_remaining for cut in cuts)
    return FittedRun(f"{out}{err}{tail}{after}", heads[0], heads[1], removed, remaining, hint, cuts)


# ---------------------------------------------------------------------------
# The cut of a reply, stream by stream
# ---------------------------------------------------------------------------


def reply_cut(run: Run, *, budget: int, hints: Mapping[Stream, str]) -> tuple[StreamCut, ...]:
    """The cut of each stream of *run* that is past its share of *budget* characters, standard output first.

    When the two streams together fit *budget*, nothing is cut. Otherwise
    a stream of at most half of it is kept whole and the other's share is
    the budget less it; when both are longer than half, each share is
    half. A stream past its share keeps the longest run of its first
    lines that fits the share with one marker line, whose hint is
    ``hints[stream]``. A first line longer than the share is left out
    whole. A cut that would not be shorter than the stream is not taken.

    A stream ``run.saved`` names already ends with a marker. It is cut
    less that last line, and its new marker counts against the whole
    saved stream, so ``tail -n R`` of the file still prints what the
    text left out. The function is pure: it reads *run* and writes
    nothing.
    """
    saved = {entry.stream: entry for entry in run.saved if isinstance(entry, SavedStream)}
    cuts: list[StreamCut] = []
    for stream, share in _shares(len(run.stdout), len(run.stderr), budget):
        cut = _stream_cut(stream, getattr(run, stream), share, hints[stream], saved.get(stream))
        if cut is not None:
            cuts.append(cut)
    return tuple(cuts)


def with_cut(
    run: Run, cuts: tuple[StreamCut, ...], *, saved: tuple[SavedStream, ...], refusal: ResultError | None
) -> Run:
    """*run* with each cut stream as its head and its marker line, naming *saved*, and warned of *refusal*.

    *saved* names the files that hold the cut streams, and *refusal* is
    the warning of a save that failed, or ``None``. Any non-stream entries
    (such as :class:`SavedBlock`) already on ``run.saved`` are preserved
    after *saved*. With no cut, no file and no refusal, *run* is returned
    as it is.
    """
    if not cuts and not saved and refusal is None:
        return run
    blocks = tuple(entry for entry in run.saved if isinstance(entry, SavedBlock))
    update: dict[str, Any] = {cut.stream: _drawn(cut) for cut in cuts}
    update["saved"] = (*saved, *blocks)
    if refusal is not None:
        update["errors"] = [*run.errors, refusal]
    return run.model_copy(update=update)


def marker_floor(run: Run, budget: int) -> int:
    """The fewest characters the streams of *run* take when they share *budget*, or 0 when both fit it whole.

    A stream the shares keep whole is counted in full, and a stream they
    cut as its marker line: the marker at its widest with its newline,
    and no wider than its stream, since a cut that is not shorter is not
    taken.
    """
    shares = _shares(len(run.stdout), len(run.stderr), budget)
    if not shares:
        return 0
    cut = [stream for stream, _ in shares]
    hints = _hints(run)
    floor = sum(len(getattr(run, stream)) for stream in STREAMS if stream not in cut)
    for stream in cut:
        text = getattr(run, stream)
        floor += min(len(text), len(output_marker(len(text), printed_line_count(text), hints[stream])) + 1)
    return floor


# ---------------------------------------------------------------------------
# The words of a marker
# ---------------------------------------------------------------------------


def stream_hint(
    stream: Stream, *, op: str, path: str | None = None, refusal: ErrorKind | None = None, other_saved: bool = False
) -> str:
    """The hint that ends the marker of one cut stream, which says what is true of that stream.

    With *path*, the stream is saved whole there, and the path is written
    as :func:`shell_word` writes it. With *refusal*, the :term:`kernel`
    cut the stream and its save was refused with that kind. With
    *other_saved*, the stream was not saved and the reply's other stream
    was. Otherwise nothing of the reply was saved. A ``cli`` line that
    was not saved is also told to narrow the command or redirect it.
    """
    if path is not None:
        return f"{stream} is saved whole in {shell_word(path)}"
    advice = f": {_NARROW}" if op == "cli" else ""
    if refusal is not None:
        return f"{stream} was not saved ({refusal!s}){advice}"
    if other_saved:
        return f"{stream} was not saved{advice}"
    return LINE_HINT if op == "cli" else EXEC_HINT


def run_hint(run: Run) -> str:
    """The one hint that stands for the whole reply of *run*, where one marker is drawn for both streams.

    It names every saved stream ``run.saved`` names. With none, it is
    :data:`LINE_HINT` for ``cli`` and :data:`EXEC_HINT` for any other.
    """
    streams = [entry for entry in run.saved if isinstance(entry, SavedStream)]
    if not streams:
        return LINE_HINT if run.op == "cli" else EXEC_HINT
    first, *rest = streams
    told = f"{first.stream} is saved whole in {shell_word(first.path)}"
    return told + "".join(f", and {entry.stream} in {shell_word(entry.path)}" for entry in rest)


def shell_word(path: str) -> str:
    """*path* as a line of the shell needs it written to read it as one word.

    A path of only ASCII letters, digits and ``_@%+=:,./-`` is returned
    as it is. Any other is put in single quotes, each ``'`` of it written
    ``'"'"'``, so a path that holds a space or ``$`` is pasted into a
    line as it is printed.
    """
    return shlex.quote(path)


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


def shown_text(text: str) -> str:
    """*text* as a caret line shows it: control characters other than tabs and format characters escaped."""
    return "".join(map(_shown, text))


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
    shown = shown_text(text)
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


def failed_status(answer: Outcome) -> int:
    """The exit status of a failed *answer*, read from its first fatal error."""
    fatal = next(error for error in answer.errors if error.is_fatal)
    return exit_status(fatal.kind)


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
        return answer.model_copy(update={"exit_code": failed_status(answer)})
    declared = type(answer).model_fields
    own = {name: getattr(answer, name) for name in _OWN_FIELDS if name in declared}
    if not answer.success and not own.get("exit_code"):
        own["exit_code"] = failed_status(answer)
    kept_out = _OWN_FIELDS | {"saved"}
    extras = {name: value for name, value in (answer.model_extra or {}).items() if name not in kept_out}
    return Run(ops=answer.ops, errors=answer.errors, **own, **extras)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _hints(run: Run) -> dict[Stream, str]:
    """The hint of each stream of *run* where a reply is drawn: its saved file, or that it has none."""
    op = run.op or ""
    paths = {saved.stream: saved.path for saved in run.saved if isinstance(saved, SavedStream)}
    return {stream: stream_hint(stream, op=op, path=paths.get(stream), other_saved=bool(paths)) for stream in STREAMS}


def _shares(out: int, err: int, budget: int) -> list[tuple[Stream, int]]:
    """Each stream past its share of *budget*, with that share, for streams of *out* and *err* characters."""
    if out + err <= budget:
        return []
    half = budget // 2
    if out <= half:
        return [("stderr", budget - out)]
    if err <= half:
        return [("stdout", budget - err)]
    return [("stdout", half), ("stderr", budget - half)]


def _stream_cut(stream: Stream, text: str, share: int, hint: str, saved: SavedStream | None) -> StreamCut | None:
    """The cut of *text* to *share* characters with its marker line, or ``None`` when it would not be shorter."""
    body, removed, rows = text, 0, 0
    if saved is not None:
        # The last line of a saved stream is the marker the kernel drew: it is no row of the file.
        body = text[: text.rstrip("\n").rfind("\n") + 1]
        removed, rows = saved.characters_removed, saved.rows_remaining
    lines = printed_line_count(body)
    widest = output_marker(len(body) + removed, lines + rows, hint)
    # A newline before the marker, the marker drawn at its widest, and the newline after it.
    head = whole_lines_within(body, max(0, share - 1 - len(widest) - 1))
    removed += len(body) - len(head)
    rows += lines - printed_line_count(head)
    kept = StreamCut(stream, head, removed, rows, output_marker(removed, rows, hint))
    return kept if len(_drawn(kept)) < len(text) else None


def _drawn(cut: StreamCut) -> str:
    """A cut stream as a reply holds it: its head, then its marker on a line of its own, with its newline."""
    open_line = bool(cut.head) and not cut.head.endswith("\n")
    return f"{cut.head}\n{cut.marker}\n" if open_line else f"{cut.head}{cut.marker}\n"


def _shown(char: str) -> str:
    """``char`` as the caret's text shows it: a control character but a tab, or a format character
    such as a bidirectional override, as its escape, so the text cannot reorder a terminal's display."""
    category = unicodedata.category(char)
    if char != "\t" and category == "Cc":
        return f"\\x{ord(char):02x}"
    if category == "Cf":
        return f"\\u{ord(char):04x}" if ord(char) <= 0xFFFF else f"\\U{ord(char):08x}"
    return char
