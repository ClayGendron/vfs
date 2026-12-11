"""The bounds one MCP reply is cut to, and the byte accounting that keeps a reply inside them.

:class:`WireBudgets` holds a host's bounds for one ``tools/call`` reply: the
characters of its text, the compact JSON bytes of its structured answer, the
error groups it carries, and the count and raw bytes of its inline media. A
host may only lower the declared ceilings. The rest of the module is the
fitting both halves of the wire adapter share: a :class:`ByteLedger` of the
bytes left, the reserves held back for what is appended last, error text and
error entries cut to what is left, and the one ``vfs.budget_exhausted.truncated``
warning that says what a reply left out::

    ledger = ByteLedger(
        DEFAULT_BUDGETS.payload_bytes - warning_reserve({"rows": 3}, None)
    )
    ledger.admit(compact_bytes({"path": "/a.txt"}))  # True: 17 bytes fit

It reads no MCP type, so the forward half, :mod:`vfs.mcp.reply`, and the
inverse, :mod:`vfs.mcp.testing`, count bytes the same way.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import pydantic_core

from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results.cut import RENDER_CHARACTER_BUDGET, Block
from vfs.results.envelope import (
    ExcessTierCount,
    _sanitize_bytes,
    _sanitize_error_bytes,
    excess_error_summary,
    severity_tier,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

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

EXCESS_RESERVE: Final[int] = 850
"""Bytes held back for up to three folded severity summaries (error, warning, info) and their commas.

Each summary is about 280 compact JSON bytes with its ``vfs.rollup`` data, so the summaries always fit.
"""

RUN_STREAM_JSON_RESERVE: Final[int] = 128
"""Bytes held beside a ``Run``'s compact stdout and stderr for the envelope's keys and separators.

It decides whether JSON-escaped control characters force the streams to be cut again.
"""

MIN_STREAM_JSON_BYTES: Final[int] = len('""') * 2
"""The floor of the combined compact JSON allowance of stdout and stderr: two empty quoted strings."""

EMBEDDING_FIELD_RESERVE: Final[int] = 16
"""Bytes held back for the ``,"embedding":`` wrapper when a long embedding model name is clipped."""

_ELIDED: Final[str] = "vfs.elided"
_ELLIPSIS: Final[str] = "…"
_ELLIPSIS_LINE_SEP: Final[str] = f"{_ELLIPSIS}\n"
_JSON_KV_OVERHEAD: Final[int] = len(",:")
# A clipped error message keeps at least this many bytes past its "…" skeleton, so it carries
# readable text instead of collapsing into a bare ellipsis before it folds into a summary.
_MIN_CLIPPED_ERROR_MARGIN: Final[int] = 16

# ---------------------------------------------------------------------------
# Wire budgets
# ---------------------------------------------------------------------------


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
# Byte accounting
# ---------------------------------------------------------------------------


def compact_bytes(obj: Any) -> int:
    """The UTF-8 length of *obj* as compact JSON, the measure every byte budget of a reply counts in."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def kv_cost(key: str, value: Any) -> int:
    """The bytes one more ``"key":value`` member adds to a compact JSON object, its comma included."""
    return _JSON_KV_OVERHEAD + compact_bytes(key) + compact_bytes(value)


def model_to_dict(model: BaseModel) -> dict[str, Any]:
    """*model* as the JSON object a reply carries, with its unset fields left out."""
    return json.loads(model.model_dump_json(exclude_none=True))


def json_safe(value: Any) -> Any:
    """Convert any Pydantic-serializable value into strict JSON primitives with non-finite floats as ``None``."""
    raw = json.loads(pydantic_core.to_json(_normalize_json_value(value)))
    return _normalize_json_value(raw)


class ByteLedger:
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


class BlockAcceptor:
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
        ledger: ByteLedger,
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


# ---------------------------------------------------------------------------
# Errors within the budgets
# ---------------------------------------------------------------------------


def clip_errors_text(rendered: str, allowance: int) -> str:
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


def append_bounded_errors(payload: dict[str, Any], bounded: list[ResultError], ledger: ByteLedger) -> None:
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
        cost = compact_bytes(raw) + sep
        limit = ledger.available - EXCESS_RESERVE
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
            cost = compact_bytes(raw) + sep
            if cost <= limit:
                payload["errors"].append(raw)
                ledger.available -= cost
                continue
        # Clip oversized message with ellipsis.
        clipped = _clip_error_dict(raw, limit - sep)
        if clipped is not None:
            cost = compact_bytes(clipped) + sep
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
                cost = compact_bytes(summary) + (1 if payload["errors"] else 0)
                if ledger.admit(cost):
                    payload["errors"].append(summary)


def clip_string_field(raw: dict[str, Any], key: str, max_bytes: int) -> dict[str, Any]:
    """Binary-search clip ``raw[key]`` with ``…`` so compact JSON fits *max_bytes*."""
    value = raw[key]
    lo, hi = 1, len(value)
    best: dict[str, Any] = {**raw, key: _ELLIPSIS}
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = {**raw, key: value[:mid] + _ELLIPSIS}
        if compact_bytes(candidate) <= max_bytes:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


# ---------------------------------------------------------------------------
# Extras and the elided warning
# ---------------------------------------------------------------------------


def admit_extras(
    payload: dict[str, Any],
    extras: Mapping[str, Any] | None,
    *,
    ledger: ByteLedger,
    elided: dict[str, Any],
) -> None:
    """Add each open extra to *payload* in key order while *ledger* has room, counting the rest in *elided*."""
    if not extras:
        return
    for key in sorted(extras):
        sanitized = _sanitize_bytes(extras[key], include_bytes=False)
        if key == "vfs.blocks":
            sanitized = _strip_raw_media_blocks(sanitized)
        clean = json_safe(sanitized)
        if ledger.admit(kv_cost(key, clean)):
            payload[key] = clean
        else:
            elided["extras"] = elided.get("extras", 0) + 1


def truncated_warning(detail: str | None, *, elided: dict[str, Any] | None = None) -> ResultError:
    """The ``vfs.budget_exhausted.truncated`` warning, carrying *elided* under ``data["vfs.elided"]``."""
    data = {_ELIDED: elided} if elided is not None else None
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data=data)


def append_elided_warning(payload: dict[str, Any], elided: dict[str, Any], *, detail: str | None) -> None:
    """Append the truncated warning for *elided* last to ``payload['errors']``; nothing when nothing was left out."""
    if not elided:
        return
    payload["errors"].append(model_to_dict(truncated_warning(detail, elided=elided)))


def warning_reserve(worst_elided: dict[str, Any], hint: str | None) -> int:
    """The bytes the truncated warning can take at most, its comma included, held back before anything is admitted."""
    return 1 + compact_bytes(model_to_dict(truncated_warning(hint, elided=worst_elided)))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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
        delta += compact_bytes(raw) + (1 if count > 0 else 0)
        count += 1
        batch.append((idx, raw))
    return delta, batch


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


def _error_to_dict(err: ResultError) -> dict[str, Any]:
    return model_to_dict(_sanitize_error_bytes(err, include_bytes=False))


def _clip_error_dict(raw: dict[str, Any], max_bytes: int) -> dict[str, Any] | None:
    """Clip ``raw['message']`` with ``…`` to fit *max_bytes*, or ``None`` if even a tiny message cannot fit."""
    msg = raw.get("message")
    if not isinstance(msg, str) or not msg:
        return None
    skeleton = {**raw, "message": _ELLIPSIS}
    if compact_bytes(skeleton) + _MIN_CLIPPED_ERROR_MARGIN > max_bytes:
        return None
    return clip_string_field(raw, "message", max_bytes)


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


def _normalize_json_value(value: Any) -> Any:
    """Replace non-finite floats and non-dict ``Mapping`` containers so strict JSON always succeeds."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): _normalize_json_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_json_value(item) for item in value]
    return value
