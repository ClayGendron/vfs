"""Tests for MCP tool schemas, ResultPayload, annotations, call_args, and fetch_columns."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path as FilePath
from typing import Any, cast, get_args

import jsonschema
import mcp_types
import pytest
from mcp_types import methods
from pydantic import create_model

import vfs.mcp.schemas as schemas_mod
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.mcp.adapter import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS, from_call_tool_result, to_call_tool_result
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

REPO = FilePath(__file__).resolve().parents[2]
MODERN = "2025-11-25"
VALID_VID = "0123456789abcdef0123"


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


def test_every_agent_op_param_is_projected_or_withheld() -> None:
    forbidden = {"$defs", "$ref", "prefixItems", "oneOf", "anyOf", "allOf"}
    for op in sorted(AGENT_OPS):
        schema = input_schema(op)
        declared = [spec.name for spec in PARAMS[op]]
        projected = list(schema["properties"].keys())
        expected = [name for name in declared if name not in WITHHELD]
        assert projected == expected, op
        assert WITHHELD.isdisjoint(projected), op
        assert schema["additionalProperties"] is False, op
        assert forbidden.isdisjoint(_walk_keys(schema)), op

        # Fresh independent copies on repeated calls.
        copy2 = input_schema(op)
        schema["properties"]["_mutated"] = True
        assert "_mutated" not in copy2["properties"]

    glob_schema = input_schema("glob")
    assert glob_schema["properties"]["kind"]["enum"] == ["directory", "file", None]
    assert glob_schema["properties"]["columns"]["items"]["enum"] == sorted(ROW_FIELDS)
    for excluded in (*RENDER_ONLY_FIELDS, "default", "all", "populated"):
        assert excluded not in glob_schema["properties"]["columns"]["items"]["enum"]

    with pytest.raises(ValueError, match="destroy"):
        input_schema("destroy")


def test_descriptions_annotations_and_revision_gating_cover_all_revisions() -> None:
    assert set(TOOL_DESCRIPTIONS) == AGENT_OPS
    for op in sorted(AGENT_OPS):
        desc = tool_description(op)
        assert isinstance(desc, str) and len(desc.strip()) > 0
        props = set(input_schema(op)["properties"])
        cited = set(re.findall(r"`([a-z][a-z0-9_]*)`", desc))
        assert cited <= props, (op, cited - props)
        assert tool_annotations(op, revision="2024-11-05") is None
        for rev in sorted(ANNOTATED_REVISIONS):
            ann = tool_annotations(op, revision=rev)
            assert ann is not None
            assert ann.idempotent_hint is None
            if op in EXEC_OPS:
                assert (ann.read_only_hint, ann.destructive_hint, ann.open_world_hint) == (False, True, True)
            else:
                assert ann.read_only_hint == (op in READ_OPS or op == "grants")
                assert ann.destructive_hint == (op in DESTRUCTIVE_OPS)
                assert ann.open_world_hint is False
        for rev in sorted(STRUCTURED_REVISIONS):
            out = output_schema(op, revision=rev)
            assert out is not None and out["type"] == "object"
            out["mutated"] = True
            assert "mutated" not in (output_schema(op, revision=rev) or {})
        for rev in sorted(TEXT_ONLY_REVISIONS):
            assert output_schema(op, revision=rev) is None

    # cli shares output_schema on structured revisions and None on text-only revisions.
    assert output_schema("cli", revision=MODERN) is not None
    assert output_schema("cli", revision="2024-11-05") is None
    with pytest.raises(ValueError, match="2099-01-01"):
        tool_annotations("ls", revision="2099-01-01")
    with pytest.raises(ValueError, match="2099-01-01"):
        output_schema("cli", revision="2099-01-01")
    with pytest.raises(ValueError, match="destroy"):
        tool_description("destroy")
    with pytest.raises(ValueError, match="destroy"):
        output_schema("destroy", revision=MODERN)


def test_verb_tools_counts_lexical_order_and_wire_validation_across_all_five_revisions() -> None:
    db_caps = DatabaseStorage(url="sqlite+aiosqlite:///:memory:").capabilities()
    tools_db = verb_tools(db_caps, revision=MODERN)
    assert len(tools_db) == 21
    names = [t.name for t in tools_db]
    assert names == sorted(names)
    assert DEVELOPER_OPS.isdisjoint(names)
    assert "cli" not in names and "exec" not in names

    assert len(verb_tools(db_caps - {"search"}, revision=MODERN)) == 20
    assert len(verb_tools(db_caps | {"exec"}, revision=MODERN)) == 22
    assert verb_tools(db_caps, revision=MODERN, allowlist=()) == []
    assert [t.name for t in verb_tools(db_caps, revision=MODERN, allowlist={"read", "ls", "destroy"})] == ["ls", "read"]

    for rev in sorted(mcp_types.version.KNOWN_PROTOCOL_VERSIONS):
        tools = verb_tools(db_caps | {"exec"}, revision=rev)
        payload = mcp_types.ListToolsResult(tools=tools).model_dump(by_alias=True, mode="json", exclude_none=True)
        served = methods.serialize_server_result("tools/list", rev, payload)
        assert len(served["tools"]) == 22
        for item in served["tools"]:
            assert ("outputSchema" in item) == (rev in STRUCTURED_REVISIONS)
            assert ("annotations" in item) == (rev in ANNOTATED_REVISIONS)


def test_result_payload_validates_every_answer_subclass_and_forbids_wire_bytes() -> None:
    schema = output_schema("read", revision=MODERN)
    assert schema is not None
    row_props = schema["$defs"]["WireRow"]["properties"]
    assert set(row_props) - {"populated"} == ROW_FIELDS

    answers: list[Outcome] = [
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
    ]
    for ans in answers:
        reply = to_call_tool_result(ans, revision=MODERN)
        assert reply.structured_content is not None
        jsonschema.validate(instance=reply.structured_content, schema=schema)
        assert reply.structured_content["success"] == ans.success

    # Non-null data or "data" in populated rejected by derived JSON Schema.
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(
            instance={"success": True, "ops": ["read"], "errors": [], "rows": [{"path": "/a", "data": "AA=="}]},
            schema=schema,
        )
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

    assert row_props["data"]["type"] == "null"
    assert '"not":{"const":"data"}' in json.dumps(row_props["populated"], separators=(",", ":"))
    assert len(json.dumps(schema, separators=(",", ":")).encode()) < 16_384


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
        ("exec", {"path": "/tool", "arguments": ["not-dict"]}),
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
        ("exec", {"path": "/tool", "env": "not-map"}),
        ("exec", {"path": "/tool", "env": {"K": 1}}),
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
def test_call_args_rejects_bad_types_withheld_fields_bad_base64_and_nested_extras(op: Op, args: Any) -> None:
    out = call_args(op, args)
    assert isinstance(out, Outcome) and not out.success
    assert out.errors[0].kind == ErrorKind.invalid
    if op == "exec":
        assert isinstance(out, Run) and out.exit_code == 2


def test_call_args_never_echoes_request_key_and_refuses_developer_ops() -> None:
    secret_key = "secret token with space"
    out = call_args("write", {"path": "/a.txt", "content": "hi", "request_key": secret_key})
    assert isinstance(out, Outcome) and not out.success
    assert "secret" not in out.errors[0].message

    # Overlong detail message is capped at 256 chars.
    long_bad_key = "k" * 300
    over = call_args("ls", {long_bad_key: 1})
    assert isinstance(over, Outcome) and len(over.errors[0].message) <= 265

    with pytest.raises(ValueError, match="destroy"):
        call_args("destroy", {"path": "/a"})


@pytest.mark.asyncio
async def test_call_args_dispatches_every_agent_op_on_live_router_and_widens_data_fetch() -> None:
    assert fetch_columns(None) is None
    assert fetch_columns(frozenset({"path", "content"})) == frozenset({"path", "content"})
    widened = fetch_columns(frozenset({"data"}))
    assert widened == (frozenset({"data"}) | MEDIA_METADATA_COLUMNS)
    assert widened is not None and "content" not in widened

    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url="sqlite+aiosqlite:///:memory:"))
    try:
        # 1. mkdir & write (text empty + binary standard base64 + batch entries with executable)
        write_cases: list[tuple[Op, Any]] = [
            ("mkdir", {"path": "/dir"}),
            ("write", {"path": "/dir/empty.txt", "content": ""}),
            ("write", {"path": "/dir/empty.bin", "data": ""}),
            ("write", {"path": "/dir/bin.dat", "data": "+/8="}),
            (
                "write",
                {
                    "entries": [
                        {"path": "/dir/hello.txt", "content": "hello world\n"},
                        {"path": "/dir/run.sh", "content": "#!/bin/sh\necho ok\n", "executable": True},
                        {"path": "/dir/img.bin", "data": "+/8="},
                    ]
                },
            ),
        ]
        for op, raw in write_cases:
            kw = call_args(op, raw)
            assert isinstance(kw, dict), (op, kw)
            res = await getattr(fs, op)(**kw)
            assert res.success, (op, res.errors)

        # Verify decoded binary and batch types.
        kw_bin = call_args("write", {"path": "/dir/bin.dat", "data": "+/8="})
        assert isinstance(kw_bin, dict) and kw_bin["data"] == b"\xfb\xff"

        # 2. read with range + fetch_columns({"data"})
        r_kw = call_args("read", {"path": "/dir/bin.dat", "range": [0, 1], "columns": ["data"]})
        assert isinstance(r_kw, dict) and r_kw["range"] == ByteRange(0, 1)
        r_kw["columns"] = fetch_columns(r_kw["columns"])
        r_ans = await fs.read(**r_kw)
        assert r_ans.success and r_ans.rows[0].data == b"\xfb"

        # 3. stat, ls, tree, glob, grep, search
        read_cases: list[tuple[Op, Any]] = [
            ("stat", {"path": "/dir/hello.txt", "columns": None}),
            ("ls", {"path": "/", "limit": 50}),
            ("tree", {"path": "/dir"}),
            ("glob", {"pattern": "/dir/*"}),
            ("grep", {"pattern": "hello", "paths": ["/dir"]}),
            ("search", {"query": "hello", "paths": ["/dir"]}),
        ]
        for op, raw in read_cases:
            kw = call_args(op, raw)
            assert isinstance(kw, dict), (op, kw)
            res = await getattr(fs, op)(**kw)
            assert res.success, (op, res.errors)

        # 4. edit, chmod, copy, move, mkedge, traverse, rmedge
        e_kw = call_args("edit", {"path": "/dir/hello.txt", "edits": [{"old": "world", "new": "vfs"}]})
        assert isinstance(e_kw, dict) and isinstance(e_kw["edits"][0], EditOperation)
        assert (await fs.edit(**e_kw)).success

        ch_kw = call_args("chmod", {"paths": ["/dir/run.sh"], "executable": False})
        assert isinstance(ch_kw, dict) and (await fs.chmod(**ch_kw)).success

        cp_kw = call_args("copy", {"copies": [{"src": "/dir/hello.txt", "dest": "/dir/copy.txt"}]})
        assert isinstance(cp_kw, dict) and isinstance(cp_kw["copies"][0], TwoPathOperation)
        assert (await fs.copy(**cp_kw)).success

        mv_kw = call_args("move", {"moves": [{"src": "/dir/copy.txt", "dest": "/dir/moved.txt"}]})
        assert isinstance(mv_kw, dict) and isinstance(mv_kw["moves"][0], TwoPathOperation)
        assert (await fs.move(**mv_kw)).success

        me_kw = call_args(
            "mkedge",
            {
                "edges": [
                    {
                        "source": "/dir/hello.txt",
                        "target": "/dir/moved.txt",
                        "edge_type": "ref",
                        "weight": 1.0,
                        "distance": 0.5,
                    }
                ]
            },
        )
        assert isinstance(me_kw, dict) and isinstance(me_kw["edges"][0], Edge)
        assert (await fs.mkedge(**me_kw)).success

        tr_kw = call_args("traverse", {"path": "/dir/hello.txt", "method": "outbound"})
        assert isinstance(tr_kw, dict) and (await fs.traverse(**tr_kw)).success

        re_kw = call_args("rmedge", {"source": "/dir/hello.txt", "target": "/dir/moved.txt", "edge_type": "ref"})
        assert isinstance(re_kw, dict) and (await fs.rmedge(**re_kw)).success

        # 5. delete (with if_vid) & restore (with if_vids)
        stat_ans = await fs.stat("/dir/moved.txt", columns=frozenset({"path", "vid"}))
        vid = stat_ans.rows[0].vid
        assert vid is not None
        del_kw = call_args("delete", {"path": "/dir/moved.txt", "if_vid": vid, "request_key": "del-key-1"})
        assert isinstance(del_kw, dict) and (await fs.delete(**del_kw, authority=Authority.system())).success
        res_kw = call_args("restore", {"paths": ["/dir/moved.txt"], "if_vids": {"/dir/moved.txt": "absent"}})
        assert isinstance(res_kw, dict) and (await fs.restore(**res_kw, authority=Authority.system())).success

        # 6. grant, grants, revoke (plus None arguments refusal on required-path grants)
        assert isinstance(call_args("grants", None), Outcome)
        grant_cases: list[tuple[Op, Any]] = [
            ("grant", {"principal": "ada", "path": "/dir", "level": "read"}),
            ("grants", {"path": "/dir"}),
            ("revoke", {"principal": "ada", "path": "/dir"}),
        ]
        for op, raw in grant_cases:
            kw = call_args(op, raw)
            assert isinstance(kw, dict) and (await getattr(fs, op)(**kw, authority=Authority.system())).success

        # 7. exec (dispatches cleanly; memory storage has no exec capability -> refused/126)
        ex_kw = call_args("exec", {"path": "/dir/run.sh", "arguments": {"a": 1}, "env": {"K": "V"}, "stdin": "AA=="})
        assert isinstance(ex_kw, dict) and ex_kw["stdin"] == b"\x00"
        ex_ans = await fs.exec(**ex_kw)
        assert isinstance(ex_ans, Run) and ex_ans.exit_code == 126
    finally:
        await fs.close()


def test_schemas_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    spec = importlib.util.spec_from_file_location("_vfs_mcp_schemas_no_extra", REPO / "src/vfs/mcp/schemas.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        spec.loader.exec_module(module)


def test_schema_and_parser_tables_cover_every_param_kind_and_refuse_non_wire_or_unknown() -> None:
    expected = frozenset(get_args(ParamKind))
    assert frozenset(schemas_mod._KIND_SCHEMAS) == expected
    assert frozenset(schemas_mod._KIND_PARSERS) == expected

    auth_spec = ParamSpec(name="authority", kind="authority")
    with pytest.raises(ValueError, match="authority"):
        schemas_mod._kind_schema(auth_spec)
    with pytest.raises(ValueError, match="authority"):
        schemas_mod._parse_param("read", auth_spec, [])

    bogus_spec = ParamSpec(name="mystery", kind=cast("Any", "unknown_kind"))
    with pytest.raises(ValueError, match="unknown_kind"):
        schemas_mod._kind_schema(bogus_spec)
    with pytest.raises(ValueError, match="unknown_kind"):
        schemas_mod._parse_param("read", bogus_spec, [])


def test_non_canonical_base64_padding_is_refused_on_tool_args_and_inbound_media() -> None:
    # "QR==" decodes to b"A" with non-zero trailing pad bits; canonical form is "QQ==".
    bad_single = call_args("write", {"path": "/a.bin", "data": "QR=="})
    assert isinstance(bad_single, Outcome)
    assert bad_single.success is False
    assert bad_single.errors[0].kind == ErrorKind.invalid

    bad_batch = call_args("write", {"entries": [{"path": "/a.bin", "data": "QR=="}]})
    assert isinstance(bad_batch, Outcome)
    assert bad_batch.success is False
    assert bad_batch.errors[0].kind == ErrorKind.invalid

    good_single = call_args("write", {"path": "/a.bin", "data": "QQ=="})
    assert isinstance(good_single, dict) and good_single["data"] == b"A"

    bad_reply = from_call_tool_result(
        {"content": [{"type": "image", "data": "QR==", "mimeType": "image/png"}], "isError": False},
        at="/x",
    )
    assert isinstance(bad_reply, Rows)
    assert bad_reply.rows == ()
    assert any("non-canonical" in (e.message or "") for e in bad_reply.errors)

    good_reply = from_call_tool_result(
        {"content": [{"type": "image", "data": "QQ==", "mimeType": "image/png"}], "isError": False},
        at="/x",
    )
    assert isinstance(good_reply, Rows)
    assert len(good_reply.rows) == 1
    assert isinstance(good_reply.rows[0], EntryRow) and good_reply.rows[0].data == b"A"


def test_output_schema_derives_field_types_from_answer_and_row_models() -> None:
    # Changing a field's type on an answer model or row model must change the derived schema.
    changed_run = create_model("Run", __base__=Run, fuel_used=(str | None, None))
    answer_models = [changed_run if cls is Run else cls for cls in dict.fromkeys(ANSWERS.values())]
    derived = schemas_mod._build_output_schema(answer_models, ROW_TYPES)
    fuel_json = json.dumps(derived["properties"]["fuel_used"])
    assert '"string"' in fuel_json and '"integer"' not in fuel_json

    changed_row = create_model("Node", __base__=Node, depth=(str | None, None))
    row_models = [changed_row if cls is Node else cls for cls in ROW_TYPES]
    derived_row = schemas_mod._build_output_schema(list(dict.fromkeys(ANSWERS.values())), row_models)
    depth_json = json.dumps(derived_row["$defs"]["WireRow"]["properties"]["depth"])
    assert '"string"' in depth_json and '"integer"' not in depth_json
