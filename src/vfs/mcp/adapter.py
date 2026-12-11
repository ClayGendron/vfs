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

:func:`from_call_tool_result` is the inverse: it reads an MCP ``tools/call``
reply (either a ``CallToolResult`` or raw JSON mapping) back into a typed
:class:`~vfs.results.Outcome` under the same :class:`WireBudgets`, never
mutating its input, opening storage, or fetching URIs. Native VFS replies
reconstruct their answer class (with ``_meta`` media reattachment and bounded
legacy embedded bytes); foreign MCP replies project into ``Rows[EntryRow]``
at ``at/<i>`` (or ``Run(exit_code=1, success=True)`` on ``isError=True``),
recording links, structured payloads, and unknown blocks under ``vfs.blocks``
and stopping at ``budgets.payload_bytes`` with ``vfs.elided``.
"""

from __future__ import annotations

import base64
import json
import math
import re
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

from vfs.mcp.strict_base64 import decode_strict_base64, encoded_length, strict_raw_length
from vfs.models import Change, EntryRow, Node, Row
from vfs.ops import LISTING_OPS
from vfs.paths import Path, is_trash_path
from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results import ANSWERS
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

STRUCTURED_REVISIONS: Final = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})
"""The protocol revisions whose reply carries a structured answer."""

TEXT_ONLY_REVISIONS: Final = frozenset({"2024-11-05", "2025-03-26"})
"""The protocol revisions whose reply carries text alone. Revisions are a set, never compared as dates."""

KNOWN_REVISIONS: Final[frozenset[str]] = STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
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


# ---------------------------------------------------------------------------
# Public wire projection and inverse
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


def from_call_tool_result(
    result: mcp_types.CallToolResult | Mapping[str, Any],
    *,
    at: Path | str,
    budgets: WireBudgets = DEFAULT_BUDGETS,
    answer: type[Outcome] | None = None,
) -> Outcome:
    """Read an MCP ``tools/call`` reply back into a typed :class:`~vfs.results.Outcome`.

    Accepts either a decoded ``mcp_types.CallToolResult`` or a raw JSON mapping
    (preserving unknown future content block types under ``vfs.blocks``). Never
    mutates *result* or any nested container, opens no storage, and fetches no
    URI.

    Native VFS replies (carrying ``ops`` and ``errors`` beside a boolean
    ``success`` or a VFS data key in ``structuredContent``) reconstruct the
    exact :class:`~vfs.results.Outcome` subclass, reconcile ``isError``
    fail-closed, bound legacy embedded ``row["data"]`` before decoding, and
    reattach ``ImageContent``/``AudioContent`` bytes strictly by ``_meta``
    (tracking original wire row positions across quarantines). Foreign MCP
    replies become indexed ``Rows[EntryRow]`` under *at* (``at/0``, ``at/1``,
    …) on ``isError=False``, or ``Run(exit_code=1, stderr=...)`` with zero
    minted fatal error kinds on ``isError=True``.
    """
    if not isinstance(result, (mcp_types.CallToolResult, Mapping)):
        msg = f"result must be a CallToolResult or Mapping, not {type(result).__name__}"
        raise TypeError(msg)
    if not isinstance(at, str):
        msg = f"at must be a Path or str, not {type(at).__name__}"
        raise TypeError(msg)
    base = Path(at)
    if not isinstance(budgets, WireBudgets):
        msg = f"budgets must be a WireBudgets, not {type(budgets).__name__}"
        raise TypeError(msg)
    if answer is not None and not (isinstance(answer, type) and issubclass(answer, Outcome)):
        msg = f"answer must be an Outcome subclass or None, not {answer!r}"
        raise TypeError(msg)

    unpacked = _unpack_wire_reply(result)
    if _is_native_payload(unpacked.structured):
        assert isinstance(unpacked.structured, Mapping)
        return _from_native_reply(
            unpacked.structured,
            unpacked.blocks,
            is_error=unpacked.is_error,
            budgets=budgets,
            answer=answer,
            envelope_warnings=unpacked.warnings,
        )
    return _from_foreign_reply(
        unpacked.structured,
        unpacked.blocks,
        base=base,
        is_error=unpacked.is_error,
        budgets=budgets,
        envelope_warnings=unpacked.warnings,
    )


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

_VFS_DATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "rows",
        "next_versions",
        "nodes",
        "edges",
        "grants",
        "members",
        "relabel",
        "rendering",
        "embedding",
        "stdout",
        "stderr",
        "exit_code",
        "statuses",
        "fuel_used",
        "observations",
    }
)

_LONE_SURROGATE_RE: Final[re.Pattern[str]] = re.compile("[\ud800-\udfff]")
# A raw reply nested deeper is cut there: the answer's own serializer fails a little past 250 levels.
_MAX_REPLY_DEPTH: Final[int] = 200
_CUT_TOO_DEEP: Final[str] = "[nested too deep]"

_R = TypeVar("_R", bound=Row)
_E = TypeVar("_E", bound=EntryRow)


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


class _UnpackedReply(NamedTuple):
    """Normalized top-level fields of an inbound ``CallToolResult`` or raw JSON mapping."""

    is_error: bool
    structured: Any
    blocks: list[Any]
    warnings: list[ResultError]


class _DecodedMedia(NamedTuple):
    """Outcome of decoding one inbound media/blob payload under first-fit media budgets."""

    data: bytes | None
    warning: ResultError | None
    exceeded_budget: bool


class _LegacyAttachResult(NamedTuple):
    """Media budget usage and mutation flag after attaching stripped legacy ``row["data"]`` fields."""

    media_count: int
    media_raw_bytes: int
    changed: bool


class _ParsedMediaMeta(NamedTuple):
    """Validated ``_meta`` fields extracted from an inbound native ``ImageContent`` or ``AudioContent`` block."""

    b64_data: str
    base_mime: str
    path: Path
    version: int | None
    wire_row: int | None


class _ForeignBlockOutcome(NamedTuple):
    """Result of decoding one foreign MCP content block into an optional row, extras, or warnings."""

    row: EntryRow | None = None
    link_entry: Any = None
    raw_entry: Any = None
    warning: ResultError | None = None
    quarantine_warning: ResultError | None = None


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


def _carries_structure(revision: str) -> bool:
    """Whether a reply on *revision* carries a structured answer; an unplaced revision raises ``ValueError``."""
    if revision in STRUCTURED_REVISIONS:
        return True
    if revision in TEXT_ONLY_REVISIONS:
        return False
    msg = f"unknown MCP protocol revision {revision!r}: the adapter places only {sorted(KNOWN_REVISIONS)}"
    raise ValueError(msg)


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


# ---------------------------------------------------------------------------
# Inverse decoding: shared wire, base64, and media-budget helpers
# ---------------------------------------------------------------------------


def _unpack_wire_reply(result: mcp_types.CallToolResult | Mapping[str, Any]) -> _UnpackedReply:
    warnings: list[ResultError] = []
    if isinstance(result, mcp_types.CallToolResult):
        is_error = bool(result.is_error)
        structured: Any = result.structured_content
        raw_content: Any = result.content
    else:
        result, replaced, cut = _scrubbed_reply(result)
        if replaced or cut:
            detail = f"{replaced} lone surrogates replaced with U+FFFD, {cut} values nested too deep cut"
            warnings.append(classified(ErrorKind.internal, detail=detail, severity=Severity.warning))
        raw_is_error = result.get("isError", False)
        if raw_is_error is None:
            is_error = False
        elif isinstance(raw_is_error, bool):
            is_error = raw_is_error
        else:
            is_error = True
            warnings.append(
                classified(
                    ErrorKind.internal,
                    detail="non-boolean isError field treated as error",
                    severity=Severity.warning,
                )
            )
        structured = result.get("structuredContent")
        raw_content = result.get("content", [])

    if raw_content is None:
        blocks: list[Any] = []
    elif isinstance(raw_content, list):
        blocks = list(raw_content)
    else:
        blocks = []
        warnings.append(
            classified(
                ErrorKind.internal,
                detail="non-list content field ignored",
                severity=Severity.warning,
            )
        )
    return _UnpackedReply(is_error, structured, blocks, warnings)


def _scrubbed_reply(reply: Mapping[str, Any]) -> tuple[Mapping[str, Any], int, int]:
    """Copy a raw JSON *reply* so that nothing in it can raise when it is read or projected onward.

    Each lone surrogate in a string or key becomes U+FFFD, and each container deeper than
    ``_MAX_REPLY_DEPTH`` becomes a placeholder string. The walk keeps its own stack, so a deep reply
    cannot exhaust Python's. Returns the copy and the counts of surrogates replaced and values cut.
    """
    replaced = cut = 0
    root: dict[str, Any] = {}
    stack: list[tuple[Any, dict[Any, Any] | list[Any], Any, int]] = [(reply, root, "reply", 0)]
    while stack:
        value, parent, key, depth = stack.pop()
        if isinstance(value, str):
            parent[key], count = _LONE_SURROGATE_RE.subn("\ufffd", value)
            replaced += count
        elif isinstance(value, (Mapping, list)) and depth > _MAX_REPLY_DEPTH:
            cut += 1
            parent[key] = _CUT_TOO_DEEP
        elif isinstance(value, Mapping):
            copied: dict[Any, Any] = {}
            parent[key] = copied
            for raw_name, item in value.items():
                name, count = (
                    _LONE_SURROGATE_RE.subn("\ufffd", raw_name) if isinstance(raw_name, str) else (raw_name, 0)
                )
                replaced += count
                copied[name] = None
                stack.append((item, copied, name, depth + 1))
        elif isinstance(value, list):
            items: list[Any] = [None] * len(value)
            parent[key] = items
            stack.extend((item, items, index, depth + 1) for index, item in enumerate(value))
        else:
            parent[key] = value
    return root["reply"], replaced, cut


def _is_native_payload(structured: Any) -> bool:
    if not isinstance(structured, Mapping):
        return False
    if "ops" not in structured or "errors" not in structured:
        return False
    return isinstance(structured.get("success"), bool) or bool(_VFS_DATA_KEYS & structured.keys())


def _select_native_class(structured: Mapping[str, Any], answer: type[Outcome] | None) -> type[Outcome]:
    if answer is not None:
        return answer
    raw_ops = structured.get("ops")
    if isinstance(raw_ops, (list, tuple)) and raw_ops and all(isinstance(o, str) and o in ANSWERS for o in raw_ops):
        classes = {ANSWERS[o] for o in raw_ops}
        if len(classes) == 1:
            return next(iter(classes))
    if "observations" in structured:
        return Outcome
    if {"stdout", "stderr", "exit_code", "statuses", "fuel_used"} & structured.keys():
        return Run
    if "nodes" in structured or "edges" in structured:
        return Graph
    if {"grants", "members", "relabel"} & structured.keys():
        return Grants
    if "rendering" in structured or "embedding" in structured:
        return Maintenance
    if "legs" in structured or "lexical_stats" in structured:
        return Ranking
    if "next_versions" in structured:
        return Versions
    if "rows" in structured:
        return Rows[EntryRow]
    return Outcome


def _base_mime(mime: str) -> str:
    return mime.split(";", 1)[0].strip().lower()


def _sanitize_inline(text: str) -> str:
    collapsed = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("|", "?")
    return "".join(ch if ch.isprintable() else "?" for ch in collapsed)


def _decode_budgeted_media(
    b64_data: str,
    *,
    b_idx: int,
    budgets: WireBudgets,
    media_count: int,
    media_raw_bytes: int,
) -> _DecodedMedia:
    """Decode one inline media or blob payload under first-fit media budgets, shared by native and foreign replies."""
    if not budgets.media_enabled or media_count >= budgets.media_blocks:
        return _DecodedMedia(None, _truncated_warning(f"block {b_idx}: media block budget exceeded"), True)
    remaining = min(budgets.media_block_bytes, budgets.media_bytes - media_raw_bytes)
    decoded = decode_strict_base64(b64_data, max_raw_bytes=remaining)
    if decoded.data is None:
        assert decoded.error is not None
        if decoded.exceeded_budget:
            return _DecodedMedia(None, _truncated_warning(f"block {b_idx}: {decoded.error}"), True)
        return _DecodedMedia(None, _block_warning(b_idx, decoded.error), False)
    return _DecodedMedia(decoded.data, None, False)


def _normalize_block(block: Any) -> dict[str, Any] | None:
    if isinstance(block, Mapping):
        return dict(block)
    if isinstance(
        block,
        (
            mcp_types.TextContent,
            mcp_types.ImageContent,
            mcp_types.AudioContent,
            mcp_types.ResourceLink,
            mcp_types.EmbeddedResource,
        ),
    ):
        return block.model_dump(by_alias=True, mode="json", exclude_none=True)
    return None


def _block_warning(block_idx: int, reason: str) -> ResultError:
    return classified(
        ErrorKind.internal,
        detail=f"block {block_idx}: {reason}",
        severity=Severity.warning,
        data={"vfs.quarantine": {"block": block_idx, "reason": reason}},
    )


def _text_entry_row(path: Path, content: str, *, mime_type: str | None = "text/plain") -> EntryRow:
    kwargs: dict[str, Any] = {
        "path": path,
        "kind": "file",
        "content": content,
        "source": "text",
        "size_bytes": len(content.encode("utf-8")),
    }
    if mime_type is not None:
        kwargs["mime_type"] = mime_type
    return EntryRow(**kwargs)


def _format_resource_link(block: Mapping[str, Any]) -> str:
    uri = _sanitize_inline(str(block["uri"]))
    parts = [f"link {uri}"]
    mime = block.get("mimeType")
    if isinstance(mime, str) and mime.strip():
        parts.append(_sanitize_inline(mime.strip()))
    size = block.get("size")
    if type(size) is int and size >= 0:
        parts.append(f"{size}B")
    name = _sanitize_inline(str(block.get("name", ""))).strip()
    head = " ".join(parts)
    return f"[{head} -- {name}]" if name else f"[{head}]"


# ---------------------------------------------------------------------------
# Inverse decoding: native VFS replies
# ---------------------------------------------------------------------------


def _strip_legacy_data(
    raw_items: Any,
    *,
    falsy_empty: bool = False,
) -> tuple[list[Any], dict[int, str | bytes | bytearray | memoryview]]:
    """Strip embedded legacy ``data`` fields before Pydantic validation without decoding them."""
    if raw_items is None or (falsy_empty and not raw_items):
        return [], {}
    items = list(raw_items) if isinstance(raw_items, (list, tuple)) else [raw_items]
    sanitized: list[Any] = []
    stripped: dict[int, str | bytes | bytearray | memoryview] = {}
    for idx, item in enumerate(items):
        if not isinstance(item, Mapping):
            sanitized.append(item)
            continue
        raw_val = item.get("data")
        if not isinstance(raw_val, (str, bytes, bytearray, memoryview)):
            sanitized.append(item)
            continue
        row_copy = dict(item)
        row_copy.pop("data")
        if isinstance(row_copy.get("populated"), (list, tuple)):
            row_copy["populated"] = [f for f in row_copy["populated"] if f != "data"]
        stripped[idx] = raw_val
        sanitized.append(row_copy)
    return sanitized, stripped


def _attach_legacy_data(
    surviving: list[_E],
    wire_to_surviving: Mapping[int, int],
    stripped: Mapping[int, str | bytes | bytearray | memoryview],
    *,
    label: str,
    budgets: WireBudgets,
    warnings: list[ResultError],
) -> _LegacyAttachResult:
    """Decode and attach stripped legacy ``data`` only for surviving items under ``budgets``."""
    media_count = 0
    media_raw_bytes = 0
    changed = False
    for w_idx, raw_val in stripped.items():
        s_idx = wire_to_surviving.get(w_idx)
        if s_idx is None:
            continue
        if not budgets.media_enabled or media_count >= budgets.media_blocks:
            warnings.append(_truncated_warning(f"{label} {w_idx}: embedded bytes exceed media budget"))
            continue
        rem = min(budgets.media_block_bytes, budgets.media_bytes - media_raw_bytes)
        if isinstance(raw_val, str):
            decoded = decode_strict_base64(
                raw_val, alphabet="standard_or_urlsafe", max_raw_bytes=rem, subject="row data"
            )
            if decoded.data is None:
                warnings.append(
                    classified(
                        ErrorKind.truncated if decoded.exceeded_budget else ErrorKind.internal,
                        detail=f"{label} {w_idx}: {decoded.error}",
                        severity=Severity.warning,
                    )
                )
                continue
            raw_bytes = decoded.data
        else:
            raw_len = raw_val.nbytes if isinstance(raw_val, memoryview) else len(raw_val)
            if raw_len > rem:
                warnings.append(_truncated_warning(f"{label} {w_idx}: embedded bytes exceed media budget"))
                continue
            raw_bytes = raw_val if isinstance(raw_val, bytes) else bytes(raw_val)
        item = surviving[s_idx]
        surviving[s_idx] = item.model_copy(update={"data": raw_bytes, "populated": item.populated | {"data"}})
        media_count += 1
        media_raw_bytes += len(raw_bytes)
        changed = True
    return _LegacyAttachResult(media_count, media_raw_bytes, changed)


def _parse_media_meta(blk: Mapping[str, Any], btype: str, b_idx: int) -> _ParsedMediaMeta | ResultError:
    b64_data = blk.get("data")
    mime = blk.get("mimeType")
    meta = blk.get("_meta")
    if not isinstance(b64_data, str) or not isinstance(mime, str) or not mime.strip():
        return _block_warning(b_idx, "media block missing string data or mimeType")
    block_base_mime = _base_mime(mime)
    if (btype == "image" and not block_base_mime.startswith("image/")) or (
        btype == "audio" and not block_base_mime.startswith("audio/")
    ):
        return _block_warning(b_idx, f"mimeType {mime!r} incompatible with {btype} block")
    if not isinstance(meta, Mapping) or not isinstance(meta.get(_META_PATH), str):
        return _block_warning(b_idx, f"missing {_META_PATH!r} in _meta")
    try:
        target_path = Path(meta[_META_PATH])
    except ValueError as exc:
        return _block_warning(b_idx, f"invalid {_META_PATH!r}: {exc}")

    target_version: int | None = None
    if _META_VERSION in meta and meta[_META_VERSION] is not None:
        raw_ver = meta[_META_VERSION]
        if type(raw_ver) is not int:
            return _block_warning(b_idx, f"non-integer {_META_VERSION!r}")
        target_version = raw_ver

    target_wire_row: int | None = None
    if _META_ROW in meta and meta[_META_ROW] is not None:
        raw_row = meta[_META_ROW]
        if type(raw_row) is not int or raw_row < 0:
            return _block_warning(b_idx, f"invalid {_META_ROW!r}")
        target_wire_row = raw_row

    return _ParsedMediaMeta(b64_data, block_base_mime, target_path, target_version, target_wire_row)


def _resolve_native_media_target(
    surviving_rows: Sequence[EntryRow],
    wire_to_surviving: Mapping[int, int],
    by_path: dict[str, list[int]] | None,
    *,
    b_idx: int,
    parsed: _ParsedMediaMeta,
) -> tuple[int | ResultError, dict[str, list[int]] | None]:
    if parsed.wire_row is not None:
        s_idx = wire_to_surviving.get(parsed.wire_row)
        if s_idx is None:
            return _block_warning(b_idx, f"row index {parsed.wire_row} missing or quarantined"), by_path
        cand = surviving_rows[s_idx]
        if cand.path != parsed.path:
            return _block_warning(b_idx, "path in _meta disagrees with row"), by_path
        if parsed.version is not None and ("version" not in cand.populated or cand.version != parsed.version):
            return _block_warning(b_idx, "version in _meta disagrees with row"), by_path
        return s_idx, by_path

    if by_path is None:
        by_path = {}
        for idx, row in enumerate(surviving_rows):
            by_path.setdefault(str(row.path), []).append(idx)
    candidates = by_path.get(str(parsed.path), ())
    matches = [
        idx
        for idx in candidates
        if parsed.version is None
        or ("version" in surviving_rows[idx].populated and surviving_rows[idx].version == parsed.version)
    ]
    if not matches:
        return _block_warning(b_idx, "unmatched media attachment"), by_path
    if len(matches) > 1:
        return _block_warning(b_idx, f"ambiguous media attachment ({len(matches)} rows match)"), by_path
    return matches[0], by_path


def _verify_existing_row_media(row_data: bytes, b64_data: str, b_idx: int) -> ResultError | None:
    """Confirm an inline media block matches already-populated legacy bytes on the target row."""
    if len(b64_data) != encoded_length(len(row_data)):
        return _block_warning(b_idx, "media block disagrees with populated row data")
    parsed_len = strict_raw_length(b64_data)
    if parsed_len is None:
        return _block_warning(b_idx, "invalid standard base64 encoding")
    if parsed_len[0] != len(row_data):
        return _block_warning(b_idx, "media block disagrees with populated row data")
    decoded = decode_strict_base64(b64_data, max_raw_bytes=len(row_data))
    if decoded.data is None:
        assert decoded.error is not None
        return _block_warning(b_idx, decoded.error)
    if decoded.data != row_data:
        return _block_warning(b_idx, "media block bytes disagree with populated row data")
    return None


def _from_native_reply(
    structured: Mapping[str, Any],
    blocks: Sequence[Any],
    *,
    is_error: bool,
    budgets: WireBudgets,
    answer: type[Outcome] | None,
    envelope_warnings: Sequence[ResultError],
) -> Outcome:
    """Reconstruct a native VFS ``Outcome`` subclass from its ``structuredContent`` and ``_meta`` media blocks.

    A native reply carries VFS envelope fields (``ops`` and ``errors`` beside a
    boolean ``success`` or a VFS data key). This decoder reconciles ``isError``
    fail-closed, bounds legacy embedded row bytes before decoding, reattaches
    inline media strictly by ``_meta``, and records unknown block types under
    ``vfs.blocks`` within ``budgets.payload_bytes``.
    """
    cls = _select_native_class(structured, answer)
    payload = dict(structured)
    if is_error or payload.get("success") is False:
        payload["success"] = False
    accepts_entry_rows = issubclass(cls, Rows) and issubclass(cls._row_type(), EntryRow)
    stripped_legacy = _strip_native_legacy(cls, payload, accepts_entry_rows=accepts_entry_rows)
    built, wire_to_surviving = cls._from_payload_indexed(payload)
    attacher = _NativeAttacher(
        built,
        wire_to_surviving,
        budgets=budgets,
        has_entry_rows=isinstance(built, Rows) and accepts_entry_rows,
        warnings=list(envelope_warnings),
    )
    attacher.attach_legacy(stripped_legacy)
    for b_idx, raw_block in enumerate(blocks):
        attacher.accept(b_idx, raw_block)
    return attacher.answer()


def _strip_native_legacy(
    cls: type[Outcome], payload: dict[str, Any], *, accepts_entry_rows: bool
) -> dict[int, str | bytes | bytearray | memoryview]:
    """Take legacy embedded ``data`` out of *payload*'s rows or nodes before validation, and return it by wire index."""
    if accepts_entry_rows and "rows" in payload:
        payload["rows"], stripped = _strip_legacy_data(payload["rows"])
        return stripped
    if issubclass(cls, Graph) and "nodes" in payload:
        payload["nodes"], stripped = _strip_legacy_data(payload["nodes"], falsy_empty=True)
        return stripped
    return {}


class _NativeAttacher:
    """Reattaches a built native answer's legacy bytes and media blocks, and keeps what it changed and warned."""

    __slots__ = (
        "_attached",
        "_budgets",
        "_built",
        "_by_path",
        "_has_entry_rows",
        "_media_count",
        "_media_raw_bytes",
        "_nodes",
        "_nodes_changed",
        "_rows",
        "_rows_changed",
        "_unknown",
        "_unknown_bytes",
        "_warnings",
        "_wire_to_surviving",
    )

    def __init__(
        self,
        built: Outcome,
        wire_to_surviving: Mapping[int, int],
        *,
        budgets: WireBudgets,
        has_entry_rows: bool,
        warnings: list[ResultError],
    ) -> None:
        self._built = built
        self._wire_to_surviving = wire_to_surviving
        self._budgets = budgets
        self._has_entry_rows = has_entry_rows
        self._warnings = warnings
        rows = built.rows if has_entry_rows and isinstance(built, Rows) else ()
        self._rows: list[EntryRow] = [row for row in rows if isinstance(row, EntryRow)]
        self._rows_changed = False
        self._nodes: list[Node] = []
        self._nodes_changed = False
        self._media_count = 0
        self._media_raw_bytes = 0
        self._attached: set[int] = set()
        self._by_path: dict[str, list[int]] | None = None
        self._unknown: dict[str, Any] = {}
        self._unknown_bytes = 0

    def attach_legacy(self, stripped: Mapping[int, str | bytes | bytearray | memoryview]) -> None:
        """Decode the stripped legacy bytes onto the rows, or the graph's nodes, that survived validation."""
        if not stripped:
            return
        if self._has_entry_rows:
            legacy = _attach_legacy_data(
                self._rows,
                self._wire_to_surviving,
                stripped,
                label="row",
                budgets=self._budgets,
                warnings=self._warnings,
            )
            self._media_count, self._media_raw_bytes, self._rows_changed = legacy
        elif isinstance(self._built, Graph):
            self._nodes = list(self._built.nodes)
            legacy = _attach_legacy_data(
                self._nodes,
                self._wire_to_surviving,
                stripped,
                label="node",
                budgets=self._budgets,
                warnings=self._warnings,
            )
            self._media_count, self._media_raw_bytes, self._nodes_changed = legacy

    def accept(self, b_idx: int, raw_block: Any) -> None:
        """Take one content block: skip text and links, warn on what is malformed, keep unknown types, attach media."""
        blk = _normalize_block(raw_block)
        if blk is None:
            self._warnings.append(_block_warning(b_idx, "content block is not a mapping"))
            return
        btype = blk.get("type")
        if not isinstance(btype, str) or not btype.strip():
            self._warnings.append(_block_warning(b_idx, "content block missing string type"))
            return
        if btype in {"text", "resource_link"}:
            return
        if btype == "resource":
            self._warnings.append(_block_warning(b_idx, "unexpected embedded resource on native VFS reply"))
            return
        if btype not in {"image", "audio"}:
            self._keep_unknown(b_idx, blk)
            return
        self._attach_media(b_idx, blk, btype)

    def answer(self) -> Outcome:
        """The built answer with the changed rows or nodes, the warnings and the kept unknown blocks folded in."""
        built = self._built
        updates: dict[str, Any] = {}
        if self._rows_changed:
            updates["rows"] = tuple(self._rows)
        if self._nodes_changed:
            updates["nodes"] = tuple(self._nodes)
        if self._warnings:
            updates["errors"] = list(built.errors) + self._warnings
        if self._unknown:
            existing_raw = (built.model_extra or {}).get("vfs.blocks")
            merged_blocks = dict(existing_raw) if isinstance(existing_raw, Mapping) else {}
            merged_blocks.update(self._unknown)
            updates["vfs.blocks"] = merged_blocks
        return built.model_copy(update=updates) if updates else built

    def _keep_unknown(self, b_idx: int, blk: Mapping[str, Any]) -> None:
        """Keep a block of a type no decoder knows under ``vfs.blocks`` while the payload budget lasts."""
        entry_cost = _compact_bytes({str(b_idx): _json_safe(blk)})
        if self._unknown_bytes + entry_cost <= self._budgets.payload_bytes:
            self._unknown[str(b_idx)] = blk
            self._unknown_bytes += entry_cost
        else:
            self._warnings.append(_truncated_warning(f"block {b_idx}: unknown block exceeds payload budget"))

    def _attach_media(self, b_idx: int, blk: Mapping[str, Any], btype: str) -> None:
        """Attach one image or audio block to the row its ``_meta`` names, under the media budget, or warn why not."""
        parsed = _parse_media_meta(blk, btype, b_idx)
        if isinstance(parsed, ResultError):
            self._warnings.append(parsed)
            return
        if not self._has_entry_rows:
            holder = type(self._built).__name__
            self._warnings.append(_block_warning(b_idx, f"unmatched attachment: {holder} holds no entry rows"))
            return
        resolved, self._by_path = _resolve_native_media_target(
            self._rows, self._wire_to_surviving, self._by_path, b_idx=b_idx, parsed=parsed
        )
        if isinstance(resolved, ResultError):
            self._warnings.append(resolved)
            return
        if resolved in self._attached:
            self._warnings.append(_block_warning(b_idx, "duplicate media attachment for row"))
            return
        row = self._rows[resolved]
        if "mime_type" in row.populated and row.mime_type is not None and _base_mime(row.mime_type) != parsed.base_mime:
            self._warnings.append(_block_warning(b_idx, "block mimeType disagrees with row mime_type"))
            return
        if row.data is not None:
            mismatch = _verify_existing_row_media(row.data, parsed.b64_data, b_idx)
            if mismatch is not None:
                self._warnings.append(mismatch)
            else:
                self._attached.add(resolved)
            return
        decoded = _decode_budgeted_media(
            parsed.b64_data,
            b_idx=b_idx,
            budgets=self._budgets,
            media_count=self._media_count,
            media_raw_bytes=self._media_raw_bytes,
        )
        if decoded.data is None:
            assert decoded.warning is not None
            self._warnings.append(decoded.warning)
            return
        self._rows[resolved] = row.model_copy(update={"data": decoded.data, "populated": row.populated | {"data"}})
        self._attached.add(resolved)
        self._media_count += 1
        self._media_raw_bytes += len(decoded.data)
        self._rows_changed = True


# ---------------------------------------------------------------------------
# Inverse decoding: foreign MCP replies
# ---------------------------------------------------------------------------


def _foreign_error_run(
    blocks: Sequence[Any],
    *,
    warnings: list[ResultError],
    extras: Mapping[str, Any],
) -> Run:
    """Project a foreign MCP reply carrying ``isError=True`` into ``Run(exit_code=1)`` without fatal error kinds."""
    stderr_parts: list[str] = []
    for b_idx, raw_block in enumerate(blocks):
        blk = _normalize_block(raw_block)
        if blk is None:
            warnings.append(_block_warning(b_idx, "content block is not a mapping"))
            continue
        if blk.get("type") == "text":
            txt = blk.get("text")
            if isinstance(txt, str):
                stderr_parts.append(txt)
            else:
                warnings.append(_block_warning(b_idx, "text block missing string text"))
    return Run(ops=(), stdout="", stderr="\n".join(stderr_parts), exit_code=1, errors=warnings, **extras)


def _foreign_structured_only_rows(
    structured: Any,
    *,
    base: Path,
    budgets: WireBudgets,
    struct_bytes_used: int,
    warnings: list[ResultError],
    extras: Mapping[str, Any],
) -> Rows[EntryRow]:
    """Project a foreign reply carrying ``structuredContent`` with zero content blocks into a JSON row at ``base/0``."""
    foreign_rows: list[EntryRow] = []
    try:
        row_path = base.joinpath("0")
    except ValueError as exc:
        warnings.append(_block_warning(0, f"synthetic path overflow: {exc}"))
    else:
        body = json.dumps(_json_safe(structured), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        row = _text_entry_row(row_path, body, mime_type="application/json")
        cost = _compact_bytes(_model_to_dict(row.without_bytes()))
        if struct_bytes_used + cost <= budgets.payload_bytes:
            foreign_rows.append(row)
        else:
            warnings.append(
                _truncated_warning("structuredContent text row exceeds payload budget", elided={"blocks": 1})
            )
    return Rows[EntryRow](ops=(), rows=tuple(foreign_rows), errors=warnings, **extras)


def _foreign_media_row(
    b64_data: str,
    row_path: Path,
    mime: str | None,
    *,
    b_idx: int,
    budgets: WireBudgets,
    media_count: int,
    media_raw_bytes: int,
    link_entry: Any = None,
) -> _ForeignBlockOutcome:
    """Decode one foreign base64 media or resource-blob payload into a binary or metadata-only ``EntryRow``."""
    decoded = _decode_budgeted_media(
        b64_data,
        b_idx=b_idx,
        budgets=budgets,
        media_count=media_count,
        media_raw_bytes=media_raw_bytes,
    )
    if decoded.data is None:
        assert decoded.warning is not None
        if not decoded.exceeded_budget:
            return _ForeignBlockOutcome(quarantine_warning=decoded.warning)
        row = EntryRow(path=row_path, kind="file", source="bytes", mime_type=mime)
        return _ForeignBlockOutcome(row=row, link_entry=link_entry, warning=decoded.warning)
    row = EntryRow(
        path=row_path,
        kind="file",
        data=decoded.data,
        source="bytes",
        mime_type=mime,
        size_bytes=len(decoded.data),
    )
    return _ForeignBlockOutcome(row=row, link_entry=link_entry)


def _decode_foreign_text_block(blk: Mapping[str, Any], row_path: Path, b_idx: int) -> _ForeignBlockOutcome:
    """Decode a foreign ``text`` block into a text row, or quarantine it when ``text`` is not a string."""
    txt = blk.get("text")
    if not isinstance(txt, str):
        return _ForeignBlockOutcome(quarantine_warning=_block_warning(b_idx, "text block missing string text"))
    return _ForeignBlockOutcome(row=_text_entry_row(row_path, txt))


def _decode_foreign_media_block(
    blk: Mapping[str, Any],
    row_path: Path,
    b_idx: int,
    *,
    budgets: WireBudgets,
    media_count: int,
    media_raw_bytes: int,
) -> _ForeignBlockOutcome:
    """Decode a foreign ``image`` or ``audio`` block within the media budgets, or quarantine it when malformed."""
    b64_data = blk.get("data")
    mime = blk.get("mimeType")
    if not isinstance(b64_data, str) or not isinstance(mime, str) or not mime.strip():
        return _ForeignBlockOutcome(
            quarantine_warning=_block_warning(b_idx, "media block missing string data or mimeType")
        )
    return _foreign_media_row(
        b64_data,
        row_path,
        mime,
        b_idx=b_idx,
        budgets=budgets,
        media_count=media_count,
        media_raw_bytes=media_raw_bytes,
    )


def _decode_foreign_resource_block(
    blk: Mapping[str, Any],
    row_path: Path,
    b_idx: int,
    *,
    budgets: WireBudgets,
    media_count: int,
    media_raw_bytes: int,
) -> _ForeignBlockOutcome:
    """Decode a foreign embedded ``resource`` holding exactly one of ``text`` or ``blob``, keeping its uri as a link."""
    res = blk.get("resource")
    if not isinstance(res, Mapping) or not isinstance(res.get("uri"), str) or not res["uri"].strip():
        return _ForeignBlockOutcome(
            quarantine_warning=_block_warning(b_idx, "embedded resource missing valid resource.uri")
        )
    has_text = "text" in res and res["text"] is not None
    has_blob = "blob" in res and res["blob"] is not None
    if has_text == has_blob:
        return _ForeignBlockOutcome(
            quarantine_warning=_block_warning(b_idx, "embedded resource must carry exactly one of text or blob")
        )
    mime = res.get("mimeType")
    if mime is not None and (not isinstance(mime, str) or not mime.strip()):
        return _ForeignBlockOutcome(quarantine_warning=_block_warning(b_idx, "embedded resource has invalid mimeType"))
    link_entry: dict[str, Any] = {"uri": res["uri"]}
    if mime is not None:
        link_entry["mimeType"] = mime
    if has_text:
        if not isinstance(res["text"], str):
            return _ForeignBlockOutcome(
                quarantine_warning=_block_warning(b_idx, "embedded resource text is not a string")
            )
        return _ForeignBlockOutcome(row=_text_entry_row(row_path, res["text"], mime_type=mime), link_entry=link_entry)
    if not isinstance(res["blob"], str):
        return _ForeignBlockOutcome(quarantine_warning=_block_warning(b_idx, "embedded resource blob is not a string"))
    return _foreign_media_row(
        res["blob"],
        row_path,
        mime,
        b_idx=b_idx,
        budgets=budgets,
        media_count=media_count,
        media_raw_bytes=media_raw_bytes,
        link_entry=link_entry,
    )


def _decode_foreign_resource_link_block(blk: Mapping[str, Any], row_path: Path, b_idx: int) -> _ForeignBlockOutcome:
    """Render a foreign ``resource_link`` block as a text row, keeping the link; quarantine a bad uri, name or size."""
    if not isinstance(blk.get("uri"), str) or not blk["uri"].strip() or not isinstance(blk.get("name"), str):
        return _ForeignBlockOutcome(
            quarantine_warning=_block_warning(b_idx, "resource_link missing string uri or name")
        )
    size = blk.get("size")
    if size is not None and (type(size) is not int or size < 0):
        return _ForeignBlockOutcome(
            quarantine_warning=_block_warning(b_idx, "resource_link size must be a non-negative int")
        )
    return _ForeignBlockOutcome(row=_text_entry_row(row_path, _format_resource_link(blk)), link_entry=dict(blk))


def _decode_foreign_unknown_block(blk: Mapping[str, Any], btype: str, row_path: Path) -> _ForeignBlockOutcome:
    """Keep a block of an unknown type raw and show it as a one-line placeholder row."""
    display = f"[unknown block {_sanitize_inline(btype)}]"
    return _ForeignBlockOutcome(row=_text_entry_row(row_path, display), raw_entry=dict(blk))


def _decode_foreign_block(
    blk: Mapping[str, Any],
    btype: str,
    row_path: Path,
    b_idx: int,
    *,
    budgets: WireBudgets,
    media_count: int,
    media_raw_bytes: int,
) -> _ForeignBlockOutcome:
    """Dispatch one normalized foreign content block to the decoder for its ``type``."""
    if btype == "text":
        return _decode_foreign_text_block(blk, row_path, b_idx)
    if btype in {"image", "audio"}:
        return _decode_foreign_media_block(
            blk, row_path, b_idx, budgets=budgets, media_count=media_count, media_raw_bytes=media_raw_bytes
        )
    if btype == "resource":
        return _decode_foreign_resource_block(
            blk, row_path, b_idx, budgets=budgets, media_count=media_count, media_raw_bytes=media_raw_bytes
        )
    if btype == "resource_link":
        return _decode_foreign_resource_link_block(blk, row_path, b_idx)
    return _decode_foreign_unknown_block(blk, btype, row_path)


def _from_foreign_reply(
    structured: Any,
    blocks: Sequence[Any],
    *,
    base: Path,
    is_error: bool,
    budgets: WireBudgets,
    envelope_warnings: Sequence[ResultError],
) -> Outcome:
    """Project a non-VFS (foreign) MCP ``tools/call`` reply into ``Rows[EntryRow]`` or ``Run``.

    A foreign reply carries no VFS structured envelope. When ``isError`` is true,
    it becomes ``Run(exit_code=1, stderr=...)`` with zero minted fatal error
    kinds; otherwise each content block maps to a synthetic ``EntryRow`` under
    *base* (``base/0``, ``base/1``, ...), storing resource links and unknown
    blocks as open extras until ``budgets.payload_bytes`` is reached.
    """
    warnings = list(envelope_warnings)
    extras: dict[str, Any] = {}
    struct_bytes_used = 0
    if structured is not None:
        s_cost = _compact_bytes({"structured": _json_safe(structured)})
        if s_cost <= budgets.payload_bytes:
            extras["structured"] = structured
            struct_bytes_used += s_cost
        else:
            warnings.append(_truncated_warning("foreign structuredContent exceeds payload budget"))

    if is_error:
        return _foreign_error_run(blocks, warnings=warnings, extras=extras)
    if not blocks and structured is not None:
        return _foreign_structured_only_rows(
            structured,
            base=base,
            budgets=budgets,
            struct_bytes_used=struct_bytes_used,
            warnings=warnings,
            extras=extras,
        )

    foreign_rows: list[EntryRow] = []
    links_extra: dict[str, Any] = {}
    vfs_blocks_extra: dict[str, Any] = {}
    media_count = 0
    media_raw_bytes = 0

    for b_idx, raw_block in enumerate(blocks):
        blk = _normalize_block(raw_block)
        if blk is None:
            warnings.append(_block_warning(b_idx, "content block is not a mapping"))
            continue
        btype = blk.get("type")
        if not isinstance(btype, str) or not btype.strip():
            warnings.append(_block_warning(b_idx, "content block missing string type"))
            continue
        try:
            row_path = base.joinpath(str(b_idx))
        except ValueError as exc:
            warnings.append(_block_warning(b_idx, f"synthetic path overflow: {exc}"))
            continue

        decoded = _decode_foreign_block(
            blk,
            btype,
            row_path,
            b_idx,
            budgets=budgets,
            media_count=media_count,
            media_raw_bytes=media_raw_bytes,
        )
        if decoded.quarantine_warning is not None:
            warnings.append(decoded.quarantine_warning)
            continue
        assert decoded.row is not None

        row_cost = _compact_bytes(_model_to_dict(decoded.row.without_bytes()))
        extra_cost = 0
        if decoded.link_entry is not None:
            extra_cost += _compact_bytes({str(b_idx): _json_safe(decoded.link_entry)})
        if decoded.raw_entry is not None:
            extra_cost += _compact_bytes({str(b_idx): _json_safe(decoded.raw_entry)})
        if struct_bytes_used + row_cost + extra_cost > budgets.payload_bytes:
            omitted = len(blocks) - b_idx
            warnings.append(
                _truncated_warning(
                    f"omitted {omitted} foreign block(s) at payload byte budget",
                    elided={"blocks": omitted},
                )
            )
            break

        struct_bytes_used += row_cost + extra_cost
        foreign_rows.append(decoded.row)
        if decoded.warning is not None:
            warnings.append(decoded.warning)
        if decoded.row.data is not None:
            media_count += 1
            media_raw_bytes += len(decoded.row.data)
        if decoded.link_entry is not None:
            links_extra[str(b_idx)] = decoded.link_entry
        if decoded.raw_entry is not None:
            vfs_blocks_extra[str(b_idx)] = decoded.raw_entry

    if links_extra:
        extras["links"] = links_extra
    if vfs_blocks_extra:
        extras["vfs.blocks"] = vfs_blocks_extra
    return Rows[EntryRow](ops=(), rows=tuple(foreign_rows), errors=warnings, **extras)
