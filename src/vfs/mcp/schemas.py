"""MCP tool descriptors, portable JSON schemas, strict argument projection, and annotations.

Every eligible verb in :data:`~vfs.ops.AGENT_OPS` (never developer-plane verbs
and never ``cli``) is projected from :data:`~vfs.params.PARAMS` into a closed,
portable JSON Schema ``inputSchema`` with zero ``$defs``/``$ref``, zero
``prefixItems``, zero top-level or nested ``oneOf``/``anyOf``/``allOf``
combinators, and zero withheld identity/provenance fields (:data:`WITHHELD`).

:func:`verb_tools` intersects :data:`~vfs.ops.AGENT_OPS` with the served
filesystem's declared capabilities (and optional host allowlist) in lexical
order, gating ``outputSchema`` (:class:`ResultPayload`, enforcing byte-free
rows on the wire) to :data:`~vfs.mcp.adapter.STRUCTURED_REVISIONS` and
``annotations`` to :data:`ANNOTATED_REVISIONS`. :func:`call_args` strictly
validates JSON wire arguments without silent coercions (rejecting ``bool`` for
``int``, URL-safe or unpadded base64, withheld fields, and unknown nested
keys), returning router-ready keyword arguments or a bounded ``vfs.invalid``
refusal (with ``exit_code=2`` for ``exec``). :func:`fetch_columns` widens
``data``-fetching column requests with :data:`MEDIA_METADATA_COLUMNS` without
adding ``content`` so ranged binary reads stay valid.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Collection, Mapping
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, WithJsonSchema, field_validator

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.schemas needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.mcp.adapter import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS, _decode_strict_base64
from vfs.models import Edge, Entry
from vfs.ops import AGENT_OPS, DESTRUCTIVE_OPS, EXEC_OPS, READ_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import INT_CEILING, PARAMS, ParamKind, ParamSpec, _require_all_param_kinds
from vfs.result_errors import ErrorKind, classified
from vfs.results import Outcome, refused
from vfs.results.envelope import validation_message
from vfs.results.execution import run_of
from vfs.results.projection import ROW_FIELDS
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import MAX_REQUEST_KEY_LENGTH, request_key_violation
from vfs.vid import ABSENT, VID_LENGTH, is_vid

ANNOTATED_REVISIONS: Final[frozenset[str]] = frozenset({"2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"})
"""MCP protocol revisions whose ``Tool`` definition carries ``annotations`` (``2024-11-05`` has none)."""

_KNOWN_REVISIONS: Final[frozenset[str]] = STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS

WITHHELD: Final[frozenset[str]] = frozenset({"authority", "provenance"})
"""Parameter names never exposed in ``inputSchema`` and always refused by :func:`call_args`."""

MEDIA_METADATA_COLUMNS: Final[frozenset[str]] = frozenset(
    {"path", "kind", "source", "mime_type", "size_bytes", "version", "vid", "updated_at"}
)
"""Metadata columns fetched alongside ``data`` so media blocks and resource links stay complete."""

_VID_PATTERN: Final[str] = rf"^(?:[0-9a-f]{{{VID_LENGTH}}}|{ABSENT})$"
_REQUEST_KEY_PATTERN: Final[str] = r"^[!-~]+$"
_MAX_DETAIL_CHARS: Final[int] = 256

_ENTRY_WIRE_KEYS: Final[frozenset[str]] = frozenset({"path", "content", "data", "executable"})
_EDIT_WIRE_KEYS: Final[frozenset[str]] = frozenset({"old", "new", "replace_all"})
_PAIR_WIRE_KEYS: Final[frozenset[str]] = frozenset({"src", "dest"})
_EDGE_WIRE_KEYS: Final[frozenset[str]] = frozenset({"source", "target", "edge_type", "weight", "distance"})

TOOL_DESCRIPTIONS: Final[dict[Op, str]] = {
    "chmod": "Set or clear the executable bit on one file (`path`) or a batch of files (`paths`).",
    "copy": (
        "Copy a file (`src` to `dest`) or a batch of source/destination `copies` without overwriting existing targets."
    ),
    "delete": (
        "Soft-delete a path (`path`) or batch of `paths` into trash, optionally guarded by `if_vid` or `if_vids` "
        "and keyed with `request_key`."
    ),
    "edit": (
        "Apply ordered search-and-replace `edits` to a text file at `path`, optionally guarded by `if_vid` and "
        "keyed with `request_key`."
    ),
    "exec": "Execute a registered capability or executable at `path` with optional `arguments`, `stdin`, and `env`.",
    "glob": "List entries matching a glob `pattern` with optional `kind`, `limit`, `after` cursor, and `columns`.",
    "grant": "Grant a permission `level` to `principal` on `path`, optionally keyed with `request_key`.",
    "grants": "List active permission grants at `path`.",
    "grep": "Search file contents matching `pattern` under optional `paths`, returning matched lines or counts.",
    "ls": "List direct children of `path` with optional `limit`, `after` cursor, and projected `columns`.",
    "mkdir": (
        "Create a directory at `path` (with optional `parents` and `exist_ok`), optionally keyed with `request_key`."
    ),
    "mkedge": (
        "Create a typed graph edge (`source`, `target`, `edge_type`) or a batch of `edges`, optionally keyed with "
        "`request_key`."
    ),
    "move": (
        "Move or rename a path (`src` to `dest`) or a batch of `moves`, optionally guarded by `if_vid` or `if_vids` "
        "and keyed with `request_key`."
    ),
    "read": (
        "Read one file (`path`) or a batch of `paths`, optionally selecting a byte `range` (`[offset, length]`) "
        "or projected `columns`."
    ),
    "restore": (
        "Restore a soft-deleted path (`path`) or batch of `paths` from trash, optionally guarded by `if_vid` or "
        "`if_vids` and keyed with `request_key`."
    ),
    "revoke": "Revoke a permission grant for `principal` on `path`, optionally keyed with `request_key`.",
    "rmedge": (
        "Remove a typed graph edge (`source`, `target`, `edge_type`) or a batch of `edges`, optionally keyed with "
        "`request_key`."
    ),
    "search": "Run ranked lexical and/or vector search for `query` under optional `paths` with `limit` and `columns`.",
    "stat": "Inspect metadata for one `path` or a batch of `paths` without fetching file contents unless requested.",
    "traverse": (
        "Walk the relationship graph starting from `path` with direction, depth, edge-type, and limit controls."
    ),
    "tree": "List a directory subtree under `path` up to `max_depth` with optional `limit`, `after`, and `columns`.",
    "write": (
        "Create, overwrite, or `append` to a file (`path` with `content` or base64 `data`), or write a batch of "
        "`entries`, optionally guarded by `if_vid`/`if_vids` and keyed with `request_key`."
    ),
}
"""Concise MCP tool descriptions for every eligible verb in :data:`~vfs.ops.AGENT_OPS`."""


# ---------------------------------------------------------------------------
# Wire output schema models (ResultPayload)
# ---------------------------------------------------------------------------

_NonDataField = Annotated[str, WithJsonSchema({"type": "string", "not": {"const": "data"}})]


class WireErrorPayload(BaseModel):
    """One serialized :class:`~vfs.result_errors.ResultError` on the MCP structured wire."""

    model_config = ConfigDict(extra="allow")

    kind: str
    message: str
    severity: str
    path: str | None = None
    source: str | None = None
    data: dict[str, Any] | None = None
    retryable: bool = False


class WireGrepLinePayload(BaseModel):
    """One serialized matched line inside a ``GrepHit`` wire row."""

    model_config = ConfigDict(extra="allow")

    number: int
    start: int
    end: int
    content: str


class WireSearchRegionPayload(BaseModel):
    """One serialized matched region inside a ``SearchHit`` wire row."""

    model_config = ConfigDict(extra="allow")

    start: int
    end: int
    score: float | None = None
    content: str | None = None
    preview: str | None = None
    preview_start: int | None = None
    preview_end: int | None = None


class WireRowPayload(BaseModel):
    """Unified byte-free wire row schema covering all six row models in :data:`~vfs.results.projection.ROW_TYPES`."""

    model_config = ConfigDict(extra="allow")

    path: str
    kind: Literal["file", "directory"] | None = None
    content: str | None = None
    data: None = None
    source: str | None = None
    render_status: (
        Literal[
            "pending",
            "ok",
            "truncated",
            "partial",
            "empty",
            "unsupported",
            "unavailable",
            "encrypted",
            "corrupt",
            "failed",
        ]
        | None
    ) = None
    content_hash: str | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    range_start: int | None = None
    range_length: int | None = None
    executable: bool | None = None
    version: int | None = None
    vid: str | None = None
    can_read: bool | None = None
    can_write: bool | None = None
    created_at: str | None = None
    updated_at: str | None = None
    deleted_at: str | None = None
    status: Literal["created", "updated", "unchanged", "deleted", "destroyed"] | None = None
    lines: list[WireGrepLinePayload] | None = None
    count: int | None = None
    score: float | None = None
    regions: list[WireSearchRegionPayload] | None = None
    depth: int | None = None
    target: str | None = None
    type: str | None = None
    weight: float | None = None
    distance: float | None = None
    populated: list[_NonDataField] | None = None

    @field_validator("populated")
    @classmethod
    def _forbid_data_in_populated(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and "data" in value:
            msg = "wire rows must not mark 'data' in populated"
            raise ValueError(msg)
        return value


class WireEdgePayload(BaseModel):
    """One serialized :class:`~vfs.models.EdgeRow` inside a ``Graph`` wire payload."""

    model_config = ConfigDict(extra="allow")

    path: str | None = None
    source: str
    target: str
    type: str
    weight: float | None = None
    distance: float | None = None


class WireGrantPayload(BaseModel):
    """One serialized :class:`~vfs.results.Grant` inside a ``Grants`` wire payload."""

    model_config = ConfigDict(extra="allow")

    principal_id: str
    path_prefix: str
    level: str | None = None
    granted_by: str | None = None
    granted_at: str | None = None
    revision: int | None = None


class WireMembershipPayload(BaseModel):
    """One serialized :class:`~vfs.results.Membership` inside a ``Grants`` wire payload."""

    model_config = ConfigDict(extra="allow")

    principal_id: str
    group_id: str
    granted_by: str | None = None
    granted_at: str | None = None


class WireRelabelPayload(BaseModel):
    """Serialized :class:`~vfs.results.RelabelReport` inside a ``Grants`` wire payload."""

    model_config = ConfigDict(extra="allow")

    rows: int
    statements: int
    transactions: int


class WireRenderingPayload(BaseModel):
    """Serialized :class:`~vfs.results.maintenance.RenderingReport` inside a ``Maintenance`` wire payload."""

    model_config = ConfigDict(extra="allow")

    rendered: int = 0
    empty: int = 0
    unsupported: int = 0
    failed: int = 0
    cached: int = 0
    unrendered: int = 0


class WireEmbeddingPayload(BaseModel):
    """Serialized :class:`~vfs.results.maintenance.EmbeddingReport` inside a ``Maintenance`` wire payload."""

    model_config = ConfigDict(extra="allow")

    model: str
    embedded: int = 0
    cached: int = 0
    tokens: int = 0
    requests: int = 0
    truncated: int = 0
    unembedded: int = 0
    refused: int = 0


class ResultPayload(BaseModel):
    """Structured MCP ``outputSchema`` covering every byte-free answer envelope emitted by the wire adapter."""

    model_config = ConfigDict(extra="allow")

    success: bool
    ops: list[str]
    errors: list[WireErrorPayload]
    rows: list[WireRowPayload] | None = None
    next_after: str | None = None
    legs: dict[str, Any] | None = None
    lexical_stats: dict[str, Any] | None = None
    nodes: list[WireRowPayload] | None = None
    edges: list[WireEdgePayload] | None = None
    grants: list[WireGrantPayload] | None = None
    members: list[WireMembershipPayload] | None = None
    relabel: WireRelabelPayload | None = None
    rendering: WireRenderingPayload | None = None
    embedding: WireEmbeddingPayload | None = None
    stdout: str | None = None
    stderr: str | None = None
    exit_code: int | None = Field(default=None, ge=0, le=255)
    statuses: list[list[int]] | None = None
    fuel_used: int | None = None


_CACHED_OUTPUT_SCHEMA: Final[dict[str, Any]] = ResultPayload.model_json_schema()


# ---------------------------------------------------------------------------
# Schema projection, descriptions, annotations, and tool descriptors
# ---------------------------------------------------------------------------


def input_schema(op: Op) -> dict[str, Any]:
    """Return a fresh portable JSON Schema ``inputSchema`` for eligible verb *op* from :data:`~vfs.params.PARAMS`."""
    _require_agent_op(op)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for spec in PARAMS[op]:
        if spec.name in WITHHELD or spec.kind == "authority":
            continue
        properties[spec.name] = _param_schema(spec)
        if spec.required:
            required.append(spec.name)
    schema: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


def output_schema(op: Op | Literal["cli"], *, revision: str) -> dict[str, Any] | None:
    """Return a fresh ``outputSchema`` for *op* on structured revisions, or ``None`` on text-only revisions."""
    if op != "cli":
        _require_agent_op(op)
    _require_known_revision(revision)
    if revision not in STRUCTURED_REVISIONS:
        return None
    return copy.deepcopy(_CACHED_OUTPUT_SCHEMA)


def tool_description(op: Op) -> str:
    """Return the MCP tool description for eligible verb *op*."""
    _require_agent_op(op)
    return TOOL_DESCRIPTIONS[op]


def tool_annotations(op: Op, *, revision: str) -> mcp_types.ToolAnnotations | None:
    """Return revision-gated MCP ``ToolAnnotations`` for *op*, or ``None`` on ``2024-11-05``."""
    _require_agent_op(op)
    _require_known_revision(revision)
    if revision not in ANNOTATED_REVISIONS:
        return None
    if op in EXEC_OPS:
        return mcp_types.ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)
    return mcp_types.ToolAnnotations(
        read_only_hint=op in READ_OPS or op == "grants",
        destructive_hint=op in DESTRUCTIVE_OPS,
        open_world_hint=False,
    )


def tool_descriptor(op: Op, *, revision: str) -> mcp_types.Tool:
    """Build the complete :class:`mcp_types.Tool` descriptor for eligible verb *op* at *revision*."""
    _require_agent_op(op)
    _require_known_revision(revision)
    return mcp_types.Tool(
        name=op,
        description=tool_description(op),
        input_schema=input_schema(op),
        output_schema=output_schema(op, revision=revision),
        annotations=tool_annotations(op, revision=revision),
    )


def verb_tools(
    capabilities: Collection[str],
    *,
    revision: str,
    allowlist: Collection[str] | None = None,
) -> list[mcp_types.Tool]:
    """Return lexically ordered MCP tools for ``AGENT_OPS & capabilities`` (and optional *allowlist*) at *revision*."""
    _require_known_revision(revision)
    eligible = AGENT_OPS & set(capabilities)
    if allowlist is not None:
        eligible &= set(allowlist)
    return [tool_descriptor(op, revision=revision) for op in sorted(eligible)]


def fetch_columns(columns: frozenset[str] | None) -> frozenset[str] | None:
    """Widen *columns* with :data:`MEDIA_METADATA_COLUMNS` when ``"data"`` is asked, without adding ``"content"``."""
    if columns is not None and "data" in columns:
        return columns | MEDIA_METADATA_COLUMNS
    return columns


# ---------------------------------------------------------------------------
# Strict wire argument validation and coercion (call_args)
# ---------------------------------------------------------------------------


def call_args(op: Op, arguments: Mapping[str, Any] | None) -> dict[str, Any] | Outcome:
    """Strictly validate MCP JSON *arguments* for *op*, returning router kwargs or a bounded ``vfs.invalid`` refusal."""
    _require_agent_op(op)
    if arguments is None:
        raw_args: Mapping[str, Any] = {}
    elif isinstance(arguments, Mapping):
        raw_args = arguments
    else:
        return _invalid(op, f"{op}: arguments must be a JSON object")

    projected = {spec.name: spec for spec in PARAMS[op] if spec.name not in WITHHELD and spec.kind != "authority"}
    for key in raw_args:
        if key not in projected:
            if key in WITHHELD:
                return _invalid(op, f"{op}: parameter '{key}' is supplied by the server and not accepted on the wire")
            return _invalid(op, f"{op}: unknown parameter '{key}'")

    kwargs: dict[str, Any] = {}
    for name, spec in projected.items():
        if name not in raw_args:
            if spec.required:
                return _invalid(op, f"{op}.{name}: missing required parameter")
            continue
        value = raw_args[name]
        if value is None:
            if spec.required or not spec.nullable:
                return _invalid(op, f"{op}.{name}: null is not allowed")
            kwargs[name] = None
            continue
        parsed, error = _parse_param(op, spec, value)
        if error is not None:
            return _invalid(op, error)
        kwargs[name] = parsed
    return kwargs


# ---------------------------------------------------------------------------
# Internal schema builders
# ---------------------------------------------------------------------------


def _require_agent_op(op: str) -> None:
    if op not in AGENT_OPS:
        msg = f"op {op!r} is not an eligible MCP agent verb"
        raise ValueError(msg)


def _require_known_revision(revision: str) -> None:
    if revision not in _KNOWN_REVISIONS:
        msg = f"unknown MCP protocol revision {revision!r}: expected one of {sorted(_KNOWN_REVISIONS)}"
        raise ValueError(msg)


def _param_schema(spec: ParamSpec) -> dict[str, Any]:
    schema = _kind_schema(spec)
    nullable = spec.nullable and not spec.required
    if nullable:
        base_type = schema["type"]
        schema["type"] = [base_type, "null"]
        if "enum" in schema:
            schema["enum"] = [*schema["enum"], None]
    if spec.doc:
        schema["description"] = spec.doc
    if spec.default is not None:
        if isinstance(spec.default, tuple):
            schema["default"] = list(spec.default)
        elif isinstance(spec.default, (bool, int, str)):
            schema["default"] = spec.default
    return schema


def _kind_schema(spec: ParamSpec) -> dict[str, Any]:
    builder = _KIND_SCHEMAS.get(spec.kind)
    if builder is None:
        msg = f"unsupported parameter kind {spec.kind!r}"
        raise ValueError(msg)
    return builder(spec)


def _schema_path(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "string"}


def _schema_str(spec: ParamSpec) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "string"}
    if spec.choices is not None:
        out["enum"] = sorted(spec.choices)
    return out


def _schema_bytes(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "string", "contentEncoding": "base64"}


def _schema_int(spec: ParamSpec) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "integer"}
    if spec.minimum is not None:
        out["minimum"] = spec.minimum
    if spec.maximum is not None:
        out["maximum"] = spec.maximum
    return out


def _schema_bool(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "boolean"}


def _schema_dict(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "object"}


def _schema_vid(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "string", "pattern": _VID_PATTERN}


def _schema_vids(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": {"type": "string", "pattern": _VID_PATTERN}}


def _schema_str_seq(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}}


def _schema_str_set(spec: ParamSpec) -> dict[str, Any]:
    items: dict[str, Any] = {"type": "string", **({"enum": sorted(ROW_FIELDS)} if spec.name == "columns" else {})}
    return {"type": "array", "uniqueItems": True, "items": items}


def _schema_str_map(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": {"type": "string"}}


def _schema_range(spec: ParamSpec) -> dict[str, Any]:
    lo = 0 if spec.minimum is None else spec.minimum
    hi = INT_CEILING if spec.maximum is None else spec.maximum
    return {
        "type": "array",
        "items": {"type": "integer", "minimum": lo, "maximum": hi},
        "minItems": 2,
        "maxItems": 2,
    }


def _schema_request_key(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "string",
        "minLength": 1,
        "maxLength": MAX_REQUEST_KEY_LENGTH,
        "pattern": _REQUEST_KEY_PATTERN,
    }


def _schema_entries(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Canonical target file path."},
                "content": {
                    "type": ["string", "null"],
                    "description": "UTF-8 text body (mutually exclusive with data).",
                },
                "data": {
                    "type": ["string", "null"],
                    "contentEncoding": "base64",
                    "description": "Standard padded base64 binary body (mutually exclusive with content).",
                },
                "executable": {
                    "type": ["boolean", "null"],
                    "description": "Optional executable bit for this entry.",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    }


def _schema_edits(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "old": {"type": "string", "description": "Exact substring to find."},
                "new": {"type": "string", "description": "Replacement substring."},
                "replace_all": {
                    "type": "boolean",
                    "default": False,
                    "description": "Replace every occurrence rather than requiring a unique match.",
                },
            },
            "required": ["old", "new"],
            "additionalProperties": False,
        },
    }


def _schema_pairs(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "src": {"type": "string", "description": "Source path."},
                "dest": {"type": "string", "description": "Destination path."},
            },
            "required": ["src", "dest"],
            "additionalProperties": False,
        },
    }


def _schema_edges(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Source entry path."},
                "target": {"type": "string", "description": "Target entry path."},
                "edge_type": {"type": "string", "description": "Relationship label."},
                "weight": {"type": ["number", "null"], "description": "Optional edge weight."},
                "distance": {"type": ["number", "null"], "description": "Optional edge distance."},
            },
            "required": ["source", "target", "edge_type"],
            "additionalProperties": False,
        },
    }


def _schema_withheld(spec: ParamSpec) -> dict[str, Any]:
    msg = f"parameter kind {spec.kind!r} is withheld from the wire"
    raise ValueError(msg)


_KIND_SCHEMAS: Final[dict[ParamKind, Callable[[ParamSpec], dict[str, Any]]]] = {
    "path": _schema_path,
    "str": _schema_str,
    "bytes": _schema_bytes,
    "int": _schema_int,
    "bool": _schema_bool,
    "dict": _schema_dict,
    "vid": _schema_vid,
    "vids": _schema_vids,
    "str_seq": _schema_str_seq,
    "str_set": _schema_str_set,
    "str_map": _schema_str_map,
    "path_seq": _schema_str_seq,
    "entries": _schema_entries,
    "edits": _schema_edits,
    "pairs": _schema_pairs,
    "edges": _schema_edges,
    "authority": _schema_withheld,
    "range": _schema_range,
    "request_key": _schema_request_key,
}
_require_all_param_kinds("vfs.mcp.schemas._KIND_SCHEMAS", _KIND_SCHEMAS)


# ---------------------------------------------------------------------------
# Internal argument validators
# ---------------------------------------------------------------------------


def _invalid(op: Op, detail: str) -> Outcome:
    bounded = detail if len(detail) <= _MAX_DETAIL_CHARS else detail[: _MAX_DETAIL_CHARS - 1] + "…"
    answer = refused(op, classified(ErrorKind.invalid, detail=bounded))
    return run_of(answer) if op == "exec" else answer


def _decode_wire_base64(label: str, value: Any) -> tuple[bytes | None, str | None]:
    if not isinstance(value, str):
        return None, f"{label}: must be a base64 string"
    decoded, err, _ = _decode_strict_base64(value, alphabet="standard", subject="standard")
    if decoded is None:
        return None, f"{label}: {err or 'must be valid padded standard base64'}"
    return decoded, None


def _parse_param(op: Op, spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    parser = _KIND_PARSERS.get(spec.kind)
    if parser is None:
        msg = f"unsupported parameter kind {spec.kind!r}"
        raise ValueError(msg)
    return parser(f"{op}.{spec.name}", spec, value)


def _parse_str(label: str, spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, str):
        return None, f"{label}: must be a string"
    if spec.choices is not None and value not in spec.choices:
        return None, f"{label}: must be one of {sorted(spec.choices)}"
    return value, None


def _parse_bytes(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    return _decode_wire_base64(label, value)


def _parse_int(label: str, spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if type(value) is not int:
        return None, f"{label}: must be an integer"
    if spec.minimum is not None and value < spec.minimum:
        return None, f"{label}: must be >= {spec.minimum}"
    if spec.maximum is not None and value > spec.maximum:
        return None, f"{label}: must be <= {spec.maximum}"
    return value, None


def _parse_bool(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, bool):
        return None, f"{label}: must be a boolean"
    return value, None


def _parse_dict(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, dict):
        return None, f"{label}: must be an object"
    return dict(value), None


def _parse_vid(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, str) or (value != ABSENT and not is_vid(value)):
        return None, f"{label}: must be a 20-hex vid or '{ABSENT}'"
    return value, None


def _parse_vids(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, Mapping):
        return None, f"{label}: must be an object mapping paths to vids"
    out_vids: dict[str, str] = {}
    for k, v in value.items():
        if not isinstance(k, str):
            return None, f"{label}: keys must be strings"
        if not isinstance(v, str) or (v != ABSENT and not is_vid(v)):
            return None, f"{label}[{k!r}]: must be a 20-hex vid or '{ABSENT}'"
        out_vids[k] = v
    return out_vids, None


def _parse_str_seq(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of strings"
    for idx, item in enumerate(value):
        if not isinstance(item, str):
            return None, f"{label}[{idx}]: must be a string"
    return tuple(value), None


def _parse_str_set(label: str, spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of unique strings"
    seen: set[str] = set()
    for idx, item in enumerate(value):
        if not isinstance(item, str):
            return None, f"{label}[{idx}]: must be a string"
        if item in seen:
            return None, f"{label}[{idx}]: duplicate value {item!r}"
        if spec.name == "columns" and item not in ROW_FIELDS:
            return None, f"{label}[{idx}]: unknown column {item!r}"
        seen.add(item)
    return frozenset(seen), None


def _parse_str_map(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, Mapping):
        return None, f"{label}: must be an object mapping strings to strings"
    out_map: dict[str, str] = {}
    for k, v in value.items():
        if not isinstance(k, str) or not isinstance(v, str):
            return None, f"{label}: keys and values must be strings"
        out_map[k] = v
    return out_map, None


def _parse_request_key(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    violation = request_key_violation(value)
    if violation is not None:
        return None, f"{label}: {violation}"
    return value, None


def _parse_withheld(_label: str, spec: ParamSpec, _value: Any) -> tuple[Any, str | None]:
    msg = f"parameter kind {spec.kind!r} is withheld from the wire"
    raise ValueError(msg)


def _parse_range(label: str, spec: ParamSpec, value: Any) -> tuple[ByteRange | None, str | None]:
    if not isinstance(value, list) or len(value) != 2:
        return None, f"{label}: must be a 2-element [offset, length] integer array"
    lo = 0 if spec.minimum is None else spec.minimum
    hi = INT_CEILING if spec.maximum is None else spec.maximum
    offset, length = value
    if type(offset) is not int or type(length) is not int:
        return None, f"{label}: offset and length must be integers"
    if offset < lo or offset > hi or length < lo or length > hi:
        return None, f"{label}: values must be between {lo} and {hi}"
    return ByteRange(offset, length), None


def _parse_entries(label: str, _spec: ParamSpec, value: Any) -> tuple[list[Entry] | None, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of entry objects"
    out: list[Entry] = []
    for idx, item in enumerate(value):
        item_label = f"{label}[{idx}]"
        if not isinstance(item, Mapping):
            return None, f"{item_label}: must be an object"
        extra = [k for k in item if k not in _ENTRY_WIRE_KEYS]
        if extra:
            return None, f"{item_label}: unexpected field {extra[0]!r}"
        path = item.get("path")
        if not isinstance(path, str):
            return None, f"{item_label}.path: must be a string"
        content = item.get("content")
        raw_data = item.get("data")
        has_content = content is not None
        has_data = raw_data is not None
        if has_content == has_data:
            return None, f"{item_label}: must specify exactly one of content or data"
        executable = item.get("executable")
        if executable is not None and not isinstance(executable, bool):
            return None, f"{item_label}.executable: must be a boolean or null"
        entry_kwargs: dict[str, Any] = {"path": path}
        if has_content:
            if not isinstance(content, str):
                return None, f"{item_label}.content: must be a string"
            entry_kwargs["content"] = content
        else:
            decoded, err = _decode_wire_base64(f"{item_label}.data", raw_data)
            if err is not None:
                return None, err
            entry_kwargs["data"] = decoded
        if executable is not None:
            entry_kwargs["executable"] = executable
        try:
            out.append(Entry(**entry_kwargs))
        except ValidationError as exc:
            return None, f"{item_label}: {validation_message(exc)}"
    return out, None


def _parse_edits(label: str, _spec: ParamSpec, value: Any) -> tuple[list[EditOperation] | None, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of edit objects"
    out: list[EditOperation] = []
    for idx, item in enumerate(value):
        item_label = f"{label}[{idx}]"
        if not isinstance(item, Mapping):
            return None, f"{item_label}: must be an object"
        extra = [k for k in item if k not in _EDIT_WIRE_KEYS]
        if extra:
            return None, f"{item_label}: unexpected field {extra[0]!r}"
        old = item.get("old")
        new = item.get("new")
        if not isinstance(old, str):
            return None, f"{item_label}.old: must be a string"
        if not isinstance(new, str):
            return None, f"{item_label}.new: must be a string"
        replace_all = item.get("replace_all", False)
        if not isinstance(replace_all, bool):
            return None, f"{item_label}.replace_all: must be a boolean"
        out.append(EditOperation(old=old, new=new, replace_all=replace_all))
    return out, None


def _parse_pairs(label: str, _spec: ParamSpec, value: Any) -> tuple[list[TwoPathOperation] | None, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of pair objects"
    out: list[TwoPathOperation] = []
    for idx, item in enumerate(value):
        item_label = f"{label}[{idx}]"
        if not isinstance(item, Mapping):
            return None, f"{item_label}: must be an object"
        extra = [k for k in item if k not in _PAIR_WIRE_KEYS]
        if extra:
            return None, f"{item_label}: unexpected field {extra[0]!r}"
        src = item.get("src")
        dest = item.get("dest")
        if not isinstance(src, str) or not isinstance(dest, str):
            return None, f"{item_label}: src and dest must be strings"
        out.append(TwoPathOperation(src=src, dest=dest))
    return out, None


def _parse_optional_finite_number(label: str, value: Any) -> tuple[float | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, f"{label}: must be a finite number or null"
    try:
        num = float(value)
    except OverflowError:
        return None, f"{label}: must be a finite number or null"
    if not math.isfinite(num):
        return None, f"{label}: must be a finite number or null"
    return num, None


def _parse_edges(label: str, _spec: ParamSpec, value: Any) -> tuple[list[Edge] | None, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of edge objects"
    out: list[Edge] = []
    for idx, item in enumerate(value):
        item_label = f"{label}[{idx}]"
        if not isinstance(item, Mapping):
            return None, f"{item_label}: must be an object"
        extra = [k for k in item if k not in _EDGE_WIRE_KEYS]
        if extra:
            return None, f"{item_label}: unexpected field {extra[0]!r}"
        source = item.get("source")
        target = item.get("target")
        edge_type = item.get("edge_type")
        if not isinstance(source, str) or not isinstance(target, str) or not isinstance(edge_type, str):
            return None, f"{item_label}: source, target, and edge_type must be strings"
        weight, w_err = _parse_optional_finite_number(f"{item_label}.weight", item.get("weight"))
        if w_err is not None:
            return None, w_err
        distance, d_err = _parse_optional_finite_number(f"{item_label}.distance", item.get("distance"))
        if d_err is not None:
            return None, d_err
        try:
            out.append(Edge(source=source, target=target, edge_type=edge_type, weight=weight, distance=distance))
        except ValidationError as exc:
            return None, f"{item_label}: {validation_message(exc)}"
    return out, None


_KIND_PARSERS: Final[dict[ParamKind, Callable[[str, ParamSpec, Any], tuple[Any, str | None]]]] = {
    "path": _parse_str,
    "str": _parse_str,
    "bytes": _parse_bytes,
    "int": _parse_int,
    "bool": _parse_bool,
    "dict": _parse_dict,
    "vid": _parse_vid,
    "vids": _parse_vids,
    "str_seq": _parse_str_seq,
    "str_set": _parse_str_set,
    "str_map": _parse_str_map,
    "path_seq": _parse_str_seq,
    "entries": _parse_entries,
    "edits": _parse_edits,
    "pairs": _parse_pairs,
    "edges": _parse_edges,
    "authority": _parse_withheld,
    "range": _parse_range,
    "request_key": _parse_request_key,
}
_require_all_param_kinds("vfs.mcp.schemas._KIND_PARSERS", _KIND_PARSERS)
