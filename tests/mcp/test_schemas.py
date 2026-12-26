"""Tests for MCP tool schemas, ResultPayload, annotations, call_args, and fetch_columns."""

from __future__ import annotations

import base64
import importlib.util
import json
import re
import sys
from itertools import product
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any, Literal, cast, get_args

import jsonschema
import mcp_types
import pytest
from mcp_types import methods
from pydantic import create_model

import vfs.mcp.schemas as schemas_mod
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.mcp.reply import (
    STRUCTURED_REVISIONS,
    TEXT_ONLY_REVISIONS,
    Revision,
    to_call_tool_result,
)
from vfs.mcp.schemas import (
    ANNOTATED_REVISIONS,
    MEDIA_METADATA_COLUMNS,
    TOOL_DESCRIPTIONS,
    WITHHELD,
    call_args,
    fetch_columns,
    input_schema,
    output_schema,
    tool_annotations,
    tool_description,
    verb_tools,
)
from vfs.mcp.testing import from_call_tool_result
from vfs.models import Change, Edge, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit
from vfs.ops import AGENT_OPS, DESTRUCTIVE_OPS, DEVELOPER_OPS, EXEC_OPS, READ_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import PARAMS, ParamKind, ParamSpec
from vfs.paths import Path
from vfs.results import (
    ANSWERS,
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Maintenance,
    Membership,
    Outcome,
    Ranking,
    RelabelReport,
    Rows,
    Run,
    classified,
)
from vfs.results.maintenance import EmbeddingReport, RenderingReport
from vfs.results.projection import RENDER_ONLY_FIELDS, ROW_FIELDS, ROW_TYPES
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

REPO = FilePath(__file__).resolve().parents[2]
MODERN = "2025-11-25"
VALID_VID = "0123456789abcdef0123"
OUTPUT_SCHEMA_OPS: list[Op | Literal["cli"]] = [*sorted(AGENT_OPS), "cli"]
FORBIDDEN_SCHEMA_KEYWORDS = {"$defs", "$ref", "prefixItems", "oneOf", "anyOf", "allOf"}


def _walk_keys(obj: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            found |= _walk_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            found |= _walk_keys(item)
    return found


@pytest.fixture
async def router_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    """Empty in-memory database router closed after each test."""
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url="sqlite+aiosqlite:///:memory:"))
    try:
        yield fs
    finally:
        await fs.close()


@pytest.fixture
async def seeded_router_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    """Seeded in-memory database router with files for live ``call_args`` dispatch tests."""
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url="sqlite+aiosqlite:///:memory:"))
    try:
        assert (await fs.mkdir("/dir")).success
        assert (await fs.write(path="/dir/hello.txt", content="hello world\n")).success
        assert (await fs.write(path="/dir/run.sh", content="#!/bin/sh\necho ok\n", executable=True)).success
        assert (await fs.write(path="/dir/bin.dat", data=b"\xfb\xff")).success
        assert (await fs.write(path="/dir/other.txt", content="other\n")).success
        yield fs
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# Input schemas, descriptions, annotations, and revision gating
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("op", sorted(AGENT_OPS))
def test_input_schema_projects_non_withheld_params_portably(op: Op) -> None:
    schema = input_schema(op)
    declared = [spec.name for spec in PARAMS[op]]
    projected = list(schema["properties"].keys())
    expected = [name for name in declared if name not in WITHHELD]
    assert projected == expected, op
    assert WITHHELD.isdisjoint(projected), op
    assert schema["additionalProperties"] is False, op
    assert FORBIDDEN_SCHEMA_KEYWORDS.isdisjoint(_walk_keys(schema)), op


@pytest.mark.parametrize("op", sorted(AGENT_OPS))
def test_input_schema_returns_independent_copy(op: Op) -> None:
    first = input_schema(op)
    second = input_schema(op)
    first["properties"]["_mutated"] = True
    assert "_mutated" not in second["properties"]


def test_glob_input_schema_restricts_kind_enum() -> None:
    glob_schema = input_schema("glob")
    assert glob_schema["properties"]["kind"]["enum"] == ["directory", "file", None]


def test_glob_input_schema_restricts_columns_to_row_fields() -> None:
    glob_schema = input_schema("glob")
    column_enum = glob_schema["properties"]["columns"]["items"]["enum"]
    assert column_enum == sorted(ROW_FIELDS)
    for excluded in (*RENDER_ONLY_FIELDS, "default", "all", "populated"):
        assert excluded not in column_enum


def test_input_schema_refuses_developer_op() -> None:
    with pytest.raises(ValueError, match="destroy"):
        input_schema("destroy")


def test_tool_descriptions_cover_exact_agent_ops() -> None:
    assert set(TOOL_DESCRIPTIONS) == AGENT_OPS


@pytest.mark.parametrize("op", sorted(AGENT_OPS))
def test_tool_description_cites_only_declared_properties(op: Op) -> None:
    desc = tool_description(op)
    assert isinstance(desc, str) and len(desc.strip()) > 0
    props = set(input_schema(op)["properties"])
    sibling_verbs = {"read"} if op == "exec" else set()
    cited = set(re.findall(r"`([a-z][a-z0-9_]*)`", desc))
    assert cited <= (props | sibling_verbs), (op, cited - (props | sibling_verbs))


def test_tool_description_refuses_developer_op() -> None:
    with pytest.raises(ValueError, match="destroy"):
        tool_description("destroy")


def _each(wrong: Sequence[object]) -> str:
    """Every failing case on a line of its own; pytest shortens a list and prints a string whole."""
    return "\n".join(str(case) for case in wrong)


def test_tool_annotations_omitted_on_unannotated_revision() -> None:
    wrong = [op for op in sorted(AGENT_OPS) if tool_annotations(op, revision="2024-11-05") is not None]
    assert not wrong, _each(wrong)


def test_tool_annotations_hints_match_op_kind() -> None:
    wrong = []
    for op, rev in product(sorted(AGENT_OPS), sorted(ANNOTATED_REVISIONS)):
        ann = tool_annotations(op, revision=rev)
        kind = (op in READ_OPS or op == "grants", op in DESTRUCTIVE_OPS, False)
        expected = (*((False, True, True) if op in EXEC_OPS else kind), None)
        hints = ann and (ann.read_only_hint, ann.destructive_hint, ann.open_world_hint, ann.idempotent_hint)
        if hints != expected:
            wrong.append((op, rev, hints, expected))
    assert not wrong, _each(wrong)


def test_tool_annotations_refuses_unknown_revision() -> None:
    with pytest.raises(ValueError, match="2099-01-01"):
        tool_annotations("ls", revision=cast("Revision", "2099-01-01"))


def test_every_structured_revision_carries_annotations() -> None:
    """Breaks if a revision gains a structured answer while its tools lose their annotations."""
    assert STRUCTURED_REVISIONS <= ANNOTATED_REVISIONS
    assert ANNOTATED_REVISIONS <= STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS


def test_output_schema_returns_independent_object_on_structured_revisions() -> None:
    wrong = []
    for op, rev in product(OUTPUT_SCHEMA_OPS, sorted(STRUCTURED_REVISIONS)):
        out = output_schema(op, revision=rev)
        if out is None or out["type"] != "object":
            wrong.append((op, rev, "is no object schema"))
            continue
        out["mutated"] = True
        if "mutated" in (output_schema(op, revision=rev) or {}):
            wrong.append((op, rev, "is shared between callers"))
        del out["mutated"]  # a shared schema would fail the cases after it
    assert not wrong, _each(wrong)


def test_output_schema_omitted_on_text_only_revisions() -> None:
    asked = product(OUTPUT_SCHEMA_OPS, sorted(TEXT_ONLY_REVISIONS))
    wrong = [(op, rev) for op, rev in asked if output_schema(op, revision=rev) is not None]
    assert not wrong, _each(wrong)


def test_output_schema_refuses_unknown_revision() -> None:
    with pytest.raises(ValueError, match="2099-01-01"):
        output_schema("cli", revision=cast("Revision", "2099-01-01"))


def test_output_schema_refuses_developer_op() -> None:
    with pytest.raises(ValueError, match="destroy"):
        output_schema("destroy", revision=MODERN)


# ---------------------------------------------------------------------------
# verb_tools discovery and wire serialization
# ---------------------------------------------------------------------------


def test_verb_tools_lists_database_agent_ops_in_lexical_order() -> None:
    db_caps = DatabaseStorage(url="sqlite+aiosqlite:///:memory:").capabilities()
    tools_db = verb_tools(db_caps, revision=MODERN)
    assert len(tools_db) == 22
    names = [t.name for t in tools_db]
    assert names == sorted(names)
    assert DEVELOPER_OPS.isdisjoint(names)
    assert "cli" not in names and "exec" not in names


def test_verb_tools_reflects_capability_set() -> None:
    db_caps = DatabaseStorage(url="sqlite+aiosqlite:///:memory:").capabilities()
    assert len(verb_tools(db_caps - {"search"}, revision=MODERN)) == 21
    assert len(verb_tools(db_caps | {"exec"}, revision=MODERN)) == 23


def test_verb_tools_filters_by_allowlist() -> None:
    db_caps = DatabaseStorage(url="sqlite+aiosqlite:///:memory:").capabilities()
    assert verb_tools(db_caps, revision=MODERN, allowlist=()) == []
    assert [t.name for t in verb_tools(db_caps, revision=MODERN, allowlist={"read", "ls", "destroy"})] == ["ls", "read"]


@pytest.mark.parametrize("rev", sorted(mcp_types.version.KNOWN_PROTOCOL_VERSIONS))
def test_verb_tools_serializes_for_protocol_revision(rev: Revision) -> None:
    db_caps = DatabaseStorage(url="sqlite+aiosqlite:///:memory:").capabilities()
    tools = verb_tools(db_caps | {"exec"}, revision=rev)
    payload = mcp_types.ListToolsResult(tools=tools).model_dump(by_alias=True, mode="json", exclude_none=True)
    served = methods.serialize_server_result("tools/list", rev, payload)
    assert len(served["tools"]) == 23
    for item in served["tools"]:
        assert ("outputSchema" in item) == (rev in STRUCTURED_REVISIONS)
        assert ("annotations" in item) == (rev in ANNOTATED_REVISIONS)


# ---------------------------------------------------------------------------
# Derived output schema validation
# ---------------------------------------------------------------------------


def test_output_schema_wire_row_covers_row_fields() -> None:
    schema = output_schema("read", revision=MODERN)
    assert schema is not None
    row_props = schema["$defs"]["WireRow"]["properties"]
    assert set(row_props) - {"populated"} == ROW_FIELDS


def test_output_schema_stays_within_size_budget() -> None:
    schema = output_schema("read", revision=MODERN)
    assert schema is not None
    assert len(json.dumps(schema, separators=(",", ":")).encode()) < 16_384


def test_output_schema_forbids_wire_bytes_in_row_data() -> None:
    schema = output_schema("read", revision=MODERN)
    assert schema is not None
    assert schema["$defs"]["WireRow"]["properties"]["data"]["type"] == "null"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(
            instance={"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/a", "data": "AA=="}]},
            schema=schema,
        )


def test_output_schema_forbids_data_in_populated_list() -> None:
    schema = output_schema("read", revision=MODERN)
    assert schema is not None
    populated_schema = schema["$defs"]["WireRow"]["properties"]["populated"]
    assert '"not":{"const":"data"}' in json.dumps(populated_schema, separators=(",", ":"))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(
            instance={
                "success": True,
                "ops": ["read"],
                "errors": [],
                "rows": [{"path": "/a", "populated": ["path", "data"]}],
            },
            schema=schema,
        )


@pytest.mark.parametrize(
    "answer",
    [
        Rows[EntryRow](ops=("read",), rows=[EntryRow(path=Path("/a.bin"), kind="file", source="bytes", data=b"\xff")]),
        Rows[Change](ops=("write",), rows=[Change(path=Path("/a.txt"), kind="file", status="created")]),
        Rows[EdgeChange](
            ops=("mkedge",),
            rows=[
                EdgeChange(
                    path=Path("/a.txt"), source=Path("/a.txt"), target=Path("/b.txt"), type="ref", status="created"
                )
            ],
        ),
        Rows[GrepHit](
            ops=("grep",),
            rows=[GrepHit(path=Path("/a.txt"), lines=(GrepLine(number=1, start=1, end=1, content="hit"),), count=1)],
        ),
        Ranking(
            ops=("search",),
            rows=[SearchHit(path=Path("/a.md"), score=float("nan"))],
            legs={"lexical": {"count": 1}},
            lexical_stats={"n_docs": 1},
        ),
        Graph(
            ops=("traverse",),
            nodes=(Node(path=Path("/a.md"), kind="file", depth=0), Node(path=Path("/b.md"), kind="file", depth=1)),
            edges=(EdgeRow(source=Path("/a.md"), target=Path("/b.md"), type="ref"),),
        ),
        Grants(
            ops=("grants",),
            grants=(Grant(principal_id="ada", path_prefix="/docs", level="read"),),
            relabel=RelabelReport(rows=2, statements=1, transactions=1),
        ),
        Grants(ops=("grants",), members=(Membership(group_id="group:a", principal_id="ada"),)),
        Maintenance(
            ops=("rebuild",),
            rendering=RenderingReport(rendered=1),
            embedding=EmbeddingReport(model="m", embedded=2),
        ),
        Run(ops=("cli",), stdout="ok\n", exit_code=0, statuses=((0,),), fuel_used=5),
        Run(ops=("exec",), stderr="boom\n", exit_code=2, errors=[classified(ErrorKind.invalid, detail="bad")]),
        Outcome(errors=[classified(ErrorKind.internal, detail="oops")], peer_extra={"ok": True}),
    ],
    ids=[
        "entry_row",
        "change",
        "edge_change",
        "grep_hit",
        "ranking",
        "graph",
        "grants_relabel",
        "grants_members",
        "maintenance",
        "run_cli",
        "run_exec_error",
        "outcome_error",
    ],
)
def test_output_schema_validates_projected_answer(answer: Outcome) -> None:
    schema = output_schema("read", revision=MODERN)
    assert schema is not None
    reply = to_call_tool_result(answer, revision=MODERN)
    assert reply.structured_content is not None
    jsonschema.validate(instance=reply.structured_content, schema=schema)
    assert reply.structured_content["success"] == answer.success


def test_output_schema_derives_field_types_from_answer_models() -> None:
    # Changing a field's type on an answer model must change the derived schema.
    changed_run = create_model("Run", __base__=Run, fuel_used=(str | None, None))
    answer_models = [changed_run if cls is Run else cls for cls in dict.fromkeys(ANSWERS.values())]
    derived = schemas_mod._build_output_schema(answer_models, ROW_TYPES)
    fuel_json = json.dumps(derived["properties"]["fuel_used"])
    assert '"string"' in fuel_json and '"integer"' not in fuel_json


def test_output_schema_derives_field_types_from_row_models() -> None:
    # Changing a field's type on a row model must change the derived WireRow schema.
    changed_row = create_model("Node", __base__=Node, depth=(str | None, None))
    row_models = [changed_row if cls is Node else cls for cls in ROW_TYPES]
    derived_row = schemas_mod._build_output_schema(list(dict.fromkeys(ANSWERS.values())), row_models)
    depth_json = json.dumps(derived_row["$defs"]["WireRow"]["properties"]["depth"])
    assert '"string"' in depth_json and '"integer"' not in depth_json


# ---------------------------------------------------------------------------
# Strict call_args validation and refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "args"),
    [
        ("ls", "not-a-mapping"),
        ("ls", {"authority": "spoof"}),
        ("mkedge", {"source": "/a", "target": "/b", "edge_type": "ref", "provenance": "system"}),
        ("read", {"observations": ["/a"]}),
        ("ls", {"unknown_key": 1}),
        ("glob", {}),
        ("glob", {"pattern": None}),
        ("write", {"path": "/a.txt", "content": "hi", "append": None}),
        ("ls", {"limit": True}),
        ("ls", {"limit": 1.5}),
        ("ls", {"limit": 0}),
        ("ls", {"limit": 10**18}),
        ("read", {"path": 123}),
        ("glob", {"pattern": "*", "kind": "symlink"}),
        ("write", {"path": "/a.bin", "data": "-_8="}),
        ("write", {"path": "/a.bin", "data": "abc"}),
        ("write", {"path": "/a.bin", "data": "AA==\n"}),
        ("write", {"path": "/a.bin", "data": "éééé"}),
        ("write", {"path": "/a.bin", "data": "===="}),
        ("write", {"path": "/a.bin", "data": 123}),
        ("write", {"path": "/a.txt", "content": "hi", "append": 1}),
        ("delete", {"path": "/a", "if_vid": "not-a-vid"}),
        ("delete", {"paths": ["/a"], "if_vids": "not-map"}),
        ("delete", {"paths": ["/a"], "if_vids": {1: VALID_VID}}),
        ("delete", {"paths": ["/a"], "if_vids": {"/a": "bad"}}),
        ("read", {"paths": "/a"}),
        ("read", {"paths": [123]}),
        ("ls", {"columns": "path"}),
        ("ls", {"columns": [123]}),
        ("ls", {"columns": ["path", "path"]}),
        ("ls", {"columns": ["rank"]}),
        ("ls", {"columns": ["populated"]}),
        ("read", {"path": "/a", "range": [0]}),
        ("read", {"path": "/a", "range": [True, 1]}),
        ("read", {"path": "/a", "range": [-1, 10]}),
        ("write", {"entries": "not-list"}),
        ("write", {"entries": ["not-obj"]}),
        ("write", {"entries": [{"path": "/a", "content": "x", "owner_id": "mallory"}]}),
        ("write", {"entries": [{"path": 1, "content": "x"}]}),
        ("write", {"entries": [{"path": "/a"}]}),
        ("write", {"entries": [{"path": "/a", "content": "x", "data": "AA=="}]}),
        ("write", {"entries": [{"path": "/a", "content": 123}]}),
        ("write", {"entries": [{"path": "/a", "data": "bad!"}]}),
        ("write", {"entries": [{"path": "/a", "content": "x", "executable": "yes"}]}),
        ("write", {"entries": [{"path": "/bad\x00path", "content": "x"}]}),
        ("write", {"entries": [{"path": "/a", "content": "null\x00byte"}]}),
        ("edit", {"path": "/a", "edits": "not-list"}),
        ("edit", {"path": "/a", "edits": ["not-obj"]}),
        ("edit", {"path": "/a", "edits": [{"old": "a", "new": "b", "extra": 1}]}),
        ("edit", {"path": "/a", "edits": [{"old": 1, "new": "b"}]}),
        ("edit", {"path": "/a", "edits": [{"old": "a", "new": 2}]}),
        ("edit", {"path": "/a", "edits": [{"old": "a", "new": "b", "replace_all": "no"}]}),
        ("copy", {"copies": "not-list"}),
        ("copy", {"copies": ["not-obj"]}),
        ("copy", {"copies": [{"src": "/a", "dest": "/b", "extra": 1}]}),
        ("copy", {"copies": [{"src": 1, "dest": "/b"}]}),
        ("mkedge", {"edges": "not-list"}),
        ("mkedge", {"edges": ["not-obj"]}),
        ("mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "ref", "extra": 1}]}),
        ("mkedge", {"edges": [{"source": 1, "target": "/b", "edge_type": "ref"}]}),
        ("mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "ref", "weight": True}]}),
        ("mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "ref", "weight": float("nan")}]}),
        ("mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "ref", "weight": 10**400}]}),
        ("mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "ref", "distance": float("inf")}]}),
        ("mkedge", {"edges": [{"source": "/a", "target": "/b", "edge_type": "fs"}]}),
        ("mkedge", {"edges": [{"source": "/", "target": "/b", "edge_type": "ref"}]}),
    ],
)
def test_call_args_refuses_invalid_arguments(op: Op, args: Any) -> None:
    out = call_args(op, args)
    assert isinstance(out, Outcome) and not out.success
    assert out.errors[0].kind == ErrorKind.invalid


@pytest.mark.parametrize(
    "args",
    [
        {"path": "/tool", "arguments": ["not-dict"]},
        {"path": "/tool", "env": "not-map"},
        {"path": "/tool", "env": {"K": 1}},
    ],
    ids=["non_dict_arguments", "non_map_env", "non_str_env_value"],
)
def test_call_args_exec_refusal_returns_run_exit_2(args: dict[str, Any]) -> None:
    out = call_args("exec", args)
    assert isinstance(out, Run) and not out.success
    assert out.exit_code == 2
    assert out.errors[0].kind == ErrorKind.invalid


def test_call_args_never_echoes_request_key() -> None:
    out = call_args("write", {"path": "/a.txt", "content": "hi", "request_key": "secret token with space"})
    assert isinstance(out, Outcome) and not out.success
    assert "secret" not in out.errors[0].message


def test_call_args_caps_overlong_error_detail() -> None:
    over = call_args("ls", {"k" * 300: 1})
    assert isinstance(over, Outcome) and len(over.errors[0].message) <= 265


def test_call_args_refuses_developer_op() -> None:
    with pytest.raises(ValueError, match="destroy"):
        call_args("destroy", {"path": "/a"})


def test_call_args_refuses_none_for_required_path_op() -> None:
    assert isinstance(call_args("grants", None), Outcome)


@pytest.mark.parametrize(
    "args",
    [
        {"path": "/a.bin", "data": "QR=="},
        {"entries": [{"path": "/a.bin", "data": "QR=="}]},
    ],
    ids=["single", "batch"],
)
def test_call_args_refuses_non_canonical_base64(args: dict[str, Any]) -> None:
    # "QR==" decodes to b"A" with non-zero trailing pad bits; canonical form is "QQ==".
    bad = call_args("write", args)
    assert isinstance(bad, Outcome)
    assert bad.success is False
    assert bad.errors[0].kind == ErrorKind.invalid


def test_call_args_accepts_canonical_base64() -> None:
    good = call_args("write", {"path": "/a.bin", "data": "QQ=="})
    assert isinstance(good, dict) and good["data"] == b"A"


def test_inbound_media_refuses_non_canonical_base64() -> None:
    bad_reply = from_call_tool_result(
        {"content": [{"type": "image", "data": "QR==", "mimeType": "image/png"}], "isError": False},
        at="/x",
    )
    assert isinstance(bad_reply, Rows)
    assert bad_reply.rows == ()
    assert any("non-canonical" in (e.message or "") for e in bad_reply.errors)


def test_inbound_media_accepts_canonical_base64() -> None:
    good_reply = from_call_tool_result(
        {"content": [{"type": "image", "data": "QQ==", "mimeType": "image/png"}], "isError": False},
        at="/x",
    )
    assert isinstance(good_reply, Rows)
    assert len(good_reply.rows) == 1
    assert isinstance(good_reply.rows[0], EntryRow) and good_reply.rows[0].data == b"A"


# ---------------------------------------------------------------------------
# fetch_columns projection widening
# ---------------------------------------------------------------------------


def test_fetch_columns_preserves_none() -> None:
    assert fetch_columns(None) is None


def test_fetch_columns_preserves_non_data_projection() -> None:
    assert fetch_columns(frozenset({"path", "content"})) == frozenset({"path", "content"})


def test_fetch_columns_widens_data_with_media_metadata() -> None:
    widened = fetch_columns(frozenset({"data"}))
    assert widened == (frozenset({"data"}) | MEDIA_METADATA_COLUMNS)
    assert widened is not None and "content" not in widened


# ---------------------------------------------------------------------------
# Live router dispatch through call_args
# ---------------------------------------------------------------------------


def test_call_args_decodes_standard_base64_write_data() -> None:
    kw_bin = call_args("write", {"path": "/dir/bin.dat", "data": "+/8="})
    assert isinstance(kw_bin, dict) and kw_bin["data"] == b"\xfb\xff"


@pytest.mark.parametrize(
    ("op", "raw"),
    [
        ("mkdir", {"path": "/dir"}),
        ("write", {"path": "/empty.txt", "content": ""}),
        ("write", {"path": "/empty.bin", "data": ""}),
        ("write", {"path": "/bin.dat", "data": "+/8="}),
        (
            "write",
            {
                "entries": [
                    {"path": "/hello.txt", "content": "hello world\n"},
                    {"path": "/run.sh", "content": "#!/bin/sh\necho ok\n", "executable": True},
                    {"path": "/img.bin", "data": "+/8="},
                ]
            },
        ),
    ],
    ids=["mkdir", "empty_text", "empty_binary", "base64_binary", "batch_entries"],
)
async def test_call_args_dispatches_write_family(
    router_fs: AsyncVirtualFileSystem,
    op: Op,
    raw: dict[str, Any],
) -> None:
    kw = call_args(op, raw)
    assert isinstance(kw, dict), (op, kw)
    res = await getattr(router_fs, op)(**kw)
    assert res.success, (op, res.errors)


async def test_call_args_dispatches_read_with_byte_range(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    r_kw = call_args("read", {"path": "/dir/bin.dat", "range": [0, 1], "columns": ["data"]})
    assert isinstance(r_kw, dict) and r_kw["range"] == ByteRange(0, 1)
    r_kw["columns"] = fetch_columns(r_kw["columns"])
    r_ans = await seeded_router_fs.read(**r_kw)
    assert r_ans.success and r_ans.rows[0].data == b"\xfb"


@pytest.mark.parametrize(
    ("op", "raw"),
    [
        ("stat", {"path": "/dir/hello.txt", "columns": None}),
        ("ls", {"path": "/", "limit": 50}),
        ("tree", {"path": "/dir"}),
        ("glob", {"pattern": "/dir/*"}),
        ("grep", {"pattern": "hello", "paths": ["/dir"]}),
        ("search", {"query": "hello", "paths": ["/dir"]}),
    ],
    ids=["stat", "ls", "tree", "glob", "grep", "search"],
)
async def test_call_args_dispatches_read_family(
    seeded_router_fs: AsyncVirtualFileSystem,
    op: Op,
    raw: dict[str, Any],
) -> None:
    kw = call_args(op, raw)
    assert isinstance(kw, dict), (op, kw)
    res = await getattr(seeded_router_fs, op)(**kw)
    assert res.success, (op, res.errors)


async def test_call_args_dispatches_edit(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("edit", {"path": "/dir/hello.txt", "edits": [{"old": "world", "new": "vfs"}]})
    assert isinstance(kw, dict) and isinstance(kw["edits"][0], EditOperation)
    assert (await seeded_router_fs.edit(**kw)).success


async def test_call_args_dispatches_chmod(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("chmod", {"paths": ["/dir/run.sh"], "executable": False})
    assert isinstance(kw, dict) and (await seeded_router_fs.chmod(**kw)).success


async def test_call_args_dispatches_copy(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("copy", {"copies": [{"src": "/dir/hello.txt", "dest": "/dir/copy.txt"}]})
    assert isinstance(kw, dict) and isinstance(kw["copies"][0], TwoPathOperation)
    assert (await seeded_router_fs.copy(**kw)).success


async def test_call_args_dispatches_move(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("move", {"moves": [{"src": "/dir/other.txt", "dest": "/dir/moved.txt"}]})
    assert isinstance(kw, dict) and isinstance(kw["moves"][0], TwoPathOperation)
    assert (await seeded_router_fs.move(**kw)).success


async def test_call_args_dispatches_mkedge(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args(
        "mkedge",
        {
            "edges": [
                {
                    "source": "/dir/hello.txt",
                    "target": "/dir/other.txt",
                    "edge_type": "ref",
                    "weight": 1.0,
                    "distance": 0.5,
                }
            ]
        },
    )
    assert isinstance(kw, dict) and isinstance(kw["edges"][0], Edge)
    assert (await seeded_router_fs.mkedge(**kw)).success


async def test_call_args_dispatches_traverse(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    assert (await seeded_router_fs.mkedge(source="/dir/hello.txt", target="/dir/other.txt", edge_type="ref")).success
    kw = call_args("traverse", {"path": "/dir/hello.txt", "method": "outbound"})
    assert isinstance(kw, dict) and (await seeded_router_fs.traverse(**kw)).success


async def test_call_args_dispatches_rmedge(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    assert (await seeded_router_fs.mkedge(source="/dir/hello.txt", target="/dir/other.txt", edge_type="ref")).success
    kw = call_args("rmedge", {"source": "/dir/hello.txt", "target": "/dir/other.txt", "edge_type": "ref"})
    assert isinstance(kw, dict) and (await seeded_router_fs.rmedge(**kw)).success


async def test_call_args_dispatches_delete_with_if_vid(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    stat_ans = await seeded_router_fs.stat("/dir/other.txt", columns=frozenset({"path", "vid"}))
    vid = stat_ans.rows[0].vid
    assert vid is not None
    kw = call_args("delete", {"path": "/dir/other.txt", "if_vid": vid, "request_key": "del-key-1"})
    assert isinstance(kw, dict) and (await seeded_router_fs.delete(**kw, authority=Authority.system())).success


async def test_call_args_dispatches_restore_with_if_vids(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    assert (await seeded_router_fs.delete("/dir/other.txt", authority=Authority.system())).success
    kw = call_args("restore", {"paths": ["/dir/other.txt"], "if_vids": {"/dir/other.txt": "absent"}})
    assert isinstance(kw, dict) and (await seeded_router_fs.restore(**kw, authority=Authority.system())).success


async def test_call_args_dispatches_grant(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("grant", {"principal": "ada", "path": "/dir", "level": "read"})
    assert isinstance(kw, dict) and (await seeded_router_fs.grant(**kw, authority=Authority.system())).success


async def test_call_args_dispatches_grants(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("grants", {"path": "/dir"})
    assert isinstance(kw, dict) and (await seeded_router_fs.grants(**kw, authority=Authority.system())).success


async def test_call_args_dispatches_revoke(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    assert (await seeded_router_fs.grant("/dir", "ada", "read", authority=Authority.system())).success
    kw = call_args("revoke", {"principal": "ada", "path": "/dir"})
    assert isinstance(kw, dict) and (await seeded_router_fs.revoke(**kw, authority=Authority.system())).success


async def test_call_args_dispatches_exec(seeded_router_fs: AsyncVirtualFileSystem) -> None:
    kw = call_args("exec", {"path": "/dir/run.sh", "arguments": {"a": 1}, "env": {"K": "V"}, "stdin": "AA=="})
    assert isinstance(kw, dict) and kw["stdin"] == b"\x00"
    ans = await seeded_router_fs.exec(**kw)
    assert isinstance(ans, Run) and ans.exit_code == 2 and ans.errors[0].kind == ErrorKind.invalid


# ---------------------------------------------------------------------------
# ParamKind table exhaustiveness and missing optional extra
# ---------------------------------------------------------------------------


def test_kind_schema_table_covers_every_param_kind() -> None:
    assert frozenset(schemas_mod._KIND_SCHEMAS) == frozenset(get_args(ParamKind))


def test_kind_parser_table_covers_every_param_kind() -> None:
    assert frozenset(schemas_mod._KIND_PARSERS) == frozenset(get_args(ParamKind))


@pytest.mark.parametrize(
    ("spec", "pattern"),
    [
        (ParamSpec(name="authority", kind="authority"), "authority"),
        (ParamSpec(name="mystery", kind=cast("Any", "unknown_kind")), "unknown_kind"),
    ],
    ids=["non_wire_authority", "unknown_kind"],
)
def test_kind_schema_refuses_non_wire_kind(spec: ParamSpec, pattern: str) -> None:
    with pytest.raises(ValueError, match=pattern):
        schemas_mod._kind_schema(spec)


@pytest.mark.parametrize(
    ("spec", "pattern"),
    [
        (ParamSpec(name="authority", kind="authority"), "authority"),
        (ParamSpec(name="mystery", kind=cast("Any", "unknown_kind")), "unknown_kind"),
    ],
    ids=["non_wire_authority", "unknown_kind"],
)
def test_parse_param_refuses_non_wire_kind(spec: ParamSpec, pattern: str) -> None:
    with pytest.raises(ValueError, match=pattern):
        schemas_mod._parse_param("read", spec, [])


def test_call_args_validates_version_key() -> None:
    key = f"3.{'a' * 20}"
    ok = call_args("versions", {"path": "/a.txt", "after": key, "limit": 10})
    assert ok == {"path": "/a.txt", "after": key, "limit": 10}
    bad = call_args("versions", {"path": "/a.txt", "after": "bad-key"})
    assert isinstance(bad, Outcome) and not bad.success and bad.errors[0].kind is ErrorKind.invalid


def test_schemas_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    spec = importlib.util.spec_from_file_location("_vfs_mcp_schemas_no_extra", REPO / "src/vfs/mcp/schemas.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        spec.loader.exec_module(module)


def test_call_args_enforces_base64_and_write_entries_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schemas_mod, "WIRE_MAX_RAW_BYTES", 16)

    # Single-file base64 exceeding WIRE_MAX_RAW_BYTES is rejected before decoding.
    oversized_b64 = base64.b64encode(b"x" * 17).decode("ascii")
    bad_write = call_args("write", {"path": "/big.bin", "data": oversized_b64})
    assert isinstance(bad_write, Outcome) and not bad_write.success and bad_write.errors[0].kind is ErrorKind.invalid

    bad_stdin = call_args("exec", {"path": "/bin/run", "stdin": oversized_b64})
    assert isinstance(bad_stdin, Outcome) and not bad_stdin.success and bad_stdin.errors[0].kind is ErrorKind.invalid

    # Cumulative bytes across write.entries exceeding WIRE_MAX_RAW_BYTES is rejected.
    too_big_batch = call_args(
        "write",
        {"entries": [{"path": "/a.txt", "content": "a" * 10}, {"path": "/b.txt", "content": "b" * 10}]},
    )
    assert isinstance(too_big_batch, Outcome) and not too_big_batch.success
    assert too_big_batch.errors[0].kind is ErrorKind.invalid


def test_call_args_enforces_wire_batch_item_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Array and map parameters past the MCP item cap are rejected before materializing items."""
    cap = 4
    monkeypatch.setattr(schemas_mod, "WIRE_MAX_BATCH_ITEMS", cap)

    over_cases: list[tuple[Op, dict[str, Any]]] = [
        ("write", {"entries": [{"path": f"/f{i}.txt", "content": ""} for i in range(cap + 1)]}),
        ("mkedge", {"edges": [{"source": "/a", "target": f"/b{i}", "edge_type": "ref"} for i in range(cap + 1)]}),
        ("copy", {"copies": [{"src": "/a", "dest": f"/b{i}"} for i in range(cap + 1)]}),
        ("edit", {"path": "/a", "edits": [{"old": "a", "new": "b"} for _ in range(cap + 1)]}),
        ("read", {"paths": [f"/f{i}.txt" for i in range(cap + 1)]}),
        ("stat", {"paths": [f"/f{i}.txt" for i in range(cap + 1)]}),
        ("glob", {"pattern": "*", "globs_not": [f"*.x{i}" for i in range(cap + 1)]}),
        ("ls", {"path": "/", "columns": sorted(ROW_FIELDS)[: cap + 1]}),
        ("delete", {"paths": ["/a"], "if_vids": {f"/f{i}": VALID_VID for i in range(cap + 1)}}),
        ("exec", {"path": "/bin/run", "env": {f"K{i}": "v" for i in range(cap + 1)}}),
        ("exec", {"path": "/bin/run", "arguments": {f"k{i}": i for i in range(cap + 1)}}),
    ]
    for op, payload in over_cases:
        out = call_args(op, payload, defer_entries=(op == "write"))
        assert isinstance(out, Outcome) and not out.success, (op, out)
        assert out.errors[0].kind is ErrorKind.invalid, (op, out.errors)

    # Advertised JSON schemas carry maxItems/maxProperties matching the wire item cap.
    assert input_schema("write")["properties"]["entries"]["maxItems"] == schemas_mod.WIRE_MAX_BATCH_ITEMS
    assert input_schema("read")["properties"]["paths"]["maxItems"] == schemas_mod.WIRE_MAX_BATCH_ITEMS
    assert input_schema("mkedge")["properties"]["edges"]["maxItems"] == schemas_mod.WIRE_MAX_BATCH_ITEMS
    assert input_schema("delete")["properties"]["if_vids"]["maxProperties"] == schemas_mod.WIRE_MAX_BATCH_ITEMS
    assert input_schema("exec")["properties"]["env"]["maxProperties"] == schemas_mod.WIRE_MAX_BATCH_ITEMS


# ---------------------------------------------------------------------------
# Part 10: exec listing and manual-discoverable description
# ---------------------------------------------------------------------------


async def test_exec_is_listed_where_the_capabilities_hold_it() -> None:
    """``exec`` is listed wherever capabilities hold it, drops under masks/allowlists, and stays on unmasked mounts."""
    system = Authority.system()
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url="sqlite+aiosqlite:///:memory:"))
    try:
        listed = [item.name for item in verb_tools(fs.capabilities(), revision=MODERN)]
        assert "exec" in listed

        without_exec = [item.name for item in verb_tools(fs.capabilities(), revision=MODERN, allowlist={"read", "ls"})]
        assert "exec" not in without_exec

        await fs.update_mount("/", deny_ops=["exec"], authority=system)
        masked_listed = [item.name for item in verb_tools(fs.capabilities(), revision=MODERN)]
        assert "exec" not in masked_listed

        await fs.add_mount(DatabaseStorage(url="sqlite+aiosqlite:///:memory:"), "/data", authority=system)
        two_mount_listed = [item.name for item in verb_tools(fs.capabilities(), revision=MODERN)]
        assert "exec" in two_mount_listed
    finally:
        await fs.close()


def test_the_description_of_exec_names_the_tools_directory() -> None:
    """The ``exec`` description names ``/bin``, a server's tools, manuals, ``args`` vs ``arguments``, and cut output."""
    expected = (
        "Run the thing at `path`: a tool listed under `/bin`, a connected server's tool under `/mcp/<server>/tools`, "
        "or a stored file that carries the executable bit. `ls /bin` lists the tools and `ls /mcp` the servers, and "
        "`read` of a tool's path is its manual. `args` are the words handed to it; "
        "`arguments` is one object for a tool, in place of words. Output past the reply is cut and not saved: "
        "narrow it with head, tail or sed -n, or redirect it to a file."
    )
    assert tool_description("exec") == expected
