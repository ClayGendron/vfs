"""Tests for the inbound MCP wire adapter: ``from_call_tool_result`` (native and foreign replies)."""

from __future__ import annotations

import base64
import copy
import importlib.util
import sys
from typing import Any

import mcp_types
import pytest

import vfs.mcp.testing
from vfs.mcp.budgets import WireBudgets
from vfs.mcp.reply import to_call_tool_result
from vfs.mcp.testing import from_call_tool_result
from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit, VersionRow
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.result_errors import ErrorKind, Severity
from vfs.results import (
    EmbeddingReport,
    Grant,
    Grants,
    Graph,
    Maintenance,
    Membership,
    Outcome,
    Ranking,
    RelabelReport,
    RenderingReport,
    Rows,
    Run,
    Versions,
)
from vfs.results.execution import NOT_RUN, run_of

_REV = "2025-11-25"
_PNG = b"\x89PNG\r\n\x1a\n\x00\x01\xfb\xff"
_WAV = b"RIFF\x00\x00\x00\x00WAVE"
_B64_PNG = base64.b64encode(_PNG).decode("ascii")
_B64_WAV = base64.b64encode(_WAV).decode("ascii")
_SAMPLE = b"\xfb\xff\x00"
_URLSAFE_SAMPLE = base64.urlsafe_b64encode(_SAMPLE).decode("ascii")
_STD_SAMPLE = base64.b64encode(_SAMPLE).decode("ascii")
_B64_2M = base64.urlsafe_b64encode(b"\xab" * (2 * 1024 * 1024)).decode("ascii")
_B64_OK = base64.urlsafe_b64encode(b"hello").decode("ascii")


# ---------------------------------------------------------------------------
# Shared builders and fixtures
# ---------------------------------------------------------------------------


def _entry_rows(ans: Outcome) -> tuple[EntryRow, ...]:
    assert isinstance(ans, Rows)
    rows = tuple(r for r in ans.rows if isinstance(r, EntryRow))
    assert len(rows) == len(ans.rows)
    return rows


@pytest.fixture
def b64decode_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record decoded byte lengths for every ``base64.b64decode`` call."""
    calls: list[int] = []
    real_b64decode = base64.b64decode

    def spy_b64decode(data: Any, *args: Any, **kwargs: Any) -> bytes:
        out = real_b64decode(data, *args, **kwargs)
        calls.append(len(out))
        return out

    monkeypatch.setattr(base64, "b64decode", spy_b64decode)
    return calls


def _native_image_reply(
    blocks: list[Any],
    rows: list[dict[str, Any]],
    *,
    extra_structured: dict[str, Any] | None = None,
) -> dict[str, Any]:
    structured: dict[str, Any] = {"success": True, "ops": ["read"], "errors": [], "rows": rows}
    if extra_structured:
        structured.update(extra_structured)
    return {"isError": False, "content": blocks, "structuredContent": structured}


def _foreign_valid_reply() -> dict[str, Any]:
    return {
        "isError": False,
        "structuredContent": {"summary": "ok"},
        "content": [
            {"type": "text", "text": "hello world"},
            {"type": "image", "data": _B64_PNG, "mimeType": "image/png"},
            {"type": "audio", "data": _B64_WAV, "mimeType": "audio/wav"},
            {"type": "resource", "resource": {"uri": "https://ex/doc", "text": "body", "mimeType": "text/markdown"}},
            {
                "type": "resource",
                "resource": {"uri": "https://ex/bin", "blob": _B64_PNG, "mimeType": "application/octet-stream"},
            },
            {
                "type": "resource_link",
                "uri": "javascript:alert(1)|x\ny",
                "name": "bad|name\n1",
                "mimeType": "text/html",
                "size": 12,
            },
            {"type": "resource_link", "uri": "file:///etc/passwd", "name": "   "},
            {"type": "video\n2", "url": "https://ex/v.mp4"},
        ],
    }


def _overlong_base_path() -> str:
    long_base = ("/" + "a" * 200) * 5 + "/" + "b" * (MAX_PATH_LENGTH - 1006 - 1)
    assert len(long_base) == MAX_PATH_LENGTH - 1
    return long_base


# ---------------------------------------------------------------------------
# Argument validation, input immutability, and envelope normalization
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "kwargs", "exc_type"),
    [
        ("not-a-reply", {"at": "/mnt"}, TypeError),
        ({"content": []}, {"at": 123}, TypeError),
        ({"content": []}, {"at": "/\x00bad"}, ValueError),
        ({"content": []}, {"at": "/mnt", "budgets": "bad"}, TypeError),
        ({"content": []}, {"at": "/mnt", "answer": int}, TypeError),
    ],
)
def test_from_call_tool_result_rejects_invalid_arguments(
    raw: Any,
    kwargs: dict[str, Any],
    exc_type: type[Exception],
) -> None:
    with pytest.raises(exc_type):
        from_call_tool_result(raw, **kwargs)


def test_from_call_tool_result_never_mutates_native_input() -> None:
    native_raw = _native_image_reply(
        blocks=[
            {"type": "text", "text": "shown"},
            {
                "type": "image",
                "data": _B64_PNG,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/pic.png", "dev.vfs/version": 1},
            },
            {"type": "video", "url": "https://example.invalid/v.mp4"},
        ],
        rows=[
            {
                "path": "/pic.png",
                "kind": "file",
                "source": "bytes",
                "mime_type": "image/png",
                "version": 1,
                "size_bytes": len(_PNG),
                "populated": ["kind", "source", "mime_type", "version", "size_bytes"],
            }
        ],
    )
    snap = copy.deepcopy(native_raw)
    ans = from_call_tool_result(native_raw, at="/mnt")
    assert native_raw == snap
    assert _entry_rows(ans)[0].data == _PNG


def test_from_call_tool_result_never_mutates_foreign_input() -> None:
    foreign_raw: dict[str, Any] = {
        "isError": False,
        "content": [{"type": "text", "text": "hello"}, {"type": "custom", "x": [1, 2]}],
        "structuredContent": {"k": "v"},
    }
    snap = copy.deepcopy(foreign_raw)
    ans = from_call_tool_result(foreign_raw, at="/mnt/tool")
    assert foreign_raw == snap
    assert len(_entry_rows(ans)) == 2


def test_from_call_tool_result_warns_on_non_list_content() -> None:
    bad_content = from_call_tool_result({"isError": None, "content": "oops"}, at="/mnt")
    assert _entry_rows(bad_content) == ()
    assert any(e.kind == ErrorKind.internal and e.severity == Severity.warning for e in bad_content.errors)


def test_from_call_tool_result_accepts_none_content() -> None:
    none_content = from_call_tool_result({"content": None}, at="/mnt")
    assert _entry_rows(none_content) == ()
    assert none_content.errors == []


# ---------------------------------------------------------------------------
# Native round-trip across Outcome subclasses and type inference
# ---------------------------------------------------------------------------


def test_native_round_trip_entry_rows_reattaches_media_by_row_index() -> None:
    rows_ans = Rows[EntryRow](
        ops=("read",),
        rows=(
            EntryRow(
                path=Path("/a.png"),
                kind="file",
                source="bytes",
                mime_type="image/png",
                version=1,
                data=_PNG,
                size_bytes=len(_PNG),
            ),
            EntryRow(
                path=Path("/a.png"),
                kind="file",
                source="bytes",
                mime_type="image/png",
                version=2,
                data=b"\xfb\xff",
                size_bytes=2,
            ),
            EntryRow(
                path=Path("/empty.wav"),
                kind="file",
                source="bytes",
                mime_type="audio/wav",
                version=1,
                data=b"",
                size_bytes=0,
            ),
            EntryRow(
                path=Path("/doc.pdf"),
                kind="file",
                source="bytes",
                mime_type="application/pdf",
                version=1,
                data=b"%PDF-1.4",
                size_bytes=8,
            ),
        ),
    )
    wire = to_call_tool_result(rows_ans, revision=_REV)
    assert not any(isinstance(b, mcp_types.ResourceLink) for b in wire.content)
    restored = from_call_tool_result(wire, at="/ignored")
    restored_rows = _entry_rows(restored)
    assert restored.success is True
    assert len(restored_rows) == 4
    assert restored_rows[0].data == _PNG and "data" in restored_rows[0].populated
    assert restored_rows[1].data == b"\xfb\xff" and restored_rows[1].version == 2
    assert restored_rows[2].data == b"" and "data" in restored_rows[2].populated
    assert restored_rows[3].data is None and "data" not in restored_rows[3].populated


def test_native_round_trip_change_rows() -> None:
    change_ans = Rows[Change](ops=("edit",), rows=(Change(path=Path("/f.txt"), status="updated", version=1),))
    restored = from_call_tool_result(to_call_tool_result(change_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Rows) and isinstance(restored.rows[0], Change) and restored.rows[0].version == 1


def test_native_round_trip_edge_change_rows() -> None:
    edge_change_ans = Rows[EdgeChange](
        ops=("mkedge",),
        rows=(EdgeChange(source=Path("/a"), type="ref", target=Path("/b"), status="created"),),
    )
    restored = from_call_tool_result(to_call_tool_result(edge_change_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Rows) and isinstance(restored.rows[0], EdgeChange)


def test_native_round_trip_grep_hit_rows() -> None:
    grep_ans = Rows[GrepHit](
        ops=("grep",),
        rows=(GrepHit(path=Path("/g.txt"), lines=[GrepLine(number=1, start=0, end=3, content="hit")]),),
    )
    restored = from_call_tool_result(to_call_tool_result(grep_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Rows) and isinstance(restored.rows[0], GrepHit)


def test_native_round_trip_ranking_reattaches_search_hit_media() -> None:
    ranking_ans = Ranking(
        ops=("search",),
        rows=(
            SearchHit(
                path=Path("/hit.png"),
                kind="file",
                source="bytes",
                mime_type="image/png",
                data=_PNG,
                size_bytes=len(_PNG),
                score=0.9,
            ),
        ),
        legs={"vector": 1},
    )
    restored = from_call_tool_result(to_call_tool_result(ranking_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Ranking) and restored.rows[0].data == _PNG and restored.legs == {"vector": 1}


def test_native_round_trip_graph() -> None:
    graph_ans = Graph(
        ops=("traverse",),
        nodes=(Node(path=Path("/a"), depth=0), Node(path=Path("/b"), depth=1)),
        edges=(EdgeRow(source=Path("/a"), type="ref", target=Path("/b")),),
    )
    restored = from_call_tool_result(to_call_tool_result(graph_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Graph) and len(restored.nodes) == 2 and len(restored.edges) == 1


def test_native_round_trip_grants() -> None:
    grants_ans = Grants(
        ops=("grants",),
        grants=(Grant(principal_id="alice", path_prefix=Path("/"), level="read"),),
        members=(Membership(principal_id="alice", group_id="group:eng"),),
        relabel=RelabelReport(rows=3, statements=1),
    )
    restored = from_call_tool_result(to_call_tool_result(grants_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Grants) and restored.grants and restored.grants[0].principal_id == "alice"


def test_native_round_trip_maintenance() -> None:
    maint_ans = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=5),
        embedding=EmbeddingReport(model="hash/blake2b-tokens-bigrams@64", embedded=5),
    )
    restored = from_call_tool_result(to_call_tool_result(maint_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Maintenance) and restored.rendering is not None and restored.rendering.rendered == 5


def test_native_round_trip_run_with_nonzero_exit() -> None:
    run_ans = Run(ops=("cli",), stdout="out\n", stderr="err\n", exit_code=1, statuses=((1,),), fuel_used=42)
    restored = from_call_tool_result(to_call_tool_result(run_ans, revision=_REV), at="/mnt")
    assert isinstance(restored, Run) and restored.success is True and restored.exit_code == 1
    assert restored.statuses == ((1,),)


def test_native_round_trip_bare_outcome() -> None:
    restored = from_call_tool_result(to_call_tool_result(Outcome(ops=("holds",)), revision=_REV), at="/mnt")
    assert type(restored) is Outcome and restored.success is True


@pytest.mark.parametrize(
    ("structured", "expected_type", "exact"),
    [
        ({"ops": ["versions"], "errors": [], "rows": [{"path": "/v.txt"}]}, Rows, False),
        ({"ops": ["future"], "errors": [], "stdout": "hi"}, Run, False),
        ({"ops": ["future"], "errors": [], "nodes": []}, Graph, False),
        ({"ops": ["future"], "errors": [], "grants": []}, Grants, False),
        ({"ops": ["future"], "errors": [], "rendering": None}, Maintenance, False),
        ({"ops": ["future"], "errors": [], "rows": [], "legs": ["lexical"]}, Ranking, False),
        ({"ops": ["future"], "errors": [], "success": True}, Outcome, True),
    ],
)
def test_native_unknown_op_infers_outcome_subclass_from_keys(
    structured: dict[str, Any],
    expected_type: type[Outcome],
    exact: bool,
) -> None:
    restored = from_call_tool_result({"structuredContent": structured}, at="/mnt")
    if exact:
        assert type(restored) is expected_type
    else:
        assert isinstance(restored, expected_type)


def test_native_explicit_answer_override_selects_target_type() -> None:
    overridden = from_call_tool_result(
        {"structuredContent": {"ops": ["future"], "errors": [], "rows": [{"path": "/c.txt", "status": "created"}]}},
        at="/mnt",
        answer=Rows[Change],
    )
    assert isinstance(overridden, Rows) and isinstance(overridden.rows[0], Change)


# ---------------------------------------------------------------------------
# Quarantine shift, forged metadata, and verdict reconciliation
# ---------------------------------------------------------------------------


def test_quarantined_row_does_not_shift_wire_index_media_attachment() -> None:
    """Wire row 0 is quarantined; ``dev.vfs/row=0`` must never attach to surviving wire row 1."""
    shift_reply = _native_image_reply(
        blocks=[
            {
                "type": "image",
                "data": _B64_PNG,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 0},
            },
            {
                "type": "image",
                "data": _B64_PNG,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/wrong.png", "dev.vfs/row": 1},
            },
            {
                "type": "image",
                "data": _B64_PNG,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 1, "dev.vfs/version": 99},
            },
            {
                "type": "image",
                "data": _B64_PNG,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 1, "dev.vfs/version": 2},
            },
            {
                "type": "image",
                "data": _B64_PNG,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 1, "dev.vfs/version": 2},
            },
        ],
        rows=[
            {"path": "/\x00bad"},
            {"path": "/ok.png", "kind": "file", "source": "bytes", "mime_type": "image/png", "version": 2},
        ],
    )
    ans = from_call_tool_result(shift_reply, at="/mnt")
    shift_rows = _entry_rows(ans)
    assert len(shift_rows) == 1
    assert shift_rows[0].data == _PNG
    assert len(ans.errors) == 5


@pytest.mark.parametrize(
    "bad_block",
    [
        "not-a-block",
        {"type": ""},
        {"type": "resource", "resource": {"uri": "vfs:///a.png", "text": "x"}},
        {"type": "image", "data": 123, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/dup.png"}},
        {"type": "image", "data": _B64_PNG, "mimeType": "audio/wav", "_meta": {"dev.vfs/path": "/dup.png"}},
        {"type": "audio", "data": _B64_WAV, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/dup.png"}},
        {"type": "image", "data": _B64_PNG, "mimeType": "image/png"},
        {"type": "image", "data": _B64_PNG, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/\x00bad"}},
        {
            "type": "image",
            "data": _B64_PNG,
            "mimeType": "image/png",
            "_meta": {"dev.vfs/path": "/dup.png", "dev.vfs/version": True},
        },
        {
            "type": "image",
            "data": _B64_PNG,
            "mimeType": "image/png",
            "_meta": {"dev.vfs/path": "/dup.png", "dev.vfs/row": True},
        },
        {
            "type": "image",
            "data": _B64_PNG,
            "mimeType": "image/png",
            "_meta": {"dev.vfs/path": "/dup.png", "dev.vfs/row": -1},
        },
        {"type": "image", "data": _B64_PNG, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/dup.png"}},
        {"type": "image", "data": _B64_PNG, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/missing.png"}},
        {"type": "image", "data": _B64_PNG, "mimeType": "image/jpeg", "_meta": {"dev.vfs/path": "/one.png"}},
    ],
)
def test_forged_native_content_block_rejected_without_attaching(bad_block: Any) -> None:
    reply = _native_image_reply(
        blocks=[bad_block],
        rows=[
            {"path": "/dup.png", "kind": "file", "source": "bytes", "mime_type": "image/png"},
            {"path": "/dup.png", "kind": "file", "source": "bytes", "mime_type": "image/png"},
            {"path": "/one.png", "kind": "file", "source": "bytes", "mime_type": "image/png"},
        ],
    )
    ans = from_call_tool_result(reply, at="/mnt")
    assert all(r.data is None for r in _entry_rows(ans))
    assert len(ans.errors) == 1


def test_native_unknown_block_preserved_beside_existing_vfs_blocks() -> None:
    reply = _native_image_reply(
        blocks=[{"type": "video", "url": "https://example.invalid/v.mp4"}],
        rows=[{"path": "/one.png", "kind": "file", "source": "bytes", "mime_type": "image/png"}],
        extra_structured={"vfs.blocks": {"existing": {"type": "x"}}},
    )
    ans = from_call_tool_result(reply, at="/mnt")
    blocks = (ans.model_extra or {})["vfs.blocks"]
    assert blocks["0"] == {"type": "video", "url": "https://example.invalid/v.mp4"}
    assert blocks["existing"] == {"type": "x"}


def test_native_oversized_unknown_block_emits_truncated_warning() -> None:
    huge_unknown = from_call_tool_result(
        {
            "isError": False,
            "content": [{"type": "video", "blob": "x" * 9000}],
            "structuredContent": {"success": True, "ops": ["holds"], "errors": []},
        },
        at="/mnt",
        budgets=WireBudgets(payload_bytes=8192),
    )
    assert any(e.kind == ErrorKind.truncated for e in huge_unknown.errors)


def test_native_image_block_on_run_emits_unmatched_warning() -> None:
    run_with_img = from_call_tool_result(
        {
            "isError": False,
            "content": [
                {"type": "image", "data": _B64_PNG, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/a.png"}}
            ],
            "structuredContent": {"success": True, "ops": ["cli"], "errors": [], "stdout": "ok\n", "exit_code": 0},
        },
        at="/mnt",
    )
    assert isinstance(run_with_img, Run) and run_with_img.stdout == "ok\n" and run_with_img.success is True
    assert len(run_with_img.errors) == 1 and run_with_img.errors[0].severity == Severity.warning


@pytest.mark.parametrize(("is_error", "structured_success"), [(True, True), (False, False)])
def test_native_contradictory_verdict_adds_fatal_claim_error(is_error: bool, structured_success: bool) -> None:
    ans = from_call_tool_result(
        {
            "isError": is_error,
            "structuredContent": {"success": structured_success, "ops": ["read"], "errors": [], "rows": []},
        },
        at="/mnt",
    )
    assert ans.success is False
    assert any("vfs.claim" in (e.data or {}) for e in ans.errors)


def test_native_fatal_result_error_forces_failure_despite_is_error_false() -> None:
    fatal_err = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "success": True,
                "ops": ["read"],
                "errors": [{"kind": "vfs.not_found", "message": "missing"}],
                "rows": [],
            },
        },
        at="/mnt",
    )
    assert fatal_err.success is False


def test_native_retired_observations_shape_fails_closed() -> None:
    old_obs = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": [], "errors": [], "observations": []}},
        at="/mnt",
    )
    assert type(old_obs) is Outcome and old_obs.success is False


def test_native_damaged_run_returns_not_run_exit_code() -> None:
    bad_run = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": ["cli"], "errors": [], "exit_code": "bad"}},
        at="/mnt",
    )
    assert isinstance(bad_run, Run) and bad_run.success is False and bad_run.exit_code == NOT_RUN


# ---------------------------------------------------------------------------
# First-fit media budgets and legacy embedded row['data']
# ---------------------------------------------------------------------------


def test_native_first_fit_media_budgets_skip_over_budget_blocks_without_decoding(b64decode_calls: list[int]) -> None:
    mib = 1 << 20
    sizes = [mib + 1, mib, mib, mib, mib - 3, 4, 3]
    rows_payload = [
        {"path": f"/f{i}.png", "kind": "file", "source": "bytes", "mime_type": "image/png"} for i in range(len(sizes))
    ]
    blocks = [
        {
            "type": "image",
            "data": base64.b64encode(bytes([i + 1]) * sz).decode("ascii"),
            "mimeType": "image/png",
            "_meta": {"dev.vfs/path": f"/f{i}.png"},
        }
        for i, sz in enumerate(sizes)
    ]
    ans = from_call_tool_result(_native_image_reply(blocks, rows_payload), at="/mnt")
    ans_rows = _entry_rows(ans)
    assert len(b64decode_calls) == 5
    assert sum(b64decode_calls) == 4 * mib
    assert ans_rows[0].data is None
    assert ans_rows[1].data is not None and len(ans_rows[1].data) == mib
    assert ans_rows[4].data is not None and len(ans_rows[4].data) == mib - 3
    assert ans_rows[5].data is None
    assert ans_rows[6].data == b"\x07\x07\x07"
    assert sum(1 for e in ans.errors if e.kind == ErrorKind.truncated) == 2


def test_native_legacy_urlsafe_row_data_matches_standard_image_block() -> None:
    reply = _native_image_reply(
        blocks=[
            {"type": "image", "data": _STD_SAMPLE, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/match.png"}}
        ],
        rows=[
            {
                "path": "/match.png",
                "source": "bytes",
                "mime_type": "image/png",
                "data": _URLSAFE_SAMPLE,
                "populated": ["source", "mime_type", "data"],
            }
        ],
    )
    ans = from_call_tool_result(reply, at="/mnt")
    assert _entry_rows(ans)[0].data == _SAMPLE
    assert ans.errors == []


def test_native_legacy_empty_row_data_decodes_as_empty_bytes() -> None:
    reply = _native_image_reply(
        blocks=[],
        rows=[
            {
                "path": "/empty_legacy.png",
                "source": "bytes",
                "mime_type": "image/png",
                "data": "",
                "populated": ["source", "mime_type", "data"],
            }
        ],
    )
    ans = from_call_tool_result(reply, at="/mnt")
    assert _entry_rows(ans)[0].data == b""
    assert ans.errors == []


@pytest.mark.parametrize(
    ("row_b64", "expected_bytes", "block_b64"),
    [
        (_URLSAFE_SAMPLE, _SAMPLE, base64.b64encode(b"\x01" * 6).decode("ascii")),
        (_URLSAFE_SAMPLE, _SAMPLE, "!!!!"),
        (_URLSAFE_SAMPLE, _SAMPLE, base64.b64encode(b"\x01").decode("ascii")),
        ("AA==", b"\x00", "AB=="),
        (_URLSAFE_SAMPLE, _SAMPLE, base64.b64encode(b"\x01\x02\x03").decode("ascii")),
    ],
)
def test_native_legacy_row_data_rejects_disagreeing_image_block(
    row_b64: str,
    expected_bytes: bytes,
    block_b64: str,
) -> None:
    reply = _native_image_reply(
        blocks=[{"type": "image", "data": block_b64, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/item.png"}}],
        rows=[
            {
                "path": "/item.png",
                "source": "bytes",
                "mime_type": "image/png",
                "data": row_b64,
                "populated": ["source", "mime_type", "data"],
            }
        ],
    )
    ans = from_call_tool_result(reply, at="/mnt")
    assert _entry_rows(ans)[0].data == expected_bytes
    assert len(ans.errors) == 1


def test_native_legacy_row_data_strips_oversized_base64_without_decoding(b64decode_calls: list[int]) -> None:
    huge_b64 = "A" * 4000
    ans = from_call_tool_result(
        _native_image_reply(
            blocks=[],
            rows=[
                {
                    "path": "/big.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": huge_b64,
                    "populated": ["source", "data"],
                },
                {
                    "path": "/raw_over.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": "AAAA",
                    "populated": ["source", "data"],
                },
            ],
        ),
        at="/mnt",
        budgets=WireBudgets(media_block_bytes=2, media_bytes=10),
    )
    assert all(r.data is None and "data" not in r.populated for r in _entry_rows(ans))
    assert b64decode_calls == []
    assert all(huge_b64[:32] not in err.message for err in ans.errors)


def test_native_legacy_row_data_strips_invalid_base64_syntax(b64decode_calls: list[int]) -> None:
    ans = from_call_tool_result(
        _native_image_reply(
            blocks=[],
            rows=[
                {
                    "path": "/bad1.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": "abc",
                    "populated": ["source", "data"],
                },
                {
                    "path": "/bad2.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": "A+_-",
                    "populated": ["source", "data"],
                },
                {
                    "path": "/badpad.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": "AB==",
                    "populated": ["source", "data"],
                },
            ],
        ),
        at="/mnt",
        budgets=WireBudgets(media_block_bytes=2, media_bytes=10),
    )
    assert all(r.data is None and "data" not in r.populated for r in _entry_rows(ans))
    # Only AB== reaches b64decode for pad-bit check; invalid syntax is rejected before decode.
    assert len(b64decode_calls) == 1


def test_native_zero_media_budget_rejects_empty_legacy_row_data(b64decode_calls: list[int]) -> None:
    ans = from_call_tool_result(
        _native_image_reply(
            blocks=[],
            rows=[{"path": "/z1.png", "source": "bytes", "mime_type": "image/png", "data": "", "populated": ["data"]}],
        ),
        at="/mnt",
        budgets=WireBudgets(media_blocks=0),
    )
    assert _entry_rows(ans)[0].data is None
    assert b64decode_calls == []
    assert sum(1 for e in ans.errors if e.kind == ErrorKind.truncated) == 1


def test_native_zero_media_budget_rejects_empty_image_block(b64decode_calls: list[int]) -> None:
    ans = from_call_tool_result(
        _native_image_reply(
            blocks=[{"type": "image", "data": "", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/z2.png"}}],
            rows=[{"path": "/z2.png", "source": "bytes", "mime_type": "image/png"}],
        ),
        at="/mnt",
        budgets=WireBudgets(media_blocks=0),
    )
    assert _entry_rows(ans)[0].data is None
    assert b64decode_calls == []
    assert sum(1 for e in ans.errors if e.kind == ErrorKind.truncated) == 1


@pytest.mark.parametrize("bad_b64", ["AB==", "-_8=", "SGVsbG8", "SGVs\nbG8=", "éééé"])
def test_native_image_block_rejects_non_rfc4648_base64_without_leaking(bad_b64: str) -> None:
    ans = from_call_tool_result(
        _native_image_reply(
            blocks=[{"type": "image", "data": bad_b64, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/b.png"}}],
            rows=[{"path": "/b.png", "source": "bytes", "mime_type": "image/png"}],
        ),
        at="/mnt",
    )
    assert _entry_rows(ans)[0].data is None
    assert len(ans.errors) == 1
    assert bad_b64 not in ans.errors[0].message


# ---------------------------------------------------------------------------
# Foreign MCP replies: block projection, extras, quarantine, and budgets
# ---------------------------------------------------------------------------


def test_foreign_reply_projects_all_block_types_into_rows() -> None:
    ans = from_call_tool_result(_foreign_valid_reply(), at="/mcp/tool")
    rows = _entry_rows(ans)
    assert ans.success is True
    assert [str(r.path) for r in rows] == [f"/mcp/tool/{i}" for i in range(8)]
    assert rows[0].content == "hello world" and rows[0].mime_type == "text/plain"
    assert rows[1].data == _PNG and rows[1].size_bytes == len(_PNG)
    assert rows[2].data == _WAV
    assert rows[3].content == "body" and rows[3].mime_type == "text/markdown"
    assert rows[4].data == _PNG and rows[4].mime_type == "application/octet-stream"
    assert rows[5].content == "[link javascript:alert(1)?x y text/html 12B -- bad?name 1]"
    assert rows[6].content == "[link file:///etc/passwd]"
    assert rows[7].content == "[unknown block video 2]"


def test_foreign_reply_preserves_structured_content_extra() -> None:
    ans = from_call_tool_result(_foreign_valid_reply(), at="/mcp/tool")
    assert (ans.model_extra or {})["structured"] == {"summary": "ok"}


def test_foreign_reply_records_resource_links_without_blobs() -> None:
    ans = from_call_tool_result(_foreign_valid_reply(), at="/mcp/tool")
    links = (ans.model_extra or {})["links"]
    assert links["3"] == {"uri": "https://ex/doc", "mimeType": "text/markdown"}
    assert links["4"] == {"uri": "https://ex/bin", "mimeType": "application/octet-stream"}
    assert "blob" not in links["4"]
    assert links["5"]["uri"] == "javascript:alert(1)|x\ny"


def test_foreign_reply_records_unknown_block_in_vfs_blocks() -> None:
    ans = from_call_tool_result(_foreign_valid_reply(), at="/mcp/tool")
    assert (ans.model_extra or {})["vfs.blocks"]["7"] == {"type": "video\n2", "url": "https://ex/v.mp4"}


@pytest.mark.parametrize(
    "bad_block",
    [
        "not-a-dict",
        {"type": ""},
        {"type": "text", "text": 42},
        {"type": "image", "data": "bad!", "mimeType": "image/png"},
        {"type": "image", "data": _B64_PNG},
        {"type": "resource", "resource": {"uri": ""}},
        {"type": "resource", "resource": {"uri": "https://ex/both", "text": "a", "blob": _B64_PNG}},
        {"type": "resource", "resource": {"uri": "https://ex/m", "text": "a", "mimeType": ""}},
        {"type": "resource", "resource": {"uri": "https://ex/t", "text": 99}},
        {"type": "resource", "resource": {"uri": "https://ex/b", "blob": 99}},
        {"type": "resource", "resource": {"uri": "https://ex/b2", "blob": "bad!"}},
        {"type": "resource_link", "uri": "https://ex/no-name"},
        {"type": "resource_link", "uri": "https://ex/neg", "name": "n", "size": -1},
    ],
)
def test_foreign_reply_quarantines_malformed_block(bad_block: Any) -> None:
    ans = from_call_tool_result({"isError": False, "content": [bad_block]}, at="/mcp/tool")
    assert _entry_rows(ans) == ()
    assert len(ans.errors) == 1


def test_foreign_empty_content_with_structured_content_emits_json_row() -> None:
    ans = from_call_tool_result({"isError": False, "content": [], "structuredContent": [1, 2, 3]}, at="/mcp/tool")
    rows = _entry_rows(ans)
    assert len(rows) == 1
    assert rows[0].path == Path("/mcp/tool/0")
    assert rows[0].content == "[1,2,3]"
    assert rows[0].mime_type == "application/json"
    assert (ans.model_extra or {})["structured"] == [1, 2, 3]


def test_foreign_empty_reply_returns_empty_rows() -> None:
    empty = from_call_tool_result({"isError": False, "content": []}, at="/mcp/tool")
    assert _entry_rows(empty) == ()
    assert not empty.model_extra


def test_foreign_oversized_structured_content_emits_truncated_warning() -> None:
    big_struct = from_call_tool_result(
        {"isError": False, "content": [], "structuredContent": {"s": "x" * 9000}},
        at="/mcp/tool",
        budgets=WireBudgets(payload_bytes=8192),
    )
    assert _entry_rows(big_struct) == ()
    assert "structured" not in (big_struct.model_extra or {})
    assert any(
        e.kind == ErrorKind.truncated and (e.data or {}).get("vfs.elided") == {"blocks": 1} for e in big_struct.errors
    )


def test_foreign_overlong_synthetic_path_quarantined_for_structured_fallback() -> None:
    ans = from_call_tool_result({"content": [], "structuredContent": [1]}, at=_overlong_base_path())
    assert _entry_rows(ans) == () and len(ans.errors) == 1


def test_foreign_overlong_synthetic_path_quarantined_for_content_block() -> None:
    ans = from_call_tool_result({"content": [{"type": "text", "text": "x"}]}, at=_overlong_base_path())
    assert _entry_rows(ans) == () and len(ans.errors) == 1


def test_foreign_zero_media_budget_leaves_metadata_only_rows_for_empty_media() -> None:
    ans = from_call_tool_result(
        {
            "content": [
                {"type": "image", "data": "", "mimeType": "image/png"},
                {"type": "resource", "resource": {"uri": "https://ex/z", "blob": ""}},
            ]
        },
        at="/mcp/tool",
        budgets=WireBudgets(media_blocks=0),
    )
    rows = _entry_rows(ans)
    assert len(rows) == 2
    assert all(r.data is None and r.source == "bytes" for r in rows)
    assert sum(1 for e in ans.errors if e.kind == ErrorKind.truncated) == 2


def test_foreign_over_budget_media_leaves_metadata_only_rows() -> None:
    ans = from_call_tool_result(
        {
            "content": [
                {"type": "image", "data": _B64_PNG, "mimeType": "image/png"},
                {"type": "resource", "resource": {"uri": "https://ex/big", "blob": _B64_PNG}},
            ]
        },
        at="/mcp/tool",
        budgets=WireBudgets(media_block_bytes=2, media_bytes=2),
    )
    rows = _entry_rows(ans)
    assert len(rows) == 2
    assert all(r.data is None for r in rows)
    assert sum(1 for e in ans.errors if e.kind == ErrorKind.truncated) == 2


def test_foreign_bulk_blocks_stop_at_payload_byte_budget_with_elided_count() -> None:
    many_blocks = [{"type": "text", "text": "a" * 1024} for _ in range(10_000)]
    capped = from_call_tool_result({"content": many_blocks}, at="/mcp/bulk", budgets=WireBudgets(payload_bytes=32_768))
    assert isinstance(capped, Rows)
    kept = len(capped.rows)
    assert 1 <= kept < 100
    assert capped.errors[-1].kind == ErrorKind.truncated
    assert (capped.errors[-1].data or {})["vfs.elided"] == {"blocks": 10_000 - kept}


def test_foreign_is_error_returns_run_with_joined_stderr() -> None:
    """Foreign ``isError=True`` becomes ``Run(exit_code=1, success=True)`` with joined text on stderr."""
    reply = mcp_types.CallToolResult(
        is_error=True,
        content=[
            mcp_types.TextContent(text="line 1"),
            mcp_types.ImageContent(data=_B64_PNG, mime_type="image/png"),
            mcp_types.TextContent(text="line 2"),
        ],
        structured_content={"code": "E_RATE"},
    )
    ans = from_call_tool_result(reply, at="/mcp/tool")
    assert type(ans) is Run
    assert ans.success is True
    assert ans.exit_code == 1
    assert ans.stdout == ""
    assert ans.stderr == "line 1\nline 2"
    assert (ans.model_extra or {})["structured"] == {"code": "E_RATE"}
    assert run_of(ans) is ans


def test_foreign_non_boolean_is_error_fails_closed_as_run_with_warnings() -> None:
    bad_err = from_call_tool_result(
        {"isError": "yes", "content": ["bad", {"type": "text", "text": 5}, {"type": "text", "text": "ok"}]},
        at="/mcp/tool",
    )
    assert type(bad_err) is Run
    assert bad_err.success is True
    assert bad_err.exit_code == 1
    assert bad_err.stderr == "ok"
    assert len(bad_err.errors) == 3
    assert all(e.severity == Severity.warning for e in bad_err.errors)


# ---------------------------------------------------------------------------
# Legacy data budgets for non-list rows, Graph.nodes, raw bytes, quarantine
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rows_shape", ["dict", "tuple"])
@pytest.mark.parametrize("budgets", [WireBudgets(), WireBudgets(media_blocks=0)])
def test_legacy_non_list_rows_respect_media_budgets_without_decoding(
    b64decode_calls: list[int],
    rows_shape: str,
    budgets: WireBudgets,
) -> None:
    row_dict: dict[str, Any] = {
        "path": "/bomb.bin",
        "source": "bytes",
        "data": _B64_2M,
        "populated": ["source", "data"],
    }
    raw_rows: Any = row_dict if rows_shape == "dict" else (row_dict,)
    ans = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": ["read"], "errors": [], "success": True, "rows": raw_rows}},
        at="/mnt",
        budgets=budgets,
    )
    rows = _entry_rows(ans)
    assert len(rows) == 1
    assert rows[0].data is None
    assert "data" not in rows[0].populated
    assert any(e.kind == ErrorKind.truncated for e in ans.errors)
    assert b64decode_calls == []


def test_legacy_graph_nodes_strip_oversized_base64_without_decoding(b64decode_calls: list[int]) -> None:
    ans = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["traverse"],
                "errors": [],
                "success": True,
                "nodes": [{"path": "/bomb.bin", "depth": 0, "data": _B64_2M}],
                "edges": [],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_blocks=0),
    )
    assert isinstance(ans, Graph)
    assert len(ans.nodes) == 1 and ans.nodes[0].data is None
    assert any(e.kind == ErrorKind.truncated for e in ans.errors)
    assert b64decode_calls == []


def test_legacy_graph_nodes_attach_small_valid_base64() -> None:
    ans = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["traverse"],
                "errors": [],
                "success": True,
                "nodes": [{"path": "/ok.bin", "depth": 0, "data": _B64_OK}],
                "edges": [],
            },
        },
        at="/mnt",
    )
    assert isinstance(ans, Graph)
    assert ans.nodes[0].data == b"hello" and "data" in ans.nodes[0].populated


def test_legacy_graph_empty_dict_nodes_returns_empty_graph() -> None:
    ans = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {"ops": ["traverse"], "errors": [], "success": True, "nodes": {}, "edges": []},
        },
        at="/mnt",
    )
    assert isinstance(ans, Graph)
    assert ans.nodes == () and ans.errors == []


@pytest.mark.parametrize("raw_val", [b"x" * 16, bytearray(b"y" * 16), memoryview(b"z" * 16)])
def test_legacy_raw_binary_values_rejected_over_media_budget(raw_val: bytes | bytearray | memoryview) -> None:
    blocked = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["read"],
                "errors": [],
                "success": True,
                "rows": [{"path": "/raw.bin", "source": "bytes", "data": raw_val}],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_block_bytes=8, media_bytes=8),
    )
    assert _entry_rows(blocked)[0].data is None
    assert any(e.kind == ErrorKind.truncated for e in blocked.errors)


@pytest.mark.parametrize("raw_val", [b"x" * 16, bytearray(b"y" * 16), memoryview(b"z" * 16)])
def test_legacy_raw_binary_values_admitted_within_media_budget(raw_val: bytes | bytearray | memoryview) -> None:
    admitted = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["read"],
                "errors": [],
                "success": True,
                "rows": [{"path": "/raw.bin", "source": "bytes", "data": raw_val}],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_block_bytes=32, media_bytes=32),
    )
    assert _entry_rows(admitted)[0].data == bytes(raw_val)


def test_legacy_quarantined_sibling_does_not_consume_media_budget(b64decode_calls: list[int]) -> None:
    ans = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["read"],
                "errors": [],
                "success": True,
                "rows": [
                    {"path": "/\x00bad", "source": "bytes", "data": _B64_OK},
                    "not-a-mapping",
                    {"path": "/valid.bin", "source": "bytes", "data": _B64_OK},
                ],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_blocks=1),
    )
    rows = _entry_rows(ans)
    assert len(rows) == 1
    assert rows[0].path == Path("/valid.bin")
    assert rows[0].data == b"hello"
    assert not any(e.kind == ErrorKind.truncated for e in ans.errors)
    assert len(b64decode_calls) == 1


def test_legacy_none_rows_returns_empty_rows() -> None:
    none_rows = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": ["read"], "errors": [], "success": True, "rows": None}},
        at="/mnt",
    )
    assert isinstance(none_rows, Rows) and none_rows.rows == ()


def test_versions_round_trip_and_next_versions_budget() -> None:
    key = f"2.{'a' * 20}"
    ans = Versions(
        ops=("versions",),
        rows=(VersionRow(path=Path("/a.txt"), version=3, vid="b" * 20, size_bytes=5),),
        next_versions={Path("/a.txt"): key},
    )
    wire = to_call_tool_result(ans, revision=_REV)
    assert wire.structured_content is not None and wire.structured_content["next_versions"] == {"/a.txt": key}
    restored = from_call_tool_result(wire, at="/ignored")
    assert isinstance(restored, Versions) and restored.next_versions == {Path("/a.txt"): key}
    inferred = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {"ops": [], "errors": [], "success": True, "next_versions": {"/a.txt": key}},
        },
        at="/ignored",
    )
    assert isinstance(inferred, Versions) and inferred.next_versions == {Path("/a.txt"): key}
    inferred_rows = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": [], "errors": [], "success": True, "rows": []}},
        at="/ignored",
    )
    assert isinstance(inferred_rows, Rows) and not isinstance(inferred_rows, Versions) and inferred_rows.rows == ()
    huge = Versions(
        ops=("versions",),
        rows=(VersionRow(path=Path("/a.txt"), version=3, vid="b" * 20, size_bytes=5),),
        next_versions={Path(f"/f/{i}.txt"): key for i in range(400)},
    )
    tight = to_call_tool_result(huge, revision=_REV, budgets=WireBudgets(payload_bytes=8_192))
    assert tight.structured_content is not None and "next_versions" not in tight.structured_content
    assert any(e.kind is ErrorKind.truncated for e in from_call_tool_result(tight, at="/ignored").errors)


def test_the_testing_module_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The module's source runs as a copy no other test can import, so ``vfs.mcp.testing`` itself stays whole."""
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    spec = importlib.util.spec_from_file_location("vfs_mcp_testing_without_extra", vfs.mcp.testing.__file__)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ImportError, match=r"install vfs-py\[mcp\]$") as raised:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert isinstance(raised.value.__cause__, ModuleNotFoundError)
    assert "vfs_mcp_testing_without_extra" not in sys.modules
    assert sys.modules["vfs.mcp.testing"] is vfs.mcp.testing
