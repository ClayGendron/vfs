"""The inverse of the wire adapter, for tests: one MCP ``tools/call`` reply read back into a typed answer.

Nothing in the package calls this module and no package exports it. It pins,
round trip by round trip, the wire format that
:func:`~vfs.mcp.adapter.to_call_tool_result` emits, until a client of a
mounted MCP server consumes it.

:func:`from_call_tool_result` reads an MCP ``tools/call`` reply (either a
``CallToolResult`` or raw JSON mapping) back into a typed
:class:`~vfs.results.Outcome` under the same
:class:`~vfs.mcp.adapter.WireBudgets`, never mutating its input, opening
storage, or fetching URIs. Native VFS replies reconstruct their answer class
(with ``_meta`` media reattachment and bounded legacy embedded bytes); foreign
MCP replies project into ``Rows[EntryRow]`` at ``at/<i>`` (or
``Run(exit_code=1, success=True)`` on ``isError=True``), recording links,
structured payloads, and unknown blocks under ``vfs.blocks`` and stopping at
``budgets.payload_bytes`` with ``vfs.elided``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, Final, NamedTuple, TypeVar

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.testing needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.mcp.adapter import (
    _META_PATH,
    _META_ROW,
    _META_VERSION,
    DEFAULT_BUDGETS,
    WireBudgets,
    _compact_bytes,
    _json_safe,
    _model_to_dict,
    _truncated_warning,
)
from vfs.mcp.strict_base64 import decode_strict_base64, encoded_length, strict_raw_length
from vfs.models import EntryRow, Node
from vfs.paths import Path
from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results import ANSWERS
from vfs.results.envelope import Outcome, Rows
from vfs.results.execution import Run
from vfs.results.grants import Grants
from vfs.results.graph import Graph
from vfs.results.maintenance import Maintenance
from vfs.results.ranking import Ranking
from vfs.results.versions import Versions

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

_E = TypeVar("_E", bound=EntryRow)


# ---------------------------------------------------------------------------
# Public inverse
# ---------------------------------------------------------------------------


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
