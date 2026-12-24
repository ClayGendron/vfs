"""An answer projected to the one reply of an MCP ``tools/call``, within text, byte, and media budgets.

:func:`to_call_tool_result` reads the answer it is handed and nothing else:
it fetches no body, runs nothing, opens nothing, and changes neither the
answer nor its rows. The reply holds one text block first, cut to
``budgets.text`` (default :data:`~vfs.results.cut.RENDER_CHARACTER_BUDGET`,
32,768 characters), followed by typed ``ImageContent`` and ``AudioContent``
blocks in ascending input row order, and its ``isError`` is
``not answer.success``, so a shell line that ran and exited 1 is no tool error.

On :data:`STRUCTURED_REVISIONS` (``2025-06-18``, ``2025-11-25``, ``2026-07-28``),
every answer (``Rows``, ``Ranking``, ``Graph``, ``Grants``, ``Maintenance``,
``Run``, or bare ``Outcome``) carries a byte-free ``structuredContent`` JSON
object matching the items shown whole in ``content[0].text`` 1:1 within
``budgets.payload_bytes`` (default :data:`~vfs.mcp.budgets.PAYLOAD_BYTE_BUDGET`, 4 MiB;
lowerable down to :data:`~vfs.mcp.budgets.MIN_PAYLOAD_BYTE_BUDGET`, 8,192 bytes). Fetched
binaries of kept ``Rows``/``Ranking`` rows (or a ``Run``'s shown
``terminal_row``) are admitted first-fit within ``budgets.media_blocks`` (8),
``budgets.media_block_bytes`` (1 MiB raw), ``budgets.media_bytes`` (4 MiB raw),
and an independent ``budgets.payload_bytes`` metadata allowance, encoding inline
images/audio in standard padded RFC 4648 base64 with reverse-DNS ``_meta``
(``dev.vfs/path``, optional ``dev.vfs/version``, and ``dev.vfs/row`` on
duplicate paths). Non-inline or over-budget binaries keep their
``[binary ...]`` text placeholder and emit no resource link. On
:data:`TEXT_ONLY_REVISIONS` (``2024-11-05``, ``2025-03-26``),
``structuredContent``, ``AudioContent``, and ``_meta`` are suppressed, supported
``ImageContent`` is kept, and suppressed binaries carry ``[binary ...]``
placeholders in ``content[0].text`` within ``budgets.text``.

A ``versions`` page that goes on says so in its text on every revision:
after the rows, one ``more: <path> after=<key>`` line for each file with
older versions, the keys a structured answer carries as ``next_versions``,
so a client that reads the text alone can page a history.

A search answer that does not fit loses regions before it loses a file. The
regions leave lowest score first and every file keeps its best, and the answer
is fitted again until every file is in the reply or each has one region; only
then do files leave from the end. The header of each shortened hit counts them
(``regions=5/12``), and ``vfs.elided`` carries ``regions``, the number that left
the rows the reply holds. A reply that fits is fitted once.

Whenever the wire projection omits output, items, pipeline statuses, extras,
or media blocks, one ``vfs.budget_exhausted.truncated`` warning carrying
``data["vfs.elided"]`` is appended last to ``structuredContent["errors"]`` with
only nonzero keys::

    reply = to_call_tool_result(await fs.cli("false"), revision="2025-11-25")
    reply.content[0].text, reply.is_error  # ("[exit status: 1]", False)

The inverse, which reads a reply back into an answer, is
:func:`vfs.mcp.testing.from_call_tool_result`; nothing in the package calls it.
"""

from __future__ import annotations

import base64
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, TypeVar

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.reply needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.mcp.budgets import (
    DEFAULT_BUDGETS,
    EMBEDDING_FIELD_RESERVE,
    EXCESS_RESERVE,
    MIN_STREAM_JSON_BYTES,
    RUN_STREAM_JSON_RESERVE,
    BlockAcceptor,
    ByteLedger,
    WireBudgets,
    admit_extras,
    append_bounded_errors,
    append_elided_warning,
    clip_errors_text,
    clip_string_field,
    compact_bytes,
    json_safe,
    kv_cost,
    model_to_dict,
    warning_reserve,
)
from vfs.models import Change, EntryRow, Node, Row, SearchHit
from vfs.ops import LISTING_OPS
from vfs.paths import Path, is_face_trash_path, is_trash_path
from vfs.results.cut import Block, Body, cut_body
from vfs.results.envelope import (
    Outcome,
    Rows,
    bound_wire_errors,
    sanitize_bytes,
)
from vfs.results.execution import LINE_HINT, FittedRun, Run, fit_run, marker_floor, run_hint
from vfs.results.grants import Grants
from vfs.results.graph import Graph
from vfs.results.maintenance import Maintenance
from vfs.results.projection import ACTION_FUNCTIONS, resolve_projection, validate_projection
from vfs.results.ranking import Ranking
from vfs.results.render import (
    FileKeys,
    FittedAnswer,
    draws_search_lines,
    fit_grants,
    fit_graph,
    fit_result,
    hint_of,
    printed_line_count,
    render_errors,
    render_placeholder,
    render_write_errors,
)
from vfs.results.versions import Versions
from vfs.storage.ranking import regions_within
from vfs.vid import format_version_key

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from pydantic import BaseModel

    from vfs.result_errors import ResultError

ACCEPTED_IMAGE_MIMES: Final[frozenset[str]] = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
"""Raster image base MIME types admitted as inline ``ImageContent`` blocks."""

META_PATH: Final[str] = "dev.vfs/path"
"""The ``_meta`` key of an inline media block naming the path of the row it carries."""

META_VERSION: Final[str] = "dev.vfs/version"
"""The ``_meta`` key of an inline media block naming the version of the row it carries, when the row has one."""

META_ROW: Final[str] = "dev.vfs/row"
"""The ``_meta`` key of an inline media block naming its row's position, when two kept rows share a path."""

Revision = Literal["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"]
"""An MCP protocol revision the adapter places; :func:`revision_of` reads one a client negotiated."""

STRUCTURED_REVISIONS: Final[frozenset[Revision]] = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})
"""The protocol revisions whose reply carries a structured answer."""

TEXT_ONLY_REVISIONS: Final[frozenset[Revision]] = frozenset({"2024-11-05", "2025-03-26"})
"""The protocol revisions whose reply carries text alone. Revisions are a set, never compared as dates."""

KNOWN_REVISIONS: Final[frozenset[Revision]] = STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
"""Every MCP protocol revision the adapter places; any other is refused."""

# ---------------------------------------------------------------------------
# Protocol revisions
# ---------------------------------------------------------------------------


def revision_of(text: str) -> Revision:
    """*text*, the protocol version a client negotiated, as a :data:`Revision`.

    Text that names no placed revision raises ``ValueError``; a value that is not text raises ``TypeError``.
    """
    if not isinstance(text, str):
        msg = f"revision must be a str, not {type(text).__name__}"
        raise TypeError(msg)
    if text not in KNOWN_REVISIONS:
        msg = f"unknown MCP protocol revision {text!r}: expected one of {sorted(KNOWN_REVISIONS)}"
        raise ValueError(msg)
    return text


# ---------------------------------------------------------------------------
# Public wire projection
# ---------------------------------------------------------------------------


def to_call_tool_result(
    answer: Outcome,
    *,
    revision: Revision,
    projection: tuple[str, ...] | list[str] | None = None,
    pageable: bool = False,
    budgets: WireBudgets = DEFAULT_BUDGETS,
    terminal_row: EntryRow | None = None,
) -> mcp_types.CallToolResult:
    """Project *answer* to an MCP ``CallToolResult`` for a client that negotiated *revision*.

    *revision* is one of :data:`STRUCTURED_REVISIONS` or
    :data:`TEXT_ONLY_REVISIONS`. Text that names no placed revision raises
    ``ValueError``; a value that is not text raises ``TypeError``.

    Every other argument follows the same rule. A value of the wrong type
    raises ``TypeError``: a *pageable* that is not a ``bool``, a *budgets*
    that is not a :class:`~vfs.mcp.budgets.WireBudgets`, a *terminal_row*
    that is neither ``None`` nor an :class:`~vfs.models.EntryRow`, and a
    *projection* that is not a tuple or list of names. A value of the
    right type that is refused raises ``ValueError``: a *terminal_row*
    beside an *answer* that is no :class:`~vfs.results.Run`, and a
    *projection* that is empty or names an unknown field. A bad
    *projection* raises on every answer type.
    """
    structured = _carries_structure(revision)
    if not isinstance(pageable, bool):
        msg = f"pageable must be a bool, not {type(pageable).__name__}"
        raise TypeError(msg)
    if not isinstance(budgets, WireBudgets):
        msg = f"budgets must be a WireBudgets, not {type(budgets).__name__}"
        raise TypeError(msg)
    if terminal_row is not None and not isinstance(terminal_row, EntryRow):
        msg = f"terminal_row must be an EntryRow or None, not {type(terminal_row).__name__}"
        raise TypeError(msg)
    if terminal_row is not None and not isinstance(answer, Run):
        msg = f"terminal_row is only valid for a Run answer, not {type(answer).__name__}"
        raise ValueError(msg)
    validate_projection(projection)
    bounded = bound_wire_errors(answer.errors, budgets.max_errors)
    if isinstance(answer, Run):
        return _project_run(answer, bounded, structured=structured, budgets=budgets, terminal_row=terminal_row)
    if isinstance(answer, Rows):
        return _project_rows(
            answer, bounded, projection=projection, pageable=pageable, structured=structured, budgets=budgets
        )
    if isinstance(answer, Graph):
        return _project_graph(answer, bounded, structured=structured, budgets=budgets)
    if isinstance(answer, Grants):
        return _project_grants(answer, bounded, structured=structured, budgets=budgets)
    return _project_outcome(answer, bounded, structured=structured, budgets=budgets)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_STATUS_LINE: Final[str] = "[exit status: {}]"
_RUN_ROOT: Final[str] = "/.vfs/run"

_SECTION_SEP: Final[str] = "\n\n"
_JSON_QUOTES_LEN: Final[int] = len('""')


_R = TypeVar("_R", bound=Row)


class _MediaBuildResult(NamedTuple):
    """Inline media blocks built for one reply, the count elided, and legacy suppressed row positions."""

    blocks: list[mcp_types.ContentBlock]
    elided: int
    suppressed_positions: set[int]


def _serialize_row(row: Row) -> dict[str, Any]:
    clean = row.without_bytes() if isinstance(row, EntryRow) else row
    return model_to_dict(clean)


def _serialize_node(node: Node) -> dict[str, Any]:
    return model_to_dict(node.without_bytes())


# ---------------------------------------------------------------------------
# Forward per-answer projection
# ---------------------------------------------------------------------------


def _attach_terminal_media(
    answer: Run,
    fitted: FittedRun,
    terminal_row: EntryRow | None,
    *,
    structured: bool,
    budgets: WireBudgets,
) -> _MediaBuildResult:
    """Attach inline media for *terminal_row* when ``stdout`` was kept whole."""
    if terminal_row is None or len(fitted.stdout) != len(answer.stdout):
        return _MediaBuildResult([], 0, set())
    return _build_media_blocks([terminal_row], structured=structured, budgets=budgets, include_row_pos=False)


def _project_run(
    answer: Run,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
    terminal_row: EntryRow | None = None,
) -> mcp_types.CallToolResult:
    """Project a ``Run`` answer, keeping streams aligned across text and JSON budgets plus optional terminal media."""
    status = "" if answer.exit_code == 0 else _STATUS_LINE.format(answer.exit_code)
    room = max(1, budgets.text - len(status) - 1) if status else budgets.text
    rendered_errors = render_errors(bounded)
    output = answer.stdout + answer.stderr
    hint = run_hint(answer)
    rows_rem = printed_line_count(output)
    marker_len = len(_run_marker(len(output), rows_rem, hint)) if output else 0
    sep_len = len(_SECTION_SEP)
    # The floor holds the one joined marker, or what the shares draw beside the facts: a whole stream and a marker.
    markers = marker_floor(answer, max(0, room - sep_len - len(rendered_errors)))
    floor_overhead = (max(min(len(output), marker_len), markers) + sep_len) if output else 0
    needs_clip = bool(rendered_errors) and (
        len(rendered_errors) > room
        or (
            bool(output)
            and len(output) + sep_len + len(rendered_errors) > room
            and len(rendered_errors) + floor_overhead > room
        )
    )
    fitted: FittedRun | None = None
    if not needs_clip:
        run_for_fit = answer if bounded == answer.errors else answer.model_copy(update={"errors": bounded})
        fitted = fit_run(run_for_fit, budget=room, max_errors=None)
        # A share narrower than its marker draws past the room: the facts then give way to one joined marker.
        if rendered_errors and output and len(fitted.text) > room:
            fitted = None
    if fitted is not None:
        pass
    elif output and room > floor_overhead:
        clipped = clip_errors_text(rendered_errors, room - floor_overhead)
        if len(output) + sep_len + len(clipped) <= room:
            fitted = FittedRun(f"{output}{_SECTION_SEP}{clipped}", answer.stdout, answer.stderr, 0, 0, hint)
        else:
            marker = _run_marker(len(output), rows_rem, hint)
            fitted = FittedRun(f"{marker}{_SECTION_SEP}{clipped}", "", "", len(output), rows_rem, hint)
    else:
        clipped = clip_errors_text(rendered_errors, room)
        fitted = FittedRun(clipped, "", "", len(output), rows_rem, hint)

    if not structured:
        media = _attach_terminal_media(answer, fitted, terminal_row, structured=False, budgets=budgets)
        return _reply(_with_status(fitted.text, status), None, failed=not answer.success, extra_blocks=media.blocks)

    shell = Run(
        ops=answer.ops,
        stdout=fitted.stdout,
        stderr=fitted.stderr,
        exit_code=answer.exit_code,
        statuses=(),
        fuel_used=answer.fuel_used,
    )
    payload = shell.to_payload()
    payload["success"] = answer.success
    worst_elided: dict[str, Any] = {
        "characters": len(answer.stdout) + len(answer.stderr) + 1,
        "rows": printed_line_count(answer.stdout + answer.stderr) + 1,
        "statuses": len(answer.statuses) + 1,
        "extras": len(answer.model_extra or {}) + 1,
    }
    if terminal_row is not None:
        worst_elided["media"] = 1
    warning_room = warning_reserve(worst_elided, fitted.hint)
    # If escaped stream JSON alone exceeds the byte budget (e.g. control chars under small payload_bytes), re-fit.
    stream_limit = (
        budgets.payload_bytes
        - compact_bytes(payload)
        + compact_bytes(fitted.stdout)
        + compact_bytes(fitted.stderr)
        - warning_room
        - EXCESS_RESERVE
        - RUN_STREAM_JSON_RESERVE
    )
    stream_cap = max(MIN_STREAM_JSON_BYTES, stream_limit)
    if compact_bytes(fitted.stdout) + compact_bytes(fitted.stderr) > stream_cap:
        fitted = _refit_run_streams(answer, bounded, room=room, byte_limit=stream_cap, hint=fitted.hint)
        payload["stdout"] = fitted.stdout
        payload["stderr"] = fitted.stderr

    ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - warning_room)
    append_bounded_errors(payload, bounded, ledger)

    elided: dict[str, Any] = {}
    if fitted.characters_removed:
        elided["characters"] = fitted.characters_removed
        elided["rows"] = fitted.rows_remaining

    elided_statuses = 0
    for pipeline in answer.statuses:
        item = list(pipeline)
        cost = compact_bytes(item) + (1 if payload["statuses"] else 0)
        if ledger.admit(cost):
            payload["statuses"].append(item)
        else:
            elided_statuses += 1
    if elided_statuses:
        elided["statuses"] = elided_statuses

    admit_extras(payload, answer.model_extra, ledger=ledger, elided=elided)
    media = _attach_terminal_media(answer, fitted, terminal_row, structured=True, budgets=budgets)
    if media.elided:
        elided["media"] = media.elided
    append_elided_warning(payload, elided, detail=fitted.hint if fitted.characters_removed else None)
    return _reply(_with_status(fitted.text, status), payload, failed=not answer.success, extra_blocks=media.blocks)


def _project_rows(
    answer: Rows[_R],
    bounded: list[ResultError],
    *,
    projection: tuple[str, ...] | list[str] | None,
    pageable: bool,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a ``Rows`` or ``Ranking`` answer with 1:1 text/JSON row alignment, cursors, and inline media."""
    is_write = answer.op == "write" and all(isinstance(row, Change) for row in answer.rows)
    raw_errors = render_write_errors(bounded) if is_write else render_errors(bounded)
    errors_text = clip_errors_text(raw_errors, budgets.text)

    def _fit(
        shown: Rows[_R],
        *,
        accept: Callable[[Block], bool] | None = None,
        fallback_lines: Callable[[Block], Sequence[str]] | None = None,
    ) -> FittedAnswer:
        return fit_result(
            shown,
            projection=projection,
            budget=budgets.text,
            pageable=pageable,
            errors_text=errors_text,
            accept=accept,
            clip_errors=clip_errors_text,
            fallback_lines=fallback_lines,
            file_keys=_file_keys(answer) if isinstance(answer, Versions) else None,
        )

    given = answer
    text_frees = _regions_free_text(answer, projection, structured=structured)

    if not structured:

        def _fit_text(fallback: Callable[[Block], Sequence[str]] | None = None) -> tuple[Rows[_R], FittedAnswer]:
            """The answer with the regions the text has room for, and its fit."""
            shown, fitted = given, _fit(given, fallback_lines=fallback)
            while (shorter := _shortened(shown, fitted, budgets.text, text_frees=text_frees)) is not None:
                shown, fitted = shorter, _fit(shorter, fallback_lines=fallback)
            return shown, fitted

        if _arrangement_prints_placeholders(answer, projection):
            answer, fitted = _fit_text()
            kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
            media = _build_media_blocks(kept_rows, structured=False, budgets=budgets)
            return _reply(fitted.text, None, failed=not answer.success, extra_blocks=media.blocks)
        suppressed = _pre_suppressed_legacy_indices(answer.rows, budgets)

        def _fallback(block: Block) -> tuple[str, ...]:
            return tuple(
                render_placeholder(row)
                for idx in block.indices
                if idx in suppressed and isinstance((row := answer.rows[idx]), EntryRow)
            )

        answer, fitted = _fit_text(_fallback if suppressed else None)
        kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
        media = _build_media_blocks(kept_rows, structured=False, budgets=budgets)
        actual_suppressed = {fitted.kept_indices[pos] for pos in media.suppressed_positions}
        if not actual_suppressed.issubset(suppressed):
            suppressed |= actual_suppressed
            answer, fitted = _fit_text(_fallback)
            kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
            forced = {pos for pos, idx in enumerate(fitted.kept_indices) if idx in suppressed}
            media = _build_media_blocks(kept_rows, structured=False, budgets=budgets, forced_suppressed=forced)
        return _reply(fitted.text, None, failed=not answer.success, extra_blocks=media.blocks)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": [], "rows": []}
    is_listing = answer.op in LISTING_OPS
    longest_path = max((str(row.path) for row in answer.rows), key=compact_bytes, default="")
    next_reserve = 0
    if is_listing and (answer.next_after is not None or pageable):
        longest_key = max([answer.next_after or "", longest_path], key=compact_bytes)
        if longest_key:
            next_reserve = kv_cost("next_after", longest_key)
    if isinstance(answer, Versions):
        next_reserve = kv_cost("next_versions", _widest_version_keys(answer))
    warning_room = warning_reserve(
        {
            "rows": len(answer.rows) + 1,
            "first": longest_path or "/x",
            "extras": len(answer.model_extra or {}) + 3,
            "media": len(answer.rows) + 1,
            **({"regions": sum(_regions_held(answer)) + 1} if isinstance(answer, Ranking) else {}),
        },
        _verb_hint(answer.op),
    )

    ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - next_reserve - warning_room)
    append_bounded_errors(payload, bounded, ledger)

    room = ledger.available
    acceptor = BlockAcceptor(ledger, answer.rows, _serialize_row)
    fitted = _fit(answer, accept=acceptor)
    while (shorter := _shortened(answer, fitted, budgets.text, text_frees=text_frees)) is not None:
        answer, acceptor = shorter, BlockAcceptor(ByteLedger(room), shorter.rows, _serialize_row)
        fitted = _fit(answer, accept=acceptor)
    payload["rows"] = [acceptor.primary[idx] for idx in fitted.kept_indices]

    elided: dict[str, Any] = {}
    if isinstance(answer, Ranking) and isinstance(given, Ranking):
        was, now = _regions_held(given), _regions_held(answer)
        if gone := sum(was[idx] - now[idx] for idx in fitted.kept_indices):
            elided["regions"] = gone
    if len(fitted.kept_indices) < len(answer.rows):
        kept_set = set(fitted.kept_indices)
        first_omitted = next(i for i in range(len(answer.rows)) if i not in kept_set)
        elided["rows"] = len(answer.rows) - len(fitted.kept_indices)
        elided["first"] = str(answer.rows[first_omitted].path)

    actual_next = kv_cost("next_after", fitted.next_after) if fitted.next_after is not None else 0
    post_ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - actual_next - warning_room)

    if isinstance(answer, Ranking):
        for field_name in ("legs", "lexical_stats"):
            val = getattr(answer, field_name)
            if val is not None:
                clean_val = json_safe(sanitize_bytes(val, include_bytes=False))
                if post_ledger.admit(kv_cost(field_name, clean_val)):
                    payload[field_name] = clean_val
                else:
                    elided["extras"] = elided.get("extras", 0) + 1
    if isinstance(answer, Versions) and (clean_next := _wire_next_versions(answer, fitted.kept_indices)):
        if post_ledger.admit(kv_cost("next_versions", clean_next)):
            payload["next_versions"] = clean_next
        else:
            elided["extras"] = elided.get("extras", 0) + 1

    admit_extras(payload, answer.model_extra, ledger=post_ledger, elided=elided)
    if fitted.next_after is not None:
        payload["next_after"] = fitted.next_after
    kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
    media = _build_media_blocks(kept_rows, structured=True, budgets=budgets)
    if media.elided:
        elided["media"] = media.elided
    append_elided_warning(payload, elided, detail=fitted.hint if fitted.truncated else None)
    return _reply(fitted.text, payload, failed=not answer.success, extra_blocks=media.blocks)


def _regions_free_text(answer: Rows[_R], projection: tuple[str, ...] | list[str] | None, *, structured: bool) -> bool:
    """Whether a ranked answer's text is shorter with fewer regions, and the reply can say that some left.

    The lines of ``search`` count them on a hit's header. The table does
    not, so on a revision that carries text alone its regions stay.
    """
    if not isinstance(answer, Ranking):
        return False
    resolved = resolve_projection(validate_projection(projection), answer.op, answer.rows)
    return "regions" in resolved and (structured or (answer.op == "search" and draws_search_lines(resolved)))


def _regions_held(answer: Ranking) -> list[int]:
    """How many regions each row of *answer* carries."""
    return [len(row.regions) for row in answer.rows]


def _shortened(answer: Rows[_R], fitted: FittedAnswer, text_budget: int, *, text_frees: bool) -> Rows[_R] | None:
    """*answer* with fewer regions, where *fitted* left a row of it out and regions can make room, else ``None``.

    Every file keeps its best region and the others leave lowest score
    first (:func:`~vfs.storage.ranking.regions_within`). Text past its
    budget sets the new total by how far past it is. Text within it means
    the bytes were short, and half the regions stay. Each answer holds at
    least one region fewer than the last, so the caller's loop ends.
    """
    if not isinstance(answer, Ranking) or len(fitted.kept_indices) == len(answer.rows):
        return None
    counts = _regions_held(answer)
    held, least = sum(counts), sum(1 for count in counts if count)
    text_over = fitted.drawn > text_budget
    if held <= least or (text_over and not text_frees):
        return None
    aim = held * text_budget // fitted.drawn if text_over else held // 2
    cut = regions_within(answer.rows, max(least, min(aim, held - 1)))
    rows = [row if len(row.regions) == count else _counted(row, count) for row, count in zip(cut, counts, strict=True)]
    return answer.model_copy(update={"rows": rows})


def _counted(hit: SearchHit, held: int) -> SearchHit:
    """A shortened *hit* that says how many regions were ranked: the *held* of the one it was cut from if unsaid."""
    if hit.region_count is not None:
        return hit
    return hit.model_copy(update={"region_count": held, "populated": hit.populated | {"region_count"}})


def _project_graph(
    answer: Graph,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a ``Graph`` answer, admitting paired node and edge blocks within text and JSON budgets."""
    errors_text = clip_errors_text(render_errors(bounded), budgets.text)
    if not structured:
        fitted = fit_graph(answer, budget=budgets.text, errors_text=errors_text, clip_errors=clip_errors_text)
        return _reply(fitted.text, None, failed=not answer.success)

    payload: dict[str, Any] = {
        "success": answer.success,
        "ops": list(answer.ops),
        "errors": [],
        "nodes": [],
        "edges": [],
    }
    longest_path = max((str(node.path) for node in answer.nodes), key=compact_bytes, default="")
    warning_room = warning_reserve(
        {
            "nodes": len(answer.nodes) + 1,
            "edges": len(answer.edges) + 1,
            "first": longest_path or "/x",
            "extras": len(answer.model_extra or {}) + 1,
        },
        _verb_hint(answer.op),
    )
    ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - warning_room)
    append_bounded_errors(payload, bounded, ledger)

    acceptor = BlockAcceptor(
        ledger,
        answer.nodes,
        _serialize_node,
        secondary_items=answer.edges,
        secondary_serialize=model_to_dict,
    )
    fitted = fit_graph(
        answer, budget=budgets.text, errors_text=errors_text, accept=acceptor, clip_errors=clip_errors_text
    )
    payload["nodes"] = [acceptor.primary[idx] for idx in fitted.kept_indices]
    payload["edges"] = [acceptor.secondary[idx] for idx in fitted.kept_secondary_indices]

    elided: dict[str, Any] = {}
    if len(fitted.kept_indices) < len(answer.nodes):
        kept_nodes = set(fitted.kept_indices)
        first_omitted = next(i for i in range(len(answer.nodes)) if i not in kept_nodes)
        elided["nodes"] = len(answer.nodes) - len(fitted.kept_indices)
        elided["first"] = str(answer.nodes[first_omitted].path)
    if len(fitted.kept_secondary_indices) < len(answer.edges):
        elided["edges"] = len(answer.edges) - len(fitted.kept_secondary_indices)

    post_ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - warning_room)
    admit_extras(payload, answer.model_extra, ledger=post_ledger, elided=elided)
    append_elided_warning(payload, elided, detail=fitted.hint if fitted.truncated else None)
    return _reply(fitted.text, payload, failed=not answer.success)


def _project_grants(
    answer: Grants,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a ``Grants`` answer, admitting grant or membership rows within text and JSON budgets."""
    errors_text = clip_errors_text(render_errors(bounded), budgets.text)
    if not structured:
        fitted = fit_grants(answer, budget=budgets.text, errors_text=errors_text, clip_errors=clip_errors_text)
        return _reply(fitted.text, None, failed=not answer.success)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": []}
    if answer.grants is not None:
        payload["grants"] = []
    if answer.members is not None:
        payload["members"] = []
    if answer.relabel is not None:
        payload["relabel"] = model_to_dict(answer.relabel)

    warning_room = warning_reserve(
        {
            "grants": len(answer.grants or ()) + 1,
            "members": len(answer.members or ()) + 1,
            "extras": len(answer.model_extra or {}) + 1,
        },
        None,
    )
    ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - warning_room)
    append_bounded_errors(payload, bounded, ledger)

    # Active collection rendered by _render_grants_table is grants when non-None, else members.
    active_key = "grants" if answer.grants is not None else "members" if answer.members is not None else None
    active_items: Sequence[BaseModel] = (
        answer.grants if active_key == "grants" and answer.grants is not None else answer.members or ()
    )
    acceptor = BlockAcceptor(ledger, active_items, model_to_dict)

    fitted = fit_grants(
        answer,
        budget=budgets.text,
        errors_text=errors_text,
        accept=acceptor if active_key is not None else None,
        clip_errors=clip_errors_text,
    )
    if active_key is not None:
        payload[active_key] = [acceptor.primary[idx] for idx in fitted.kept_indices]

    elided: dict[str, Any] = {}
    if answer.grants is not None:
        kept_g = len(payload["grants"])
        if kept_g < len(answer.grants):
            elided["grants"] = len(answer.grants) - kept_g
    if answer.members is not None:
        kept_m = len(payload["members"])
        if kept_m < len(answer.members):
            elided["members"] = len(answer.members) - kept_m

    post_ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - warning_room)
    admit_extras(payload, answer.model_extra, ledger=post_ledger, elided=elided)
    append_elided_warning(payload, elided, detail=None)
    return _reply(fitted.text, payload, failed=not answer.success)


def _project_outcome(
    answer: Outcome,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a bare ``Outcome`` or ``Maintenance`` answer with bounded errors and open extras."""
    errors_text = clip_errors_text(render_errors(bounded), budgets.text)
    if not structured:
        return _reply(errors_text, None, failed=not answer.success)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": []}
    warning_room = warning_reserve({"extras": len(answer.model_extra or {}) + 1}, None)
    if isinstance(answer, Maintenance):
        if answer.rendering is not None:
            payload["rendering"] = model_to_dict(answer.rendering)
        if answer.embedding is not None:
            emb = model_to_dict(answer.embedding)
            max_emb = (
                budgets.payload_bytes - compact_bytes(payload) - warning_room - EXCESS_RESERVE - EMBEDDING_FIELD_RESERVE
            )
            if compact_bytes(emb) > max_emb:
                emb = clip_string_field(emb, "model", max_emb)
            payload["embedding"] = emb

    ledger = ByteLedger(budgets.payload_bytes - compact_bytes(payload) - warning_room)
    append_bounded_errors(payload, bounded, ledger)

    elided: dict[str, Any] = {}
    admit_extras(payload, answer.model_extra, ledger=ledger, elided=elided)
    append_elided_warning(payload, elided, detail=None)
    return _reply(errors_text, payload, failed=not answer.success)


# ---------------------------------------------------------------------------
# Run cuts, version keys, and text helpers
# ---------------------------------------------------------------------------


def _refit_run_streams(
    answer: Run,
    bounded: list[ResultError],
    *,
    room: int,
    byte_limit: int,
    hint: str | None,
) -> FittedRun:
    """Re-cut a ``Run``'s streams when compact JSON escaping causes them to exceed *byte_limit*."""
    output = answer.stdout + answer.stderr
    *ended, last = output.split("\n")
    blocks = [Block(f"{line}\n", 1, ()) for line in ended]
    if last:
        blocks.append(Block(last, 1, ()))
    body = Body(blocks, "")
    marker_len = len(_run_marker(len(output), len(blocks), hint))
    sep_len = len(_SECTION_SEP)
    raw_facts = render_errors(bounded)
    facts = clip_errors_text(raw_facts, max(1, room - marker_len - sep_len)) if raw_facts else ""
    tail = f"{_SECTION_SEP}{facts}" if facts else ""
    text_allowance = max(0, room - marker_len - sep_len - len(tail))
    stream_ledger = ByteLedger(byte_limit)

    def accept_line(block: Block) -> bool:
        return stream_ledger.admit(compact_bytes(block.text) - _JSON_QUOTES_LEN)

    cut = cut_body(body, text_allowance, whole_blocks=True, accept=accept_line)
    marker = _run_marker(cut.characters_removed, cut.rows_remaining, hint)
    body_text = f"{cut.text}\n{marker}" if cut.open_line else f"{cut.text}{marker}"
    text = f"{body_text}{tail}"
    shown = len(cut.text)
    return FittedRun(
        text,
        answer.stdout[:shown],
        answer.stderr[: max(0, shown - len(answer.stdout))],
        len(output) - shown,
        cut.rows_remaining,
        hint,
    )


def _run_marker(removed: int, remaining: int, hint: str | None) -> str:
    chars = f"{removed} {'character' if removed == 1 else 'characters'} removed"
    rows = f"{remaining} {'row' if remaining == 1 else 'rows'} remaining"
    return f"[output truncated: {chars}, {rows}]" if hint is None else f"[output truncated: {chars}, {rows}; {hint}]"


def _widest_version_keys(answer: Versions) -> dict[str, str]:
    """A ``next_versions`` mapping no smaller than any a cut of *answer* carries: each file of its rows, widest key."""
    own = (format_version_key(row.version, row.vid) for row in answer.rows if row.version is not None and row.vid)
    widest = max([*answer.next_versions.values(), *own], key=compact_bytes, default="")
    return dict.fromkeys((str(row.path) for row in answer.rows), widest)


def _file_keys(answer: Versions) -> FileKeys:
    """The keys the text of *answer* draws, the ones its structured answer carries for the same rows."""
    widest = max(_widest_version_keys(answer).values(), key=len, default="")
    return FileKeys(_wire_next_versions(answer, range(len(answer.rows))), widest, partial(_wire_next_versions, answer))


def _wire_next_versions(answer: Versions, kept_indices: Sequence[int]) -> dict[str, str]:
    """The continuation keys *answer* sends with the rows at *kept_indices*.

    A whole page keeps the storage's keys. On a cut page each file is
    keyed by its own rows, since the wire draws a batch in path order and
    the call may name its paths in another: a file sent whole keeps the
    storage's key, a file cut part way resumes behind its last row that
    left on the wire, and a file with no row sent has no key and is read
    again from its start.
    """
    if len(kept_indices) == len(answer.rows):
        keys = answer.next_versions
    else:
        keys = answer.next_versions_keeping(frozenset(kept_indices))
    return {str(path): token for path, token in keys.items()}


def _verb_hint(op: str | None) -> str | None:
    return LINE_HINT if op == "cli" else hint_of(op)


def _carries_structure(revision: Revision) -> bool:
    """Whether a reply on *revision* carries a structured answer; an unplaced revision raises ``ValueError``."""
    return revision_of(revision) in STRUCTURED_REVISIONS


def _with_status(text: str, status: str) -> str:
    """*text*, then *status* on a line of its own when there is one."""
    if not status:
        return text
    newline = "" if not text or text.endswith("\n") else "\n"
    return f"{text}{newline}{status}"


# ---------------------------------------------------------------------------
# Media blocks
# ---------------------------------------------------------------------------


def _is_run_path(path: Path) -> bool:
    raw = str(path)
    return raw == _RUN_ROOT or raw.startswith(_RUN_ROOT + "/")


def _classify_media_row(row: Row) -> Literal["none", "image", "audio", "non_inline"]:
    if not isinstance(row, EntryRow):
        return "none"
    if row.kind is not None and row.kind != "file":
        return "none"
    if str(row.path) == "/" or is_trash_path(row.path) or is_face_trash_path(row.path):
        return "none"
    if "mime_type" not in row.populated or row.mime_type is None:
        return "none"
    base_mime = row.mime_type.split(";", 1)[0].strip().lower()
    if not base_mime or base_mime == "image/svg+xml" or base_mime.startswith("text/"):
        return "none"
    has_data = "data" in row.populated and row.data is not None
    if not has_data or row.source == "text":
        return "none"
    if base_mime in ACCEPTED_IMAGE_MIMES:
        return "image"
    if base_mime.startswith("audio/"):
        return "audio"
    return "non_inline"


def _arrangement_prints_placeholders(answer: Rows[_R], projection: tuple[str, ...] | list[str] | None) -> bool:
    resolved = resolve_projection(validate_projection(projection), answer.op, answer.rows)
    if answer.op == "read" and resolved == ("content",):
        return True
    return "data" in resolved and answer.op not in ({"tree", "write"} | ACTION_FUNCTIONS)


def _pre_suppressed_legacy_indices(rows: Sequence[Row], budgets: WireBudgets) -> set[int]:
    """Row indices deterministically suppressed on legacy revisions regardless of budget order."""
    suppressed: set[int] = set()
    for idx, row in enumerate(rows):
        kind = _classify_media_row(row)
        if kind == "none" or _is_run_path(row.path):
            continue
        if kind in {"audio", "non_inline"} or (
            isinstance(row, EntryRow)
            and row.data is not None
            and (not budgets.media_enabled or len(row.data) > budgets.media_block_bytes)
        ):
            suppressed.add(idx)
    return suppressed


def _block_meta(row: EntryRow, *, structured: bool, kept_pos: int | None) -> dict[str, Any] | None:
    if not structured:
        return None
    meta: dict[str, Any] = {META_PATH: str(row.path)}
    if "version" in row.populated and row.version is not None:
        meta[META_VERSION] = row.version
    if kept_pos is not None:
        meta[META_ROW] = kept_pos
    return meta


def _build_media_blocks(
    rows: Sequence[Row],
    *,
    structured: bool,
    budgets: WireBudgets,
    include_row_pos: bool = True,
    forced_suppressed: set[int] | None = None,
) -> _MediaBuildResult:
    """Build first-fit inline media blocks for kept *rows* in ascending input order."""
    path_counts: dict[str, int] = {}
    if include_row_pos:
        for row in rows:
            key = str(row.path)
            path_counts[key] = path_counts.get(key, 0) + 1

    blocks: list[mcp_types.ContentBlock] = []
    media_count = 0
    media_raw_bytes = 0
    meta_bytes_used = 0
    media_elided = 0
    suppressed_positions: set[int] = set()

    for pos, row in enumerate(rows):
        kind = _classify_media_row(row)
        if kind == "none":
            continue
        assert isinstance(row, EntryRow) and row.mime_type is not None
        row_pos = pos if (include_row_pos and path_counts[str(row.path)] > 1) else None
        meta = _block_meta(row, structured=structured, kept_pos=row_pos)
        is_run = _is_run_path(row.path)

        if kind == "image" or (kind == "audio" and structured):
            assert row.data is not None
            raw_len = len(row.data)
            admitted = False
            if (
                (forced_suppressed is None or pos not in forced_suppressed)
                and budgets.media_enabled
                and media_count < budgets.media_blocks
                and raw_len <= budgets.media_block_bytes
                and media_raw_bytes + raw_len <= budgets.media_bytes
            ):
                block_cls = mcp_types.ImageContent if kind == "image" else mcp_types.AudioContent
                skeleton = block_cls(data="", mime_type=row.mime_type, meta=meta)
                meta_cost = compact_bytes(skeleton.model_dump(by_alias=True, mode="json", exclude_none=True))
                if meta_bytes_used + meta_cost <= budgets.payload_bytes:
                    encoded = base64.b64encode(row.data).decode("ascii")
                    blocks.append(block_cls(data=encoded, mime_type=row.mime_type, meta=meta))
                    media_count += 1
                    media_raw_bytes += raw_len
                    meta_bytes_used += meta_cost
                    admitted = True
            if admitted:
                continue
            media_elided += 1
            if not structured and not is_run:
                suppressed_positions.add(pos)
        elif not structured and not is_run:
            suppressed_positions.add(pos)

    return _MediaBuildResult(blocks, media_elided, suppressed_positions)


def _reply(
    text: str,
    payload: dict[str, Any] | None,
    *,
    failed: bool,
    extra_blocks: Sequence[mcp_types.ContentBlock] = (),
) -> mcp_types.CallToolResult:
    """One text block, followed by any media blocks, the structured answer when present, and the verdict."""
    content: list[mcp_types.ContentBlock] = [mcp_types.TextContent(text=text), *extra_blocks]
    return mcp_types.CallToolResult(content=content, structured_content=payload, is_error=failed)
