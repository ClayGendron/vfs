"""Text rendering for answers — the human/agent-facing string surface.

For an answer of rows, :func:`render_result` dispatches on the result's
``op`` into a per-arrangement renderer: ripgrep-style lines for grep, an
ASCII tree, verbatim content for read, Markdown tables for everything
tabular, one-liners for actions, and a dedicated write formatter.
:func:`render_graph` draws a walk's hierarchy with its edge types, and
:func:`render_grants` the table of a rights verb's grants or members.
A bytes body is never printed: one
placeholder line, ``[binary <path> <mime> <size>B v<version>]``, names it
wherever its body or its ``data`` would print. Errors render one
agent-facing line for each distinct fact — severity, locus, cause, contract
hint, retry directive — so a failure several mounts report alike prints once
naming every mount; errors first, then warnings, then info. Rendering is pure —
it reads what is on the envelope and never performs I/O.

Text is rendered once, at the final human/agent boundary (CLI output or a
top-level MCP tool). Inter-mount hops travel as structured payloads only.

A renderer that takes a ``budget`` keeps its text within that many
characters. Each arrangement draws its body as blocks of whole lines
(:mod:`vfs.results.cut`), so a body over the budget is cut at the end of a
line and followed by one marker line,
``[output truncated: N characters removed, R rows remaining; <hint>]``,
whose hint names the arguments of the verb that narrow the call. The
unpopulated-projection note, the ``more: after=`` line and the errors are
never cut.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Final, NamedTuple, TypeGuard, TypeVar

from vfs.models import Change, EntryRow, GrepHit, GrepLine, Row, SearchHit, SearchRegion
from vfs.paths import MAX_STORED_PATH_LENGTH, byte_length, face_trash_path_of
from vfs.pattern_matching.grep import split_lines
from vfs.results.cut import Block, Body, checked_budget, cut_body
from vfs.results.kinds import (
    KIND_CONTRACTS,
    TARGET_KEY,
    TRASH_PATH_KEY,
    TRASHED_KEY,
    ErrorKind,
    Severity,
    kind_family,
)
from vfs.results.paging import resume_key
from vfs.results.preview import select_preview
from vfs.results.projection import (
    ACTION_FUNCTIONS,
    RENDER_ONLY_FIELDS,
    ROW_FIELDS,
    resolve_projection,
    validate_projection,
)
from vfs.results.slice_marker import slice_marker

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from vfs.models import EdgeRow
    from vfs.results import ResultError, Rows
    from vfs.results.cut import Cut
    from vfs.results.grants import Grants
    from vfs.results.graph import Graph
    from vfs.results.kinds import KindContract


R = TypeVar("R", bound=Row)
"""The row of the answer being rendered, which is any row: the verb's name alone says which arrangement reads it."""
S = TypeVar("S", bound=Row)
"""The row an arrangement reads, which :func:`_holds` finds an answer's rows to be."""
P = TypeVar("P", bound=str)
"""The key type of a mapping by path: ``str``, or the ``Path`` brand of it."""

_EMPTY_WORDS: dict[str, str] = {
    "ls": "(no entries)",
    "tree": "(no entries)",
    "glob": "(no matches)",
    "grep": "(no matches)",
    "search": "(no matches)",
}
"""The body of a successful listing or matching result that holds no rows."""
_NO_ROWS = "(no rows)"
"""The body of any other successful result with no rows, so no text is ever silent."""
_SELF_WORDED_FUNCTIONS: frozenset[str] = ACTION_FUNCTIONS
"""The verbs whose arrangement already words an empty answer: ``No changes``."""


class _Narrowing(NamedTuple):
    """The arguments of a verb that narrow its call, and the hint that names them."""

    arguments: tuple[str, ...]
    hint: str


_NARROWING: Final[dict[str, _Narrowing]] = {
    "ls": _Narrowing(("limit",), "set limit, or list a subdirectory"),
    "tree": _Narrowing(("limit", "max_depth"), "set limit or max_depth"),
    "glob": _Narrowing(("paths", "limit"), "scope with paths or set limit"),
    "grep": _Narrowing(("paths", "ext", "globs", "max_count"), "scope with paths, add ext or globs, or set max_count"),
    "search": _Narrowing(("paths", "ext", "globs", "limit"), "scope with paths, add ext or globs, or lower limit"),
    "traverse": _Narrowing(("depth", "limit"), "lower depth or limit"),
    "read": _Narrowing(("range",), "set range"),
}
"""The hint a cut text's marker gives, by verb; a verb with no argument that narrows it is absent."""
_MORE = "more: after="
"""The words before the key of a listing page that goes on."""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def render_result(
    result: Rows[R], *, projection: tuple[str, ...] | list[str] | None = None, budget: int | None = None
) -> str:
    """Render *result* to text. *projection* selects the columns of a row to show.

    - ``None`` → the op's default projection.
    - Tuple/list of field names, possibly with ``default`` / ``all`` sentinels.
    - ``write`` results use a dedicated ``write errors:`` / ``write success:``
      formatter regardless of projection.
    - For other ops, a failed result with no rows short-circuits
      to the error block alone.
    - A successful result with no rows is never the empty string:
      ``ls`` and ``tree`` read ``(no entries)``, ``glob``, ``grep`` and
      ``search`` read ``(no matches)``, the action verbs keep their own
      words, and every other op reads ``(no rows)``.
    - A listing page with a key appends ``more: after=<key>`` after the
      body, so a reader sees the listing goes on and what to pass next.
    - Any remaining errors (warnings, info, partial failures) append as an
      error block after the body.

    A bad projection raises on every path — including write and error
    results that ignore it for the body — so a typo fails the same way
    regardless of what result it lands on.

    A verb's own arrangement reads the verb's own rows. An answer that
    names a verb and holds rows of another type, as one read back without
    its row type does, prints by the general arrangement.

    *budget* is a count of characters, and ``None`` draws everything. The
    returned text is never longer than the unbudgeted text, and it is at
    most *budget* whenever the marker and the parts that are never cut
    fit inside it. A body over the budget keeps whole rows from the top,
    then whole lines of the first row that does not fit, and never ends
    inside a line. One marker line follows it,
    ``[output truncated: N characters removed, R rows remaining; <hint>]``.
    N counts the characters of the body left out. R counts every row not
    drawn whole, so a row cut part way counts. The hint names the
    arguments of ``ls``, ``tree``, ``glob``, ``grep``, ``search``, ``read``
    and ``traverse`` that narrow the call, and any other verb's marker
    ends after the two counts. A cut is made only when it shortens the
    text, so a body shorter than any marker is never replaced by one.

    The note, the ``more: after=`` line and the errors are never cut. The
    errors grow with the distinct failures of the answer, and no budget
    bounds them. A listing page whose cut leaves out a row prints a key
    that skips no row the text did not show. When the first row in path
    order is not shown, it prints no ``more:`` line, and the hint narrows
    the call. A ``write`` answer and a failed answer with no rows have no
    body to cut, and are returned whole. ``vfs.results.cut.RENDER_CHARACTER_BUDGET``
    is the declared budget, 32,768 characters, which a caller passes to
    opt in.

    Every row is drawn before the cut, so a budgeted render costs in
    proportion to the rows of the answer, not to the budget. A renderer
    that stops drawing once the budget is spent is the direction this
    takes at scale. A *budget* that is not a positive ``int`` raises
    ``TypeError`` or ``ValueError`` on every path, before anything is
    drawn.
    """
    proj = validate_projection(projection)
    limit = checked_budget(budget)

    if result.op == "write" and _holds(result, Change):
        return _render_write(result)

    if not result.success and not result.rows:
        return _render_errors(result.errors, ops=result.ops)

    resolved = resolve_projection(proj, result.op, result.rows)
    if result.rows or result.op in _SELF_WORDED_FUNCTIONS:
        body = _render_body(result, resolved)
    else:
        body = _word_body(_EMPTY_WORDS.get(result.op or "", _NO_ROWS))
    note = _render_unpopulated_projection_note(result, proj)
    return _fitted(
        body,
        note=note,
        next_after=result.next_after,
        errors=_render_errors(result.errors, ops=result.ops),
        budget=limit,
        hint=hint_of(result.op),
    )


def render_errors(errors: list[ResultError], *, ops: tuple[str, ...] = ()) -> str:
    """The errors section alone, as :func:`render_result` draws it after a body; empty for no errors.

    For a caller whose text has no rows of its own, such as a shell line's
    facts: it adds no word for an empty answer, since the caller prints
    what it printed.
    """
    return _render_errors(errors, ops=ops)


def render_graph(graph: Graph, *, budget: int | None = None) -> str:
    """Return a walk's answer as text: its hierarchy, then its errors.

    A failed walk that reached nothing is its errors alone. *budget* cuts
    the hierarchy's lines as :func:`render_result` cuts a body. A line
    under a start counts as two rows, the node and the edge that reached
    it. A start and a further edge count as one, and the closing count as
    none. The marker's hint names ``depth`` and ``limit``. The errors are
    never cut, and every line is drawn before the cut.
    """
    limit = checked_budget(budget)
    held = bool(graph.nodes or graph.edges)
    if not graph.success and not held:
        return _render_errors(graph.errors, ops=graph.ops)
    body = _render_walk(graph) if held else _word_body(_NO_ROWS)
    return _fitted(body, errors=_render_errors(graph.errors, ops=graph.ops), budget=limit, hint=hint_of(graph.op))


def render_grants(grants: Grants, *, budget: int | None = None) -> str:
    """Return a rights verb's answer as text: the table of its grants or members, then its errors.

    A refusal is its errors alone. *budget* cuts the table as
    :func:`render_result` cuts a body, one row for each grant or
    membership, and its marker gives no hint. The errors are never cut.
    """
    limit = checked_budget(budget)
    if not grants.success:
        return _render_errors(grants.errors, ops=grants.ops)
    return _fitted(
        _render_grants_table(grants), errors=_render_errors(grants.errors, ops=grants.ops), budget=limit, hint=None
    )


def render_write_errors(errors: list[ResultError]) -> str:
    """The ``write errors:`` section alone, for wire callers that pre-bound *errors*."""
    return _render_write_errors(errors)


class FittedAnswer(NamedTuple):
    """What a wire-fitting entry point drew: text, kept input indices, listing cursor, and cut state."""

    text: str
    """Rendered text within the character budget and whole-block / accept constraints."""
    kept_indices: tuple[int, ...]
    """Primary input indices (rows, nodes, grants, members) whose block was kept whole, in ascending order."""
    kept_secondary_indices: tuple[int, ...]
    """Secondary input indices (graph edges) whose block was kept whole, in ascending order."""
    next_after: str | None
    """Safe listing resume cursor matching ``more: after=``, or ``None`` when absent."""
    truncated: bool
    """Whether the body was cut by the text budget or the incremental *accept* predicate."""
    hint: str | None
    """The narrowing hint for the verb, or ``None`` when the verb has none."""
    drawn: int = 0
    """The length of the whole text before any cut, errors and note included: what the budget was held against."""


class FileKeys(NamedTuple):
    """The continuation keys of a page that keys each file apart, as a ``versions`` page does.

    A fitted text draws them where a listing draws its ``more: after=``
    line, one :func:`more_lines` line for each file that goes on.
    """

    whole: Mapping[str, str]
    """The key of each file that goes on, by its path, when every row of the page is drawn."""
    widest: str
    """A key no shorter than any the page gives, whole or cut: what a file's line is charged at before the cut."""
    kept: Callable[[tuple[int, ...]], Mapping[str, str]]
    """The keys of the page cut to the rows at these input indices."""


def more_lines(keys: Mapping[P, str]) -> str:
    """One ``more: <path> after=<key>`` line for each file of *keys*, in its order; empty for no key."""
    return "\n".join(f"more: {path} after={key}" for path, key in keys.items())


def fit_result(
    result: Rows[R],
    *,
    projection: tuple[str, ...] | list[str] | None = None,
    budget: int | None = None,
    pageable: bool = False,
    errors_text: str,
    accept: Callable[[Block], bool] | None = None,
    clip_errors: Callable[[str, int], str] | None = None,
    fallback_lines: Callable[[Block], Sequence[str]] | None = None,
    file_keys: FileKeys | None = None,
) -> FittedAnswer:
    """Fit a :class:`~vfs.results.Rows` answer for wire projection using whole blocks and incremental *accept*.

    Preserves original input indices across sorted/reordered arrangements,
    keeps ``more: after=`` and ``next_after`` aligned (honoring *pageable* on
    cut listing pages), optionally collects per-block *fallback_lines* charged
    against *budget* before the cut, and uses pre-bounded *errors_text*
    (optionally clipped by *clip_errors* when non-error output plus errors
    would exceed *budget*).

    *file_keys* draws the keys of a page that keys each file apart in the
    place of the listing's ``more:`` line: the whole page's keys under a
    whole body, and under a cut body the keys of the rows kept. The line
    a file may add is charged against *budget* with the first row of that
    file, so a batch of many files keeps the rows whose lines fit and is
    never emptied by a reserve for every file's line.
    """
    proj = validate_projection(projection)
    limit = checked_budget(budget)
    if result.op == "write" and _holds(result, Change):
        files = [(i, o) for i, o in enumerate(result.rows) if o.kind == "file"]
        success_block = _render_write_success(result.rows)
        if not errors_text and not success_block:
            return FittedAnswer("write: nothing to do", (), (), None, False, None)
        if limit is not None and errors_text and clip_errors is not None:
            overhead = (len(success_block) + 2) if success_block else 0
            if len(errors_text) + overhead > limit:
                if limit > overhead:
                    errors_text = clip_errors(errors_text, limit - overhead)
                else:
                    return FittedAnswer(clip_errors(errors_text, limit), (), (), None, True, None)
        text = "\n\n".join(b for b in (errors_text, success_block) if b)
        kept: tuple[int, ...] = ()
        if len(files) == 1:
            file_idx = files[0][0]
            if accept is None or accept(Block(success_block, 1, (), (file_idx,))):
                kept = (file_idx,)
        return FittedAnswer(text, kept, (), None, False, None)

    hint = hint_of(result.op)
    if not result.success and not result.rows:
        return FittedAnswer(errors_text, (), (), None, False, hint)

    resolved = resolve_projection(proj, result.op, result.rows)
    if result.rows or result.op in _SELF_WORDED_FUNCTIONS:
        body = _render_body(result, resolved)
    else:
        body = _word_body(_EMPTY_WORDS.get(result.op or "", _NO_ROWS))
    note = _render_unpopulated_projection_note(result, proj)
    is_listing = result.op in _MARKED_FUNCTIONS
    return _fitted_wire(
        body,
        note=note,
        next_after=result.next_after if is_listing else None,
        pageable=pageable and is_listing,
        errors=errors_text,
        budget=limit,
        hint=hint,
        accept=accept,
        clip_errors=clip_errors,
        fallback_lines=fallback_lines,
        file_keys=file_keys,
    )


def fit_graph(
    graph: Graph,
    *,
    budget: int | None = None,
    errors_text: str,
    accept: Callable[[Block], bool] | None = None,
    clip_errors: Callable[[str, int], str] | None = None,
) -> FittedAnswer:
    """Fit a :class:`~vfs.results.Graph` answer for wire projection using whole blocks and incremental *accept*."""
    limit = checked_budget(budget)
    hint = hint_of(graph.op)
    held = bool(graph.nodes or graph.edges)
    if not graph.success and not held:
        return FittedAnswer(errors_text, (), (), None, False, hint)
    body = _render_walk(graph) if held else _word_body(_NO_ROWS)
    return _fitted_wire(body, errors=errors_text, budget=limit, hint=hint, accept=accept, clip_errors=clip_errors)


def fit_grants(
    grants: Grants,
    *,
    budget: int | None = None,
    errors_text: str,
    accept: Callable[[Block], bool] | None = None,
    clip_errors: Callable[[str, int], str] | None = None,
) -> FittedAnswer:
    """Fit a :class:`~vfs.results.Grants` answer for wire projection using whole blocks and incremental *accept*."""
    limit = checked_budget(budget)
    if not grants.success:
        return FittedAnswer(errors_text, (), (), None, False, None)
    return _fitted_wire(
        _render_grants_table(grants),
        errors=errors_text,
        budget=limit,
        hint=None,
        accept=accept,
        clip_errors=clip_errors,
    )


def render_output(output: str, errors: list[ResultError], *, budget: int | None = None, hint: str | None = None) -> str:
    """Return what a program printed, then its facts after a blank line, cut by printed lines to *budget*.

    Unbudgeted, the text is *output*, then ``"\\n"`` and the errors section
    when *errors* holds any. A line of *output* is a run of characters
    ended by ``"\\n"``, or the characters after the last ``"\\n"``, and each
    is one row. Under *budget*, the lines that fit are kept whole, each
    with its ``"\\n"``, then one marker line ends with *hint* when one is
    given, then ``"\\n"``, then a blank line and every fact. The returned
    text is never longer than the unbudgeted one, and it is at most
    *budget* whenever the marker and the facts fit inside it. Output that
    printed nothing is returned whole. A *budget* that is not a positive
    ``int`` raises ``TypeError`` or ``ValueError``.
    """
    return fit_output(output, errors, budget=budget, hint=hint).text


class FittedOutput(NamedTuple):
    """What :func:`fit_output` drew of a program's output: the text, and how much of the output it shows."""

    text: str
    """The text :func:`render_output` returns for the same arguments."""
    shown: int
    """The characters of the output the text keeps, a head of it: all of them when nothing was cut."""
    rows_remaining: int
    """The printed lines the text leaves out, as its marker counts them: 0 when nothing was cut."""


def fit_output(
    output: str, errors: list[ResultError], *, budget: int | None = None, hint: str | None = None
) -> FittedOutput:
    """:func:`render_output`'s text, with the head of *output* it shows and the rows it leaves out.

    The text keeps ``output[:shown]`` and then its marker, whose counts are
    ``len(output) - shown`` and ``rows_remaining``, so a caller reads what
    was shown from the cut and never by finding the marker in the text,
    where a printed line may read like one.
    """
    limit = checked_budget(budget)
    facts = _render_errors(errors)
    whole = f"{output}\n{facts}" if facts else output
    if limit is None or len(whole) <= limit:
        return FittedOutput(whole, len(output), 0)
    body = Body(printed_lines(output), "")
    tail = f"\n{facts}" if facts else ""
    # A newline before the marker, the marker drawn at its widest, the newline after it, then the facts.
    reservation = 1 + len(output_marker(len(output), len(body.blocks), hint)) + 1 + len(tail)
    cut = cut_body(body, max(0, limit - reservation))
    text = f"{_with_marker(cut, hint)}\n{tail}"
    if len(text) < len(whole):
        return FittedOutput(text, len(cut.text), cut.rows_remaining)
    return FittedOutput(whole, len(output), 0)


# ---------------------------------------------------------------------------
# The binary placeholder
# ---------------------------------------------------------------------------


def is_bytes_sourced(observation: Row) -> bool:
    """Whether *observation*'s body is bytes: its source says so, or it carries bytes.

    ``data`` counts by its value, never by the mask: a text row read with
    ``data`` projected holds ``None`` there and is not bytes-sourced, while an
    empty bytes body ``b""`` is. Only the row is read; nothing is fetched.
    A row that is no entry row, an edge change, has no body.
    """
    return isinstance(observation, EntryRow) and (observation.source == "bytes" or observation.data is not None)


def render_placeholder(observation: EntryRow) -> str:
    """The one line that names a bytes body: ``[binary <path> <mime> <size>B v<version>]``.

    A part the row does not carry prints as ``?``: the media type is never
    sniffed, and the size is ``size_bytes``, the whole body, never the length
    of ``data``. Every line break a peer put in a part collapses to a space,
    so the placeholder is always one line, and any other character that does
    not print, a terminal escape or a NUL, prints as ``?``. Any row is
    formatted and nothing raises; the caller decides with
    :func:`is_bytes_sourced` when to print it.
    """
    mime = _UNKNOWN_PART if observation.mime_type is None else observation.mime_type
    size = _UNKNOWN_PART if observation.size_bytes is None else str(observation.size_bytes)
    version = _UNKNOWN_PART if observation.version is None else str(observation.version)
    line = f"[binary {observation.path} {mime} {size}B v{version}]"
    return "".join(c if c.isprintable() else "?" for c in " ".join(line.splitlines()))


_UNKNOWN_PART = "?"
"""The mark for a placeholder part the row does not carry."""


# ---------------------------------------------------------------------------
# Narrowing hints
# ---------------------------------------------------------------------------


def hint_of(op: str | None) -> str | None:
    """The hint of *op*'s marker, or ``None`` for a verb with no argument that narrows it."""
    narrowing = _NARROWING.get(op or "")
    return None if narrowing is None else narrowing.hint


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _word_body(word: str) -> Body:
    """The body of an answer with no rows to draw: its one word, which finishes no row."""
    return Body([Block(word, 0, ())], "\n")


def _fitted(
    body: Body,
    *,
    note: str = "",
    next_after: str | None = None,
    errors: str,
    budget: int | None,
    hint: str | None,
) -> str:
    """The body, then the note, the ``more:`` line and the errors, each after a blank line, cut to *budget*.

    Only the body is cut. Its allowance is *budget* less the newline and
    the widest marker the body could need, and less every other part with
    its blank line, the ``more:`` line reserved at its widest key. The cut
    text is returned only when it is shorter than the whole one.
    """
    drawn = body.text
    more = "" if next_after is None else f"{_MORE}{next_after}"
    whole = _joined(drawn, note, more, errors)
    if budget is None or len(whole) <= budget:
        return whole
    paths = [path for block in body.blocks for path in block.paths]
    widths = [len(part) for part in (note, errors) if part]
    if next_after is not None:
        widths.append(len(_MORE) + max([len(next_after), *map(len, paths)]))
    rows = sum(block.rows for block in body.blocks)
    max_footer = max((1 + len(block.footer) for block in body.blocks if block.footer), default=0)
    reservation = 1 + len(output_marker(len(drawn), rows, hint)) + max_footer + sum(2 + width for width in widths)
    cut = cut_body(body, max(0, budget - reservation))
    if next_after is not None and cut.rows_remaining:
        key = resume_key(paths, cut.shown)
        more = "" if key is None else f"{_MORE}{key}"
    marked = _with_marker(cut, hint)
    if cut.footer:
        marked = f"{marked}\n{cut.footer}"
    text = _joined(marked, note, more, errors)
    return text if len(text) < len(whole) else whole


def _all_block_indices(blocks: Sequence[Block]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """All primary and secondary indices across *blocks*, deduplicated in ascending order."""
    primary = tuple(sorted({idx for block in blocks for idx in block.indices}))
    secondary = tuple(sorted({idx for block in blocks for idx in block.secondary_indices}))
    return primary, secondary


class _WireFitter:
    """Fits one rendered ``Body`` to a character budget and optional wire ``accept`` gate without nested closures."""

    __slots__ = (
        "_accept",
        "_accepted_prefix",
        "_all_fallback",
        "_body",
        "_budget",
        "_can_page",
        "_clip_errors",
        "_drawn",
        "_errors",
        "_fallback_allowance",
        "_fallback_body_len",
        "_fallback_extra_len",
        "_fallback_extra_lines",
        "_fallback_gate",
        "_fallback_kept_blocks",
        "_fallback_lines",
        "_file_keys",
        "_hint",
        "_keyed_paths",
        "_keys_len",
        "_more",
        "_next_after",
        "_note",
        "_paths",
        "_rejected_by_accept",
        "_remaining",
        "_whole",
    )

    def __init__(
        self,
        body: Body,
        *,
        note: str,
        next_after: str | None,
        pageable: bool,
        errors: str,
        budget: int | None,
        hint: str | None,
        accept: Callable[[Block], bool] | None,
        clip_errors: Callable[[str, int], str] | None,
        fallback_lines: Callable[[Block], Sequence[str]] | None,
        file_keys: FileKeys | None,
    ) -> None:
        self._body = body
        self._note = note
        self._next_after = next_after
        self._errors = errors
        self._budget = budget
        self._hint = hint
        self._accept = accept
        self._clip_errors = clip_errors
        self._fallback_lines = fallback_lines
        self._file_keys = file_keys

        self._drawn = body.text
        self._all_fallback = (
            "\n".join(line for block in body.blocks for line in fallback_lines(block))
            if fallback_lines is not None
            else ""
        )
        if file_keys is not None:
            self._more = more_lines(file_keys.whole)
        else:
            self._more = "" if next_after is None else f"{_MORE}{next_after}"
        self._whole = _joined(self._drawn, self._all_fallback, note, self._more, errors)
        self._can_page = next_after is not None or pageable
        self._paths = [path for block in body.blocks for path in block.paths]

        self._fallback_allowance = 0
        self._fallback_gate: Callable[[Block], bool] | None = None
        self._fallback_body_len = 0
        self._fallback_kept_blocks = 0
        self._fallback_extra_lines: list[str] = []
        self._fallback_extra_len = 0
        self._keyed_paths: set[str] = set()
        self._keys_len = 0
        self._remaining = 0
        self._rejected_by_accept = False
        self._accepted_prefix = 0

    def _whole_answer(self) -> FittedAnswer:
        prim, sec = _all_block_indices(self._body.blocks)
        return FittedAnswer(self._whole, prim, sec, self._next_after, False, self._hint, len(self._whole))

    def _cut_answer(self, text: str, cut: Cut, out_next: str | None) -> FittedAnswer:
        return FittedAnswer(
            text, cut.kept_indices, cut.kept_secondary_indices, out_next, True, self._hint, len(self._whole)
        )

    def _reservation(self) -> int:
        widths = [len(part) for part in (self._note, self._errors) if part]
        if self._can_page:
            max_key = max([len(self._next_after or ""), *map(len, self._paths)], default=0)
            if max_key:
                widths.append(len(_MORE) + max_key)
        rows = sum(block.rows for block in self._body.blocks)
        return 1 + len(output_marker(len(self._drawn), rows, self._hint)) + sum(2 + width for width in widths)

    def _key_lines_len(self, paths: Iterable[str]) -> int:
        """The characters the key lines of *paths* take at the widest key, each line with its newline."""
        if self._file_keys is None:
            return 0
        widest = self._file_keys.widest
        return sum(len(more_lines({path: widest})) + 1 for path in paths)

    def _admit_with_extras(self, block: Block) -> bool:
        """Whether *block* fits the allowance with what it adds after the body: fallback lines and key lines."""
        block_extras = () if self._fallback_lines is None else tuple(self._fallback_lines(block))
        sep_len = len(self._body.separator)
        new_body_len = self._fallback_body_len + (sep_len if self._fallback_kept_blocks > 0 else 0) + len(block.text)
        new_extra_len = self._fallback_extra_len
        for line in block_extras:
            new_extra_len += (1 if new_extra_len > 0 else 0) + len(line)
        fresh = [path for path in dict.fromkeys(block.paths) if path not in self._keyed_paths]
        new_keys_len = self._keys_len + self._key_lines_len(fresh)
        section_len = ((2 + new_extra_len) if new_extra_len > 0 else 0) + ((2 + new_keys_len) if new_keys_len else 0)
        if new_body_len + section_len > self._fallback_allowance:
            return False
        if self._fallback_gate is not None and not self._fallback_gate(block):
            return False
        self._fallback_body_len = new_body_len
        self._fallback_kept_blocks += 1
        self._fallback_extra_lines.extend(block_extras)
        self._fallback_extra_len = new_extra_len
        self._keyed_paths.update(fresh)
        self._keys_len = new_keys_len
        return True

    def _cut_with_fallback(self, allowance: int, gate: Callable[[Block], bool] | None) -> tuple[Cut, str]:
        if self._fallback_lines is None and self._file_keys is None:
            return cut_body(self._body, allowance, whole_blocks=True, accept=gate), ""
        self._fallback_allowance = allowance
        self._fallback_gate = gate
        self._fallback_body_len = 0
        self._fallback_kept_blocks = 0
        self._fallback_extra_lines = []
        self._fallback_extra_len = 0
        self._keyed_paths = set()
        self._keys_len = 0
        cut_out = cut_body(self._body, allowance, whole_blocks=True, accept=self._admit_with_extras)
        return cut_out, "\n".join(self._fallback_extra_lines)

    def _take_prefix(self, _block: Block) -> bool:
        if self._remaining <= 0:
            return False
        self._remaining -= 1
        return True

    def _checked_accept(self, block: Block) -> bool:
        assert self._accept is not None
        if self._accept(block):
            self._accepted_prefix += 1
            return True
        self._rejected_by_accept = True
        return False

    def _render_cut(self, allowance: int, gate: Callable[[Block], bool] | None) -> tuple[str, Cut, str | None]:
        cut, fallback = self._cut_with_fallback(allowance, gate)
        out_next = resume_key(self._paths, cut.shown) if self._can_page else None
        if self._file_keys is not None:
            out_more = more_lines(self._file_keys.kept(cut.kept_indices))
        else:
            out_more = "" if out_next is None else f"{_MORE}{out_next}"
        text = _joined(_with_marker(cut, self._hint), fallback, self._note, out_more, self._errors)
        return text, cut, out_next

    def fit(self) -> FittedAnswer:
        if (
            self._budget is not None
            and self._errors
            and self._clip_errors is not None
            and len(self._whole) > self._budget
        ):
            rows = sum(block.rows for block in self._body.blocks)
            whole_head = _joined(self._drawn, self._all_fallback, self._note, self._more)
            cut_head = _joined(output_marker(len(self._drawn), rows, self._hint), self._note)
            floor_overhead = min(len(whole_head), len(cut_head)) + 2
            if len(self._errors) + floor_overhead > self._budget:
                if self._budget <= floor_overhead:
                    clipped = self._clip_errors(self._errors, self._budget)
                    return FittedAnswer(clipped, (), (), None, True, self._hint, len(self._whole))
                self._errors = self._clip_errors(self._errors, self._budget - floor_overhead)
                self._whole = _joined(self._drawn, self._all_fallback, self._note, self._more, self._errors)

        if self._budget is None or len(self._whole) <= self._budget:
            if self._accept is None:
                return self._whole_answer()
            accepted_count = 0
            for block in self._body.blocks:
                if not self._accept(block):
                    break
                accepted_count += 1
            if accepted_count == len(self._body.blocks):
                return self._whole_answer()
            if self._budget is None:
                every_key = self._key_lines_len(dict.fromkeys(self._paths))
                allowance = len(self._drawn) + sum(2 + extra for extra in (len(self._all_fallback), every_key) if extra)
            else:
                allowance = max(0, self._budget - self._reservation())
            self._remaining = accepted_count
            text, cut, out_next = self._render_cut(allowance, self._take_prefix)
            return self._cut_answer(text, cut, out_next)

        allowance = max(0, self._budget - self._reservation())
        gate = self._checked_accept if self._accept is not None else None
        text, cut, out_next = self._render_cut(allowance, gate)
        if len(text) < len(self._whole) or self._rejected_by_accept:
            return self._cut_answer(text, cut, out_next)
        if self._accept is not None and not all(
            self._accept(block) for block in self._body.blocks[self._accepted_prefix :]
        ):
            return self._cut_answer(text, cut, out_next)
        return self._whole_answer()


def _fitted_wire(
    body: Body,
    *,
    note: str = "",
    next_after: str | None = None,
    pageable: bool = False,
    errors: str,
    budget: int | None,
    hint: str | None,
    accept: Callable[[Block], bool] | None = None,
    clip_errors: Callable[[str, int], str] | None = None,
    fallback_lines: Callable[[Block], Sequence[str]] | None = None,
    file_keys: FileKeys | None = None,
) -> FittedAnswer:
    """Fit *body* for wire projection using whole blocks, optional *accept*, fallback lines, and pageable cursors."""
    return _WireFitter(
        body,
        note=note,
        next_after=next_after,
        pageable=pageable,
        errors=errors,
        budget=budget,
        hint=hint,
        accept=accept,
        clip_errors=clip_errors,
        fallback_lines=fallback_lines,
        file_keys=file_keys,
    ).fit()


def _joined(*parts: str) -> str:
    """The parts that are not empty, one blank line between each two."""
    return "\n\n".join(part for part in parts if part)


def printed_lines(output: str) -> list[Block]:
    """Each line of *output* as a block of one row, its ``"\\n"`` kept, so the blocks join to *output*."""
    *ended, last = output.split("\n")
    blocks = [Block(f"{line}\n", 1, ()) for line in ended]
    if last:
        blocks.append(Block(last, 1, ()))
    return blocks


def printed_line_count(output: str) -> int:
    """The lines of *output* as :func:`printed_lines` counts them, with no object built for a line."""
    return output.count("\n") + (1 if output and not output.endswith("\n") else 0)


def whole_lines_within(output: str, allowance: int) -> str:
    """The longest run of the first whole lines of *output* within *allowance* characters; all of it when it fits.

    It reads at most *allowance* characters of a longer *output*, so a
    cut costs what it keeps and never what the stream holds.
    """
    if len(output) <= allowance:
        return output
    return output[: output.rfind("\n", 0, max(0, allowance)) + 1]


def output_marker(removed: int, remaining: int, hint: str | None) -> str:
    """``[output truncated: N characters removed, R rows remaining; <hint>]``, without the hint when none."""
    counts = f"{_pluralize('character', removed)} removed, {_pluralize('row', remaining)} remaining"
    return f"[output truncated: {counts}]" if hint is None else f"[output truncated: {counts}; {hint}]"


def _with_marker(cut: Cut, hint: str | None) -> str:
    """The kept text, then the marker on a line of its own."""
    marker = output_marker(cut.characters_removed, cut.rows_remaining, hint)
    return f"{cut.text}\n{marker}" if cut.open_line else f"{cut.text}{marker}"


# Fatal first (unknown severity reads as error), then warnings, then info.
_SEVERITY_ORDER: dict[str, int] = {Severity.warning: 1, Severity.info: 2}


# Verbs that accept parents=True to mint missing ancestors.
_PARENTS_OPS: frozenset[str] = frozenset({"write", "mkdir", "restore"})


def _render_errors(errors: list[ResultError], *, ops: tuple[str, ...] = ()) -> str:
    """One line per group of equal entries, grouped errors → warnings → info."""
    return "\n".join(_error_line(head, sources, ops=ops) for head, sources in _error_groups(errors))


def _error_groups(errors: list[ResultError]) -> list[tuple[ResultError, list[str]]]:
    """The entries the text prints once each: a first member and every distinct source, in order.

    Entries equal in kind, severity, retryable, path, message and ``data``
    are one fact reported by several mounts; an empty ``data`` equals an
    absent one. A rollup entry is never merged, since two merged counts
    would read as one. Groups follow the severity tiers, each in arrival
    order; one pass over *errors*, one key per entry.
    """
    ordered = sorted(errors, key=lambda e: _SEVERITY_ORDER.get(e.severity, 0))
    groups: dict[object, tuple[ResultError, dict[str, None]]] = {}
    for index, error in enumerate(ordered):
        data = error.data or {}
        fact = (str(error.kind), str(error.severity), error.retryable, error.path, error.message, repr(data or None))
        key = index if "vfs.rollup" in data else fact
        _head, sources = groups.setdefault(key, (error, {}))
        if error.source is not None:
            sources.setdefault(str(error.source))
    return [(head, list(sources)) for head, sources in groups.values()]


def _error_line(error: ResultError, sources: list[str], *, ops: tuple[str, ...] = ()) -> str:
    """``SEVERITY locus: message (target <second entry>) — hint (retry: class)`` on one line.

    The locus is the implicated ``path``, else ``mount <source>`` for one
    of *sources* and ``mounts <a>, <b>`` for several; the
    second entry, when the fact names one, is ``data["vfs.target"]``.
    Both are read here, after every rebase, so the line shows the
    reader's coordinates and never the producer's. Hint and retry
    directive come from the contract table via ``kind_family``; an
    unknown kind renders bare — no hint is better than a wrong one. A
    rollup entry appends its count. One-line-ness is enforced, not
    assumed: peer-controlled fields (message, unknown severities, rollup
    junk) have their newlines collapsed so an entry can never forge a
    sibling error line.
    """
    severity = str(error.severity).upper()
    if error.path is not None:
        locus = f" {error.path}"
    elif len(sources) > 1:
        locus = f" mounts {', '.join(sources)}"
    elif sources:
        locus = f" mount {sources[0]}"
    else:
        locus = ""
    line = f"{severity}{locus}: {error.message}"
    target = (error.data or {}).get(TARGET_KEY)
    if target is not None:
        line += f" (target {target})"
    family = kind_family(error.kind)
    if family is not None:
        contract = KIND_CONTRACTS[family]
        hint = _error_hint(error, family, contract, ops=ops)
        line += f" — {hint} (retry: {contract.retry_class})"
    rollup = (error.data or {}).get("vfs.rollup")
    if isinstance(rollup, dict) and "count" in rollup:
        line += f" [+{rollup['count']} more rolled up]"
    return " ".join(line.splitlines())


def _is_missing_parent(error: ResultError, family: ErrorKind, data: Mapping[str, Any]) -> bool:
    """Whether *error* is a missing-ancestor ``not_found`` refusal rather than a direct, move, or edge miss."""
    target = data.get(TARGET_KEY)
    return (
        family == ErrorKind.not_found
        and error.severity == Severity.error
        and error.path is not None
        and isinstance(target, str)
        and target.startswith(str(error.path) + "/")
        and "dest" not in data
        and "edge_type" not in data
    )


def _error_hint(error: ResultError, family: ErrorKind, contract: KindContract, *, ops: tuple[str, ...] = ()) -> str:
    """The agent-facing hint for *error*, specializing missing-ancestor ``not_found`` refusals."""
    data = error.data or {}
    if _is_missing_parent(error, family, data):
        takes_parents = not ops or any(op in _PARENTS_OPS for op in ops)
        if data.get(TRASHED_KEY):
            trash_path = data.get(TRASH_PATH_KEY)
            if not isinstance(trash_path, str):
                derived = _derived_trash_path(error)
                trash_path = (
                    str(error.path)
                    if error.path is not None and byte_length(str(error.path)) > MAX_STORED_PATH_LENGTH
                    else derived
                )
            if takes_parents:
                return f"Restore {trash_path} first, or pass parents=True."
            return f"Restore {trash_path} first."
        if takes_parents:
            return f"Create {error.path} first (mkdir {error.path}), or pass parents=True."
    return contract.hint


def _derived_trash_path(error: ResultError) -> str:
    """Fallback face trash path for a trashed ancestor when ``vfs.trash_path`` is absent."""
    assert error.path is not None
    return face_trash_path_of(str(error.path))


# Functions whose body ignores per-field projection columns — a
# "not populated" note about columns is meaningless under them.
_PROJECTION_FREE_FUNCTIONS: frozenset[str] = frozenset({"tree"}) | ACTION_FUNCTIONS


def _render_unpopulated_projection_note(result: Rows[R], projection: tuple[str, ...] | None) -> str:
    """Return a note for explicitly projected fields that render nothing.

    Only fields the caller named outright are considered (``default`` / ``all``
    expand elsewhere). A field counts as populated when the body renderer shows
    data for it on at least one row; for ``grep`` the per-line fields draw from
    the matched lines, so a field carried by ``lines`` counts even when the
    row's own column is null. Functions whose body ignores projection columns
    (``tree``, the action one-liners) never emit the note.
    """
    observations = result.rows
    if projection is None or not observations:
        return ""
    if result.op in _PROJECTION_FREE_FUNCTIONS:
        return ""

    missing: list[str] = []
    seen: set[str] = set()
    for name in projection:
        if name not in ROW_FIELDS | RENDER_ONLY_FIELDS or name in seen:
            continue
        seen.add(name)
        if _field_unpopulated(result.op, name, observations):
            missing.append(name)
    if not missing:
        return ""

    fields = ", ".join(missing)
    return f"NOTE: {fields} not populated for any observations."


def _field_unpopulated(function: str | None, field: str, observations: Sequence[Row]) -> bool:
    """Whether *field* has no rendered data on any row, accounting for its source.

    ``grep`` renders ``path`` / ``lines`` / ``content`` from the matched
    lines, so those fields read from ``lines`` (with the row's own column
    as a fallback for ``content``) rather than the column alone. Rows that
    are no hits hold no lines, and are read by their own columns.
    """
    hits = [o for o in observations if isinstance(o, GrepHit)]
    if function == "grep" and field in _GREP_LINE_LEVEL_FIELDS and len(hits) == len(observations):
        if field == "path":
            return False
        if field == "lines":
            return all(not o.lines for o in hits)
        return all(o.content is None and not any(line.content for line in (o.lines or ())) for o in hits)
    if field == "data":
        return not any(is_bytes_sourced(o) for o in observations)
    if field == "rank":
        return function != "search"
    return all(getattr(o, field, None) is None for o in observations)


def _render_body(result: Rows[R], projection: tuple[str, ...]) -> Body:
    """Dispatch to the op-specific arrangement helper, which draws the body as blocks.

    Unknown ops — and ``None``, a cross-op merge — fall through to the
    path-list/table renderer: the forward-compatible fallback for an op
    name this client predates. So does an answer of ``grep``, ``search``
    or ``tree`` whose rows are not the rows that verb answers with.
    """
    fn = result.op
    if fn == "grep" and _holds(result, GrepHit):
        return _render_grep(result, projection)
    if fn == "search" and _holds(result, SearchHit):
        return _render_search(result, projection)
    if fn == "tree" and _holds(result, EntryRow):
        return _render_tree(result)
    if fn == "read":
        return _render_read(result, projection)
    if fn == "stat":
        return _render_block(result, projection)
    if fn in ACTION_FUNCTIONS:
        return _render_action(result)
    return _render_path_list(result, projection)


def _holds(result: Rows[R], row: type[S]) -> TypeGuard[Rows[S]]:
    """Whether every row of *result* is a *row*, so the arrangement that reads that row can read them all."""
    return all(isinstance(held, row) for held in result.rows)


def _format_field(name: str, value: Any) -> str:
    """Canonical text rendering for a single field value of a row."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    if isinstance(value, (list, tuple)):
        return ",".join(f"{v.start}-{v.end}" if isinstance(v, (GrepLine, SearchRegion)) else str(v) for v in value)
    return str(value)


_RIGHT_ALIGN_FIELDS: frozenset[str] = frozenset(
    {"size_bytes", "score", "count", "rank", "depth", "version", "region_count"},
)
"""Projection fields that render right-aligned in Markdown tables — numeric values."""


def _row_field(observation: Row, name: str, *, mark_directories: bool = False, rank: int | None = None) -> str:
    """One field of a row as text; ``data`` is the placeholder for a bytes body and empty otherwise.

    ``rank`` is ``#N`` for a row of a ranked result and empty on any other.
    """
    if name == "rank":
        return "" if rank is None else f"#{rank}"
    if name == "data":
        bytes_body = isinstance(observation, EntryRow) and is_bytes_sourced(observation)
        return render_placeholder(observation) if bytes_body else ""
    if name == "path" and mark_directories:
        return _marked_path(observation)
    return _format_field(name, getattr(observation, name, None))


_MARKED_FUNCTIONS: frozenset[str] = frozenset({"ls", "glob", "tree"})
"""The listings whose text ends a directory row's path in ``/``."""


def _marked_path(observation: Row) -> str:
    """The row's path, with a trailing ``/`` when its own ``kind`` is ``directory`` and it is not the root."""
    path = str(observation.path)
    directory = isinstance(observation, EntryRow) and observation.kind == "directory"
    return f"{path}/" if directory and path != "/" else path


def _render_path_list(result: Rows[R], projection: tuple[str, ...]) -> Body:
    """One path per line for a path-only projection; a Markdown table otherwise.

    Markdown is the one textual format agents and chat UIs both parse
    reliably, and tables sidestep the ``:`` ambiguity that bites a
    colon-joined format when cells contain colons (timestamps, tuples).
    Column widths expand to fit the longest cell so pipes line up.
    """
    mark = result.op in _MARKED_FUNCTIONS
    indexed = sorted(enumerate(result.rows), key=lambda pair: pair[1].path)
    return _render_rows(
        [row for _, row in indexed],
        projection,
        mark_directories=mark,
        indices=[idx for idx, _ in indexed],
    )


def _render_rows(
    observations: Sequence[Row],
    projection: tuple[str, ...],
    *,
    mark_directories: bool = False,
    ranked: bool = False,
    indices: Sequence[int] | None = None,
) -> Body:
    """*observations* in the order given — one path per line, or a Markdown table.

    With *mark_directories*, a row whose own ``kind`` is ``directory`` prints
    its path with a trailing ``/``; the row's ``path`` is unchanged. With
    *ranked*, a ``rank`` cell is the row's one-based position. Each row is
    a block keyed by its path, after the table's header and divider.
    """
    paths = [(str(o.path),) for o in observations]
    row_indices = [(idx,) for idx in (range(len(observations)) if indices is None else indices)]
    if projection == ("path",):
        lines = [_marked_path(o) if mark_directories else str(o.path) for o in observations]
        return Body(
            [Block(line, 1, path, idx) for line, path, idx in zip(lines, paths, row_indices, strict=True)], "\n"
        )
    rows = [
        [_row_field(o, f, mark_directories=mark_directories, rank=index if ranked else None) for f in projection]
        for index, o in enumerate(observations, start=1)
    ]
    return _table_body(_markdown_table(list(projection), rows), paths, row_indices)


def _table_body(lines: list[str], paths: Sequence[tuple[str, ...]], indices: Sequence[tuple[int, ...]]) -> Body:
    """A table's header/divider block of no row, then one block per row with its *paths* and *indices*."""
    head, divider, *rows = lines
    return Body(
        [
            Block(f"{head}\n{divider}", 0, (), ()),
            *(Block(row, 1, p, idx) for row, p, idx in zip(rows, paths, indices, strict=True)),
        ],
        "\n",
    )


def _markdown_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    """The lines of *headers* + *rows* as an aligned GitHub-flavored Markdown table.

    Column widths are the max of the header and every cell in that
    column, floored at 3 (GFM minimum divider length).  Numeric fields
    listed in :data:`_RIGHT_ALIGN_FIELDS` get a ``---:`` divider and
    right-padded cells so the digits line up.  ``|`` and embedded
    newlines in cell values are escaped/stripped so each row stays on
    one line.
    """
    cells = [[escape_table_cell(c) for c in row] for row in rows]
    widths = [max(3, len(h)) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            if len(cell) > widths[i]:
                widths[i] = len(cell)

    aligns = ["right" if h in _RIGHT_ALIGN_FIELDS else "left" for h in headers]

    def _cell(value: str, width: int, align: str) -> str:
        return value.rjust(width) if align == "right" else value.ljust(width)

    def _row(values: list[str]) -> str:
        padded = [_cell(v, widths[i], aligns[i]) for i, v in enumerate(values)]
        return "| " + " | ".join(padded) + " |"

    divider_cells = [
        "-" * (widths[i] - 1) + ":" if aligns[i] == "right" else "-" * widths[i] for i in range(len(headers))
    ]
    out = [_row(headers), "| " + " | ".join(divider_cells) + " |"]
    out.extend(_row(row) for row in cells)
    return out


_CELL_LINE_BREAKS: Final = str.maketrans(dict.fromkeys("\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029", " "))
_PIPE_RUN: Final = re.compile(r"(\\*)\|")


def escape_table_cell(value: str) -> str:
    """Keep a Markdown table cell one-line and pipe-safe."""
    one_line = value.replace("\r\n", " ").translate(_CELL_LINE_BREAKS)
    return _PIPE_RUN.sub(lambda m: m.group(1) * 2 + r"\|", one_line)


def _render_block(result: Rows[R], projection: tuple[str, ...], *, mark_slices: bool = False) -> Body:
    """First projection column is the block header; remaining columns are indented.

    A multi-line field value keeps its continuation lines indented under the
    field label so the block structure survives embedded newlines. Each row
    is one block, and a blank line separates two.
    """
    if not projection:
        return Body([], "\n\n")
    head, *rest = projection
    blocks = []
    for orig_idx, o in sorted(enumerate(result.rows), key=lambda pair: pair[1].path):
        lines = [_row_field(o, head)]
        for field in rest:
            shown = is_bytes_sourced(o) if field == "data" else getattr(o, field, None) is not None
            if shown:
                lines.append(_format_block_field(field, _row_field(o, field)))
        footer = (slice_marker(o) or "") if mark_slices and isinstance(o, EntryRow) else ""
        blocks.append(Block("\n".join(lines), 1, (), (orig_idx,), footer=footer))
    return Body(blocks, "\n\n")


def _format_block_field(field: str, rendered: str) -> str:
    """``  field: value`` with any continuation lines indented under the label."""
    first, *rest = rendered.split("\n")
    head = f"  {field}: {first}"
    if not rest:
        return head
    return "\n".join([head, *(f"    {line}" for line in rest)])


def _render_read(result: Rows[R], projection: tuple[str, ...]) -> Body:
    """Dump content verbatim. Multi-observation gets ``==> path <==`` headers, one block for each row."""
    if projection != ("content",) or not _holds(result, EntryRow):
        # More than content was asked for, or the rows hold no content to dump: the block format.
        return _render_block(result, projection, mark_slices=True)
    if len(result.rows) == 1:
        row = result.one()
        return Body([Block(_read_body(row), 1, (), (0,), footer=slice_marker(row) or "")], "\n")
    indexed = sorted(enumerate(result.rows), key=lambda pair: pair[1].path)
    return Body(
        [
            Block(f"==> {o.path} <==\n{_read_body(o)}", 1, (), (orig_idx,), footer=slice_marker(o) or "")
            for orig_idx, o in indexed
        ],
        "\n\n",
    )


def _read_body(observation: EntryRow) -> str:
    """A row's body in the verbatim read: its text, or the placeholder then any rendering."""
    if not is_bytes_sourced(observation):
        return observation.content or ""
    if observation.content:
        return f"{render_placeholder(observation)}\n{observation.content}"
    return render_placeholder(observation)


_GREP_LINE_LEVEL_FIELDS: frozenset[str] = frozenset({"path", "lines", "content"})
"""Fields that make sense on a per-source-line basis in grep output."""


def _render_grep(result: Rows[GrepHit], projection: tuple[str, ...]) -> Body:
    """Ripgrep-style line output — or a Markdown table for row-level fields.

    When the projection contains only ``path`` / ``lines`` / ``content``
    (grep's native vocabulary), each source line of a matched line's span
    becomes its own prefixed row:

    - match lines use ``:`` separators (``path:N:text``).
    - context lines use ``-`` separators (``path-N-text``).

    The text comes from ``GrepLine.content`` (each line carries its own
    text with its context), falling back to slicing the row's ``content``
    when a line's text is empty.

    As soon as the projection asks for row-level fields (``size_bytes``,
    ``updated_at``, ``count``, …) we switch to the standard Markdown-table
    render — those fields are per-file, not per-line, and jamming them onto
    an rg-style line produces ambiguous mixed-separator output.

    A path-only projection renders one line per file regardless of how many
    lines it matched — the files-with-matches view. The ``files`` and
    ``count`` output modes produce rows with no ``lines`` and render the
    same way.

    The lines of one row are one block. A row that draws no line has none.
    """
    if not set(projection).issubset(_GREP_LINE_LEVEL_FIELDS):
        return _render_path_list(result, projection)

    include_path = "path" in projection
    include_numbers = "lines" in projection
    if not include_numbers and "content" not in projection:
        # Path-only projection — the files-with-matches view, one line per row.
        indexed = sorted(enumerate(result.rows), key=lambda pair: str(pair[1].path))
        return Body([Block(str(o.path), 1, (), (orig_idx,)) for orig_idx, o in indexed], "\n")

    blocks: list[Block] = []
    for orig_idx, o in enumerate(result.rows):
        if not o.lines:
            if include_path:
                blocks.append(Block(str(o.path), 1, (), (orig_idx,)))
            continue

        # Several matched lines can share one span. Emit each span once with
        # every matching line inside it; the first non-empty text wins.
        grouped: dict[tuple[int, int], tuple[set[int], str]] = {}
        for line in o.lines:
            key = (line.start, line.end)
            hits, text = grouped.get(key, (set(), ""))
            hits.add(line.number)
            grouped[key] = (hits, text or line.content)

        lines_out: list[str] = []
        for (start, end), (hits, span_text) in grouped.items():
            for lineno, text in _span_lines(start, end, span_text, o.content):
                pieces = []
                if include_path:
                    pieces.append(str(o.path))
                if include_numbers:
                    pieces.append(str(lineno))
                pieces.append(text)
                lines_out.append((":" if lineno in hits else "-").join(pieces))
        if lines_out:
            blocks.append(Block("\n".join(lines_out), 1, (), (orig_idx,)))
    return Body(blocks, "\n")


def _span_lines(start: int, end: int, span_text: str, full_content: str | None) -> list[tuple[int, str]]:
    """Return ``(lineno, text)`` pairs for the span of a matched line.

    Prefers the span's own text; an empty one falls back to slicing the
    full content, then to bare empty lines for the span — empty is treated
    as "text not carried", never as "render nothing". Line numbers are
    1-indexed file positions.
    """
    if span_text:
        return list(enumerate(split_lines(span_text), start=start))
    if full_content:
        text_lines = split_lines(full_content)
        return [(n, text_lines[n - 1]) for n in range(start, end + 1) if 0 < n <= len(text_lines)]
    return [(n, "") for n in range(start, end + 1)]


_SEARCH_LINE_LEVEL_FIELDS: frozenset[str] = frozenset({"path", "rank", "score", "regions"})
"""Fields search prints as ranked lines; anything else switches to the table."""


def draws_search_lines(projection: tuple[str, ...]) -> bool:
    """Whether ``search`` prints *projection*, already resolved, as ranked lines and not as the table."""
    return set(projection).issubset(_SEARCH_LINE_LEVEL_FIELDS)


def _render_search(result: Rows[SearchHit], projection: tuple[str, ...]) -> Body:
    """Rank-ordered output — a ranked list never renders path-sorted.

    With the native vocabulary (``path`` / ``rank`` / ``score`` /
    ``regions``) each entry prints in rank order: a header line, the path
    then ``#N`` when ``rank`` is projected then ``score=0.8731`` when the
    scaled score is projected, as ``path  #1  score=0.8731``,
    then ``regions=5/12`` when the hit carries 5 of the 12 regions that
    were ranked, then per region a ``path:start-end`` locator and the preview as
    quoted lines (``> …``) — quoted, never fenced, so the bold markers
    style. A region without a preview but with text shows the head of
    that text; one with neither shows the locator alone.

    Row-level fields (``size_bytes``, ``updated_at``, …) switch to the
    Markdown table, still in rank order, with ``regions`` as ``start-end``
    spans. The lines of one hit are one block.
    """
    if not draws_search_lines(projection):
        return _render_rows(result.rows, projection, ranked=True)
    include_rank = "rank" in projection
    include_score = "score" in projection
    include_regions = "regions" in projection
    blocks: list[Block] = []
    for orig_idx, o in enumerate(result.rows):
        header = f"{o.path}  #{orig_idx + 1}" if include_rank else str(o.path)
        if include_score:
            header = f"{header}  score={_format_field('score', o.score)}"
        if include_regions and o.region_count is not None and o.region_count > len(o.regions):
            header = f"{header}  regions={len(o.regions)}/{o.region_count}"
        lines_out = [header]
        for region in o.regions if include_regions else ():
            lines_out.append(f"{o.path}:{region.start}-{region.end}")
            lines_out.extend(f"> {line}" if line else ">" for line in _preview_lines(region))
        blocks.append(Block("\n".join(lines_out), 1, (), (orig_idx,)))
    return Body(blocks, "\n")


def _preview_lines(region: SearchRegion) -> list[str]:
    """The region's preview lines — the carried preview, else the head of its text."""
    if region.preview is not None:
        return split_lines(region.preview)
    if region.content:
        return split_lines(select_preview(region.content, region.start, ()).text)
    return []


def _render_tree(result: Rows[EntryRow]) -> Body:
    """ASCII tree of observation paths; a node whose row is a directory ends in ``/``.

    The mark is read from the row's own ``kind``: an ancestor no row stands
    for prints bare. Each line is a block, keyed by the path of the row
    that stands for it; an ancestor's line finishes no row.
    """
    paths = sorted(o.path.strip("/").split("/") for o in result.rows if o.path != "/")
    directories = {tuple(o.path.strip("/").split("/")) for o in result.rows if o.kind == "directory"}
    held: dict[tuple[str, ...], str] = {}
    held_indices: dict[tuple[str, ...], list[int]] = {}
    for orig_idx, o in enumerate(result.rows):
        if o.path != "/":
            key = tuple(o.path.strip("/").split("/"))
            held[key] = str(o.path)
            held_indices.setdefault(key, []).append(orig_idx)
    tree: dict[str, dict] = {}
    for parts in paths:
        cursor = tree
        for part in parts:
            cursor = cursor.setdefault(part, {})

    blocks: list[Block] = []

    def walk(node: dict[str, dict], parts: tuple[str, ...], prefix: str = "") -> None:
        names = sorted(node)
        for index, name in enumerate(names):
            connector = "└── " if index == len(names) - 1 else "├── "
            key = (*parts, name)
            mark = "/" if key in directories else ""
            line = f"{prefix}{connector}{name}{mark}"
            path = held.get(key)
            blocks.append(Block(line, 0, (), ()) if path is None else Block(line, 1, (path,), tuple(held_indices[key])))
            extension = "    " if index == len(names) - 1 else "│   "
            walk(node[name], key, prefix + extension)

    walk(tree, ())
    return Body(blocks, "\n")


def _render_walk(graph: Graph) -> Body:
    """The walk as a hierarchy: starts as roots, every node under the node one level up that reached it.

    A node's parent is the node one level shallower that an edge joins
    it to, the least by ``(type, path)`` when several qualify; a start,
    and any node with no such neighbour, is a root. The line names the
    edge's type and the arrow's direction (``→`` when the parent is the
    source, ``←`` when the child points at the parent) and the depth in
    brackets. Every further edge prints where its source sits, marked
    ``↑ cycle`` when its target is an ancestor in the rendered tree and
    ``↑ shown`` otherwise. Measures append only when the edge has them.

    Each line is a block. A start's line finishes one row, its node. A
    child's finishes two, the node and the edge that reached it. A further
    edge's finishes one, and the closing count none.
    """
    depth: dict[str, int] = {str(node.path): node.depth for node in graph.nodes}
    node_index: dict[str, int] = {str(node.path): i for i, node in enumerate(graph.nodes)}
    edge_index: dict[int, int] = {id(edge): i for i, edge in enumerate(graph.edges)}
    touching: dict[str, list[tuple[str, EdgeRow]]] = {}
    for edge in graph.edges:
        source, target = str(edge.source), str(edge.target)
        touching.setdefault(source, []).append((target, edge))
        touching.setdefault(target, []).append((source, edge))
    parent: dict[str, tuple[str, EdgeRow]] = {}
    for path, level in depth.items():
        above = [(other, edge) for other, edge in touching.get(path, ()) if depth.get(other) == level - 1]
        candidates = [(edge.type, other, edge) for other, edge in above]
        if candidates:
            _type, other, edge = min(candidates, key=lambda c: (c[0], c[1]))
            parent[path] = (other, edge)
    children: dict[str, list[tuple[str, EdgeRow]]] = {}
    for path, (above, edge) in parent.items():
        children.setdefault(above, []).append((path, edge))
    tree_edges = {id(edge) for _above, edge in parent.values()}
    extras: dict[str, list[EdgeRow]] = {}
    for edge in graph.edges:
        if id(edge) not in tree_edges:
            extras.setdefault(str(edge.source), []).append(edge)

    lines: list[Block] = []

    def walk(path: str, prefix: str, ancestors: frozenset[str]) -> None:
        below = sorted(children.get(path, ()), key=lambda item: (item[1].type, item[0]))
        further = sorted(extras.get(path, ()), key=lambda e: (e.type, str(e.target)))
        items: list[tuple[str, EdgeRow]] = [*below, *((str(e.target), e) for e in further)]
        for index, (target, edge) in enumerate(items):
            last = index == len(items) - 1
            connector = "└── " if last else "├── "
            eidx = edge_index[id(edge)]
            if index < len(below):
                arrow = "→" if str(edge.source) == path else "←"
                line = f"{edge.type} {arrow} {target}  [{depth[target]}]{_edge_measures(edge)}"
                lines.append(Block(f"{prefix}{connector}{line}", 2, (), (node_index[target],), (eidx,)))
                walk(target, prefix + ("    " if last else "│   "), ancestors | {path})
            else:
                mark = "↑ cycle" if target in ancestors or target == path else "↑ shown"
                lines.append(
                    Block(
                        f"{prefix}{connector}{edge.type} → {target}  {mark}{_edge_measures(edge)}", 1, (), (), (eidx,)
                    )
                )

    for root in sorted(path for path in depth if path not in parent):
        label = f"{root}  (seed)" if depth[root] == 0 else f"{root}  [{depth[root]}]"
        lines.append(Block(label, 1, (), (node_index[root],), ()))
        walk(root, "", frozenset())
    lines.append(Block(f"edges: {len(graph.edges)} among {_pluralize('node', len(graph.nodes))}", 0, (), (), ()))
    return Body(lines, "\n")


def _edge_measures(edge: EdgeRow) -> str:
    """The measures an edge has as a parenthesised suffix, or nothing."""
    parts = [
        f"{name} {_format_field(name, value)}"
        for name, value in (("weight", edge.weight), ("distance", edge.distance))
        if value is not None
    ]
    return f"  ({', '.join(parts)})" if parts else ""


# The columns a rights verb's grants and members print, in order.
_GRANTS_COLUMNS: dict[str, tuple[str, ...]] = {
    "grants": ("path_prefix", "principal_id", "level", "granted_by", "granted_at"),
    "members": ("group_id", "principal_id"),
}


def _render_grants_table(grants: Grants) -> Body:
    """The grants or the members as a Markdown table; a revoke shows level ``none``.

    A column no row has a value for is dropped, apart from ``level``, so
    a revoke prints its two names and ``none``, and a listing adds who
    granted each row and when. Each grant or membership is a block of one
    row, after the header and divider.
    """
    for key, columns in _GRANTS_COLUMNS.items():
        listed = getattr(grants, key)
        if listed is None:
            continue
        if not listed:
            return _word_body(f"No {key}")
        shown = [c for c in columns if c == "level" or any(getattr(row, c) is not None for row in listed)]
        cells = [
            [_format_field(c, getattr(row, c) or ("none" if c == "level" else None)) for c in shown] for row in listed
        ]
        return _table_body(_markdown_table(shown, cells), [()] * len(listed), [(i,) for i in range(len(listed))])
    return _word_body("No changes")


def _render_action(result: Rows[R]) -> Body:
    """Action one-liner — ``{Verb} {path}`` or ``{Verb} {N} paths``; it finishes a row only when it names one."""
    count = len(result.rows)
    verb = _verb_for(result.op)
    if count == 0:
        return _word_body("No changes")
    if count == 1:
        return Body([Block(f"{verb} {result.one().path}", 1, (), (0,))], "\n")
    return _word_body(f"{verb} {count} paths")


# Kinds counted in the write-success summary.
_WRITE_SUMMARY_KINDS: tuple[str, ...] = ("file", "directory")

# File write statuses, in breakdown order. A missing status reads as created.
_FILE_STATUSES: tuple[str, ...] = ("created", "updated", "unchanged")


def _render_write(result: Rows[Change]) -> str:
    """Render a ``write`` result.

    Up to two blocks, errors first when present. Empty results render
    ``write: nothing to do``. The summary line counts files and directories.
    Single-file batches append a ``  <status> <path>`` line below the
    summary.
    """
    error_block = _render_write_errors(result.errors)
    success_block = _render_write_success(result.rows)

    if not error_block and not success_block:
        return "write: nothing to do"

    blocks = [b for b in (error_block, success_block) if b]
    return "\n\n".join(blocks)


def _render_write_errors(errors: list[ResultError]) -> str:
    if not errors:
        return ""
    lines = [
        "write errors:",
        *(f"  {_error_line(head, sources, ops=('write',))}" for head, sources in _error_groups(errors)),
    ]
    return "\n".join(lines)


def _render_write_success(observations: Sequence[Change]) -> str:
    """Summarize a write: a reconciling file breakdown plus a directory count.

    File rows are reported by status — created / updated / unchanged — and the
    buckets always sum to the file count (a missing status reads as created).
    Directories are a bare count — a directory-only batch is a real write,
    never ``nothing to do``. A single-file write appends a
    ``  <status> <path>`` detail line.
    """
    files = [o for o in observations if o.kind == "file"]
    other: dict[str, int] = {}
    for o in observations:
        if o.kind in _WRITE_SUMMARY_KINDS and o.kind != "file":
            other[o.kind] = other.get(o.kind, 0) + 1

    if not files and not other:
        return ""

    parts: list[str] = []
    if files:
        parts.append(_file_summary(files))
    parts += [_pluralize(kind, other[kind]) for kind in _WRITE_SUMMARY_KINDS if other.get(kind)]

    summary = "write success: " + ", ".join(parts)
    if len(files) == 1:
        [o] = files
        return f"{summary}\n\n  {o.status or 'created'} {o.path}"
    return summary


def _file_summary(files: list[Change]) -> str:
    """``N files (a created, b updated, c unchanged)``; status omitted for one file.

    Every file lands in exactly one bucket (a missing status reads as created),
    so the breakdown always reconciles with the count, reported in
    created/updated/unchanged order.
    """
    if len(files) == 1:
        return "1 file"
    counts: dict[str, int] = {}
    for o in files:
        status = o.status or "created"
        counts[status] = counts.get(status, 0) + 1
    breakdown = ", ".join(f"{counts[s]} {s}" for s in _FILE_STATUSES if s in counts)
    return f"{_pluralize('file', len(files))} ({breakdown})"


def _pluralize(kind: str, n: int) -> str:
    if n == 1:
        return f"1 {kind}"
    word = "directories" if kind == "directory" else kind + "s"
    return f"{n} {word}"


def _verb_for(operation: str | None) -> str:
    match operation:
        case "write":
            return "Wrote"
        case "edit":
            return "Edited"
        case "delete":
            return "Deleted"
        case "restore":
            return "Restored"
        case "destroy":
            return "Destroyed"
        case "move":
            return "Moved"
        case "copy":
            return "Copied"
        case "chmod":
            return "Changed the mode of"
        case "mkdir":
            return "Created"
        case "mkedge":
            return "Connected"
        case "rmedge":
            return "Disconnected"
        case _:
            return operation.replace("_", " ").capitalize() if operation else "Completed"
