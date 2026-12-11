"""An answer projected to the one reply of an MCP ``tools/call``, within text, byte, media, and link budgets.

:func:`to_call_tool_result` reads the answer it is handed and nothing else:
it fetches no body, runs nothing, opens nothing, and changes neither the
answer nor its rows. The reply holds one text block first, cut to
``budgets.text`` (default :data:`~vfs.results.cut.RENDER_CHARACTER_BUDGET`,
32,768 characters), followed by typed ``ImageContent``, ``AudioContent``, and
``ResourceLink`` blocks in ascending input row order, and its ``isError`` is
``not answer.success``, so a shell line that ran and exited 1 is no tool error.

On :data:`STRUCTURED_REVISIONS` (``2025-06-18``, ``2025-11-25``, ``2026-07-28``),
every answer (``Rows``, ``Ranking``, ``Graph``, ``Grants``, ``Maintenance``,
``Run``, or bare ``Outcome``) carries a byte-free ``structuredContent`` JSON
object matching the items shown whole in ``content[0].text`` 1:1 within
``budgets.payload_bytes`` (default :data:`PAYLOAD_BYTE_BUDGET`, 4 MiB;
lowerable down to :data:`MIN_PAYLOAD_BYTE_BUDGET`, 8,192 bytes). Fetched
binaries of kept ``Rows``/``Ranking`` rows (or a ``Run``'s shown
``terminal_row``) are admitted first-fit within ``budgets.media_blocks`` (8),
``budgets.media_block_bytes`` (1 MiB raw), ``budgets.media_bytes`` (4 MiB raw),
``budgets.links`` (64), and an independent ``budgets.payload_bytes`` metadata
allowance, encoding inline images/audio in standard padded RFC 4648 base64 with
reverse-DNS ``_meta`` (``dev.vfs/path``, optional ``dev.vfs/version``, and
``dev.vfs/row`` on duplicate paths). Non-inline binaries emit ``ResourceLink``
blocks with ``vfs:///`` URIs. On :data:`TEXT_ONLY_REVISIONS` (``2024-11-05``,
``2025-03-26``), ``structuredContent``, ``AudioContent``, ``ResourceLink``, and
``_meta`` are suppressed, supported ``ImageContent`` is kept, and suppressed
audio/link rows carry ``[binary ...]`` placeholders in ``content[0].text``
within ``budgets.text``.

Whenever the wire projection omits output, items, pipeline statuses, extras,
media blocks, or links, one ``vfs.budget_exhausted.truncated`` warning carrying
``data["vfs.elided"]`` is appended last to ``structuredContent["errors"]`` with
only nonzero keys::

    reply = to_call_tool_result(await fs.cli("false"), revision="2025-11-25")
    reply.content[0].text, reply.is_error  # ("[exit status: 1]", False)
"""

from __future__ import annotations

import base64
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal, TypeVar

import pydantic_core

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.adapter needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.mcp.uri import vfs_uri
from vfs.models import Change, EntryRow, Row
from vfs.paths import Path, is_trash_path
from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results.cut import RENDER_CHARACTER_BUDGET, Block, Body, cut_body
from vfs.results.envelope import (
    Outcome,
    Rows,
    _sanitize_bytes,
    _sanitize_error_bytes,
    bound_wire_errors,
    excess_error_summary,
    severity_tier,
)
from vfs.results.execution import LINE_HINT, FittedRun, Run, fit_run
from vfs.results.grants import Grants
from vfs.results.graph import Graph
from vfs.results.maintenance import Maintenance
from vfs.results.projection import ACTION_FUNCTIONS, resolve_projection, validate_projection
from vfs.results.ranking import Ranking
from vfs.results.render import (
    _hint_of,
    fit_grants,
    fit_graph,
    fit_result,
    is_bytes_sourced,
    render_errors,
    render_placeholder,
    render_write_errors,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

PAYLOAD_ERROR_BUDGET: Final = 100
"""The default ``max_errors`` ceiling on the wire: past it, errors fold identically in both channels."""

PAYLOAD_BYTE_BUDGET: Final[int] = 4 << 20
"""The default compact UTF-8 JSON byte ceiling for ``structuredContent`` and media/link metadata (4 MiB)."""

MIN_PAYLOAD_BYTE_BUDGET: Final[int] = 8_192
"""The smallest ``payload_bytes`` budget accepted: enough for the minimum envelope, summaries, and warning."""

MEDIA_BLOCK_BUDGET: Final[int] = 8
"""The default maximum number of inline ``ImageContent``/``AudioContent`` blocks per reply."""

MEDIA_BLOCK_BYTE_BUDGET: Final[int] = 1 << 20
"""The default maximum raw byte length of one inline media block (1 MiB)."""

MEDIA_BYTE_BUDGET: Final[int] = 4 << 20
"""The default maximum total raw byte length across all inline media blocks per reply (4 MiB)."""

LINK_BUDGET: Final[int] = 64
"""The default maximum number of ``ResourceLink`` blocks per reply."""

ACCEPTED_IMAGE_MIMES: Final[frozenset[str]] = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
"""Raster image base MIME types admitted as inline ``ImageContent`` blocks."""

STRUCTURED_REVISIONS: Final = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})
"""The protocol revisions whose reply carries a structured answer."""

TEXT_ONLY_REVISIONS: Final = frozenset({"2024-11-05", "2025-03-26"})
"""The protocol revisions whose reply carries text alone. Revisions are a set, never compared as dates."""

_KNOWN_REVISIONS: Final = STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
"""Every revision the adapter places; any other is refused."""

_STATUS_LINE: Final = "[exit status: {}]"
"""The last line of the text of a ``Run`` that did not exit 0."""

_ELIDED: Final = "vfs.elided"
"""The key of the wire's single projection warning, which no other error carries."""

_LISTING_OPS: Final = frozenset({"ls", "tree", "glob"})
_RUN_ROOT: Final[str] = "/.vfs/run"
_EXCESS_RESERVE: Final = 850


def _check_int_range(name: str, value: object, lo: int, hi: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"{name} must be an int, not {type(value).__name__}"
        raise TypeError(msg)
    if value < lo or value > hi:
        msg = f"{name} must be between {lo} and {hi}, not {value}"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class WireBudgets:
    """Host-configurable bounds for one MCP ``tools/call`` projection (may only lower declared ceilings)."""

    text: int = RENDER_CHARACTER_BUDGET
    payload_bytes: int = PAYLOAD_BYTE_BUDGET
    max_errors: int = PAYLOAD_ERROR_BUDGET
    media_blocks: int = MEDIA_BLOCK_BUDGET
    media_block_bytes: int = MEDIA_BLOCK_BYTE_BUDGET
    media_bytes: int = MEDIA_BYTE_BUDGET
    links: int = LINK_BUDGET

    def __post_init__(self) -> None:
        _check_int_range("text", self.text, 1, RENDER_CHARACTER_BUDGET)
        _check_int_range("payload_bytes", self.payload_bytes, MIN_PAYLOAD_BYTE_BUDGET, PAYLOAD_BYTE_BUDGET)
        _check_int_range("max_errors", self.max_errors, 1, PAYLOAD_ERROR_BUDGET)
        _check_int_range("media_blocks", self.media_blocks, 0, MEDIA_BLOCK_BUDGET)
        _check_int_range("media_block_bytes", self.media_block_bytes, 0, MEDIA_BLOCK_BYTE_BUDGET)
        _check_int_range("media_bytes", self.media_bytes, 0, MEDIA_BYTE_BUDGET)
        _check_int_range("links", self.links, 0, LINK_BUDGET)


DEFAULT_BUDGETS: Final[WireBudgets] = WireBudgets()
"""Default wire budgets: 32,768 chars, 4 MiB JSON, 100 error groups, 8 media (1 MiB/4 MiB raw), 64 links."""


# ---------------------------------------------------------------------------
# The reply
# ---------------------------------------------------------------------------


def to_call_tool_result(
    answer: Outcome,
    *,
    revision: str,
    projection: tuple[str, ...] | list[str] | None = None,
    pageable: bool = False,
    budgets: WireBudgets = DEFAULT_BUDGETS,
    terminal_row: EntryRow | None = None,
) -> mcp_types.CallToolResult:
    """Project *answer* to an MCP ``CallToolResult`` for a client that negotiated *revision*.

    *revision* must be in :data:`STRUCTURED_REVISIONS` or
    :data:`TEXT_ONLY_REVISIONS`; any other raises ``ValueError``.
    *pageable* must be a ``bool``, *budgets* a :class:`WireBudgets`, and
    *terminal_row* either ``None`` or an :class:`~vfs.models.EntryRow` (valid
    only when *answer* is a :class:`~vfs.results.Run`, raising ``ValueError``
    otherwise). A bad *projection* raises on every answer type.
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
# Per-answer projection
# ---------------------------------------------------------------------------


def _project_run(
    answer: Run,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
    terminal_row: EntryRow | None = None,
) -> mcp_types.CallToolResult:
    status = "" if answer.exit_code == 0 else _STATUS_LINE.format(answer.exit_code)
    room = max(1, budgets.text - len(status) - 1) if status else budgets.text
    rendered_errors = render_errors(bounded)
    output = answer.stdout + answer.stderr
    hint = LINE_HINT if answer.op == "cli" else None
    rows_rem = _count_printed_lines(output)
    marker_len = len(_run_marker(len(output), rows_rem, hint)) if output else 0
    floor_overhead = (min(len(output), marker_len) + 2) if output else 0
    needs_clip = bool(rendered_errors) and (
        len(rendered_errors) > room
        or (
            bool(output)
            and len(output) + 2 + len(rendered_errors) > room
            and len(rendered_errors) + floor_overhead > room
        )
    )
    if not needs_clip:
        run_for_fit = answer if bounded == answer.errors else answer.model_copy(update={"errors": bounded})
        fitted = fit_run(run_for_fit, budget=room, max_errors=None)
    elif output and room > floor_overhead:
        clipped = _clip_errors_text(rendered_errors, room - floor_overhead)
        if len(output) + 2 + len(clipped) <= room:
            fitted = FittedRun(f"{output}\n\n{clipped}", answer.stdout, answer.stderr, 0, 0, hint)
        else:
            marker = _run_marker(len(output), rows_rem, hint)
            fitted = FittedRun(f"{marker}\n\n{clipped}", "", "", len(output), rows_rem, hint)
    else:
        clipped = _clip_errors_text(rendered_errors, room)
        fitted = FittedRun(clipped, "", "", len(output), rows_rem, hint)

    if not structured:
        extra_blocks: list[mcp_types.ContentBlock] = []
        if terminal_row is not None and len(fitted.stdout) == len(answer.stdout):
            extra_blocks, _, _, _ = _build_media_and_links(
                [terminal_row],
                structured=False,
                budgets=budgets,
                include_row_pos=False,
                allow_data_cleared_link=True,
            )
        return _reply(_with_status(fitted.text, status), None, failed=not answer.success, extra_blocks=extra_blocks)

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
        "rows": _count_printed_lines(answer.stdout + answer.stderr) + 1,
        "statuses": len(answer.statuses) + 1,
        "extras": len(answer.model_extra or {}) + 1,
    }
    if terminal_row is not None:
        worst_elided["media"] = 1
        worst_elided["links"] = 1
    warning_reserve = _warning_reserve(worst_elided, fitted.hint)
    # If escaped stream JSON alone exceeds the byte budget (e.g. control chars under small payload_bytes), re-fit.
    stream_limit = (
        budgets.payload_bytes
        - _compact_bytes(payload)
        + _compact_bytes(fitted.stdout)
        + _compact_bytes(fitted.stderr)
        - warning_reserve
        - _EXCESS_RESERVE
        - 128
    )
    if _compact_bytes(fitted.stdout) + _compact_bytes(fitted.stderr) > max(4, stream_limit):
        fitted = _refit_run_streams(answer, bounded, room=room, byte_limit=max(4, stream_limit), hint=fitted.hint)
        payload["stdout"] = fitted.stdout
        payload["stderr"] = fitted.stderr

    available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve
    available = _append_bounded_errors(payload, bounded, available)

    elided: dict[str, Any] = {}
    if fitted.characters_removed:
        elided["characters"] = fitted.characters_removed
        elided["rows"] = fitted.rows_remaining

    elided_statuses = 0
    for pipeline in answer.statuses:
        item = list(pipeline)
        cost = _compact_bytes(item) + (1 if payload["statuses"] else 0)
        if cost <= available:
            payload["statuses"].append(item)
            available -= cost
        else:
            elided_statuses += 1
    if elided_statuses:
        elided["statuses"] = elided_statuses

    _admit_extras(payload, answer.model_extra, available=available, elided=elided)
    extra_blocks = []
    if terminal_row is not None and len(fitted.stdout) == len(answer.stdout):
        extra_blocks, media_elided, links_elided, _ = _build_media_and_links(
            [terminal_row],
            structured=True,
            budgets=budgets,
            include_row_pos=False,
            allow_data_cleared_link=True,
        )
        if media_elided:
            elided["media"] = media_elided
        if links_elided:
            elided["links"] = links_elided
    _append_elided_warning(payload, elided, detail=fitted.hint if fitted.characters_removed else None)
    return _reply(_with_status(fitted.text, status), payload, failed=not answer.success, extra_blocks=extra_blocks)


_R = TypeVar("_R", bound=Row)


def _project_rows(
    answer: Rows[_R],
    bounded: list[ResultError],
    *,
    projection: tuple[str, ...] | list[str] | None,
    pageable: bool,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    is_write = answer.op == "write" and all(isinstance(row, Change) for row in answer.rows)
    raw_errors = render_write_errors(bounded) if is_write else render_errors(bounded)
    errors_text = _clip_errors_text(raw_errors, budgets.text)

    if not structured:
        if _arrangement_prints_placeholders(answer, projection):
            fitted = fit_result(
                answer,
                projection=projection,
                budget=budgets.text,
                pageable=pageable,
                errors_text=errors_text,
                clip_errors=_clip_errors_text,
            )
            kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
            extra_blocks, _, _, _ = _build_media_and_links(kept_rows, structured=False, budgets=budgets)
            return _reply(fitted.text, None, failed=not answer.success, extra_blocks=extra_blocks)
        suppressed = _pre_suppressed_legacy_indices(answer.rows, budgets)

        def _fallback(block: Block) -> tuple[str, ...]:
            return tuple(
                render_placeholder(row)
                for idx in block.indices
                if idx in suppressed and isinstance((row := answer.rows[idx]), EntryRow)
            )

        fitted = fit_result(
            answer,
            projection=projection,
            budget=budgets.text,
            pageable=pageable,
            errors_text=errors_text,
            clip_errors=_clip_errors_text,
            fallback_lines=_fallback if suppressed else None,
        )
        kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
        extra_blocks, _, _, suppressed_pos = _build_media_and_links(kept_rows, structured=False, budgets=budgets)
        actual_suppressed = {fitted.kept_indices[pos] for pos in suppressed_pos}
        if not actual_suppressed.issubset(suppressed):
            suppressed |= actual_suppressed
            fitted = fit_result(
                answer,
                projection=projection,
                budget=budgets.text,
                pageable=pageable,
                errors_text=errors_text,
                clip_errors=_clip_errors_text,
                fallback_lines=_fallback,
            )
            kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
            forced = {pos for pos, idx in enumerate(fitted.kept_indices) if idx in suppressed}
            extra_blocks, _, _, _ = _build_media_and_links(
                kept_rows, structured=False, budgets=budgets, forced_suppressed=forced
            )
        return _reply(fitted.text, None, failed=not answer.success, extra_blocks=extra_blocks)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": [], "rows": []}
    is_listing = answer.op in _LISTING_OPS
    longest_path = max((str(row.path) for row in answer.rows), key=_compact_bytes, default="")
    next_reserve = 0
    if is_listing and (answer.next_after is not None or pageable):
        longest_key = max([answer.next_after or "", longest_path], key=_compact_bytes)
        if longest_key:
            next_reserve = 1 + _compact_bytes("next_after") + 1 + _compact_bytes(longest_key)
    warning_reserve = _warning_reserve(
        {
            "rows": len(answer.rows) + 1,
            "first": longest_path or "/x",
            "extras": len(answer.model_extra or {}) + 3,
            "media": len(answer.rows) + 1,
            "links": len(answer.rows) + 1,
        },
        _verb_hint(answer.op),
    )

    available = budgets.payload_bytes - _compact_bytes(payload) - next_reserve - warning_reserve
    available = _append_bounded_errors(payload, bounded, available)

    serialized: dict[int, dict[str, Any]] = {}

    def accept(block: Block) -> bool:
        nonlocal available
        new_indices = [idx for idx in block.indices if idx not in serialized]
        if not new_indices:
            return True
        batch: list[tuple[int, dict[str, Any]]] = []
        delta = 0
        count = len(serialized)
        for idx in new_indices:
            row = answer.rows[idx]
            clean = row.without_bytes() if isinstance(row, EntryRow) else row
            raw = _model_to_dict(clean)
            delta += _compact_bytes(raw) + (1 if count > 0 else 0)
            count += 1
            batch.append((idx, raw))
        if delta > available:
            return False
        available -= delta
        serialized.update(batch)
        return True

    fitted = fit_result(
        answer,
        projection=projection,
        budget=budgets.text,
        pageable=pageable,
        errors_text=errors_text,
        accept=accept,
        clip_errors=_clip_errors_text,
    )
    payload["rows"] = [serialized[idx] for idx in fitted.kept_indices]

    elided: dict[str, Any] = {}
    if len(fitted.kept_indices) < len(answer.rows):
        kept_set = set(fitted.kept_indices)
        first_omitted = next(i for i in range(len(answer.rows)) if i not in kept_set)
        elided["rows"] = len(answer.rows) - len(fitted.kept_indices)
        elided["first"] = str(answer.rows[first_omitted].path)

    actual_next = 0
    if fitted.next_after is not None:
        actual_next = 1 + _compact_bytes("next_after") + 1 + _compact_bytes(fitted.next_after)
    available = budgets.payload_bytes - _compact_bytes(payload) - actual_next - warning_reserve

    if isinstance(answer, Ranking):
        for field_name in ("legs", "lexical_stats"):
            val = getattr(answer, field_name)
            if val is not None:
                clean_val = _json_safe(_sanitize_bytes(val, include_bytes=False))
                cost = 1 + _compact_bytes(field_name) + 1 + _compact_bytes(clean_val)
                if cost <= available:
                    payload[field_name] = clean_val
                    available -= cost
                else:
                    elided["extras"] = elided.get("extras", 0) + 1

    _admit_extras(payload, answer.model_extra, available=available, elided=elided)
    if fitted.next_after is not None:
        payload["next_after"] = fitted.next_after
    kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
    extra_blocks, media_elided, links_elided, _ = _build_media_and_links(kept_rows, structured=True, budgets=budgets)
    if media_elided:
        elided["media"] = media_elided
    if links_elided:
        elided["links"] = links_elided
    _append_elided_warning(payload, elided, detail=fitted.hint if fitted.truncated else None)
    return _reply(fitted.text, payload, failed=not answer.success, extra_blocks=extra_blocks)


def _project_graph(
    answer: Graph,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    errors_text = _clip_errors_text(render_errors(bounded), budgets.text)
    if not structured:
        fitted = fit_graph(answer, budget=budgets.text, errors_text=errors_text, clip_errors=_clip_errors_text)
        return _reply(fitted.text, None, failed=not answer.success)

    payload: dict[str, Any] = {
        "success": answer.success,
        "ops": list(answer.ops),
        "errors": [],
        "nodes": [],
        "edges": [],
    }
    longest_path = max((str(node.path) for node in answer.nodes), key=_compact_bytes, default="")
    warning_reserve = _warning_reserve(
        {
            "nodes": len(answer.nodes) + 1,
            "edges": len(answer.edges) + 1,
            "first": longest_path or "/x",
            "extras": len(answer.model_extra or {}) + 1,
        },
        _verb_hint(answer.op),
    )
    available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve
    available = _append_bounded_errors(payload, bounded, available)

    ser_nodes: dict[int, dict[str, Any]] = {}
    ser_edges: dict[int, dict[str, Any]] = {}

    def accept(block: Block) -> bool:
        nonlocal available
        new_nodes = [idx for idx in block.indices if idx not in ser_nodes]
        new_edges = [idx for idx in block.secondary_indices if idx not in ser_edges]
        if not new_nodes and not new_edges:
            return True
        delta = 0
        node_batch: list[tuple[int, dict[str, Any]]] = []
        edge_batch: list[tuple[int, dict[str, Any]]] = []
        ncount = len(ser_nodes)
        for idx in new_nodes:
            raw = _model_to_dict(answer.nodes[idx].without_bytes())
            delta += _compact_bytes(raw) + (1 if ncount > 0 else 0)
            ncount += 1
            node_batch.append((idx, raw))
        ecount = len(ser_edges)
        for idx in new_edges:
            raw = _model_to_dict(answer.edges[idx])
            delta += _compact_bytes(raw) + (1 if ecount > 0 else 0)
            ecount += 1
            edge_batch.append((idx, raw))
        if delta > available:
            return False
        available -= delta
        ser_nodes.update(node_batch)
        ser_edges.update(edge_batch)
        return True

    fitted = fit_graph(
        answer, budget=budgets.text, errors_text=errors_text, accept=accept, clip_errors=_clip_errors_text
    )
    payload["nodes"] = [ser_nodes[idx] for idx in fitted.kept_indices]
    payload["edges"] = [ser_edges[idx] for idx in fitted.kept_secondary_indices]

    elided: dict[str, Any] = {}
    if len(fitted.kept_indices) < len(answer.nodes):
        kept_nodes = set(fitted.kept_indices)
        first_omitted = next(i for i in range(len(answer.nodes)) if i not in kept_nodes)
        elided["nodes"] = len(answer.nodes) - len(fitted.kept_indices)
        elided["first"] = str(answer.nodes[first_omitted].path)
    if len(fitted.kept_secondary_indices) < len(answer.edges):
        elided["edges"] = len(answer.edges) - len(fitted.kept_secondary_indices)

    available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve
    _admit_extras(payload, answer.model_extra, available=available, elided=elided)
    _append_elided_warning(payload, elided, detail=fitted.hint if fitted.truncated else None)
    return _reply(fitted.text, payload, failed=not answer.success)


def _project_grants(
    answer: Grants,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    errors_text = _clip_errors_text(render_errors(bounded), budgets.text)
    if not structured:
        fitted = fit_grants(answer, budget=budgets.text, errors_text=errors_text, clip_errors=_clip_errors_text)
        return _reply(fitted.text, None, failed=not answer.success)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": []}
    if answer.grants is not None:
        payload["grants"] = []
    if answer.members is not None:
        payload["members"] = []
    if answer.relabel is not None:
        payload["relabel"] = _model_to_dict(answer.relabel)

    warning_reserve = _warning_reserve(
        {
            "grants": len(answer.grants or ()) + 1,
            "members": len(answer.members or ()) + 1,
            "extras": len(answer.model_extra or {}) + 1,
        },
        None,
    )
    available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve
    available = _append_bounded_errors(payload, bounded, available)

    # Active collection rendered by _render_grants_table is grants when non-None, else members.
    active_key = "grants" if answer.grants is not None else "members" if answer.members is not None else None
    active_items: Sequence[BaseModel] = (
        answer.grants if active_key == "grants" and answer.grants is not None else answer.members or ()
    )
    serialized: dict[int, dict[str, Any]] = {}

    def accept(block: Block) -> bool:
        nonlocal available
        new_indices = [idx for idx in block.indices if idx not in serialized]
        if not new_indices:
            return True
        delta = 0
        batch: list[tuple[int, dict[str, Any]]] = []
        count = len(serialized)
        for idx in new_indices:
            raw = _model_to_dict(active_items[idx])
            delta += _compact_bytes(raw) + (1 if count > 0 else 0)
            count += 1
            batch.append((idx, raw))
        if delta > available:
            return False
        available -= delta
        serialized.update(batch)
        return True

    fitted = fit_grants(
        answer,
        budget=budgets.text,
        errors_text=errors_text,
        accept=accept if active_key is not None else None,
        clip_errors=_clip_errors_text,
    )
    if active_key is not None:
        payload[active_key] = [serialized[idx] for idx in fitted.kept_indices]

    elided: dict[str, Any] = {}
    if answer.grants is not None:
        kept_g = len(payload["grants"])
        if kept_g < len(answer.grants):
            elided["grants"] = len(answer.grants) - kept_g
    if answer.members is not None:
        kept_m = len(payload["members"])
        if kept_m < len(answer.members):
            elided["members"] = len(answer.members) - kept_m

    available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve
    _admit_extras(payload, answer.model_extra, available=available, elided=elided)
    _append_elided_warning(payload, elided, detail=None)
    return _reply(fitted.text, payload, failed=not answer.success)


def _project_outcome(
    answer: Outcome,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    errors_text = _clip_errors_text(render_errors(bounded), budgets.text)
    if not structured:
        return _reply(errors_text, None, failed=not answer.success)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": []}
    warning_reserve = _warning_reserve({"extras": len(answer.model_extra or {}) + 1}, None)
    if isinstance(answer, Maintenance):
        if answer.rendering is not None:
            payload["rendering"] = _model_to_dict(answer.rendering)
        if answer.embedding is not None:
            emb = _model_to_dict(answer.embedding)
            max_emb = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve - _EXCESS_RESERVE - 16
            if _compact_bytes(emb) > max_emb:
                emb = _clip_string_field(emb, "model", max_emb)
            payload["embedding"] = emb

    available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve
    available = _append_bounded_errors(payload, bounded, available)

    elided: dict[str, Any] = {}
    _admit_extras(payload, answer.model_extra, available=available, elided=elided)
    _append_elided_warning(payload, elided, detail=None)
    return _reply(errors_text, payload, failed=not answer.success)


# ---------------------------------------------------------------------------
# Wire error fold, text clipping, and byte-budget helpers
# ---------------------------------------------------------------------------


def _clip_errors_text(rendered: str, allowance: int) -> str:
    """Hard-cap *rendered* error text to *allowance* characters, preserving complete lines where possible."""
    if not rendered or len(rendered) <= allowance:
        return rendered
    lines = rendered.split("\n")
    best = 0
    prefix_len = 0
    for idx in range(len(lines) - 1):
        prefix_len += len(lines[idx]) + (1 if idx > 0 else 0)
        footer = _omitted_footer(lines[idx + 1 :])
        if prefix_len + 1 + len(footer) <= allowance:
            best = idx + 1
        else:
            break
    if best > 0:
        return "\n".join(lines[:best]) + "\n" + _omitted_footer(lines[best:])
    if len(lines) > 1:
        footer = _omitted_footer(lines[1:])
        if len(footer) + 3 <= allowance:
            return f"{lines[0][: allowance - len(footer) - 2]}…\n{footer}"
        if len(footer) <= allowance:
            return footer
        return f"{footer[: allowance - 1]}…" if allowance > 1 else "…"
    return f"{lines[0][: allowance - 1]}…" if allowance > 1 else "…"


def _omitted_footer(omitted: Sequence[str]) -> str:
    errors = warnings = infos = 0
    for line in omitted:
        stripped = line.lstrip()
        if stripped.startswith("WARNING"):
            warnings += 1
        elif stripped.startswith("INFO"):
            infos += 1
        else:
            errors += 1
    parts: list[str] = []
    if errors:
        parts.append(f"{errors} {'error' if errors == 1 else 'errors'}")
    if warnings:
        parts.append(f"{warnings} {'warning' if warnings == 1 else 'warnings'}")
    if infos:
        parts.append(f"{infos} info")
    return f"[errors truncated: {', '.join(parts)} omitted]"


def _append_bounded_errors(payload: dict[str, Any], bounded: list[ResultError], available: int) -> int:
    """Serialize *bounded* errors into ``payload['errors']`` within *available* bytes, returning remaining bytes."""
    excess: dict[Severity, list[int]] = {
        Severity.error: [0, 0],
        Severity.warning: [0, 0],
        Severity.info: [0, 0],
    }
    overflowed = False
    for err in bounded:
        if overflowed:
            tier = severity_tier(err.severity)
            weight, groups = _error_counts(err)
            excess[tier][0] += weight
            excess[tier][1] += groups
            continue
        raw = _error_to_dict(err)
        sep = 1 if payload["errors"] else 0
        cost = _compact_bytes(raw) + sep
        limit = available - _EXCESS_RESERVE
        if cost <= limit:
            payload["errors"].append(raw)
            available -= cost
            continue
        # Step 1: strip oversized data while preserving vfs.rollup if present.
        if "data" in raw:
            rollup = raw["data"].get("vfs.rollup") if isinstance(raw["data"], dict) else None
            trimmed = dict(raw)
            if rollup is not None:
                trimmed["data"] = {"vfs.rollup": rollup}
            else:
                trimmed.pop("data", None)
            raw = trimmed
            cost = _compact_bytes(raw) + sep
            if cost <= limit:
                payload["errors"].append(raw)
                available -= cost
                continue
        # Step 2: clip oversized message with ellipsis.
        clipped = _clip_error_dict(raw, limit - sep)
        if clipped is not None:
            cost = _compact_bytes(clipped) + sep
            payload["errors"].append(clipped)
            available -= cost
            continue
        # Step 3: fold this and remaining entries into severity excess summaries.
        overflowed = True
        tier = severity_tier(err.severity)
        weight, groups = _error_counts(err)
        excess[tier][0] += weight
        excess[tier][1] += groups

    if overflowed:
        for sev in (Severity.error, Severity.warning, Severity.info):
            count, groups = excess[sev]
            if count:
                summary = _error_to_dict(excess_error_summary(sev, count, groups))
                cost = _compact_bytes(summary) + (1 if payload["errors"] else 0)
                if cost <= available:
                    payload["errors"].append(summary)
                    available -= cost
    return available


def _error_counts(err: ResultError) -> tuple[int, int]:
    """Return ``(error_count, group_count)`` for *err*, ignoring non-positive or boolean rollup values."""
    rollup = (err.data or {}).get("vfs.rollup")
    if isinstance(rollup, dict):
        raw_count = rollup.get("count")
        count = raw_count if type(raw_count) is int and raw_count > 0 else 1
        raw_groups = rollup.get("groups")
        groups = raw_groups if type(raw_groups) is int and raw_groups > 0 else 1
        return count, groups
    return 1, 1


def _clip_string_field(raw: dict[str, Any], key: str, max_bytes: int) -> dict[str, Any]:
    """Binary-search clip ``raw[key]`` with ``…`` so compact JSON fits *max_bytes*."""
    value = raw[key]
    lo, hi = 1, len(value)
    best: dict[str, Any] = {**raw, key: "…"}
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = {**raw, key: value[:mid] + "…"}
        if _compact_bytes(candidate) <= max_bytes:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _clip_error_dict(raw: dict[str, Any], max_bytes: int) -> dict[str, Any] | None:
    """Clip ``raw['message']`` with ``…`` to fit *max_bytes*, or ``None`` if even a tiny message cannot fit."""
    msg = raw.get("message")
    if not isinstance(msg, str) or not msg:
        return None
    skeleton = {**raw, "message": "…"}
    if _compact_bytes(skeleton) + 16 > max_bytes:
        return None
    return _clip_string_field(raw, "message", max_bytes)


def _admit_extras(
    payload: dict[str, Any],
    extras: Mapping[str, Any] | None,
    *,
    available: int,
    elided: dict[str, Any],
) -> int:
    if not extras:
        return available
    for key in sorted(extras):
        sanitized = _sanitize_bytes(extras[key], include_bytes=False)
        if key == "vfs.blocks":
            sanitized = _strip_raw_media_blocks(sanitized)
        clean = _json_safe(sanitized)
        cost = 1 + _compact_bytes(key) + 1 + _compact_bytes(clean)
        if cost <= available:
            payload[key] = clean
            available -= cost
        else:
            elided["extras"] = elided.get("extras", 0) + 1
    return available


def _strip_raw_media_blocks(value: Any) -> Any:
    """Strip raw media-carrier fields from open extra ``"vfs.blocks"`` while keeping metadata intact."""
    if not isinstance(value, Mapping):
        return value
    out: dict[Any, Any] = {}
    for key, entry in value.items():
        if not isinstance(entry, Mapping):
            out[key] = entry
            continue
        block_type = entry.get("type")
        if block_type in {"image", "audio"}:
            out[key] = {k: v for k, v in entry.items() if k != "data"}
        elif block_type == "resource" and isinstance(entry.get("resource"), Mapping):
            resource = {k: v for k, v in entry["resource"].items() if k != "blob"}
            out[key] = {**entry, "resource": resource}
        else:
            out[key] = dict(entry)
    return out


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
    raw_facts = render_errors(bounded)
    facts = _clip_errors_text(raw_facts, max(1, room - marker_len - 2)) if raw_facts else ""
    tail = f"\n\n{facts}" if facts else ""
    text_allowance = max(0, room - marker_len - 2 - len(tail))
    used_bytes = 0

    def accept_line(block: Block) -> bool:
        nonlocal used_bytes
        cost = _compact_bytes(block.text) - 2
        if used_bytes + cost > byte_limit:
            return False
        used_bytes += cost
        return True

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


def _append_elided_warning(payload: dict[str, Any], elided: dict[str, Any], *, detail: str | None) -> None:
    if not elided:
        return
    warning = classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data={_ELIDED: elided})
    payload["errors"].append(_model_to_dict(warning))


def _warning_reserve(worst_elided: dict[str, Any], hint: str | None) -> int:
    warning = classified(ErrorKind.truncated, severity=Severity.warning, detail=hint, data={_ELIDED: worst_elided})
    return 1 + _compact_bytes(_model_to_dict(warning))


def _error_to_dict(err: ResultError) -> dict[str, Any]:
    return _model_to_dict(_sanitize_error_bytes(err, include_bytes=False))


def _model_to_dict(model: BaseModel) -> dict[str, Any]:
    return json.loads(model.model_dump_json(exclude_none=True))


def _normalize_json_value(value: Any) -> Any:
    """Replace non-finite floats and non-dict ``Mapping`` containers so strict JSON always succeeds."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): _normalize_json_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_json_value(item) for item in value]
    return value


def _json_safe(value: Any) -> Any:
    """Convert any Pydantic-serializable value into strict JSON primitives with non-finite floats as ``None``."""
    raw = json.loads(pydantic_core.to_json(_normalize_json_value(value)))
    return _normalize_json_value(raw)


def _compact_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def _count_printed_lines(output: str) -> int:
    if not output:
        return 0
    *ended, last = output.split("\n")
    return len(ended) + (1 if last else 0)


def _verb_hint(op: str | None) -> str | None:
    return LINE_HINT if op == "cli" else _hint_of(op)


def _carries_structure(revision: str) -> bool:
    """Whether a reply on *revision* carries a structured answer; an unplaced revision raises ``ValueError``."""
    if revision in STRUCTURED_REVISIONS:
        return True
    if revision in TEXT_ONLY_REVISIONS:
        return False
    msg = f"unknown MCP protocol revision {revision!r}: the adapter places only {sorted(_KNOWN_REVISIONS)}"
    raise ValueError(msg)


def _with_status(text: str, status: str) -> str:
    """*text*, then *status* on a line of its own when there is one."""
    if not status:
        return text
    newline = "" if not text or text.endswith("\n") else "\n"
    return f"{text}{newline}{status}"


# ---------------------------------------------------------------------------
# Media blocks and resource links
# ---------------------------------------------------------------------------


def _is_run_path(path: Path) -> bool:
    raw = str(path)
    return raw == _RUN_ROOT or raw.startswith(_RUN_ROOT + "/")


def _classify_media_row(
    row: Row,
    *,
    allow_data_cleared_link: bool = False,
) -> Literal["none", "image", "audio", "link_only"]:
    if not isinstance(row, EntryRow):
        return "none"
    if row.kind is not None and row.kind != "file":
        return "none"
    if str(row.path) == "/" or is_trash_path(row.path):
        return "none"
    if "mime_type" not in row.populated or row.mime_type is None:
        return "none"
    base_mime = row.mime_type.split(";", 1)[0].strip().lower()
    if not base_mime or base_mime == "image/svg+xml" or base_mime.startswith("text/"):
        return "none"
    has_data = "data" in row.populated and row.data is not None
    if not has_data:
        if allow_data_cleared_link and is_bytes_sourced(row) and not _is_run_path(row.path):
            return "link_only"
        return "none"
    if row.source == "text":
        return "none"
    if base_mime in ACCEPTED_IMAGE_MIMES:
        return "image"
    if base_mime.startswith("audio/"):
        return "audio"
    return "link_only"


def _arrangement_prints_placeholders(answer: Rows[_R], projection: tuple[str, ...] | list[str] | None) -> bool:
    resolved = resolve_projection(validate_projection(projection), answer.op, answer.rows)
    if answer.op == "read" and resolved == ("content",):
        return True
    return "data" in resolved and answer.op not in ({"tree", "write"} | ACTION_FUNCTIONS)


def _pre_suppressed_legacy_indices(rows: Sequence[Row], budgets: WireBudgets) -> set[int]:
    """Row indices deterministically suppressed on legacy revisions regardless of budget order."""
    media_enabled = budgets.media_blocks > 0 and budgets.media_block_bytes > 0 and budgets.media_bytes > 0
    suppressed: set[int] = set()
    for idx, row in enumerate(rows):
        kind = _classify_media_row(row)
        if kind == "none" or _is_run_path(row.path):
            continue
        if kind in {"audio", "link_only"} or (
            isinstance(row, EntryRow)
            and row.data is not None
            and (not media_enabled or len(row.data) > budgets.media_block_bytes)
        ):
            suppressed.add(idx)
    return suppressed


def _block_meta(row: EntryRow, *, structured: bool, kept_pos: int | None) -> dict[str, Any] | None:
    if not structured:
        return None
    meta: dict[str, Any] = {"dev.vfs/path": str(row.path)}
    if "version" in row.populated and row.version is not None:
        meta["dev.vfs/version"] = row.version
    if kept_pos is not None:
        meta["dev.vfs/row"] = kept_pos
    return meta


def _build_media_and_links(
    rows: Sequence[Row],
    *,
    structured: bool,
    budgets: WireBudgets,
    include_row_pos: bool = True,
    allow_data_cleared_link: bool = False,
    forced_suppressed: set[int] | None = None,
) -> tuple[list[mcp_types.ContentBlock], int, int, set[int]]:
    """Build first-fit media blocks and resource links for kept *rows* in ascending input order."""
    path_counts: dict[str, int] = {}
    if include_row_pos:
        for row in rows:
            key = str(row.path)
            path_counts[key] = path_counts.get(key, 0) + 1

    media_enabled = budgets.media_blocks > 0 and budgets.media_block_bytes > 0 and budgets.media_bytes > 0
    blocks: list[mcp_types.ContentBlock] = []
    media_count = 0
    media_raw_bytes = 0
    link_count = 0
    meta_bytes_used = 0
    media_elided = 0
    links_elided = 0
    suppressed_positions: set[int] = set()

    for pos, row in enumerate(rows):
        kind = _classify_media_row(row, allow_data_cleared_link=allow_data_cleared_link)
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
                and media_enabled
                and media_count < budgets.media_blocks
                and raw_len <= budgets.media_block_bytes
                and media_raw_bytes + raw_len <= budgets.media_bytes
            ):
                block_cls = mcp_types.ImageContent if kind == "image" else mcp_types.AudioContent
                skeleton = block_cls(data="", mime_type=row.mime_type, meta=meta)
                meta_cost = _compact_bytes(skeleton.model_dump(by_alias=True, mode="json", exclude_none=True))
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
            if not structured:
                if not is_run:
                    suppressed_positions.add(pos)
                continue
        elif not structured:
            if not is_run:
                suppressed_positions.add(pos)
            continue

        # ResourceLink admission (STRUCTURED_REVISIONS only; /.vfs/run/ omits fallback links).
        if is_run:
            continue
        if link_count >= budgets.links:
            links_elided += 1
            continue
        size = row.size_bytes if ("size_bytes" in row.populated and row.size_bytes is not None) else None
        annotations = (
            mcp_types.Annotations(last_modified=row.updated_at.isoformat())
            if ("updated_at" in row.populated and row.updated_at is not None)
            else None
        )
        link = mcp_types.ResourceLink(
            uri=vfs_uri(row.path),
            name=row.path.name,
            description=render_placeholder(row),
            mime_type=row.mime_type,
            size=size,
            annotations=annotations,
            meta=meta,
        )
        wire_size = _compact_bytes(link.model_dump(by_alias=True, mode="json", exclude_none=True))
        if meta_bytes_used + wire_size > budgets.payload_bytes:
            links_elided += 1
            continue
        meta_bytes_used += wire_size
        link_count += 1
        blocks.append(link)

    return blocks, media_elided, links_elided, suppressed_positions


def _reply(
    text: str,
    payload: dict[str, Any] | None,
    *,
    failed: bool,
    extra_blocks: Sequence[mcp_types.ContentBlock] = (),
) -> mcp_types.CallToolResult:
    """One text block, followed by any media or link blocks, the structured answer when present, and the verdict."""
    content: list[mcp_types.ContentBlock] = [mcp_types.TextContent(text=text), *extra_blocks]
    return mcp_types.CallToolResult(content=content, structured_content=payload, is_error=failed)
