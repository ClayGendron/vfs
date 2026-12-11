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
``budgets.payload_bytes`` (default :data:`PAYLOAD_BYTE_BUDGET`, 4 MiB;
lowerable down to :data:`MIN_PAYLOAD_BYTE_BUDGET`, 8,192 bytes). Fetched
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
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, TypeVar

import pydantic_core

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.adapter needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.models import Change, EntryRow, Node, Row
from vfs.ops import LISTING_OPS
from vfs.paths import Path, is_trash_path
from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results.cut import RENDER_CHARACTER_BUDGET, Block, Body, cut_body
from vfs.results.envelope import (
    ExcessTierCount,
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
    FileKeys,
    _hint_of,
    fit_grants,
    fit_graph,
    fit_result,
    render_errors,
    render_placeholder,
    render_write_errors,
)
from vfs.results.versions import Versions
from vfs.vid import format_version_key

if TYPE_CHECKING:
    from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Public wire budgets and protocol revisions
# ---------------------------------------------------------------------------

PAYLOAD_ERROR_BUDGET: Final = 100
"""The default ``max_errors`` ceiling on the wire: past it, errors fold identically in both channels."""

PAYLOAD_BYTE_BUDGET: Final[int] = 4 << 20
"""The default compact UTF-8 JSON byte ceiling for ``structuredContent`` and media metadata (4 MiB)."""

MIN_PAYLOAD_BYTE_BUDGET: Final[int] = 8_192
"""The smallest ``payload_bytes`` budget accepted: enough for the minimum envelope, summaries, and warning."""

MEDIA_BLOCK_BUDGET: Final[int] = 8
"""The default maximum number of inline ``ImageContent``/``AudioContent`` blocks per reply."""

MEDIA_BLOCK_BYTE_BUDGET: Final[int] = 1 << 20
"""The default maximum raw byte length of one inline media block (1 MiB)."""

MEDIA_BYTE_BUDGET: Final[int] = 4 << 20
"""The default maximum total raw byte length across all inline media blocks per reply (4 MiB)."""

ACCEPTED_IMAGE_MIMES: Final[frozenset[str]] = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
"""Raster image base MIME types admitted as inline ``ImageContent`` blocks."""

Revision = Literal["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"]
"""An MCP protocol revision the adapter places; :func:`revision_of` reads one a client negotiated."""

STRUCTURED_REVISIONS: Final[frozenset[Revision]] = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})
"""The protocol revisions whose reply carries a structured answer."""

TEXT_ONLY_REVISIONS: Final[frozenset[Revision]] = frozenset({"2024-11-05", "2025-03-26"})
"""The protocol revisions whose reply carries text alone. Revisions are a set, never compared as dates."""

KNOWN_REVISIONS: Final[frozenset[Revision]] = STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
"""Every MCP protocol revision the adapter places; any other is refused."""


@dataclass(frozen=True, slots=True)
class WireBudgets:
    """Host-configurable bounds for one MCP ``tools/call`` projection (may only lower declared ceilings)."""

    text: int = RENDER_CHARACTER_BUDGET
    payload_bytes: int = PAYLOAD_BYTE_BUDGET
    max_errors: int = PAYLOAD_ERROR_BUDGET
    media_blocks: int = MEDIA_BLOCK_BUDGET
    media_block_bytes: int = MEDIA_BLOCK_BYTE_BUDGET
    media_bytes: int = MEDIA_BYTE_BUDGET

    def __post_init__(self) -> None:
        self._check_int_range("text", self.text, 1, RENDER_CHARACTER_BUDGET)
        self._check_int_range("payload_bytes", self.payload_bytes, MIN_PAYLOAD_BYTE_BUDGET, PAYLOAD_BYTE_BUDGET)
        self._check_int_range("max_errors", self.max_errors, 1, PAYLOAD_ERROR_BUDGET)
        self._check_int_range("media_blocks", self.media_blocks, 0, MEDIA_BLOCK_BUDGET)
        self._check_int_range("media_block_bytes", self.media_block_bytes, 0, MEDIA_BLOCK_BYTE_BUDGET)
        self._check_int_range("media_bytes", self.media_bytes, 0, MEDIA_BYTE_BUDGET)

    @staticmethod
    def _check_int_range(name: str, value: object, lo: int, hi: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            msg = f"{name} must be an int, not {type(value).__name__}"
            raise TypeError(msg)
        if value < lo or value > hi:
            msg = f"{name} must be between {lo} and {hi}, not {value}"
            raise ValueError(msg)

    @property
    def media_enabled(self) -> bool:
        """Whether all three inline media ceilings are positive so binary blocks may be admitted."""
        return self.media_blocks > 0 and self.media_block_bytes > 0 and self.media_bytes > 0


DEFAULT_BUDGETS: Final[WireBudgets] = WireBudgets()
"""Default wire budgets: 32,768 chars, 4 MiB JSON, 100 error groups, 8 media (1 MiB/4 MiB raw)."""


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
# Internal helpers
# ---------------------------------------------------------------------------

_STATUS_LINE: Final[str] = "[exit status: {}]"
_ELIDED: Final[str] = "vfs.elided"
_RUN_ROOT: Final[str] = "/.vfs/run"
_META_PATH: Final[str] = "dev.vfs/path"
_META_VERSION: Final[str] = "dev.vfs/version"
_META_ROW: Final[str] = "dev.vfs/row"

_SECTION_SEP: Final[str] = "\n\n"
_ELLIPSIS: Final[str] = "…"
_ELLIPSIS_LINE_SEP: Final[str] = f"{_ELLIPSIS}\n"
_JSON_QUOTES_LEN: Final[int] = len('""')
_JSON_KV_OVERHEAD: Final[int] = len(",:")

# Hold back bytes for up to three folded severity excess summaries (error, warning, info) plus
# commas (~280 compact JSON bytes each with vfs.rollup metadata), so summaries always fit.
_EXCESS_RESERVE: Final[int] = 850
# Hold back headroom beside compact Run stdout/stderr strings for envelope keys and separators
# when deciding whether JSON-escaped control characters force a stream re-fit.
_RUN_STREAM_JSON_RESERVE: Final[int] = 128
# Floor for combined compact JSON stdout+stderr byte allowance (two empty quoted strings: "" + "").
_MIN_STREAM_JSON_BYTES: Final[int] = len('""') * 2
# Hold back bytes for the ,"embedding": field wrapper and punctuation when clipping a long
# Maintenance embedding model name to keep the structured payload inside payload_bytes.
_EMBEDDING_FIELD_RESERVE: Final[int] = 16
# Require at least 16 bytes past a clipped "…" skeleton so a retained error message carries
# readable text instead of collapsing into a bare ellipsis before folding to a summary.
_MIN_CLIPPED_ERROR_MARGIN: Final[int] = 16


_R = TypeVar("_R", bound=Row)


class _ByteLedger:
    """Tracks remaining compact-JSON byte budget for one structured wire projection."""

    __slots__ = ("available",)

    def __init__(self, available: int) -> None:
        self.available = available

    def admit(self, cost: int) -> bool:
        """Deduct *cost* and return ``True`` when it fits, or leave ``available`` unchanged and return ``False``."""
        if cost > self.available:
            return False
        self.available -= cost
        return True


class _BlockAcceptor:
    """Deduplicating compact-JSON block gate shared by row, graph, and grant projections."""

    __slots__ = (
        "_ledger",
        "_primary_items",
        "_primary_serialize",
        "_secondary_items",
        "_secondary_serialize",
        "primary",
        "secondary",
    )

    def __init__(
        self,
        ledger: _ByteLedger,
        primary_items: Sequence[Any],
        primary_serialize: Callable[[Any], dict[str, Any]],
        *,
        secondary_items: Sequence[Any] = (),
        secondary_serialize: Callable[[Any], dict[str, Any]] | None = None,
    ) -> None:
        self._ledger = ledger
        self._primary_items = primary_items
        self._primary_serialize = primary_serialize
        self._secondary_items = secondary_items
        self._secondary_serialize = secondary_serialize
        self.primary: dict[int, dict[str, Any]] = {}
        self.secondary: dict[int, dict[str, Any]] = {}

    def __call__(self, block: Block) -> bool:
        new_primary = [idx for idx in block.indices if idx not in self.primary]
        new_secondary = [idx for idx in block.secondary_indices if idx not in self.secondary]
        if not new_primary and not new_secondary:
            return True
        delta, p_batch = _serialize_unseen(new_primary, self._primary_items, self._primary_serialize, len(self.primary))
        s_batch: list[tuple[int, dict[str, Any]]] = []
        if new_secondary:
            assert self._secondary_serialize is not None
            s_delta, s_batch = _serialize_unseen(
                new_secondary, self._secondary_items, self._secondary_serialize, len(self.secondary)
            )
            delta += s_delta
        if not self._ledger.admit(delta):
            return False
        self.primary.update(p_batch)
        self.secondary.update(s_batch)
        return True


class _MediaBuildResult(NamedTuple):
    """Inline media blocks built for one reply, the count elided, and legacy suppressed row positions."""

    blocks: list[mcp_types.ContentBlock]
    elided: int
    suppressed_positions: set[int]


def _serialize_unseen(
    indices: Sequence[int],
    items: Sequence[Any],
    serialize: Callable[[Any], dict[str, Any]],
    existing_count: int,
) -> tuple[int, list[tuple[int, dict[str, Any]]]]:
    delta = 0
    batch: list[tuple[int, dict[str, Any]]] = []
    count = existing_count
    for idx in indices:
        raw = serialize(items[idx])
        delta += _compact_bytes(raw) + (1 if count > 0 else 0)
        count += 1
        batch.append((idx, raw))
    return delta, batch


def _serialize_row(row: Row) -> dict[str, Any]:
    clean = row.without_bytes() if isinstance(row, EntryRow) else row
    return _model_to_dict(clean)


def _serialize_node(node: Node) -> dict[str, Any]:
    return _model_to_dict(node.without_bytes())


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
    hint = LINE_HINT if answer.op == "cli" else None
    rows_rem = _count_printed_lines(output)
    marker_len = len(_run_marker(len(output), rows_rem, hint)) if output else 0
    sep_len = len(_SECTION_SEP)
    floor_overhead = (min(len(output), marker_len) + sep_len) if output else 0
    needs_clip = bool(rendered_errors) and (
        len(rendered_errors) > room
        or (
            bool(output)
            and len(output) + sep_len + len(rendered_errors) > room
            and len(rendered_errors) + floor_overhead > room
        )
    )
    if not needs_clip:
        run_for_fit = answer if bounded == answer.errors else answer.model_copy(update={"errors": bounded})
        fitted = fit_run(run_for_fit, budget=room, max_errors=None)
    elif output and room > floor_overhead:
        clipped = _clip_errors_text(rendered_errors, room - floor_overhead)
        if len(output) + sep_len + len(clipped) <= room:
            fitted = FittedRun(f"{output}{_SECTION_SEP}{clipped}", answer.stdout, answer.stderr, 0, 0, hint)
        else:
            marker = _run_marker(len(output), rows_rem, hint)
            fitted = FittedRun(f"{marker}{_SECTION_SEP}{clipped}", "", "", len(output), rows_rem, hint)
    else:
        clipped = _clip_errors_text(rendered_errors, room)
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
        "rows": _count_printed_lines(answer.stdout + answer.stderr) + 1,
        "statuses": len(answer.statuses) + 1,
        "extras": len(answer.model_extra or {}) + 1,
    }
    if terminal_row is not None:
        worst_elided["media"] = 1
    warning_reserve = _warning_reserve(worst_elided, fitted.hint)
    # If escaped stream JSON alone exceeds the byte budget (e.g. control chars under small payload_bytes), re-fit.
    stream_limit = (
        budgets.payload_bytes
        - _compact_bytes(payload)
        + _compact_bytes(fitted.stdout)
        + _compact_bytes(fitted.stderr)
        - warning_reserve
        - _EXCESS_RESERVE
        - _RUN_STREAM_JSON_RESERVE
    )
    stream_cap = max(_MIN_STREAM_JSON_BYTES, stream_limit)
    if _compact_bytes(fitted.stdout) + _compact_bytes(fitted.stderr) > stream_cap:
        fitted = _refit_run_streams(answer, bounded, room=room, byte_limit=stream_cap, hint=fitted.hint)
        payload["stdout"] = fitted.stdout
        payload["stderr"] = fitted.stderr

    ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - warning_reserve)
    _append_bounded_errors(payload, bounded, ledger)

    elided: dict[str, Any] = {}
    if fitted.characters_removed:
        elided["characters"] = fitted.characters_removed
        elided["rows"] = fitted.rows_remaining

    elided_statuses = 0
    for pipeline in answer.statuses:
        item = list(pipeline)
        cost = _compact_bytes(item) + (1 if payload["statuses"] else 0)
        if ledger.admit(cost):
            payload["statuses"].append(item)
        else:
            elided_statuses += 1
    if elided_statuses:
        elided["statuses"] = elided_statuses

    _admit_extras(payload, answer.model_extra, ledger=ledger, elided=elided)
    media = _attach_terminal_media(answer, fitted, terminal_row, structured=True, budgets=budgets)
    if media.elided:
        elided["media"] = media.elided
    _append_elided_warning(payload, elided, detail=fitted.hint if fitted.characters_removed else None)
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
    errors_text = _clip_errors_text(raw_errors, budgets.text)

    def _fit(
        *,
        accept: Callable[[Block], bool] | None = None,
        fallback_lines: Callable[[Block], Sequence[str]] | None = None,
    ) -> Any:
        return fit_result(
            answer,
            projection=projection,
            budget=budgets.text,
            pageable=pageable,
            errors_text=errors_text,
            accept=accept,
            clip_errors=_clip_errors_text,
            fallback_lines=fallback_lines,
            file_keys=_file_keys(answer) if isinstance(answer, Versions) else None,
        )

    if not structured:
        if _arrangement_prints_placeholders(answer, projection):
            fitted = _fit()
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

        fitted = _fit(fallback_lines=_fallback if suppressed else None)
        kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
        media = _build_media_blocks(kept_rows, structured=False, budgets=budgets)
        actual_suppressed = {fitted.kept_indices[pos] for pos in media.suppressed_positions}
        if not actual_suppressed.issubset(suppressed):
            suppressed |= actual_suppressed
            fitted = _fit(fallback_lines=_fallback)
            kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
            forced = {pos for pos, idx in enumerate(fitted.kept_indices) if idx in suppressed}
            media = _build_media_blocks(kept_rows, structured=False, budgets=budgets, forced_suppressed=forced)
        return _reply(fitted.text, None, failed=not answer.success, extra_blocks=media.blocks)

    payload: dict[str, Any] = {"success": answer.success, "ops": list(answer.ops), "errors": [], "rows": []}
    is_listing = answer.op in LISTING_OPS
    longest_path = max((str(row.path) for row in answer.rows), key=_compact_bytes, default="")
    next_reserve = 0
    if is_listing and (answer.next_after is not None or pageable):
        longest_key = max([answer.next_after or "", longest_path], key=_compact_bytes)
        if longest_key:
            next_reserve = _kv_cost("next_after", longest_key)
    if isinstance(answer, Versions):
        next_reserve = _kv_cost("next_versions", _widest_version_keys(answer))
    warning_reserve = _warning_reserve(
        {
            "rows": len(answer.rows) + 1,
            "first": longest_path or "/x",
            "extras": len(answer.model_extra or {}) + 3,
            "media": len(answer.rows) + 1,
        },
        _verb_hint(answer.op),
    )

    ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - next_reserve - warning_reserve)
    _append_bounded_errors(payload, bounded, ledger)

    acceptor = _BlockAcceptor(ledger, answer.rows, _serialize_row)
    fitted = _fit(accept=acceptor)
    payload["rows"] = [acceptor.primary[idx] for idx in fitted.kept_indices]

    elided: dict[str, Any] = {}
    if len(fitted.kept_indices) < len(answer.rows):
        kept_set = set(fitted.kept_indices)
        first_omitted = next(i for i in range(len(answer.rows)) if i not in kept_set)
        elided["rows"] = len(answer.rows) - len(fitted.kept_indices)
        elided["first"] = str(answer.rows[first_omitted].path)

    actual_next = _kv_cost("next_after", fitted.next_after) if fitted.next_after is not None else 0
    post_ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - actual_next - warning_reserve)

    if isinstance(answer, Ranking):
        for field_name in ("legs", "lexical_stats"):
            val = getattr(answer, field_name)
            if val is not None:
                clean_val = _json_safe(_sanitize_bytes(val, include_bytes=False))
                if post_ledger.admit(_kv_cost(field_name, clean_val)):
                    payload[field_name] = clean_val
                else:
                    elided["extras"] = elided.get("extras", 0) + 1
    if isinstance(answer, Versions) and (clean_next := _wire_next_versions(answer, fitted.kept_indices)):
        if post_ledger.admit(_kv_cost("next_versions", clean_next)):
            payload["next_versions"] = clean_next
        else:
            elided["extras"] = elided.get("extras", 0) + 1

    _admit_extras(payload, answer.model_extra, ledger=post_ledger, elided=elided)
    if fitted.next_after is not None:
        payload["next_after"] = fitted.next_after
    kept_rows = [answer.rows[idx] for idx in fitted.kept_indices]
    media = _build_media_blocks(kept_rows, structured=True, budgets=budgets)
    if media.elided:
        elided["media"] = media.elided
    _append_elided_warning(payload, elided, detail=fitted.hint if fitted.truncated else None)
    return _reply(fitted.text, payload, failed=not answer.success, extra_blocks=media.blocks)


def _project_graph(
    answer: Graph,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a ``Graph`` answer, admitting paired node and edge blocks within text and JSON budgets."""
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
    ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - warning_reserve)
    _append_bounded_errors(payload, bounded, ledger)

    acceptor = _BlockAcceptor(
        ledger,
        answer.nodes,
        _serialize_node,
        secondary_items=answer.edges,
        secondary_serialize=_model_to_dict,
    )
    fitted = fit_graph(
        answer, budget=budgets.text, errors_text=errors_text, accept=acceptor, clip_errors=_clip_errors_text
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

    post_ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - warning_reserve)
    _admit_extras(payload, answer.model_extra, ledger=post_ledger, elided=elided)
    _append_elided_warning(payload, elided, detail=fitted.hint if fitted.truncated else None)
    return _reply(fitted.text, payload, failed=not answer.success)


def _project_grants(
    answer: Grants,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a ``Grants`` answer, admitting grant or membership rows within text and JSON budgets."""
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
    ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - warning_reserve)
    _append_bounded_errors(payload, bounded, ledger)

    # Active collection rendered by _render_grants_table is grants when non-None, else members.
    active_key = "grants" if answer.grants is not None else "members" if answer.members is not None else None
    active_items: Sequence[BaseModel] = (
        answer.grants if active_key == "grants" and answer.grants is not None else answer.members or ()
    )
    acceptor = _BlockAcceptor(ledger, active_items, _model_to_dict)

    fitted = fit_grants(
        answer,
        budget=budgets.text,
        errors_text=errors_text,
        accept=acceptor if active_key is not None else None,
        clip_errors=_clip_errors_text,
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

    post_ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - warning_reserve)
    _admit_extras(payload, answer.model_extra, ledger=post_ledger, elided=elided)
    _append_elided_warning(payload, elided, detail=None)
    return _reply(fitted.text, payload, failed=not answer.success)


def _project_outcome(
    answer: Outcome,
    bounded: list[ResultError],
    *,
    structured: bool,
    budgets: WireBudgets,
) -> mcp_types.CallToolResult:
    """Project a bare ``Outcome`` or ``Maintenance`` answer with bounded errors and open extras."""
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
            max_emb = (
                budgets.payload_bytes
                - _compact_bytes(payload)
                - warning_reserve
                - _EXCESS_RESERVE
                - _EMBEDDING_FIELD_RESERVE
            )
            if _compact_bytes(emb) > max_emb:
                emb = _clip_string_field(emb, "model", max_emb)
            payload["embedding"] = emb

    ledger = _ByteLedger(budgets.payload_bytes - _compact_bytes(payload) - warning_reserve)
    _append_bounded_errors(payload, bounded, ledger)

    elided: dict[str, Any] = {}
    _admit_extras(payload, answer.model_extra, ledger=ledger, elided=elided)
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
        sep_len = len(_ELLIPSIS_LINE_SEP)
        if len(footer) + sep_len + 1 <= allowance:
            return f"{lines[0][: allowance - len(footer) - sep_len]}{_ELLIPSIS_LINE_SEP}{footer}"
        if len(footer) <= allowance:
            return footer
        return f"{footer[: allowance - 1]}{_ELLIPSIS}" if allowance > 1 else _ELLIPSIS
    return f"{lines[0][: allowance - 1]}{_ELLIPSIS}" if allowance > 1 else _ELLIPSIS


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


def _append_bounded_errors(payload: dict[str, Any], bounded: list[ResultError], ledger: _ByteLedger) -> None:
    """Serialize *bounded* errors into ``payload['errors']`` within *ledger*'s remaining byte budget."""
    excess: dict[Severity, ExcessTierCount] = {
        Severity.error: ExcessTierCount(),
        Severity.warning: ExcessTierCount(),
        Severity.info: ExcessTierCount(),
    }
    overflowed = False
    for err in bounded:
        if overflowed:
            _record_excess_error(excess, err)
            continue
        raw = _error_to_dict(err)
        sep = 1 if payload["errors"] else 0
        cost = _compact_bytes(raw) + sep
        limit = ledger.available - _EXCESS_RESERVE
        if cost <= limit:
            payload["errors"].append(raw)
            ledger.available -= cost
            continue
        # Strip oversized data while preserving vfs.rollup if present.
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
                ledger.available -= cost
                continue
        # Clip oversized message with ellipsis.
        clipped = _clip_error_dict(raw, limit - sep)
        if clipped is not None:
            cost = _compact_bytes(clipped) + sep
            payload["errors"].append(clipped)
            ledger.available -= cost
            continue
        # Fold this and all remaining entries into per-severity excess summaries.
        overflowed = True
        _record_excess_error(excess, err)

    if overflowed:
        for sev in (Severity.error, Severity.warning, Severity.info):
            totals = excess[sev]
            if totals.errors:
                summary = _error_to_dict(excess_error_summary(sev, totals.errors, totals.groups))
                cost = _compact_bytes(summary) + (1 if payload["errors"] else 0)
                if ledger.admit(cost):
                    payload["errors"].append(summary)


def _record_excess_error(excess: Mapping[Severity, ExcessTierCount], err: ResultError) -> None:
    tier = severity_tier(err.severity)
    weight, groups = _error_counts(err)
    excess[tier].errors += weight
    excess[tier].groups += groups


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
    best: dict[str, Any] = {**raw, key: _ELLIPSIS}
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = {**raw, key: value[:mid] + _ELLIPSIS}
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
    skeleton = {**raw, "message": _ELLIPSIS}
    if _compact_bytes(skeleton) + _MIN_CLIPPED_ERROR_MARGIN > max_bytes:
        return None
    return _clip_string_field(raw, "message", max_bytes)


def _admit_extras(
    payload: dict[str, Any],
    extras: Mapping[str, Any] | None,
    *,
    ledger: _ByteLedger,
    elided: dict[str, Any],
) -> None:
    if not extras:
        return
    for key in sorted(extras):
        sanitized = _sanitize_bytes(extras[key], include_bytes=False)
        if key == "vfs.blocks":
            sanitized = _strip_raw_media_blocks(sanitized)
        clean = _json_safe(sanitized)
        if ledger.admit(_kv_cost(key, clean)):
            payload[key] = clean
        else:
            elided["extras"] = elided.get("extras", 0) + 1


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
    sep_len = len(_SECTION_SEP)
    raw_facts = render_errors(bounded)
    facts = _clip_errors_text(raw_facts, max(1, room - marker_len - sep_len)) if raw_facts else ""
    tail = f"{_SECTION_SEP}{facts}" if facts else ""
    text_allowance = max(0, room - marker_len - sep_len - len(tail))
    stream_ledger = _ByteLedger(byte_limit)

    def accept_line(block: Block) -> bool:
        return stream_ledger.admit(_compact_bytes(block.text) - _JSON_QUOTES_LEN)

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


def _truncated_warning(detail: str | None, *, elided: dict[str, Any] | None = None) -> ResultError:
    data = {_ELIDED: elided} if elided is not None else None
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data=data)


def _append_elided_warning(payload: dict[str, Any], elided: dict[str, Any], *, detail: str | None) -> None:
    if not elided:
        return
    payload["errors"].append(_model_to_dict(_truncated_warning(detail, elided=elided)))


def _warning_reserve(worst_elided: dict[str, Any], hint: str | None) -> int:
    return 1 + _compact_bytes(_model_to_dict(_truncated_warning(hint, elided=worst_elided)))


def _kv_cost(key: str, value: Any) -> int:
    return _JSON_KV_OVERHEAD + _compact_bytes(key) + _compact_bytes(value)


def _widest_version_keys(answer: Versions) -> dict[str, str]:
    """A ``next_versions`` mapping no smaller than any a cut of *answer* carries: each file of its rows, widest key."""
    own = (format_version_key(row.version, row.vid) for row in answer.rows if row.version is not None and row.vid)
    widest = max([*answer.next_versions.values(), *own], key=_compact_bytes, default="")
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
    if str(row.path) == "/" or is_trash_path(row.path):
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
    meta: dict[str, Any] = {_META_PATH: str(row.path)}
    if "version" in row.populated and row.version is not None:
        meta[_META_VERSION] = row.version
    if kept_pos is not None:
        meta[_META_ROW] = kept_pos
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
