"""MCP tool descriptors, portable JSON schemas, strict argument projection, and annotations.

Every eligible verb in :data:`~vfs.ops.AGENT_OPS` (never developer-plane verbs
and never ``cli``) is projected from :data:`~vfs.params.PARAMS` into a closed,
portable JSON Schema ``inputSchema`` with zero ``$defs``/``$ref``, zero
``prefixItems``, zero top-level or nested ``oneOf``/``anyOf``/``allOf``
combinators, and zero withheld identity/provenance fields (:data:`WITHHELD`).

:func:`verb_tools` intersects :data:`~vfs.ops.AGENT_OPS` with the served
filesystem's declared capabilities (and optional host allowlist) in lexical
order, gating ``outputSchema`` (derived from :data:`~vfs.results.ANSWERS` and
:data:`~vfs.results.projection.ROW_TYPES`, enforcing byte-free rows on the
wire) to :data:`~vfs.mcp.reply.STRUCTURED_REVISIONS` and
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
import functools
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any, Final, Literal, NamedTuple

from pydantic import BaseModel, ValidationError

try:
    import mcp_types
except ImportError as exc:
    msg = "vfs.mcp.schemas needs the 'mcp-types' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.mcp.reply import STRUCTURED_REVISIONS, Revision, revision_of
from vfs.mcp.strict_base64 import decode_strict_base64
from vfs.models import Edge, Entry
from vfs.ops import AGENT_OPS, DESTRUCTIVE_OPS, EXEC_OPS, READ_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import INT_CEILING, PARAMS, ParamKind, ParamSpec, require_all_param_kinds
from vfs.paths import Path, resolve_path
from vfs.result_errors import ErrorKind, classified
from vfs.results import ANSWERS, Outcome, refused
from vfs.results.envelope import validation_message
from vfs.results.execution import run_of
from vfs.results.projection import ROW_FIELDS, ROW_TYPES
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import MAX_REQUEST_KEY_LENGTH, request_key_violation
from vfs.vid import ABSENT, VID_LENGTH, is_vid, version_key_violation

ANNOTATED_REVISIONS: Final[frozenset[Revision]] = frozenset({"2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"})
"""MCP protocol revisions whose ``Tool`` definition carries ``annotations`` (``2024-11-05`` has none)."""

WITHHELD: Final[frozenset[str]] = frozenset({"authority", "provenance"})
"""Parameter names never exposed in ``inputSchema`` and always refused by :func:`call_args`."""

MEDIA_METADATA_COLUMNS: Final[frozenset[str]] = frozenset(
    {"path", "kind", "source", "mime_type", "size_bytes", "version", "vid", "updated_at"}
)
"""Metadata columns fetched alongside ``data`` so media blocks and resource links stay complete."""

WIRE_MAX_RAW_BYTES: Final[int] = 4 << 20
"""Maximum decoded binary or cumulative batch entry payload size accepted on the MCP wire (4 MiB).

Matches the HTTP transport's 4 MiB request body limit so base64 decoding and batch write parsing
cannot amplify a single wire call past the transport byte budget.
"""

WIRE_MAX_BATCH_ITEMS: Final[int] = 1_000
"""Maximum number of items in any array or map parameter accepted on the MCP wire (1,000)."""


class RawWireEntry(NamedTuple):
    """A wire-validated ``write.entries`` item before ``Entry`` construction and SHA-256 measurement."""

    path: Path
    content: str | None
    data: bytes | None
    executable: bool | None
    byte_size: int


def materialize_wire_entry(raw: RawWireEntry) -> Entry:
    """Build one validated :class:`Entry` from a wire-checked :class:`RawWireEntry`."""
    kwargs: dict[str, Any] = {"path": raw.path}
    if raw.content is not None:
        kwargs["content"] = raw.content
    else:
        kwargs["data"] = raw.data
    if raw.executable is not None:
        kwargs["executable"] = raw.executable
    return Entry(**kwargs)


_VID_PATTERN: Final[str] = rf"^(?:[0-9a-f]{{{VID_LENGTH}}}|{ABSENT})$"
_VERSION_KEY_PATTERN: Final[str] = rf"^[1-9][0-9]*\.[0-9a-f]{{{VID_LENGTH}}}$"
_REQUEST_KEY_PATTERN: Final[str] = r"^[!-~]+$"
_MAX_DETAIL_CHARS: Final[int] = 256

_ENTRY_WIRE_KEYS: Final[frozenset[str]] = frozenset({"path", "content", "data", "executable"})
_EDIT_WIRE_KEYS: Final[frozenset[str]] = frozenset({"old", "new", "replace_all"})
_PAIR_WIRE_KEYS: Final[frozenset[str]] = frozenset({"src", "dest"})
_EDGE_WIRE_KEYS: Final[frozenset[str]] = frozenset({"source", "target", "edge_type", "weight", "distance"})

TOOL_DESCRIPTIONS: Final[dict[Op, str]] = {
    "chmod": "Set or clear the executable bit on one file (`path`) or a batch of files (`paths`).",
    "copy": (
        "Copy a file (`src` to `dest`) or a batch of source/destination `copies`, optionally replacing an occupied "
        "file (`replace=True`) with `if_vid`/`if_dest_vid` preconditions."
    ),
    "delete": (
        "Soft-delete a path (`path`) or batch of `paths` into trash, optionally guarded by `if_vid` or `if_vids` "
        "and keyed with `request_key`."
    ),
    "edit": (
        "Apply ordered search-and-replace `edits` to a text file at `path`, optionally guarded by `if_vid` and "
        "keyed with `request_key`."
    ),
    "exec": (
        "Run the thing at `path`: a tool listed under `/bin`, a connected server's tool under `/mcp/<server>/tools`, "
        "or a stored file that carries the executable bit. `ls /bin` lists the tools and `ls /mcp` the servers, and "
        "`read` of a tool's path is its manual. `args` are the words handed to it; "
        "`arguments` is one object for a tool, in place of words. Output past the reply is cut and not saved: "
        "narrow it with head, tail or sed -n, or redirect it to a file."
    ),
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
        "Move or rename a path (`src` to `dest`) or a batch of `moves`, optionally replacing an occupied file "
        "(`replace=True`), guarded by `if_vid`/`if_dest_vid`, and keyed with `request_key`."
    ),
    "read": (
        "Read one file (`path`) or a batch of `paths`, optionally selecting a byte `range` (`[offset, length]`), "
        "a prior `version`, hash verification (`verify`), or projected `columns`."
    ),
    "restore": (
        "Restore a soft-deleted path (`path`) or batch of `paths` from trash (optionally to a new path `to` with "
        "`parents`), guarded by `if_vid` or `if_vids` and keyed with `request_key`."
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
    "versions": (
        "List body-start versions newest first for one file (`path`) or a batch of `paths`, with optional `after` "
        "version key and per-file `limit`."
    ),
    "write": (
        "Create, overwrite, or `append` to a file (`path` with `content` or base64 `data`), or write a batch of "
        "`entries`, optionally guarded by `if_vid`/`if_vids` and keyed with `request_key`."
    ),
}
"""Concise MCP tool descriptions for every eligible verb in :data:`~vfs.ops.AGENT_OPS`."""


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


def output_schema(op: Op | Literal["cli"], *, revision: Revision) -> dict[str, Any] | None:
    """Return a fresh ``outputSchema`` for *op* on structured revisions, or ``None`` on text-only revisions."""
    if op != "cli":
        _require_agent_op(op)
    revision_of(revision)
    if revision not in STRUCTURED_REVISIONS:
        return None
    return copy.deepcopy(_wire_output_schema())


def tool_description(op: Op) -> str:
    """Return the MCP tool description for eligible verb *op*."""
    _require_agent_op(op)
    return TOOL_DESCRIPTIONS[op]


def tool_annotations(op: Op, *, revision: Revision) -> mcp_types.ToolAnnotations | None:
    """Return revision-gated MCP ``ToolAnnotations`` for *op*, or ``None`` on ``2024-11-05``."""
    _require_agent_op(op)
    revision_of(revision)
    if revision not in ANNOTATED_REVISIONS:
        return None
    if op in EXEC_OPS:
        return mcp_types.ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)
    return mcp_types.ToolAnnotations(
        read_only_hint=op in READ_OPS or op == "grants",
        destructive_hint=op in DESTRUCTIVE_OPS,
        open_world_hint=False,
    )


def tool_descriptor(op: Op, *, revision: Revision) -> mcp_types.Tool:
    """Build the complete :class:`mcp_types.Tool` descriptor for eligible verb *op* at *revision*."""
    _require_agent_op(op)
    revision_of(revision)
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
    revision: Revision,
    allowlist: Collection[str] | None = None,
) -> list[mcp_types.Tool]:
    """Return lexically ordered MCP tools for ``AGENT_OPS & capabilities`` (and optional *allowlist*) at *revision*."""
    revision_of(revision)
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


def call_args(op: Op, arguments: Mapping[str, Any] | None, *, defer_entries: bool = False) -> dict[str, Any] | Outcome:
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
        if defer_entries and spec.kind == "entries":
            parsed, error = _parse_raw_entries(f"{op}.{spec.name}", value)
        else:
            parsed, error = _parse_param(op, spec, value)
        if error is not None:
            return _invalid(op, error)
        kwargs[name] = parsed
    return kwargs


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _require_agent_op(op: str) -> None:
    if op not in AGENT_OPS:
        msg = f"op {op!r} is not an eligible MCP agent verb"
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
    return {"type": "object", "maxProperties": WIRE_MAX_BATCH_ITEMS}


def _schema_vid(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "string", "pattern": _VID_PATTERN}


def _schema_vids(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "object",
        "maxProperties": WIRE_MAX_BATCH_ITEMS,
        "additionalProperties": {"type": "string", "pattern": _VID_PATTERN},
    }


def _schema_str_seq(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "array", "maxItems": WIRE_MAX_BATCH_ITEMS, "items": {"type": "string"}}


def _schema_str_set(spec: ParamSpec) -> dict[str, Any]:
    items: dict[str, Any] = {"type": "string", **({"enum": sorted(ROW_FIELDS)} if spec.name == "columns" else {})}
    return {"type": "array", "maxItems": WIRE_MAX_BATCH_ITEMS, "uniqueItems": True, "items": items}


def _schema_str_map(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "object", "maxProperties": WIRE_MAX_BATCH_ITEMS, "additionalProperties": {"type": "string"}}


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


def _schema_version_key(_spec: ParamSpec) -> dict[str, Any]:
    return {"type": "string", "pattern": _VERSION_KEY_PATTERN}


def _schema_entries(_spec: ParamSpec) -> dict[str, Any]:
    return {
        "type": "array",
        "maxItems": WIRE_MAX_BATCH_ITEMS,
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
        "maxItems": WIRE_MAX_BATCH_ITEMS,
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
        "maxItems": WIRE_MAX_BATCH_ITEMS,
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
        "maxItems": WIRE_MAX_BATCH_ITEMS,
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


@functools.cache
def _wire_output_schema() -> dict[str, Any]:
    """The one ``outputSchema`` every tool advertises, derived once from the answer and row models."""
    return _build_output_schema(tuple(dict.fromkeys(ANSWERS.values())), ROW_TYPES)


def _strip_schema_noise(node: Any) -> Any:
    """Drop verbose ``title``/``description`` metadata and allow peer extra fields on wire objects."""
    if isinstance(node, list):
        return [_strip_schema_noise(item) for item in node]
    if not isinstance(node, dict):
        return node
    cleaned = {k: _strip_schema_noise(v) for k, v in node.items() if k not in ("title", "description", "default")}
    if cleaned.get("type") == "object" and "properties" in cleaned and "additionalProperties" not in cleaned:
        cleaned["additionalProperties"] = True
    return cleaned


def _nullable_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Ensure JSON ``null`` is accepted by *schema*."""
    if "anyOf" in schema:
        branches = list(schema["anyOf"])
        if {"type": "null"} not in branches:
            branches.append({"type": "null"})
        return {**schema, "anyOf": branches}
    return {"anyOf": [schema, {"type": "null"}]}


def _non_null_branches(schema: dict[str, Any]) -> list[dict[str, Any]]:
    if "anyOf" in schema:
        return [b for b in schema["anyOf"] if b != {"type": "null"}]
    return [] if schema == {"type": "null"} else [schema]


def _merge_row_property(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Merge a row property schema shared by two row models, widening enum+string to string."""
    branches = _non_null_branches(existing)
    for branch in _non_null_branches(incoming):
        if branch not in branches:
            branches.append(branch)
    if {"type": "string"} in branches:
        branches = [b for b in branches if not (b.get("type") == "string" and "enum" in b)]
    merged: dict[str, Any] = branches[0] if len(branches) == 1 else {"anyOf": branches}
    return _nullable_schema(merged)


def _build_wire_row_schema(row_models: Sequence[type[BaseModel]], defs: dict[str, Any]) -> dict[str, Any]:
    """Derive the unified byte-free ``WireRow`` definition from every row model's JSON schema."""
    row_props: dict[str, Any] = {}
    for row_cls in row_models:
        raw = row_cls.model_json_schema(mode="serialization")
        for def_name, def_schema in raw.get("$defs", {}).items():
            if def_name not in defs:
                defs[def_name] = _strip_schema_noise(def_schema)
        for name, prop in raw.get("properties", {}).items():
            cleaned = _strip_schema_noise(prop)
            if name in row_props:
                row_props[name] = _merge_row_property(row_props[name], cleaned)
            else:
                row_props[name] = cleaned if name == "path" else _nullable_schema(cleaned)
    # Wire transformation: raw bytes never travel inside structuredContent rows.
    row_props["data"] = {"type": "null"}
    row_props["populated"] = _nullable_schema({"type": "array", "items": {"type": "string", "not": {"const": "data"}}})
    return {
        "type": "object",
        "properties": row_props,
        "required": ["path"],
        "additionalProperties": True,
    }


def _build_output_schema(
    answer_models: Sequence[type[BaseModel]],
    row_models: Sequence[type[BaseModel]],
) -> dict[str, Any]:
    """Derive the unified MCP ``outputSchema`` directly from *answer_models* and *row_models*."""
    defs: dict[str, Any] = {}
    row_names = {cls.__name__ for cls in row_models}
    defs["WireRow"] = _build_wire_row_schema(row_models, defs)
    top_props: dict[str, Any] = {"success": {"type": "boolean"}}
    for ans_cls in answer_models:
        raw = ans_cls.model_json_schema(mode="serialization")
        for def_name, def_schema in raw.get("$defs", {}).items():
            if def_name not in row_names and def_name not in defs:
                defs[def_name] = _strip_schema_noise(def_schema)
        for name, prop in raw.get("properties", {}).items():
            if name in top_props:
                continue
            cleaned = _strip_schema_noise(prop)
            if name in ("rows", "nodes"):
                top_props[name] = _nullable_schema({"type": "array", "items": {"$ref": "#/$defs/WireRow"}})
            elif name in ("ops", "errors"):
                top_props[name] = cleaned
            else:
                top_props[name] = _nullable_schema(cleaned)
    return {
        "$defs": defs,
        "type": "object",
        "properties": top_props,
        "required": ["success", "ops", "errors"],
        "additionalProperties": True,
    }


def _invalid(op: Op, detail: str) -> Outcome:
    bounded = detail if len(detail) <= _MAX_DETAIL_CHARS else detail[: _MAX_DETAIL_CHARS - 1] + "…"
    answer = refused(op, classified(ErrorKind.invalid, detail=bounded))
    return run_of(answer) if op == "exec" else answer


def _decode_wire_base64(label: str, value: Any, *, max_raw_bytes: int | None = None) -> tuple[bytes | None, str | None]:
    if not isinstance(value, str):
        return None, f"{label}: must be a base64 string"
    limit = WIRE_MAX_RAW_BYTES if max_raw_bytes is None else max_raw_bytes
    decoded, err, _ = decode_strict_base64(value, alphabet="standard", max_raw_bytes=limit, subject="standard")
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


def _item_cap_error(label: str, size: int) -> str | None:
    if size > WIRE_MAX_BATCH_ITEMS:
        return f"{label}: exceeds {WIRE_MAX_BATCH_ITEMS}-item wire limit"
    return None


def _parse_dict(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, dict):
        return None, f"{label}: must be an object"
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
    return dict(value), None


def _parse_vid(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, str) or (value != ABSENT and not is_vid(value)):
        return None, f"{label}: must be a 20-hex vid or '{ABSENT}'"
    return value, None


def _parse_vids(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, Mapping):
        return None, f"{label}: must be an object mapping paths to vids"
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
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
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
    for idx, item in enumerate(value):
        if not isinstance(item, str):
            return None, f"{label}[{idx}]: must be a string"
    return tuple(value), None


def _parse_str_set(label: str, spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of unique strings"
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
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
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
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


def _parse_version_key(label: str, _spec: ParamSpec, value: Any) -> tuple[Any, str | None]:
    violation = version_key_violation(value)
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


def _parse_raw_entries(label: str, value: Any) -> tuple[tuple[RawWireEntry, ...] | None, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of entry objects"
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
    out: list[RawWireEntry] = []
    remaining = WIRE_MAX_RAW_BYTES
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
        resolved = resolve_path(path, mutation=True)
        if resolved.path is None:
            return None, f"{item_label}.path: {resolved.error or 'invalid path'}"
        content = item.get("content")
        raw_data = item.get("data")
        has_content = content is not None
        has_data = raw_data is not None
        if has_content == has_data:
            return None, f"{item_label}: must specify exactly one of content or data"
        executable = item.get("executable")
        if executable is not None and not isinstance(executable, bool):
            return None, f"{item_label}.executable: must be a boolean or null"
        if has_content:
            if not isinstance(content, str):
                return None, f"{item_label}.content: must be a string"
            if len(content) > remaining:
                return None, f"{item_label}.content: batch payload exceeds {WIRE_MAX_RAW_BYTES}-byte wire limit"
            try:
                encoded_len = len(content.encode("utf-8"))
            except UnicodeEncodeError:
                return None, f"{item_label}.content: must be valid UTF-8 text"
            if encoded_len > remaining:
                return None, f"{item_label}.content: batch payload exceeds {WIRE_MAX_RAW_BYTES}-byte wire limit"
            remaining -= encoded_len
            out.append(RawWireEntry(resolved.path, content, None, executable, encoded_len))
        else:
            decoded, err = _decode_wire_base64(f"{item_label}.data", raw_data, max_raw_bytes=remaining)
            if err is not None or decoded is None:
                return None, err or f"{item_label}.data: invalid base64"
            remaining -= len(decoded)
            out.append(RawWireEntry(resolved.path, None, decoded, executable, len(decoded)))
    return tuple(out), None


def _parse_entries(label: str, _spec: ParamSpec, value: Any) -> tuple[list[Entry] | None, str | None]:
    raw_entries, err = _parse_raw_entries(label, value)
    if err is not None or raw_entries is None:
        return None, err
    out: list[Entry] = []
    for idx, raw in enumerate(raw_entries):
        try:
            out.append(materialize_wire_entry(raw))
        except ValidationError as exc:
            return None, f"{label}[{idx}]: {validation_message(exc)}"
    return out, None


def _parse_edits(label: str, _spec: ParamSpec, value: Any) -> tuple[list[EditOperation] | None, str | None]:
    if not isinstance(value, list):
        return None, f"{label}: must be an array of edit objects"
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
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
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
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
    if (err := _item_cap_error(label, len(value))) is not None:
        return None, err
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


# The kind tables name the helpers above, so they close the module; each is checked complete on import.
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
    "version_key": _schema_version_key,
}
require_all_param_kinds("vfs.mcp.schemas._KIND_SCHEMAS", _KIND_SCHEMAS)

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
    "version_key": _parse_version_key,
}
require_all_param_kinds("vfs.mcp.schemas._KIND_PARSERS", _KIND_PARSERS)
