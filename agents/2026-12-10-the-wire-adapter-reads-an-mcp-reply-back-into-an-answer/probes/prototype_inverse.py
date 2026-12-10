"""Probe 2: Prototype Run fail-closed from_payload, strict base64, and from_call_tool_result (native + foreign)."""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

import mcp_types

from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import (
    ANSWERS,
    EmbeddingReport,
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Maintenance,
    Membership,
    Outcome,
    Ranking,
    RelabelReport,
    RenderingReport,
    ResultError,
    Rows,
    Run,
    Severity,
    classified,
)
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.execution import NOT_RUN, exit_status, run_of

# Constants matching Landings 2 & 3
PAYLOAD_BYTE_BUDGET: Final[int] = 4 << 20
MIN_PAYLOAD_BYTE_BUDGET: Final[int] = 8_192
PAYLOAD_ERROR_BUDGET: Final[int] = 100
MEDIA_BLOCK_BUDGET: Final[int] = 8
MEDIA_BLOCK_BYTE_BUDGET: Final[int] = 1 << 20
MEDIA_BYTE_BUDGET: Final[int] = 4 << 20
LINK_BUDGET: Final[int] = 64

_META_PATH: Final[str] = "dev.vfs/path"
_META_VERSION: Final[str] = "dev.vfs/version"
_META_ROW: Final[str] = "dev.vfs/row"
_VFS_DATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "rows",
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
_STD_B64_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9+/]*={0,2}$")
_URLSAFE_B64_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_-]*={0,2}$")


@dataclass(frozen=True, slots=True)
class WireBudgets:
    text: int = RENDER_CHARACTER_BUDGET
    payload_bytes: int = PAYLOAD_BYTE_BUDGET
    max_errors: int = PAYLOAD_ERROR_BUDGET
    media_blocks: int = MEDIA_BLOCK_BUDGET
    media_block_bytes: int = MEDIA_BLOCK_BYTE_BUDGET
    media_bytes: int = MEDIA_BYTE_BUDGET
    links: int = LINK_BUDGET


DEFAULT_BUDGETS: Final[WireBudgets] = WireBudgets()


def _max_b64_len(raw_limit: int) -> int:
    return ((raw_limit + 2) // 3) * 4


def _compact_json_bytes(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _base_mime(mime: str) -> str:
    return mime.split(";", 1)[0].strip().lower()


def _sanitize_inline(text: str) -> str:
    collapsed = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("|", "?")
    return "".join(ch if ch.isprintable() else "?" for ch in collapsed)


def _decode_strict_standard_b64(encoded: str, *, max_raw_bytes: int) -> tuple[bytes | None, str | None, bool]:
    """Decode strict standard padded RFC 4648 base64 with pre-decode size guard.

    Returns (bytes_or_none, error_reason_or_none, exceeded_budget).
    Checks length BEFORE scanning or allocating, and checks RFC 4648 §3.5 canonical pad bits.
    """
    if len(encoded) > _max_b64_len(max_raw_bytes):
        return None, f"encoded media exceeds {max_raw_bytes}-byte limit", True
    if encoded == "":
        return b"", None, False
    if len(encoded) % 4 != 0 or not encoded.isascii() or not _STD_B64_RE.fullmatch(encoded):
        return None, "invalid standard base64 encoding", False
    pad = 2 if encoded.endswith("==") else 1 if encoded.endswith("=") else 0
    raw_len = (len(encoded) // 4) * 3 - pad
    if raw_len > max_raw_bytes:
        return None, f"decoded media ({raw_len} bytes) exceeds {max_raw_bytes}-byte limit", True
    try:
        decoded = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (binascii.Error, ValueError):
        return None, "invalid standard base64 encoding", False
    # Check RFC 4648 §3.5 canonical zero pad bits (re-encode last 4-char quantum only: O(1)!)
    if pad:
        tail_raw = decoded[-(3 - pad) :]
        if base64.b64encode(tail_raw).decode("ascii") != encoded[-4:]:
            return None, "non-canonical base64 padding bits", False
    return decoded, None, False


def _decode_legacy_urlsafe_b64(encoded: str, *, max_raw_bytes: int) -> tuple[bytes | None, str | None, bool]:
    """Decode legacy row['data'] (URL-safe or standard padded base64) with pre-decode size guard."""
    if len(encoded) > _max_b64_len(max_raw_bytes):
        return None, f"encoded row data exceeds {max_raw_bytes}-byte limit", True
    if encoded == "":
        return b"", None, False
    if len(encoded) % 4 != 0 or not encoded.isascii():
        return None, "invalid legacy base64 encoding", False
    is_url = bool(_URLSAFE_B64_RE.fullmatch(encoded))
    is_std = bool(_STD_B64_RE.fullmatch(encoded))
    if not (is_url or is_std):
        return None, "invalid legacy base64 encoding", False
    pad = 2 if encoded.endswith("==") else 1 if encoded.endswith("=") else 0
    raw_len = (len(encoded) // 4) * 3 - pad
    if raw_len > max_raw_bytes:
        return None, f"decoded row data ({raw_len} bytes) exceeds {max_raw_bytes}-byte limit", True
    normalized = encoded.replace("-", "+").replace("_", "/") if is_url and not is_std else encoded
    try:
        decoded = base64.b64decode(normalized.encode("ascii"), validate=True)
    except (binascii.Error, ValueError):
        return None, "invalid legacy base64 encoding", False
    return decoded, None, False


def _probe_base64_edge_cases() -> None:
    print("=== Base64 strictness & RFC 4648 §3.5 probe ===")
    cases = [
        ("empty", ""),
        ("std +/8=", "+/8="),
        ("urlsafe -_8=", "-_8="),
        ("non-canonical pad bit AB==", "AB=="),  # 'A'=0, 'B'=1 -> low 4 bits non-zero!
        ("canonical pad bit AA==", "AA=="),
        ("unpadded SGVsbG8", "SGVsbG8"),
        ("whitespace SGVs\\nbG8=", "SGVs\nbG8="),
        ("non-ascii éééé", "éééé"),
        ("embedded = in middle =AAA", "=AAA"),
        ("triple pad A===", "A==="),
    ]
    for label, s in cases:
        # Check what stdlib b64decode(validate=True) alone does
        try:
            py_dec = base64.b64decode(s, validate=True)
        except Exception as exc:
            py_dec = f"ERR:{type(exc).__name__}"
        dec, err, over = _decode_strict_standard_b64(s, max_raw_bytes=1024)
        print(f"  {label:28s}: stdlib(validate=True)={py_dec!r:24s} strict=({dec!r}, {err!r}, over={over})")


def _run_from_payload_fixed(payload: Any) -> Run:
    """Prototype of fail-closed Run.from_payload (Choice 1 of bad-field spec + run_of status invariant)."""
    if not isinstance(payload, Mapping):
        ans = Run._hopeless(payload, f"payload is {type(payload).__name__}, not a mapping")
        return run_of(ans)
    if "observations" in payload:
        ans = Run._hopeless(payload, "an answer of the old shape: it holds its rows under `observations`, and an answer holds them under `rows`")
        return run_of(ans)
    data = dict(payload)
    # Reject bool for exit_code / fuel_used before Pydantic coerces True->1 / False->0
    items, errors = Run._validated_items(data)
    if data.get("success") is False and not any(e.is_fatal for e in errors):
        errors.append(
            ResultError(
                kind=ErrorKind.internal,
                message="Peer payload claimed failure but carried no classifiable error",
                data={"vfs.claim": {"success": False}},
            )
        )
    bool_bad = [k for k in ("exit_code", "fuel_used") if isinstance(data.get(k), bool)]
    if bool_bad:
        errors.append(
            ResultError(
                kind=ErrorKind.internal,
                message="Quarantined malformed envelope fields from peer payload",
                severity=Severity.error,
                data={"vfs.quarantine": {"item": dict(data), "reason": f"boolean not allowed for {bool_bad}"}},
            )
        )
        return Run(errors=errors, exit_code=exit_status(next(e for e in errors if e.is_fatal).kind))
    try:
        built = Run.model_validate(data | items | {"errors": errors})
    except Exception as exc:
        errors.append(
            ResultError(
                kind=ErrorKind.internal,
                message="Quarantined malformed envelope fields from peer payload",
                severity=Severity.error,
                data={"vfs.quarantine": {"item": dict(data), "reason": str(exc)[:512]}},
            )
        )
        built = Run(errors=errors)
    return run_of(built)


def _probe_run_fix() -> None:
    print("\n=== Prototype fail-closed Run.from_payload ===")
    cases: list[tuple[str, Any]] = [
        ("valid exit 0", {"ops": ["cli"], "stdout": "ok\n", "exit_code": 0}),
        ("valid exit 1", {"ops": ["cli"], "stdout": "", "exit_code": 1, "statuses": [[1]]}),
        ("bad exit_code='boom'", {"ops": ["exec"], "exit_code": "boom", "stdout": "out"}),
        ("exit_code=256", {"ops": ["cli"], "exit_code": 256, "stdout": "out"}),
        ("exit_code=False (bool)", {"ops": ["cli"], "exit_code": False, "stdout": "out"}),
        ("bad stdout=123 + exit_code=1", {"ops": ["exec"], "stdout": 123, "exit_code": 1}),
        ("bad statuses='nope'", {"ops": ["cli"], "statuses": "nope", "exit_code": 1}),
        ("bad ops=42", {"ops": 42, "exit_code": 1}),
        ("success=False no errors", {"ops": ["exec"], "success": False, "exit_code": 0}),
        ("fatal invalid error with exit_code=0", {"ops": ["exec"], "exit_code": 0, "errors": [{"kind": "vfs.invalid", "message": "bad"}]}),
        ("non-mapping list", [1, 2, 3]),
        ("old observations", {"ops": ["exec"], "observations": []}),
        ("malformed error item", {"ops": ["exec"], "exit_code": 0, "errors": [{"bad": 1}]}),
    ]
    for label, payload in cases:
        r = _run_from_payload_fixed(payload)
        print(f"  {label:38s} -> success={r.success!s:5s} exit_code={r.exit_code:3d} stdout={r.stdout!r} errors={[(str(e.kind), str(e.severity)) for e in r.errors]}")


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
    if any(k in structured for k in ("stdout", "stderr", "exit_code", "statuses", "fuel_used")):
        return Run
    if "nodes" in structured or "edges" in structured:
        return Graph
    if any(k in structured for k in ("grants", "members", "relabel")):
        return Grants
    if "rendering" in structured or "embedding" in structured:
        return Maintenance
    if "legs" in structured or "lexical_stats" in structured:
        return Ranking
    if "rows" in structured:
        return Rows[EntryRow]
    return Outcome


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


def _media_warning(block_idx: int, reason: str, *, kind: ErrorKind = ErrorKind.internal) -> ResultError:
    return classified(
        kind,
        detail=f"block {block_idx}: {reason}",
        severity=Severity.warning,
        data={"vfs.quarantine": {"block": block_idx, "reason": reason}} if kind is ErrorKind.internal else None,
    )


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


def from_call_tool_result(
    result: mcp_types.CallToolResult | Mapping[str, Any],
    *,
    at: Path | str,
    budgets: WireBudgets = DEFAULT_BUDGETS,
    answer: type[Outcome] | None = None,
) -> Outcome:
    if not isinstance(at, str):
        raise TypeError("at must be a Path or str")
    base = Path(at)
    if not isinstance(budgets, WireBudgets):
        raise TypeError("budgets must be a WireBudgets")
    if answer is not None and not (isinstance(answer, type) and issubclass(answer, Outcome)):
        raise TypeError("answer must be an Outcome subclass or None")

    envelope_warnings: list[ResultError] = []
    if isinstance(result, mcp_types.CallToolResult):
        is_error = bool(result.is_error)
        structured = result.structured_content
        raw_content: Any = result.content
    elif isinstance(result, Mapping):
        raw_is_error = result.get("isError", False)
        if raw_is_error is None:
            is_error = False
        elif isinstance(raw_is_error, bool):
            is_error = raw_is_error
        else:
            is_error = True  # fail-closed on non-bool isError
            envelope_warnings.append(
                classified(ErrorKind.internal, detail="non-boolean isError treated as error", severity=Severity.warning)
            )
        structured = result.get("structuredContent")
        raw_content = result.get("content", [])
    else:
        raise TypeError("result must be a CallToolResult or Mapping")

    if raw_content is None:
        blocks: list[Any] = []
    elif isinstance(raw_content, list):
        blocks = list(raw_content)
    else:
        blocks = []
        envelope_warnings.append(
            classified(ErrorKind.internal, detail="non-list content field ignored", severity=Severity.warning)
        )

    # Native VFS branch
    if _is_native_payload(structured):
        assert isinstance(structured, Mapping)
        cls = _select_native_class(structured, answer)
        payload = dict(structured)
        # Reconcile isError: either isError=True or structured["success"] is False claims failure
        if is_error or payload.get("success") is False:
            payload["success"] = False

        media_count = 0
        media_raw_bytes = 0
        extra_warnings: list[ResultError] = list(envelope_warnings)
        media_enabled = budgets.media_blocks > 0 and budgets.media_block_bytes > 0 and budgets.media_bytes > 0

        # Pre-bound legacy embedded row['data'] BEFORE handing to EntryRow decoder
        wire_to_surviving: dict[int, int] = {}
        pre_decoded_legacy: dict[int, bytes] = {}
        if issubclass(cls, Rows) and isinstance(payload.get("rows"), list):
            sanitized_rows: list[Any] = []
            for idx, item in enumerate(payload["rows"]):
                if isinstance(item, Mapping) and isinstance(item.get("data"), str):
                    row_copy = dict(item)
                    b64_val = row_copy["data"]
                    if not media_enabled or media_count >= budgets.media_blocks:
                        row_copy.pop("data", None)
                        if isinstance(row_copy.get("populated"), list):
                            row_copy["populated"] = [f for f in row_copy["populated"] if f != "data"]
                        extra_warnings.append(
                            classified(
                                ErrorKind.truncated,
                                detail=f"row {idx}: embedded bytes exceed media budget",
                                severity=Severity.warning,
                            )
                        )
                    else:
                        rem = min(budgets.media_block_bytes, budgets.media_bytes - media_raw_bytes)
                        dec, err, over = _decode_legacy_urlsafe_b64(b64_val, max_raw_bytes=rem)
                        if dec is None:
                            row_copy.pop("data", None)
                            if isinstance(row_copy.get("populated"), list):
                                row_copy["populated"] = [f for f in row_copy["populated"] if f != "data"]
                            extra_warnings.append(
                                classified(
                                    ErrorKind.truncated if over else ErrorKind.internal,
                                    detail=f"row {idx}: {err}",
                                    severity=Severity.warning,
                                )
                            )
                        else:
                            # Keep pre-decoded bytes; strip from payload so EntryRow doesn't decode twice
                            pre_decoded_legacy[idx] = dec
                            row_copy.pop("data", None)
                            if isinstance(row_copy.get("populated"), list):
                                row_copy["populated"] = [f for f in row_copy["populated"] if f != "data"]
                    sanitized_rows.append(row_copy)
                else:
                    sanitized_rows.append(item)
            payload["rows"] = sanitized_rows

            # Track original wire positions across quarantines (single validation pass)
            row_type = cls._row_type()
            surviving_idx = 0
            for idx, item in enumerate(sanitized_rows):
                try:
                    row_type.model_validate(item)
                    wire_to_surviving[idx] = surviving_idx
                    surviving_idx += 1
                except Exception:
                    pass

        if cls is Run:
            built: Outcome = _run_from_payload_fixed(payload)
        else:
            built = cls.from_payload(payload)

        # Re-attach pre-decoded legacy row bytes to surviving rows and charge budgets ONCE
        if isinstance(built, Rows) and issubclass(cls._row_type(), EntryRow) and pre_decoded_legacy:
            rows_list = list(built.rows)
            for w_idx, raw_bytes in pre_decoded_legacy.items():
                s_idx = wire_to_surviving.get(w_idx)
                if s_idx is not None and s_idx < len(rows_list):
                    row = rows_list[s_idx]
                    assert isinstance(row, EntryRow)
                    rows_list[s_idx] = row.model_copy(update={"data": raw_bytes, "populated": row.populated | {"data"}})
                    media_count += 1
                    media_raw_bytes += len(raw_bytes)
            built = built.model_copy(update={"rows": tuple(rows_list)})

        # Walk content blocks for media reattachment and unknown blocks
        attached_surviving: set[int] = set()
        unknown_blocks: dict[str, Any] = {}
        unknown_bytes_used = 0
        surviving_rows_mut: list[Any] = list(built.rows) if isinstance(built, Rows) else []
        rows_changed = False

        for b_idx, raw_block in enumerate(blocks):
            blk = _normalize_block(raw_block)
            if blk is None:
                extra_warnings.append(_media_warning(b_idx, "content block is not a mapping"))
                continue
            btype = blk.get("type")
            if not isinstance(btype, str) or not btype.strip():
                extra_warnings.append(_media_warning(b_idx, "content block missing string type"))
                continue
            if btype in ("text", "resource_link"):
                continue
            if btype == "resource":
                extra_warnings.append(_media_warning(b_idx, "unexpected embedded resource on native VFS reply"))
                continue
            if btype not in ("image", "audio"):
                entry_cost = _compact_json_bytes({str(b_idx): blk})
                if unknown_bytes_used + entry_cost <= budgets.payload_bytes:
                    unknown_blocks[str(b_idx)] = blk
                    unknown_bytes_used += entry_cost
                else:
                    extra_warnings.append(
                        classified(ErrorKind.truncated, detail=f"block {b_idx}: unknown block exceeds payload budget", severity=Severity.warning)
                    )
                continue

            # Image / Audio reattachment
            b64_data = blk.get("data")
            mime = blk.get("mimeType")
            meta = blk.get("_meta")
            if not isinstance(b64_data, str) or not isinstance(mime, str) or not mime.strip():
                extra_warnings.append(_media_warning(b_idx, "media block missing string data or mimeType"))
                continue
            block_base_mime = _base_mime(mime)
            if (btype == "image" and not block_base_mime.startswith("image/")) or (
                btype == "audio" and not block_base_mime.startswith("audio/")
            ):
                extra_warnings.append(_media_warning(b_idx, f"mimeType {mime!r} incompatible with {btype} block"))
                continue
            if not isinstance(meta, Mapping) or not isinstance(meta.get(_META_PATH), str):
                extra_warnings.append(_media_warning(b_idx, f"missing {_META_PATH!r} in _meta"))
                continue
            try:
                target_path = Path(meta[_META_PATH])
            except ValueError as exc:
                extra_warnings.append(_media_warning(b_idx, f"invalid {_META_PATH!r}: {exc}"))
                continue

            target_version: int | None = None
            if _META_VERSION in meta and meta[_META_VERSION] is not None:
                v = meta[_META_VERSION]
                if type(v) is not int:
                    extra_warnings.append(_media_warning(b_idx, f"non-integer {_META_VERSION!r}"))
                    continue
                target_version = v

            target_wire_row: int | None = None
            if _META_ROW in meta and meta[_META_ROW] is not None:
                r_idx = meta[_META_ROW]
                if type(r_idx) is not int or r_idx < 0:
                    extra_warnings.append(_media_warning(b_idx, f"invalid {_META_ROW!r}"))
                    continue
                target_wire_row = r_idx

            if not (isinstance(built, Rows) and issubclass(cls._row_type(), EntryRow)):
                extra_warnings.append(_media_warning(b_idx, f"unmatched attachment: {type(built).__name__} holds no entry rows"))
                continue

            # Resolve target row strictly
            if target_wire_row is not None:
                s_idx = wire_to_surviving.get(target_wire_row)
                if s_idx is None or s_idx >= len(surviving_rows_mut):
                    extra_warnings.append(_media_warning(b_idx, f"row index {target_wire_row} missing or quarantined"))
                    continue
                cand = surviving_rows_mut[s_idx]
                if cand.path != target_path:
                    extra_warnings.append(_media_warning(b_idx, "path in _meta disagrees with row"))
                    continue
                if target_version is not None and ("version" not in cand.populated or cand.version != target_version):
                    extra_warnings.append(_media_warning(b_idx, "version in _meta disagrees with row"))
                    continue
                matched_idx = s_idx
            else:
                matches = [
                    i
                    for i, row in enumerate(surviving_rows_mut)
                    if row.path == target_path
                    and (target_version is None or ("version" in row.populated and row.version == target_version))
                ]
                if len(matches) == 0:
                    extra_warnings.append(_media_warning(b_idx, "unmatched media attachment"))
                    continue
                if len(matches) > 1:
                    extra_warnings.append(_media_warning(b_idx, f"ambiguous media attachment ({len(matches)} rows match)"))
                    continue
                matched_idx = matches[0]

            if matched_idx in attached_surviving:
                extra_warnings.append(_media_warning(b_idx, "duplicate media attachment for row"))
                continue

            row = surviving_rows_mut[matched_idx]
            if "mime_type" in row.populated and row.mime_type is not None and _base_mime(row.mime_type) != block_base_mime:
                extra_warnings.append(_media_warning(b_idx, "block mimeType disagrees with row mime_type"))
                continue

            # Check already-populated body (legacy row['data'])
            if row.data is not None:
                expected_len = _max_b64_len(len(row.data))
                if len(b64_data) != expected_len:
                    extra_warnings.append(_media_warning(b_idx, "media block disagrees with populated row data"))
                    continue
                dec, err, _ = _decode_strict_standard_b64(b64_data, max_raw_bytes=len(row.data))
                if dec is None:
                    extra_warnings.append(_media_warning(b_idx, err or "invalid base64"))
                    continue
                if dec != row.data:
                    extra_warnings.append(_media_warning(b_idx, "media block bytes disagree with populated row data"))
                    continue
                attached_surviving.add(matched_idx)
                continue

            # Check media budgets before decoding
            if not media_enabled or media_count >= budgets.media_blocks:
                extra_warnings.append(
                    classified(ErrorKind.truncated, detail=f"block {b_idx}: media block budget exceeded", severity=Severity.warning)
                )
                continue
            rem_bytes = min(budgets.media_block_bytes, budgets.media_bytes - media_raw_bytes)
            dec, err, over = _decode_strict_standard_b64(b64_data, max_raw_bytes=rem_bytes)
            if dec is None:
                if over:
                    extra_warnings.append(
                        classified(ErrorKind.truncated, detail=f"block {b_idx}: {err}", severity=Severity.warning)
                    )
                else:
                    extra_warnings.append(_media_warning(b_idx, err or "invalid base64"))
                continue

            surviving_rows_mut[matched_idx] = row.model_copy(update={"data": dec, "populated": row.populated | {"data"}})
            attached_surviving.add(matched_idx)
            media_count += 1
            media_raw_bytes += len(dec)
            rows_changed = True

        updates: dict[str, Any] = {}
        if rows_changed:
            updates["rows"] = tuple(surviving_rows_mut)
        if extra_warnings:
            updates["errors"] = list(built.errors) + extra_warnings
        if updates:
            built = built.model_copy(update=updates)
        if unknown_blocks:
            existing_blocks = dict((built.model_extra or {}).get("vfs.blocks") or {})
            existing_blocks.update(unknown_blocks)
            built = built.model_copy(update={"vfs.blocks": existing_blocks})
        return built

    # Foreign MCP tool branch
    warnings = list(envelope_warnings)
    extras: dict[str, Any] = {}
    struct_bytes_used = 0
    if structured is not None:
        s_cost = _compact_json_bytes({"structured": structured})
        if s_cost <= budgets.payload_bytes:
            extras["structured"] = structured
            struct_bytes_used += s_cost
        else:
            warnings.append(
                classified(ErrorKind.truncated, detail="foreign structuredContent exceeds payload budget", severity=Severity.warning)
            )

    if is_error:
        stderr_parts: list[str] = []
        for b_idx, raw_block in enumerate(blocks):
            blk = _normalize_block(raw_block)
            if blk is None:
                warnings.append(_media_warning(b_idx, "content block is not a mapping"))
                continue
            if blk.get("type") == "text":
                txt = blk.get("text")
                if isinstance(txt, str):
                    stderr_parts.append(txt)
                else:
                    warnings.append(_media_warning(b_idx, "text block missing string text"))
        return Run(ops=(), stdout="", stderr="\n".join(stderr_parts), exit_code=1, errors=warnings, **extras)

    # Foreign success (isError is False/omitted)
    foreign_rows: list[EntryRow] = []
    links_extra: dict[str, Any] = {}
    vfs_blocks_extra: dict[str, Any] = {}
    media_count = 0
    media_raw_bytes = 0
    media_enabled = budgets.media_blocks > 0 and budgets.media_block_bytes > 0 and budgets.media_bytes > 0

    if not blocks and structured is not None:
        try:
            row_path = base.joinpath("0")
        except ValueError as exc:
            warnings.append(_media_warning(0, f"synthetic path overflow: {exc}"))
        else:
            body = json.dumps(structured, ensure_ascii=False, separators=(",", ":"))
            row = EntryRow(
                path=row_path,
                kind="file",
                content=body,
                source="text",
                mime_type="application/json",
                size_bytes=len(body.encode("utf-8")),
            )
            cost = _compact_json_bytes(json.loads(row.without_bytes().model_dump_json(exclude_none=True)))
            if struct_bytes_used + cost <= budgets.payload_bytes:
                foreign_rows.append(row)
                struct_bytes_used += cost
            else:
                warnings.append(
                    classified(
                        ErrorKind.truncated,
                        detail="structuredContent text row exceeds payload budget",
                        severity=Severity.warning,
                        data={"vfs.elided": {"blocks": 1}},
                    )
                )
        return Rows[EntryRow](ops=(), rows=tuple(foreign_rows), errors=warnings, **extras)

    omitted = 0
    for b_idx, raw_block in enumerate(blocks):
        blk = _normalize_block(raw_block)
        if blk is None:
            warnings.append(_media_warning(b_idx, "content block is not a mapping"))
            continue
        btype = blk.get("type")
        if not isinstance(btype, str) or not btype.strip():
            warnings.append(_media_warning(b_idx, "content block missing string type"))
            continue
        try:
            row_path = base.joinpath(str(b_idx))
        except ValueError as exc:
            warnings.append(_media_warning(b_idx, f"synthetic path overflow: {exc}"))
            continue

        row_cand: EntryRow | None = None
        link_entry: Any = None
        raw_entry: Any = None
        charged_media = 0
        block_warnings: list[ResultError] = []

        if btype == "text":
            txt = blk.get("text")
            if not isinstance(txt, str):
                warnings.append(_media_warning(b_idx, "text block missing string text"))
                continue
            row_cand = EntryRow(
                path=row_path,
                kind="file",
                content=txt,
                source="text",
                mime_type="text/plain",
                size_bytes=len(txt.encode("utf-8")),
            )
        elif btype in ("image", "audio"):
            b64_data = blk.get("data")
            mime = blk.get("mimeType")
            if not isinstance(b64_data, str) or not isinstance(mime, str) or not mime.strip():
                warnings.append(_media_warning(b_idx, "media block missing string data or mimeType"))
                continue
            if not media_enabled or media_count >= budgets.media_blocks:
                block_warnings.append(
                    classified(ErrorKind.truncated, detail=f"block {b_idx}: media block budget exceeded", severity=Severity.warning)
                )
                row_cand = EntryRow(path=row_path, kind="file", source="bytes", mime_type=mime)
            else:
                rem = min(budgets.media_block_bytes, budgets.media_bytes - media_raw_bytes)
                dec, err, over = _decode_strict_standard_b64(b64_data, max_raw_bytes=rem)
                if dec is None:
                    if over:
                        block_warnings.append(
                            classified(ErrorKind.truncated, detail=f"block {b_idx}: {err}", severity=Severity.warning)
                        )
                        row_cand = EntryRow(path=row_path, kind="file", source="bytes", mime_type=mime)
                    else:
                        warnings.append(_media_warning(b_idx, err or "invalid base64"))
                        continue
                else:
                    charged_media = len(dec)
                    row_cand = EntryRow(
                        path=row_path,
                        kind="file",
                        data=dec,
                        source="bytes",
                        mime_type=mime,
                        size_bytes=len(dec),
                    )
        elif btype == "resource":
            res = blk.get("resource")
            if not isinstance(res, Mapping) or not isinstance(res.get("uri"), str) or not res["uri"].strip():
                warnings.append(_media_warning(b_idx, "embedded resource missing valid resource.uri"))
                continue
            has_text = "text" in res and res["text"] is not None
            has_blob = "blob" in res and res["blob"] is not None
            if has_text == has_blob:
                warnings.append(_media_warning(b_idx, "embedded resource must carry exactly one of text or blob"))
                continue
            mime = res.get("mimeType")
            if mime is not None and (not isinstance(mime, str) or not mime.strip()):
                warnings.append(_media_warning(b_idx, "embedded resource has invalid mimeType"))
                continue
            link_entry = {"uri": res["uri"]}
            if mime is not None:
                link_entry["mimeType"] = mime
            if has_text:
                if not isinstance(res["text"], str):
                    warnings.append(_media_warning(b_idx, "embedded resource text is not a string"))
                    continue
                txt = res["text"]
                kwargs: dict[str, Any] = {
                    "path": row_path,
                    "kind": "file",
                    "content": txt,
                    "source": "text",
                    "size_bytes": len(txt.encode("utf-8")),
                }
                if mime is not None:
                    kwargs["mime_type"] = mime
                row_cand = EntryRow(**kwargs)
            else:
                if not isinstance(res["blob"], str):
                    warnings.append(_media_warning(b_idx, "embedded resource blob is not a string"))
                    continue
                b64_blob = res["blob"]
                kwargs = {"path": row_path, "kind": "file", "source": "bytes"}
                if mime is not None:
                    kwargs["mime_type"] = mime
                if not media_enabled or media_count >= budgets.media_blocks:
                    block_warnings.append(
                        classified(ErrorKind.truncated, detail=f"block {b_idx}: media block budget exceeded", severity=Severity.warning)
                    )
                    row_cand = EntryRow(**kwargs)
                else:
                    rem = min(budgets.media_block_bytes, budgets.media_bytes - media_raw_bytes)
                    dec, err, over = _decode_strict_standard_b64(b64_blob, max_raw_bytes=rem)
                    if dec is None:
                        if over:
                            block_warnings.append(
                                classified(ErrorKind.truncated, detail=f"block {b_idx}: {err}", severity=Severity.warning)
                            )
                            row_cand = EntryRow(**kwargs)
                        else:
                            warnings.append(_media_warning(b_idx, err or "invalid base64"))
                            continue
                    else:
                        charged_media = len(dec)
                        row_cand = EntryRow(**kwargs, data=dec, size_bytes=len(dec))
        elif btype == "resource_link":
            if not isinstance(blk.get("uri"), str) or not blk["uri"].strip() or not isinstance(blk.get("name"), str):
                warnings.append(_media_warning(b_idx, "resource_link missing string uri or name"))
                continue
            size = blk.get("size")
            if size is not None and (type(size) is not int or size < 0):
                warnings.append(_media_warning(b_idx, "resource_link size must be a non-negative int"))
                continue
            display = _format_resource_link(blk)
            row_cand = EntryRow(
                path=row_path,
                kind="file",
                content=display,
                source="text",
                mime_type="text/plain",
                size_bytes=len(display.encode("utf-8")),
            )
            link_entry = dict(blk)
        else:
            safe_type = _sanitize_inline(btype)
            display = f"[unknown block {safe_type}]"
            row_cand = EntryRow(
                path=row_path,
                kind="file",
                content=display,
                source="text",
                mime_type="text/plain",
                size_bytes=len(display.encode("utf-8")),
            )
            raw_entry = dict(blk)

        # Charge body-free compact JSON against budgets.payload_bytes
        row_cost = _compact_json_bytes(json.loads(row_cand.without_bytes().model_dump_json(exclude_none=True)))
        extra_cost = 0
        if link_entry is not None:
            extra_cost += _compact_json_bytes({str(b_idx): link_entry})
        if raw_entry is not None:
            extra_cost += _compact_json_bytes({str(b_idx): raw_entry})
        if struct_bytes_used + row_cost + extra_cost > budgets.payload_bytes:
            omitted = len(blocks) - b_idx
            warnings.append(
                classified(
                    ErrorKind.truncated,
                    detail=f"omitted {omitted} foreign block(s) at payload byte budget",
                    severity=Severity.warning,
                    data={"vfs.elided": {"blocks": omitted}},
                )
            )
            break

        struct_bytes_used += row_cost + extra_cost
        foreign_rows.append(row_cand)
        if row_cand.data is not None:
            media_count += 1
            media_raw_bytes += charged_media
        if link_entry is not None:
            links_extra[str(b_idx)] = link_entry
        if raw_entry is not None:
            vfs_blocks_extra[str(b_idx)] = raw_entry
        warnings.extend(block_warnings)

    if links_extra:
        extras["links"] = links_extra
    if vfs_blocks_extra:
        extras["vfs.blocks"] = vfs_blocks_extra
    return Rows[EntryRow](ops=(), rows=tuple(foreign_rows), errors=warnings, **extras)


def _probe_native_roundtrips() -> None:
    print("\n=== Prototype native VFS round-trips across all 7 Outcome subclasses ===")
    # 1. Rows[EntryRow] with PNG image + duplicate path + ResourceLink + TextContent
    png_bytes = b"\xfb\xff\x89PNG"
    zero_bytes = b""
    rows_ans = Rows[EntryRow](
        ops=("read",),
        rows=[
            EntryRow(path=Path("/a.png"), kind="file", source="bytes", mime_type="image/png", size_bytes=len(png_bytes), version=1),
            EntryRow(path=Path("/dup.png"), kind="file", source="bytes", mime_type="image/png", size_bytes=0, version=1),
            EntryRow(path=Path("/dup.png"), kind="file", source="bytes", mime_type="image/png", size_bytes=len(png_bytes), version=2),
        ],
    )
    reply_rows = mcp_types.CallToolResult(
        content=[
            mcp_types.TextContent(text="[binary /a.png image/png 6B v1]"),
            mcp_types.ImageContent(
                data=base64.b64encode(png_bytes).decode(),
                mime_type="image/png",
                meta={"dev.vfs/path": "/a.png", "dev.vfs/version": 1},
            ),
            mcp_types.ImageContent(
                data="",
                mime_type="image/png",
                meta={"dev.vfs/path": "/dup.png", "dev.vfs/version": 1, "dev.vfs/row": 1},
            ),
            mcp_types.ImageContent(
                data=base64.b64encode(png_bytes).decode(),
                mime_type="image/png",
                meta={"dev.vfs/path": "/dup.png", "dev.vfs/version": 2, "dev.vfs/row": 2},
            ),
            mcp_types.ResourceLink(uri="vfs:///big.mp4", name="big.mp4", mime_type="video/mp4", size=9999999),
        ],
        structured_content=rows_ans.to_payload(),
        is_error=False,
    )
    restored = from_call_tool_result(reply_rows, at="/tmp/call")
    assert isinstance(restored, Rows)
    assert restored.success and not restored.errors
    assert restored.rows[0].data == png_bytes and "data" in restored.rows[0].populated
    assert restored.rows[1].data == zero_bytes and "data" in restored.rows[1].populated
    assert restored.rows[2].data == png_bytes and "data" in restored.rows[2].populated
    print("  1. Rows[EntryRow] + 3 images (incl. 0-byte & dup path) + ignored link: PASS")

    # 2. All other 6 subclasses
    subclasses: list[tuple[str, Outcome]] = [
        ("Rows[Change]", Rows[Change](ops=("write",), rows=[Change(path=Path("/x.txt"), status="created")])),
        ("Rows[EdgeChange]", Rows[EdgeChange](ops=("mkedge",), rows=[EdgeChange(source=Path("/a"), type="ref", target=Path("/b"), status="created")])),
        ("Rows[GrepHit]", Rows[GrepHit](ops=("grep",), rows=[GrepHit(path=Path("/a"), lines=[GrepLine(number=1, start=0, end=2, content="hi")])])),
        ("Ranking", Ranking(ops=("search",), rows=[SearchHit(path=Path("/a"), score=0.9)], legs={"lexical": 1})),
        ("Graph", Graph(ops=("traverse",), nodes=[Node(path=Path("/a"), depth=0)], edges=[EdgeRow(source=Path("/a"), type="ref", target=Path("/b"))])),
        ("Grants", Grants(ops=("set_posture",), grants=[Grant(principal_id="*", path_prefix="/", level="read")], relabel=RelabelReport(rows=5, statements=1))),
        ("Maintenance", Maintenance(ops=("rebuild",), rendering=RenderingReport(rendered=2), embedding=EmbeddingReport(model="m", embedded=4))),
        ("Run", Run(ops=("cli",), stdout="hi\n", stderr="", exit_code=1, statuses=((1,),), fuel_used=42)),
        ("Outcome", Outcome(ops=("holds",))),
    ]
    for name, orig in subclasses:
        wire = mcp_types.CallToolResult(
            content=[mcp_types.TextContent(text=orig.to_str())],
            structured_content=orig.to_payload(),
            is_error=not orig.success,
        )
        got = from_call_tool_result(wire, at="/tmp/call")
        assert type(got) is type(orig), f"{name}: got {type(got)}, want {type(orig)}"
        assert got == orig, f"{name}: {got} != {orig}"
        print(f"  2. {name:18s}: exact round-trip PASS")

    # 3. Adversarial native cases: quarantine shifts wire index, forged _meta, ambiguous dup, MIME mismatch, isError lie
    bad_first_payload = {
        "success": True,
        "ops": ["read"],
        "rows": [
            {"path": "/\x00bad"},  # wire idx 0 -> quarantined!
            {"path": "/good.png", "mime_type": "image/png", "version": 1},  # wire idx 1 -> surviving 0
            {"path": "/good.png", "mime_type": "image/png", "version": 1},  # wire idx 2 -> surviving 1
        ],
        "errors": [],
    }
    adv_reply = {
        "isError": False,
        "structuredContent": bad_first_payload,
        "content": [
            {"type": "text", "text": "..."},
            # Targets quarantined wire row 0 -> MUST NOT attach to surviving row 0!
            {"type": "image", "data": "+/8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/good.png", "dev.vfs/row": 0}},
            # Ambiguous duplicate without dev.vfs/row -> MUST NOT attach to either!
            {"type": "image", "data": "+/8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/good.png", "dev.vfs/version": 1}},
            # Valid wire row 2 -> attaches ONLY to surviving row 1!
            {"type": "image", "data": "+/8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/good.png", "dev.vfs/row": 2}},
            # Duplicate targeting wire row 2 again -> warning!
            {"type": "image", "data": "+/8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/good.png", "dev.vfs/row": 2}},
            # Invalid URL-safe base64 -> warning!
            {"type": "image", "data": "-_8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/good.png", "dev.vfs/row": 1}},
            # MIME mismatch -> warning!
            {"type": "image", "data": "+/8=", "mimeType": "image/jpeg", "_meta": {"dev.vfs/path": "/good.png", "dev.vfs/row": 1}},
            # Unknown future block on native reply -> preserved in vfs.blocks!
            {"type": "video", "url": "https://example.com/v.mp4"},
        ],
    }
    adv = from_call_tool_result(adv_reply, at="/tmp/call")
    assert isinstance(adv, Rows)
    assert adv.success is True
    assert len(adv.rows) == 2
    assert adv.rows[0].data is None  # surviving row 0 untouched!
    assert adv.rows[1].data == b"\xfb\xff"  # surviving row 1 restored!
    assert (adv.model_extra or {}).get("vfs.blocks") == {"7": {"type": "video", "url": "https://example.com/v.mp4"}}
    assert len(adv.errors) == 6  # 1 quarantined row + 5 media warnings
    print(f"  3. Adversarial native (quarantine shift, ambiguous, dup, urlsafe, mime mismatch, unknown block): PASS ({len(adv.errors)} warnings)")

    # 4. Contradictory isError=True with structured success=True and no errors
    contradict = from_call_tool_result(
        {"isError": True, "structuredContent": {"success": True, "ops": ["ls"], "rows": [], "errors": []}, "content": []},
        at="/tmp/call",
    )
    assert contradict.success is False
    assert contradict.errors[0].data == {"vfs.claim": {"success": False}}
    print("  4. Native isError=True contradiction -> fatal vfs.claim: PASS")

    # 5. Native damaged Run -> fail-closed exit_code=126
    bad_run = from_call_tool_result(
        {"isError": False, "structuredContent": {"success": True, "ops": ["cli"], "exit_code": "boom", "stdout": "hi", "errors": []}, "content": []},
        at="/tmp/call",
    )
    assert isinstance(bad_run, Run)
    assert bad_run.success is False and bad_run.exit_code == NOT_RUN
    print(f"  5. Native damaged Run -> success={bad_run.success}, exit_code={bad_run.exit_code}: PASS")


def _probe_foreign_replies() -> None:
    print("\n=== Prototype foreign MCP tool replies ===")
    # 1. Mixed 5 standard block types + 1 unknown block + foreign structuredContent
    foreign_mixed = {
        "isError": False,
        "structuredContent": {"city": "Paris", "lat": 48.85},
        "content": [
            {"type": "text", "text": "Hello\nworld"},
            {"type": "image", "data": "+/8=", "mimeType": "image/png"},
            {"type": "audio", "data": "AA==", "mimeType": "audio/mpeg"},
            {"type": "resource", "resource": {"uri": "https://example.com/doc", "mimeType": "text/markdown", "text": "# Hi"}},
            {"type": "resource", "resource": {"uri": "https://example.com/bin", "mimeType": "application/octet-stream", "blob": "+/8="}},
            {"type": "resource_link", "uri": "javascript:alert(1)", "name": "evil|name\n2", "mimeType": "text/html", "size": 99},
            {"type": "video\nfuture", "url": "https://example.com/v.mp4"},
        ],
    }
    res = from_call_tool_result(foreign_mixed, at="/tmp/sess/call1")
    assert isinstance(res, Rows)
    assert res.success and not res.errors
    assert len(res.rows) == 7
    assert [str(r.path) for r in res.rows] == [f"/tmp/sess/call1/{i}" for i in range(7)]
    assert res.rows[0].content == "Hello\nworld" and res.rows[0].mime_type == "text/plain"
    assert res.rows[1].data == b"\xfb\xff" and res.rows[1].mime_type == "image/png"
    assert res.rows[2].data == b"\x00" and res.rows[2].mime_type == "audio/mpeg"
    assert res.rows[3].content == "# Hi" and res.rows[3].mime_type == "text/markdown"
    assert res.rows[4].data == b"\xfb\xff" and res.rows[4].mime_type == "application/octet-stream"
    assert res.rows[5].content == "[link javascript:alert(1) text/html 99B -- evil?name 2]"
    assert res.rows[6].content == "[unknown block video future]"
    assert (res.model_extra or {})["structured"] == {"city": "Paris", "lat": 48.85}
    assert set((res.model_extra or {})["links"]) == {"3", "4", "5"}
    assert set((res.model_extra or {})["vfs.blocks"]) == {"6"}
    print("  1. Foreign 7 mixed blocks (text, image, audio, embedded text/blob, link, unknown) + structured: PASS")

    # 2. Empty content + foreign structuredContent -> 1 application/json row at at/0
    struct_only = from_call_tool_result(
        {"isError": False, "content": [], "structuredContent": [1, 2, 3]},
        at="/tmp/call2",
    )
    assert isinstance(struct_only, Rows)
    assert len(struct_only.rows) == 1
    assert str(struct_only.rows[0].path) == "/tmp/call2/0"
    assert struct_only.rows[0].content == "[1,2,3]"
    assert struct_only.rows[0].mime_type == "application/json"
    assert (struct_only.model_extra or {})["structured"] == [1, 2, 3]
    print("  2. Foreign empty content + array structuredContent -> application/json row at /tmp/call2/0: PASS")

    # 3. Foreign isError=True -> Run(exit_code=1, stderr=joined text, success=True, structured kept)
    err_reply = from_call_tool_result(
        {
            "isError": True,
            "structuredContent": {"code": "RATE_LIMIT"},
            "content": [
                {"type": "text", "text": "line 1"},
                {"type": "image", "data": "+/8=", "mimeType": "image/png"},
                {"type": "text", "text": "line 2"},
            ],
        },
        at="/tmp/call3",
    )
    assert isinstance(err_reply, Run)
    assert err_reply.success is True  # NO minted ErrorKind!
    assert err_reply.exit_code == 1
    assert err_reply.stderr == "line 1\nline 2"
    assert err_reply.stdout == ""
    assert (err_reply.model_extra or {})["structured"] == {"code": "RATE_LIMIT"}
    assert run_of(err_reply) is err_reply  # survives run_of intact!
    print("  3. Foreign isError=True -> Run(success=True, exit_code=1, stderr='line 1\\nline 2', structured kept): PASS")

    # 4. Oversize base64 memory-bomb guard (10 MiB encoded -> rejected before decode, zero allocation!)
    bomb = "A" * (10 * 1024 * 1024)
    bomb_res = from_call_tool_result(
        {"isError": False, "content": [{"type": "image", "data": bomb, "mimeType": "image/png"}]},
        at="/tmp/bomb",
    )
    assert isinstance(bomb_res, Rows)
    assert bomb_res.success is True
    assert len(bomb_res.rows) == 1
    assert bomb_res.rows[0].data is None and "data" not in bomb_res.rows[0].populated
    assert bomb_res.errors[0].kind is ErrorKind.truncated
    assert bomb[:32] not in str(bomb_res.errors[0].model_dump())
    print("  4. 10 MiB base64 bomb -> metadata-only row + truncated warning, zero raw base64 in error: PASS")

    # 5. Overlong synthetic path at/i -> quarantined individually
    deep_base = "/" + "/".join(["a" * 200] * 5) + "/bbbbbbbbbbbbbbbbbbb"  # 1025? Let's make 1023 bytes
    deep_base = "/" + "/".join(["a" * 200] * 5) + "/" + "b" * 17  # 5 + 1000 + 1 + 17 = 1023 bytes
    assert len(deep_base.encode("utf-8")) == 1023
    overlong_res = from_call_tool_result(
        {"isError": False, "content": [{"type": "text", "text": "x"}]},
        at=deep_base,
    )
    assert isinstance(overlong_res, Rows)
    assert len(overlong_res.rows) == 0
    assert len(overlong_res.errors) == 1 and overlong_res.errors[0].kind is ErrorKind.internal
    print("  5. Overlong synthetic path (1025 B) -> quarantined warning, no crash: PASS")


if __name__ == "__main__":
    _probe_base64_edge_cases()
    _probe_run_fix()
    _probe_native_roundtrips()
    _probe_foreign_replies()
