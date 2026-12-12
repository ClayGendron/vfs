"""Prototype input_schema(op), ResultPayload / output_schema(op, revision), and mcp_types wire checks across all 5 revisions."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

import mcp_types
from mcp_types.methods import serialize_server_result
from mcp_types.version import KNOWN_PROTOCOL_VERSIONS
from pydantic import BaseModel, ConfigDict, Field, field_validator

from vfs.mcp.adapter import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS
from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit, SearchRegion
from vfs.ops import ALL_OPS, DEVELOPER_OPS, EXEC_OPS, READ_OPS, Op
from vfs.params import INT_CEILING, PARAMS, ParamSpec
from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results import Grant, Grants, Graph, Maintenance, Membership, Outcome, Ranking, RelabelReport, Rows, Run
from vfs.results.maintenance import EmbeddingReport, RenderingReport
from vfs.results.projection import ROW_FIELDS
from vfs.storage.request_keys import MAX_REQUEST_KEY_LENGTH, _HIGHEST, _LOWEST
from vfs.vid import VID_LENGTH

AGENT_OPS: frozenset[Op] = ALL_OPS - DEVELOPER_OPS
DESTRUCTIVE_OPS: frozenset[Op] = frozenset({"delete", "destroy", "move", "write", "edit", "revoke", "rmedge"})
WITHHELD: frozenset[str] = frozenset({"authority", "provenance"})

_VID_PATTERN = f"^(?:[0-9a-f]{{{VID_LENGTH}}}|absent)$"
_REQUEST_KEY_PATTERN = f"^[{_LOWEST}-{_HIGHEST}]+$"
_SORTED_ROW_FIELDS: list[str] = sorted(ROW_FIELDS)
_WIRE_POPULATED_FIELDS: list[str] = sorted(ROW_FIELDS - {"data"})


def _nullable(schema: dict[str, Any], nullable: bool) -> dict[str, Any]:
    if not nullable:
        return schema
    out = dict(schema)
    t = out.get("type")
    if isinstance(t, str):
        out["type"] = [t, "null"]
    elif isinstance(t, list) and "null" not in t:
        out["type"] = [*t, "null"]
    if "enum" in out and None not in out["enum"]:
        out["enum"] = [*out["enum"], None]
    return out


def _param_schema(spec: ParamSpec) -> dict[str, Any]:
    kind = spec.kind
    nullable = spec.nullable and not spec.required
    schema: dict[str, Any]
    if kind == "path":
        schema = {"type": "string"}
    elif kind == "str":
        schema = {"type": "string"}
        if spec.choices is not None:
            schema["enum"] = sorted(spec.choices)
    elif kind == "bytes":
        schema = {"type": "string", "contentEncoding": "base64"}
    elif kind == "int":
        schema = {"type": "integer"}
        if spec.minimum is not None:
            schema["minimum"] = spec.minimum
        if spec.maximum is not None:
            schema["maximum"] = spec.maximum
    elif kind == "bool":
        schema = {"type": "boolean"}
    elif kind == "dict":
        schema = {"type": "object"}
    elif kind == "vid":
        schema = {"type": "string", "pattern": _VID_PATTERN}
    elif kind == "vids":
        schema = {"type": "object", "additionalProperties": {"type": "string", "pattern": _VID_PATTERN}}
    elif kind in ("str_seq", "path_seq"):
        schema = {"type": "array", "items": {"type": "string"}}
    elif kind == "str_set":
        item_schema: dict[str, Any] = {"type": "string"}
        if spec.name == "columns":
            item_schema["enum"] = _SORTED_ROW_FIELDS
        schema = {"type": "array", "uniqueItems": True, "items": item_schema}
    elif kind == "str_map":
        schema = {"type": "object", "additionalProperties": {"type": "string"}}
    elif kind == "range":
        min_v = 0 if spec.minimum is None else spec.minimum
        max_v = INT_CEILING if spec.maximum is None else spec.maximum
        schema = {
            "type": "array",
            "items": {"type": "integer", "minimum": min_v, "maximum": max_v},
            "minItems": 2,
            "maxItems": 2,
        }
    elif kind == "request_key":
        schema = {
            "type": "string",
            "minLength": 1,
            "maxLength": MAX_REQUEST_KEY_LENGTH,
            "pattern": _REQUEST_KEY_PATTERN,
        }
    elif kind == "entries":
        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "entry path"},
                    "content": {"type": ["string", "null"], "description": "UTF-8 text body (mutually exclusive with data)"},
                    "data": {
                        "type": ["string", "null"],
                        "contentEncoding": "base64",
                        "description": "standard RFC 4648 base64 bytes body (mutually exclusive with content)",
                    },
                    "executable": {
                        "type": ["boolean", "null"],
                        "description": "set or clear the file's executable bit; null keeps it",
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        }
    elif kind == "edits":
        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "old": {"type": "string", "description": "text to find"},
                    "new": {"type": "string", "description": "replacement text"},
                    "replace_all": {"type": "boolean", "default": False, "description": "replace every match of old"},
                },
                "required": ["old", "new"],
                "additionalProperties": False,
            },
        }
    elif kind == "pairs":
        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "src": {"type": "string", "description": "source path"},
                    "dest": {"type": "string", "description": "destination path"},
                },
                "required": ["src", "dest"],
                "additionalProperties": False,
            },
        }
    elif kind == "edges":
        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string", "description": "edge tail endpoint"},
                    "target": {"type": "string", "description": "edge head endpoint"},
                    "edge_type": {"type": "string", "description": "edge label, one path segment"},
                    "weight": {"type": ["number", "null"], "description": "optional finite edge weight"},
                    "distance": {"type": ["number", "null"], "description": "optional finite edge distance"},
                },
                "required": ["source", "target", "edge_type"],
                "additionalProperties": False,
            },
        }
    else:
        raise ValueError(f"Unhandled ParamKind: {kind!r}")

    schema = _nullable(schema, nullable)
    if spec.doc:
        schema["description"] = spec.doc
    if spec.default is not None:
        if isinstance(spec.default, tuple):
            schema["default"] = list(spec.default)
        elif isinstance(spec.default, (bool, int, str)):
            schema["default"] = spec.default
    return schema


def input_schema(op: Op) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    required: list[str] = []
    for spec in PARAMS[op]:
        if spec.name in WITHHELD or spec.kind == "authority":
            continue
        properties[spec.name] = _param_schema(spec)
        if spec.required:
            required.append(spec.name)
    out: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        out["required"] = required
    return out


# --- Output schema model (ResultPayload) ---


class WireErrorPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    kind: str
    message: str
    severity: str = "error"
    path: str | None = None
    source: str | None = None
    data: dict[str, Any] | None = None
    retryable: bool = False


class WireRowPayload(BaseModel):
    """Wire row covering EntryRow, Change, GrepHit, SearchHit, Node, EdgeRow, EdgeChange — strictly byte-free."""

    model_config = ConfigDict(extra="allow")

    path: str
    kind: Literal["file", "directory"] | None = None
    content: str | None = None
    data: None = None
    source: str | None = None
    render_status: Literal["pending", "rendered", "empty", "unsupported", "failed"] | None = None
    content_hash: str | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    executable: bool | None = None
    version: int | None = None
    vid: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    range_start: int | None = None
    range_length: int | None = None
    can_read: bool | None = None
    can_write: bool | None = None
    populated: list[str] | None = None
    # Subclass fields
    status: Literal["created", "updated", "unchanged", "deleted", "destroyed"] | None = None
    lines: list[dict[str, Any]] | None = None
    count: int | None = None
    score: float | None = None
    regions: list[dict[str, Any]] | None = None
    depth: int | None = None
    # EdgeRow / EdgeChange fields
    target: str | None = None
    type: str | None = None
    weight: float | None = None
    distance: float | None = None

    @field_validator("populated")
    @classmethod
    def _no_data_in_populated(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and "data" in value:
            raise ValueError("wire row populated mask must not contain 'data'")
        return value


class WireEdgePayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    path: str
    source: str
    type: str
    target: str
    weight: float | None = None
    distance: float | None = None


class WireGrantPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    principal_id: str
    path_prefix: str
    level: str | None = None
    granted_by: str | None = None
    granted_at: datetime | None = None
    revision: int | None = None


class WireMembershipPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    principal_id: str
    group_id: str
    granted_by: str | None = None
    granted_at: datetime | None = None


class WireRelabelPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    rows: int
    statements: int
    transactions: int = 0


class ResultPayload(BaseModel):
    """Structured wire envelope for every VFS answer (success and failure)."""

    model_config = ConfigDict(extra="allow")

    success: bool
    ops: list[str]
    errors: list[WireErrorPayload]
    # Rows & Ranking
    rows: list[WireRowPayload] | None = None
    next_after: str | None = None
    legs: dict[str, Any] | None = None
    lexical_stats: dict[str, Any] | None = None
    # Graph
    nodes: list[WireRowPayload] | None = None
    edges: list[WireEdgePayload] | None = None
    # Grants
    grants: list[WireGrantPayload] | None = None
    members: list[WireMembershipPayload] | None = None
    relabel: WireRelabelPayload | None = None
    # Maintenance
    rendering: dict[str, Any] | None = None
    embedding: dict[str, Any] | None = None
    # Run
    stdout: str | None = None
    stderr: str | None = None
    exit_code: int | None = Field(default=None, ge=0, le=255)
    statuses: list[list[int]] | None = None
    fuel_used: int | None = None


def tool_annotations(op: Op) -> mcp_types.ToolAnnotations:
    if op in EXEC_OPS:
        return mcp_types.ToolAnnotations(
            read_only_hint=False,
            destructive_hint=True,
            open_world_hint=True,
        )
    read_only = op in READ_OPS or op == "grants"
    return mcp_types.ToolAnnotations(
        read_only_hint=read_only,
        destructive_hint=op in DESTRUCTIVE_OPS,
        open_world_hint=False,
    )


def main() -> None:
    # 1. Verify input_schema for all 22 AGENT_OPS
    total_input_bytes = 0
    for op in sorted(AGENT_OPS):
        sch = input_schema(op)
        raw = json.dumps(sch, separators=(",", ":"))
        total_input_bytes += len(raw.encode())
        # Check invariants: no $defs, no $ref, no top-level anyOf/oneOf/allOf, no withheld keys
        assert "$defs" not in raw and "$ref" not in raw, f"{op} has $defs/$ref"
        for bad in ("anyOf", "oneOf", "allOf"):
            assert bad not in sch, f"{op} has top-level {bad}"
        for w in ("authority", "provenance", "observations"):
            assert w not in sch["properties"], f"{op} leaks {w}"
        print(f"input_schema({op:10s}): {len(sch['properties']):2d} props, req={sch.get('required', [])}, {len(raw):4d}B")
    print(f"Total input_schema bytes across {len(AGENT_OPS)} ops: {total_input_bytes}B")

    # 2. Check ResultPayload JSON schema size and validate every Outcome subclass payload
    rp_schema = ResultPayload.model_json_schema()
    rp_compact = json.dumps(rp_schema, separators=(",", ":"))
    print(f"\nResultPayload.model_json_schema() compact size: {len(rp_compact)}B, has $defs: {'$defs' in rp_schema}")
    print(f"ResultPayload required: {rp_schema.get('required')}")
    print(f"ResultPayload additionalProperties: {rp_schema.get('additionalProperties')}")

    # Check WireRowPayload covers all ROW_FIELDS
    row_schema_fields = set(WireRowPayload.model_fields) - {"populated"}
    missing_row_fields = ROW_FIELDS - row_schema_fields
    extra_row_fields = row_schema_fields - ROW_FIELDS
    print(f"ROW_FIELDS vs WireRowPayload: missing={missing_row_fields}, extra={extra_row_fields}")

    # Validate actual payloads from every Outcome subclass
    samples: list[tuple[str, Outcome]] = [
        ("Rows[EntryRow]", Rows[EntryRow](ops=("read",), rows=(EntryRow(path="/a.txt", kind="file", content="hi", version=1, vid="a" * 20),))),
        ("Rows[EntryRow] bytes stripped", Rows[EntryRow](ops=("read",), rows=(EntryRow(path="/p.png", kind="file", data=b"\x89PNG", source="bytes", mime_type="image/png", size_bytes=4),))),
        ("Rows[Change]", Rows[Change](ops=("write",), rows=(Change(path="/a.txt", kind="file", status="created", version=1, vid="b" * 20),))),
        ("Rows[EdgeChange]", Rows[EdgeChange](ops=("mkedge",), rows=(EdgeChange(source="/a.txt", type="refs", target="/b.txt", weight=1.0, distance=0.5, status="created"),))),
        ("Rows[GrepHit]", Rows[GrepHit](ops=("grep",), rows=(GrepHit(path="/a.txt", lines=(GrepLine(number=1, start=1, end=1, content="hi"),), count=1),))),
        ("Ranking", Ranking(ops=("search",), rows=(SearchHit(path="/a.txt", score=0.9, regions=(SearchRegion(start=1, end=5, score=0.9, preview="**hi**", preview_start=1, preview_end=1),)), SearchHit(path="/b.txt", score=float("nan"))), legs={"lexical": {"hits": 2}}, lexical_stats={"n_docs": 2})),
        ("Graph", Graph(ops=("traverse",), nodes=(Node(path="/a.txt", kind="file", depth=0),), edges=(EdgeRow(source="/a.txt", type="refs", target="/b.txt", weight=1.0),))),
        ("Grants (grants)", Grants(ops=("grants",), grants=(Grant(principal_id="u:1", path_prefix="/", level="read"),), relabel=RelabelReport(rows=1, statements=1, transactions=1))),
        ("Grants (members)", Grants(ops=("add_member",), members=(Membership(principal_id="u:1", group_id="group:eng"),))),
        ("Maintenance", Maintenance(ops=("rebuild",), rendering=RenderingReport(rendered=1), embedding=EmbeddingReport(model="test", embedded=1))),
        ("Run success", Run(ops=("exec",), stdout="ok\n", stderr="", exit_code=0, statuses=((0,),), fuel_used=42)),
        ("Run failed", Run(ops=("exec",), stdout="", stderr="err", exit_code=2, errors=[classified(ErrorKind.invalid, detail="bad")])),
        ("Outcome bare failed", Outcome(ops=("read",), errors=[classified(ErrorKind.not_found, path="/missing")])),
    ]
    for label, ans in samples:
        payload = ans.to_payload(include_bytes=False)
        validated = ResultPayload.model_validate(payload)
        assert validated.success == ans.success
        print(f"  ResultPayload validated {label}: keys={sorted(payload)}")

    # Verify byte-bearing row and populated=['data'] are rejected by ResultPayload
    bad_payload = Rows[EntryRow](ops=("read",), rows=(EntryRow(path="/p.png", data=b"\x01\x02"),)).to_payload(include_bytes=True)
    for case_name, bad in [
        ("byte-bearing row", bad_payload),
        ("populated includes data", {"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/p.png", "populated": ["path", "data"]}]}),
    ]:
        try:
            ResultPayload.model_validate(bad)
            raise AssertionError(f"Should have rejected {case_name}!")
        except Exception as exc:
            print(f"  Correctly rejected {case_name}: {type(exc).__name__}")

    # 3. Validate mcp_types.ListToolsResult across all 5 MCP revisions
    print("\n--- Validating tools/list across all 5 MCP revisions ---")
    ANNOTATED_REVISIONS = frozenset({"2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"})
    for rev in KNOWN_PROTOCOL_VERSIONS:
        tools = [
            mcp_types.Tool(
                name=op,
                description=f"VFS {op} operation.",
                input_schema=input_schema(op),
                output_schema=rp_schema if rev in STRUCTURED_REVISIONS else None,
                annotations=tool_annotations(op) if rev in ANNOTATED_REVISIONS else None,
            )
            for op in sorted(AGENT_OPS)
        ]
        result = mcp_types.ListToolsResult(tools=tools)
        dumped = result.model_dump(by_alias=True, mode="json", exclude_none=True)
        wire = serialize_server_result("tools/list", rev, dumped)
        sample_tool = wire["tools"][0]
        exec_tool = next(t for t in wire["tools"] if t["name"] == "exec")
        read_tool = next(t for t in wire["tools"] if t["name"] == "read")
        write_tool = next(t for t in wire["tools"] if t["name"] == "write")
        mkdir_tool = next(t for t in wire["tools"] if t["name"] == "mkdir")
        print(
            f"  rev={rev}: tools={len(wire['tools'])}, top_keys={sorted(wire)}, "
            f"has_outputSchema={'outputSchema' in sample_tool}, has_annotations={'annotations' in sample_tool}"
        )
        if rev == "2026-07-28":
            print("    read annotations :", read_tool.get("annotations"))
            print("    mkdir annotations:", mkdir_tool.get("annotations"))
            print("    write annotations:", write_tool.get("annotations"))
            print("    exec annotations :", exec_tool.get("annotations"))


if __name__ == "__main__":
    main()
