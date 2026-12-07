"""Text rendering for Rows — the human/agent-facing string surface.

One entry point, :func:`render_result`, dispatches on the result's ``op``
into a per-arrangement renderer: ripgrep-style lines for grep, an ASCII
tree, the walk's hierarchy with its edge types for traverse, verbatim content
for read, Markdown tables for everything tabular, one-liners for actions,
and a dedicated write formatter. A bytes body is never printed: one
placeholder line, ``[binary <path> <mime> <size>B v<version>]``, names it
wherever its body or its ``data`` would print. Errors render one
agent-facing line for each distinct fact — severity, locus, cause, contract
hint, retry directive — so a failure several mounts report alike prints once
naming every mount; errors first, then warnings, then info. Rendering is pure —
it reads what is on the envelope and never performs I/O.

Text is rendered once, at the final human/agent boundary (CLI output or a
top-level MCP tool). Inter-mount hops travel as structured payloads only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vfs.models import EntryRow, Match
from vfs.pattern_matching.grep import split_lines
from vfs.results.kinds import KIND_CONTRACTS, Severity, kind_family
from vfs.results.preview import select_preview
from vfs.results.projection import (
    ACTION_FUNCTIONS,
    GRANT_FUNCTIONS,
    OBSERVATION_FIELDS,
    RENDER_ONLY_FIELDS,
    resolve_projection,
    validate_projection,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.models import Change, Observation, Row
    from vfs.results import ResultError, Rows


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
_SELF_WORDED_FUNCTIONS: frozenset[str] = ACTION_FUNCTIONS | GRANT_FUNCTIONS
"""The verbs whose arrangement already words an empty answer: ``No changes``, ``No grants``."""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def render_result(result: Rows[Any], *, projection: tuple[str, ...] | list[str] | None = None) -> str:
    """Render *result* to text. *projection* selects Observation columns to show.

    - ``None`` → the op's default projection.
    - Tuple/list of field names, possibly with ``default`` / ``all`` sentinels.
    - ``write`` results use a dedicated ``write errors:`` / ``write success:``
      formatter regardless of projection.
    - For other ops, a failed result with no rows short-circuits
      to the error block alone.
    - A successful result with no rows is never the empty string:
      ``ls`` and ``tree`` read ``(no entries)``, ``glob``, ``grep`` and
      ``search`` read ``(no matches)``, the action and grant verbs keep their
      own words, and every other op reads ``(no rows)``.
    - A listing page with a key appends ``more: after=<key>`` after the
      body, so a reader sees the listing goes on and what to pass next.
    - Any remaining errors (warnings, info, partial failures) append as an
      error block after the body.

    A bad projection raises on every path — including write and error
    results that ignore it for the body — so a typo fails the same way
    regardless of what result it lands on.
    """
    proj = validate_projection(projection)

    if result.op == "write":
        return _render_write(result)

    if not result.success and not result.rows:
        return _render_errors(result.errors)

    resolved = resolve_projection(proj, result.op, result.rows)
    if result.rows or result.op in _SELF_WORDED_FUNCTIONS:
        body = _render_body(result, resolved)
    else:
        body = _EMPTY_WORDS.get(result.op or "", _NO_ROWS)
    note = _render_unpopulated_projection_note(result, proj)

    more = "" if result.next_after is None else f"more: after={result.next_after}"
    blocks = [block for block in (body, note, more, _render_errors(result.errors)) if block]
    return "\n\n".join(blocks)


def render_errors(errors: list[ResultError]) -> str:
    """The errors section alone, as :func:`render_result` draws it after a body; empty for no errors.

    For a caller whose text has no rows of its own, such as a shell line's
    facts: it adds no word for an empty answer, since the caller prints
    what it printed.
    """
    return _render_errors(errors)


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
# Internal helpers
# ---------------------------------------------------------------------------

# Fatal first (unknown severity reads as error), then warnings, then info.
_SEVERITY_ORDER: dict[str, int] = {Severity.warning: 1, Severity.info: 2}


def _render_errors(errors: list[ResultError]) -> str:
    """One line per group of equal entries, grouped errors → warnings → info."""
    return "\n".join(_error_line(head, sources) for head, sources in _error_groups(errors))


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


def _error_line(error: ResultError, sources: list[str]) -> str:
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
    target = (error.data or {}).get("vfs.target")
    if target is not None:
        line += f" (target {target})"
    family = kind_family(error.kind)
    if family is not None:
        contract = KIND_CONTRACTS[family]
        line += f" — {contract.hint} (retry: {contract.retry_class})"
    rollup = (error.data or {}).get("vfs.rollup")
    if isinstance(rollup, dict) and "count" in rollup:
        line += f" [+{rollup['count']} more rolled up]"
    return " ".join(line.splitlines())


# Functions whose body ignores per-field projection columns — a
# "not populated" note about columns is meaningless under them.
_PROJECTION_FREE_FUNCTIONS: frozenset[str] = frozenset({"tree", "traverse"}) | ACTION_FUNCTIONS | GRANT_FUNCTIONS


def _render_unpopulated_projection_note(result: Rows[Any], projection: tuple[str, ...] | None) -> str:
    """Return a note for explicitly projected fields that render nothing.

    Only fields the caller named outright are considered (``default`` / ``all``
    expand elsewhere). A field counts as populated when the body renderer shows
    data for it on at least one row; for ``grep`` the per-line fields draw from
    the match regions, so a field carried by ``matches`` counts even when the
    Observation column is null. Functions whose body ignores projection columns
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
        if name not in OBSERVATION_FIELDS | RENDER_ONLY_FIELDS or name in seen:
            continue
        seen.add(name)
        if _field_unpopulated(result.op, name, observations):
            missing.append(name)
    if not missing:
        return ""

    fields = ", ".join(missing)
    return f"NOTE: {fields} not populated for any observations."


def _field_unpopulated(function: str | None, field: str, observations: Sequence[Any]) -> bool:
    """Whether *field* has no rendered data on any row, accounting for its source.

    ``grep`` renders ``path`` / ``matches`` / ``content`` from the per-line
    match regions, so those fields read from ``matches`` (with the Observation
    column as a fallback for ``content``) rather than the column alone.
    """
    if function == "grep" and field in _GREP_LINE_LEVEL_FIELDS:
        if field == "path":
            return False
        if field == "matches":
            return all(not o.matches for o in observations)
        return all(o.content is None and not any(m.content for m in (o.matches or [])) for o in observations)
    if field == "data":
        return not any(is_bytes_sourced(o) for o in observations)
    if field == "rank":
        return function != "search"
    return all(getattr(o, field, None) is None for o in observations)


def _render_body(result: Rows[Any], projection: tuple[str, ...]) -> str:
    """Dispatch to the op-specific arrangement helper.

    Unknown ops — and ``None``, a cross-op merge — fall through to the
    path-list/table renderer: the forward-compatible fallback for an op
    name this client predates.
    """
    fn = result.op
    if fn == "grep":
        return _render_grep(result, projection)
    if fn == "search":
        return _render_search(result, projection)
    if fn == "tree":
        return _render_tree(result)
    if fn == "traverse":
        return _render_traverse(result)
    if fn == "read":
        return _render_read(result, projection)
    if fn == "stat":
        return _render_block(result, projection)
    if fn in ACTION_FUNCTIONS:
        return _render_action(result)
    if fn in GRANT_FUNCTIONS:
        return _render_grant_rows(result)
    return _render_path_list(result, projection)


def _format_field(name: str, value: Any) -> str:
    """Canonical text rendering for a single Observation field value."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    if isinstance(value, list):
        return ",".join(f"{v.start}-{v.end}" if isinstance(v, Match) else str(v) for v in value)
    return str(value)


_RIGHT_ALIGN_FIELDS: frozenset[str] = frozenset(
    {"size_bytes", "score", "rank", "in_degree", "out_degree", "depth", "version"},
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


def _render_path_list(result: Rows[Any], projection: tuple[str, ...]) -> str:
    """One path per line for a path-only projection; a Markdown table otherwise.

    Markdown is the one textual format agents and chat UIs both parse
    reliably, and tables sidestep the ``:`` ambiguity that bites a
    colon-joined format when cells contain colons (timestamps, tuples).
    Column widths expand to fit the longest cell so pipes line up.
    """
    mark = result.op in _MARKED_FUNCTIONS
    return _render_rows(sorted(result.rows, key=lambda x: x.path), projection, mark_directories=mark)


def _render_rows(
    observations: Sequence[Row],
    projection: tuple[str, ...],
    *,
    mark_directories: bool = False,
    ranked: bool = False,
) -> str:
    """*observations* in the order given — one path per line, or a Markdown table.

    With *mark_directories*, a row whose own ``kind`` is ``directory`` prints
    its path with a trailing ``/``; the row's ``path`` is unchanged. With
    *ranked*, a ``rank`` cell is the row's one-based position.
    """
    if projection == ("path",):
        return "\n".join(_marked_path(o) if mark_directories else o.path for o in observations)
    rows = [
        [_row_field(o, f, mark_directories=mark_directories, rank=index if ranked else None) for f in projection]
        for index, o in enumerate(observations, start=1)
    ]
    return _markdown_table(list(projection), rows)


def _markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    """Render *headers* + *rows* as an aligned GitHub-flavored Markdown table.

    Column widths are the max of the header and every cell in that
    column, floored at 3 (GFM minimum divider length).  Numeric fields
    listed in :data:`_RIGHT_ALIGN_FIELDS` get a ``---:`` divider and
    right-padded cells so the digits line up.  ``|`` and embedded
    newlines in cell values are escaped/stripped so each row stays on
    one line.
    """
    cells = [[_escape_table_cell(c) for c in row] for row in rows]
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
    return "\n".join(out)


def _escape_table_cell(value: str) -> str:
    """Keep a cell one-line and pipe-safe."""
    return value.replace("|", r"\|").replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _render_block(result: Rows[EntryRow], projection: tuple[str, ...]) -> str:
    """First projection column is the block header; remaining columns are indented.

    A multi-line field value keeps its continuation lines indented under the
    field label so the block structure survives embedded newlines.
    """
    if not projection:
        return ""
    head, *rest = projection
    blocks = []
    for o in sorted(result.rows, key=lambda x: x.path):
        lines = [_row_field(o, head)]
        for field in rest:
            shown = is_bytes_sourced(o) if field == "data" else getattr(o, field, None) is not None
            if shown:
                lines.append(_format_block_field(field, _row_field(o, field)))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _format_block_field(field: str, rendered: str) -> str:
    """``  field: value`` with any continuation lines indented under the label."""
    first, *rest = rendered.split("\n")
    head = f"  {field}: {first}"
    if not rest:
        return head
    return "\n".join([head, *(f"    {line}" for line in rest)])


def _render_read(result: Rows[EntryRow], projection: tuple[str, ...]) -> str:
    """Dump content verbatim. Multi-observation gets ``==> path <==`` headers."""
    if projection != ("content",):
        # If the caller asks for more than content, fall back to block format.
        return _render_block(result, projection)
    if len(result.rows) == 1:
        return _read_body(result.one())
    blocks = [f"==> {o.path} <==\n{_read_body(o)}" for o in sorted(result.rows, key=lambda x: x.path)]
    return "\n\n".join(blocks)


def _read_body(observation: EntryRow) -> str:
    """A row's body in the verbatim read: its text, or the placeholder then any rendering."""
    if not is_bytes_sourced(observation):
        return observation.content or ""
    if observation.content:
        return f"{render_placeholder(observation)}\n{observation.content}"
    return render_placeholder(observation)


_GREP_LINE_LEVEL_FIELDS: frozenset[str] = frozenset({"path", "matches", "content"})
"""Fields that make sense on a per-source-line basis in grep output."""


def _render_grep(result: Rows[Observation], projection: tuple[str, ...]) -> str:
    """Ripgrep-style line output — or a Markdown table for row-level fields.

    When the projection contains only ``path`` / ``matches`` / ``content``
    (grep's native vocabulary), each source line in a match's region becomes
    its own prefixed row:

    - match lines use ``:`` separators (``path:N:text``).
    - context lines use ``-`` separators (``path-N-text``).

    Region text comes from ``Match.content`` (each region carries its own
    text), falling back to slicing ``Observation.content`` when the region
    text was not fetched. A ``Match`` with ``match=None`` is a whole-region
    hit (an indexed-chunk match) — every line in it renders as a match.

    As soon as the projection asks for row-level fields (``size_bytes``,
    ``updated_at``, degrees, …) we switch to the standard Markdown-table
    render — those fields are per-file, not per-line, and jamming them onto
    an rg-style line produces ambiguous mixed-separator output.

    A path-only projection renders one line per file regardless of how many
    regions it matched — the files-with-matches view. ``--files-with-matches``
    / ``--count`` output modes produce observations with no ``Match`` regions
    and render the same way.
    """
    if not set(projection).issubset(_GREP_LINE_LEVEL_FIELDS):
        return _render_path_list(result, projection)

    include_path = "path" in projection
    include_numbers = "matches" in projection
    if not include_numbers and "content" not in projection:
        # Path-only projection — the files-with-matches view, one line per row.
        return "\n".join(sorted(o.path for o in result.rows))

    lines_out: list[str] = []
    for o in result.rows:
        regions = o.matches or []
        if not regions:
            if include_path:
                lines_out.append(o.path)
            continue

        # Multiple matches can share one merged region span. Emit each span
        # once; collect every hit line inside it. A None hit marks the whole
        # span as matched; the first non-empty region text wins.
        grouped: dict[tuple[int, int], tuple[set[int], bool, str | None]] = {}
        for region in regions:
            key = (region.start, region.end)
            hits, whole, text = grouped.get(key, (set(), False, None))
            if region.match is None:
                whole = True
            else:
                hits.add(region.match)
            if not text:
                text = region.content
            grouped[key] = (hits, whole, text)

        for (start, end), (hits, whole, region_text) in grouped.items():
            text_lines = _region_lines(start, end, region_text, o.content)
            if text_lines is None:
                linenos = range(start, end + 1) if whole else sorted(hits)
                for lineno in linenos:
                    pieces = []
                    if include_path:
                        pieces.append(str(o.path))
                    if include_numbers:
                        pieces.append(str(lineno))
                    if pieces:
                        lines_out.append(":".join(pieces))
                continue
            for lineno, text in text_lines:
                is_match = whole or lineno in hits
                sep = ":" if is_match else "-"
                pieces = []
                if include_path:
                    pieces.append(str(o.path))
                if include_numbers:
                    pieces.append(str(lineno))
                pieces.append(text)
                lines_out.append(sep.join(pieces))
    return "\n".join(lines_out)


def _region_lines(
    start: int,
    end: int,
    region_text: str | None,
    full_content: str | None,
) -> list[tuple[int, str]] | None:
    """Return ``(lineno, text)`` pairs for a match region, or None without text.

    Prefers the region's own text; an empty-string region falls back to
    slicing the full content, then to bare empty lines for the span — empty
    is treated as "text not carried", never as "render nothing". Line
    numbers are 1-indexed file positions.
    """
    if region_text:
        return list(enumerate(split_lines(region_text), start=start))
    if full_content:
        text_lines = split_lines(full_content)
        return [(n, text_lines[n - 1]) for n in range(start, end + 1) if 0 < n <= len(text_lines)]
    if region_text is not None:
        return [(n, "") for n in range(start, end + 1)]
    return None


_SEARCH_LINE_LEVEL_FIELDS: frozenset[str] = frozenset({"path", "rank", "score", "matches"})
"""Fields search prints as ranked lines; anything else switches to the table."""


def _render_search(result: Rows[Observation], projection: tuple[str, ...]) -> str:
    """Rank-ordered output — a ranked list never renders path-sorted.

    With the native vocabulary (``path`` / ``rank`` / ``score`` /
    ``matches``) each entry prints in rank order: a header line, the path
    then ``#N`` when ``rank`` is projected then ``score=0.8731`` when the
    scaled score is projected, as ``path  #1  score=0.8731``,
    then per region a ``path:start-end`` locator and the preview as
    quoted lines (``> …``) — quoted, never fenced, so the bold markers
    style. A region without a preview but with text shows the head of
    that text; one with neither shows the locator alone.

    Row-level fields (``size_bytes``, ``updated_at``, …) switch to the
    Markdown table, still in rank order, with ``matches`` as ``start-end``
    spans.
    """
    if not set(projection).issubset(_SEARCH_LINE_LEVEL_FIELDS):
        return _render_rows(result.rows, projection, ranked=True)
    include_rank = "rank" in projection
    include_score = "score" in projection
    include_matches = "matches" in projection
    lines_out: list[str] = []
    for index, o in enumerate(result.rows, start=1):
        header = f"{o.path}  #{index}" if include_rank else str(o.path)
        if include_score and o.score is not None:
            header = f"{header}  score={_format_field('score', o.score)}"
        lines_out.append(header)
        if not include_matches:
            continue
        for region in o.matches or []:
            lines_out.append(f"{o.path}:{region.start}-{region.end}")
            lines_out.extend(f"> {line}" if line else ">" for line in _preview_lines(region))
    return "\n".join(lines_out)


def _preview_lines(region: Match) -> list[str]:
    """The region's preview lines — the carried preview, else the head of its text."""
    if region.preview is not None:
        return split_lines(region.preview)
    if region.content:
        return split_lines(select_preview(region.content, region.start, ()).text)
    return []


def _render_tree(result: Rows[EntryRow]) -> str:
    """ASCII tree of observation paths; a node whose row is a directory ends in ``/``.

    The mark is read from the row's own ``kind``: an ancestor no row stands
    for prints bare.
    """
    paths = sorted(o.path.strip("/").split("/") for o in result.rows if o.path != "/")
    directories = {tuple(o.path.strip("/").split("/")) for o in result.rows if o.kind == "directory"}
    tree: dict[str, dict] = {}
    for parts in paths:
        cursor = tree
        for part in parts:
            cursor = cursor.setdefault(part, {})

    lines: list[str] = []

    def walk(node: dict[str, dict], parts: tuple[str, ...], prefix: str = "") -> None:
        names = sorted(node)
        for index, name in enumerate(names):
            connector = "└── " if index == len(names) - 1 else "├── "
            mark = "/" if (*parts, name) in directories else ""
            lines.append(f"{prefix}{connector}{name}{mark}")
            extension = "    " if index == len(names) - 1 else "│   "
            walk(node[name], (*parts, name), prefix + extension)

    walk(tree, ())
    return "\n".join(lines)


def _render_traverse(result: Rows[Observation]) -> str:
    """The walk as a hierarchy: seeds as roots, every node under the node one level up that reached it.

    A node row's parent is the returned node one level shallower that an
    edge row joins it to, the least by ``(edge_type, path)`` when several
    qualify; a seed, and any node with no such neighbour, is a root. The
    line names the edge type and the arrow's direction (``→`` when the
    parent is the source, ``←`` when the child points at the parent) and
    the depth in brackets. Every further edge prints where its source
    sits, marked ``↑ cycle`` when its target is an ancestor in the rendered
    tree and ``↑ shown`` otherwise. Measures append only when populated.
    """
    nodes = [o for o in result.rows if o.edge_target is None]
    edges = [o for o in result.rows if o.edge_target is not None]
    depth: dict[str, int] = {str(o.path): o.depth if o.depth is not None else 0 for o in nodes}
    touching: dict[str, list[tuple[str, Observation]]] = {}
    for edge in edges:
        source, target = str(edge.path), str(edge.edge_target)
        touching.setdefault(source, []).append((target, edge))
        touching.setdefault(target, []).append((source, edge))
    parent: dict[str, tuple[str, Observation]] = {}
    for path, level in depth.items():
        candidates = [
            (str(edge.edge_type), other, edge)
            for other, edge in touching.get(path, ())
            if depth.get(other) == level - 1
        ]
        if candidates:
            _type, other, edge = min(candidates, key=lambda c: (c[0], c[1]))
            parent[path] = (other, edge)
    children: dict[str, list[tuple[str, Observation]]] = {}
    for path, (above, edge) in parent.items():
        children.setdefault(above, []).append((path, edge))
    tree_edges = {id(edge) for _above, edge in parent.values()}
    extras: dict[str, list[Observation]] = {}
    for edge in edges:
        if id(edge) not in tree_edges:
            extras.setdefault(str(edge.path), []).append(edge)

    lines: list[str] = []

    def walk(path: str, prefix: str, ancestors: frozenset[str]) -> None:
        below = sorted(children.get(path, ()), key=lambda item: (str(item[1].edge_type), item[0]))
        further = sorted(extras.get(path, ()), key=lambda e: (str(e.edge_type), str(e.edge_target)))
        items: list[tuple[str, Observation]] = [*below, *((str(e.edge_target), e) for e in further)]
        for index, (target, edge) in enumerate(items):
            last = index == len(items) - 1
            connector = "└── " if last else "├── "
            if index < len(below):
                arrow = "→" if str(edge.path) == path else "←"
                line = f"{edge.edge_type} {arrow} {target}  [{depth[target]}]{_measures(edge)}"
                lines.append(f"{prefix}{connector}{line}")
                walk(target, prefix + ("    " if last else "│   "), ancestors | {path})
            else:
                mark = "↑ cycle" if target in ancestors or target == path else "↑ shown"
                lines.append(f"{prefix}{connector}{edge.edge_type} → {target}  {mark}{_measures(edge)}")

    for root in sorted(path for path in depth if path not in parent):
        lines.append(f"{root}  (seed)" if depth[root] == 0 else f"{root}  [{depth[root]}]")
        walk(root, "", frozenset())
    lines.append(f"edges: {len(edges)} among {_pluralize('node', len(nodes))}")
    return "\n".join(lines)


def _measures(edge: Observation) -> str:
    """The populated measures of an edge row as a parenthesised suffix, or nothing."""
    parts = [
        f"{name} {_format_field(name, value)}"
        for name, value in (("weight", edge.edge_weight), ("distance", edge.edge_distance))
        if value is not None
    ]
    return f"  ({', '.join(parts)})" if parts else ""


def _render_action(result: Rows[Any]) -> str:
    """Action one-liner — ``{Verb} {path}`` or ``{Verb} {N} paths``."""
    count = len(result.rows)
    verb = _verb_for(result.op)
    if count == 0:
        return "No changes"
    if count == 1:
        return f"{verb} {result.one().path}"
    return f"{verb} {count} paths"


# The extras a grant verb answers with, and the columns each renders.
_GRANT_ROW_COLUMNS: dict[str, tuple[str, ...]] = {
    "grants": ("path_prefix", "principal_id", "level", "granted_by", "granted_at"),
    "members": ("group_id", "principal_id"),
}


def _render_grant_rows(result: Rows[Observation]) -> str:
    """The ``grants=`` or ``members=`` rows as a Markdown table; a revoke shows level ``none``.

    A column no row carries is dropped, so a written grant renders its
    three facts and a listing adds who granted it and when.
    """
    extras = result.model_extra or {}
    for key, columns in _GRANT_ROW_COLUMNS.items():
        listed = extras.get(key)
        if not isinstance(listed, list):
            continue
        rows = [row for row in listed if isinstance(row, dict)]
        if not rows:
            return f"No {key}"
        shown = [column for column in columns if any(column in row for row in rows)]
        cells = [[_format_field(c, row.get(c) or ("none" if c == "level" else None)) for c in shown] for row in rows]
        return _markdown_table(shown, cells)
    return "No changes"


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
    lines = ["write errors:", *(f"  {_error_line(head, sources)}" for head, sources in _error_groups(errors))]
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
