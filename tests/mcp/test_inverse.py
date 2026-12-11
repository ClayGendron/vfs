"""Tests for the inbound MCP wire adapter: ``from_call_tool_result`` (native and foreign replies)."""

from __future__ import annotations

import base64
import copy
from typing import Any

import mcp_types
import pytest

from vfs.mcp.adapter import WireBudgets, from_call_tool_result, to_call_tool_result
from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit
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
)
from vfs.results.execution import NOT_RUN, run_of

_REV = "2025-11-25"
_PNG = b"\x89PNG\r\n\x1a\n\x00\x01\xfb\xff"
_WAV = b"RIFF\x00\x00\x00\x00WAVE"


def _entry_rows(ans: Outcome) -> tuple[EntryRow, ...]:
    assert isinstance(ans, Rows)
    rows = tuple(r for r in ans.rows if isinstance(r, EntryRow))
    assert len(rows) == len(ans.rows)
    return rows


def test_from_call_tool_result_validates_arguments_and_never_mutates_input() -> None:
    """Bad caller arguments raise immediately, and input mappings/lists are never mutated."""
    with pytest.raises(TypeError):
        from_call_tool_result("not-a-reply", at="/mnt")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError):
        from_call_tool_result({"content": []}, at=123)  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError):
        from_call_tool_result({"content": []}, at="/\x00bad")
    with pytest.raises(TypeError):
        from_call_tool_result({"content": []}, at="/mnt", budgets="bad")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError):
        from_call_tool_result({"content": []}, at="/mnt", answer=int)  # ty: ignore[invalid-argument-type]

    native_raw: dict[str, Any] = {
        "isError": False,
        "content": [
            {"type": "text", "text": "shown"},
            {
                "type": "image",
                "data": base64.b64encode(_PNG).decode("ascii"),
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/pic.png", "dev.vfs/version": 1},
            },
            {"type": "video", "url": "https://example.invalid/v.mp4"},
        ],
        "structuredContent": {
            "success": True,
            "ops": ["read"],
            "errors": [],
            "rows": [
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
        },
    }
    native_snap = copy.deepcopy(native_raw)
    native_ans = from_call_tool_result(native_raw, at="/mnt")
    assert native_raw == native_snap
    assert _entry_rows(native_ans)[0].data == _PNG

    foreign_raw: dict[str, Any] = {
        "isError": False,
        "content": [{"type": "text", "text": "hello"}, {"type": "custom", "x": [1, 2]}],
        "structuredContent": {"k": "v"},
    }
    foreign_snap = copy.deepcopy(foreign_raw)
    foreign_ans = from_call_tool_result(foreign_raw, at="/mnt/tool")
    assert foreign_raw == foreign_snap
    assert len(_entry_rows(foreign_ans)) == 2

    # Raw mapping envelope normalization for None and non-list content.
    bad_content = from_call_tool_result({"isError": None, "content": "oops"}, at="/mnt")
    assert _entry_rows(bad_content) == ()
    assert any(e.kind == ErrorKind.internal and e.severity == Severity.warning for e in bad_content.errors)

    none_content = from_call_tool_result({"content": None}, at="/mnt")
    assert _entry_rows(none_content) == () and none_content.errors == []


def test_native_round_trip_across_all_seven_outcome_subclasses() -> None:
    """Every Outcome subclass, media block, duplicate path, unknown op, and answer override round-trips."""
    # 1. Rows[EntryRow] with PNG, empty audio, duplicate paths (dev.vfs/row), and ResourceLink ignored.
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

    # 2. Rows[Change], Rows[EdgeChange], Rows[GrepHit]
    change_ans = Rows[Change](ops=("edit",), rows=(Change(path=Path("/f.txt"), status="updated", version=1),))
    r_change = from_call_tool_result(to_call_tool_result(change_ans, revision=_REV), at="/mnt")
    assert isinstance(r_change, Rows) and isinstance(r_change.rows[0], Change) and r_change.rows[0].version == 1

    edge_change_ans = Rows[EdgeChange](
        ops=("mkedge",),
        rows=(EdgeChange(source=Path("/a"), type="ref", target=Path("/b"), status="created"),),
    )
    r_edge = from_call_tool_result(to_call_tool_result(edge_change_ans, revision=_REV), at="/mnt")
    assert isinstance(r_edge, Rows) and isinstance(r_edge.rows[0], EdgeChange)

    grep_ans = Rows[GrepHit](
        ops=("grep",),
        rows=(GrepHit(path=Path("/g.txt"), lines=[GrepLine(number=1, start=0, end=3, content="hit")]),),
    )
    r_grep = from_call_tool_result(to_call_tool_result(grep_ans, revision=_REV), at="/mnt")
    assert isinstance(r_grep, Rows) and isinstance(r_grep.rows[0], GrepHit)

    # 3. Ranking (SearchHit inherits EntryRow, so media attaches too)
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
    r_rank = from_call_tool_result(to_call_tool_result(ranking_ans, revision=_REV), at="/mnt")
    assert isinstance(r_rank, Ranking) and r_rank.rows[0].data == _PNG and r_rank.legs == {"vector": 1}

    # 4. Graph
    graph_ans = Graph(
        ops=("traverse",),
        nodes=(Node(path=Path("/a"), depth=0), Node(path=Path("/b"), depth=1)),
        edges=(EdgeRow(source=Path("/a"), type="ref", target=Path("/b")),),
    )
    r_graph = from_call_tool_result(to_call_tool_result(graph_ans, revision=_REV), at="/mnt")
    assert isinstance(r_graph, Graph) and len(r_graph.nodes) == 2 and len(r_graph.edges) == 1

    # 5. Grants
    grants_ans = Grants(
        ops=("grants",),
        grants=(Grant(principal_id="alice", path_prefix=Path("/"), level="read"),),
        members=(Membership(principal_id="alice", group_id="group:eng"),),
        relabel=RelabelReport(rows=3, statements=1),
    )
    r_grants = from_call_tool_result(to_call_tool_result(grants_ans, revision=_REV), at="/mnt")
    assert isinstance(r_grants, Grants) and r_grants.grants and r_grants.grants[0].principal_id == "alice"

    # 6. Maintenance
    maint_ans = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=5),
        embedding=EmbeddingReport(model="hash/blake2b-tokens-bigrams@64", embedded=5),
    )
    r_maint = from_call_tool_result(to_call_tool_result(maint_ans, revision=_REV), at="/mnt")
    assert isinstance(r_maint, Maintenance) and r_maint.rendering is not None and r_maint.rendering.rendered == 5

    # 7. Run (including exit 1) and bare Outcome
    run_ans = Run(ops=("cli",), stdout="out\n", stderr="err\n", exit_code=1, statuses=((1,),), fuel_used=42)
    r_run = from_call_tool_result(to_call_tool_result(run_ans, revision=_REV), at="/mnt")
    assert isinstance(r_run, Run) and r_run.success is True and r_run.exit_code == 1 and r_run.statuses == ((1,),)

    bare_ans = Outcome(ops=("holds",))
    r_bare = from_call_tool_result(to_call_tool_result(bare_ans, revision=_REV), at="/mnt")
    assert type(r_bare) is Outcome and r_bare.success is True

    # Forward-compatible unknown op falls back to structural key inference across all branches.
    fwd_rows = from_call_tool_result(
        {"structuredContent": {"ops": ["versions"], "errors": [], "rows": [{"path": "/v.txt"}]}},
        at="/mnt",
    )
    assert isinstance(fwd_rows, Rows) and len(fwd_rows.rows) == 1

    assert isinstance(
        from_call_tool_result({"structuredContent": {"ops": ["future"], "errors": [], "stdout": "hi"}}, at="/mnt"),
        Run,
    )
    assert isinstance(
        from_call_tool_result({"structuredContent": {"ops": ["future"], "errors": [], "nodes": []}}, at="/mnt"),
        Graph,
    )
    assert isinstance(
        from_call_tool_result({"structuredContent": {"ops": ["future"], "errors": [], "grants": []}}, at="/mnt"),
        Grants,
    )
    assert isinstance(
        from_call_tool_result({"structuredContent": {"ops": ["future"], "errors": [], "rendering": None}}, at="/mnt"),
        Maintenance,
    )
    assert isinstance(
        from_call_tool_result(
            {"structuredContent": {"ops": ["future"], "errors": [], "rows": [], "legs": ["lexical"]}}, at="/mnt"
        ),
        Ranking,
    )
    assert (
        type(
            from_call_tool_result({"structuredContent": {"ops": ["future"], "errors": [], "success": True}}, at="/mnt")
        )
        is Outcome
    )

    # Explicit answer= override.
    overridden = from_call_tool_result(
        {"structuredContent": {"ops": ["future"], "errors": [], "rows": [{"path": "/c.txt", "status": "created"}]}},
        at="/mnt",
        answer=Rows[Change],
    )
    assert isinstance(overridden, Rows) and isinstance(overridden.rows[0], Change)


def test_native_quarantine_shift_forged_meta_and_reconciliation() -> None:
    """Quarantined rows never shift media attachments; forged _meta and contradictory flags fail closed."""
    b64_png = base64.b64encode(_PNG).decode("ascii")
    b64_wav = base64.b64encode(_WAV).decode("ascii")

    # Wire row 0 is malformed (quarantined), shifting surviving row 0 to wire index 1.
    # dev.vfs/row=0 MUST be rejected without attaching to surviving row 0!
    shift_reply: dict[str, Any] = {
        "isError": False,
        "content": [
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 0},
            },
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/wrong.png", "dev.vfs/row": 1},
            },
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 1, "dev.vfs/version": 99},
            },
            # Valid attachment via wire index 1:
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 1, "dev.vfs/version": 2},
            },
            # Duplicate attachment for same row:
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/ok.png", "dev.vfs/row": 1, "dev.vfs/version": 2},
            },
        ],
        "structuredContent": {
            "success": True,
            "ops": ["read"],
            "errors": [],
            "rows": [
                {"path": "/\x00bad"},
                {"path": "/ok.png", "kind": "file", "source": "bytes", "mime_type": "image/png", "version": 2},
            ],
        },
    }
    ans = from_call_tool_result(shift_reply, at="/mnt")
    shift_rows = _entry_rows(ans)
    assert len(shift_rows) == 1
    assert shift_rows[0].data == _PNG
    # 1 quarantined row + 4 rejected media blocks
    assert len(ans.errors) == 5

    # Forged / malformed / ambiguous / mismatched blocks on a native reply.
    forged_reply: dict[str, Any] = {
        "isError": False,
        "content": [
            "not-a-block",
            {"type": ""},
            {"type": "resource", "resource": {"uri": "vfs:///a.png", "text": "x"}},
            {"type": "video", "url": "https://example.invalid/v.mp4"},
            {"type": "image", "data": 123, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/dup.png"}},
            {"type": "image", "data": b64_png, "mimeType": "audio/wav", "_meta": {"dev.vfs/path": "/dup.png"}},
            {"type": "audio", "data": b64_wav, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/dup.png"}},
            {"type": "image", "data": b64_png, "mimeType": "image/png"},
            {"type": "image", "data": b64_png, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/\x00bad"}},
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/dup.png", "dev.vfs/version": True},
            },
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/dup.png", "dev.vfs/row": True},
            },
            {
                "type": "image",
                "data": b64_png,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/dup.png", "dev.vfs/row": -1},
            },
            # Ambiguous duplicate path without dev.vfs/row:
            {"type": "image", "data": b64_png, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/dup.png"}},
            # Unmatched path:
            {"type": "image", "data": b64_png, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/missing.png"}},
            # MIME disagreement with row:
            {"type": "image", "data": b64_png, "mimeType": "image/jpeg", "_meta": {"dev.vfs/path": "/one.png"}},
        ],
        "structuredContent": {
            "success": True,
            "ops": ["read"],
            "errors": [],
            "rows": [
                {"path": "/dup.png", "kind": "file", "source": "bytes", "mime_type": "image/png"},
                {"path": "/dup.png", "kind": "file", "source": "bytes", "mime_type": "image/png"},
                {"path": "/one.png", "kind": "file", "source": "bytes", "mime_type": "image/png"},
            ],
            "vfs.blocks": {"existing": {"type": "x"}},
        },
    }
    forged_ans = from_call_tool_result(forged_reply, at="/mnt")
    assert all(r.data is None for r in _entry_rows(forged_ans))
    assert (forged_ans.model_extra or {})["vfs.blocks"]["3"] == {
        "type": "video",
        "url": "https://example.invalid/v.mp4",
    }
    assert (forged_ans.model_extra or {})["vfs.blocks"]["existing"] == {"type": "x"}
    # Unknown block exceeding payload_bytes budget emits truncated warning.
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

    # ImageContent on a Run records an unmatched warning while keeping Run intact.
    run_with_img = from_call_tool_result(
        {
            "isError": False,
            "content": [
                {"type": "image", "data": b64_png, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/a.png"}}
            ],
            "structuredContent": {"success": True, "ops": ["cli"], "errors": [], "stdout": "ok\n", "exit_code": 0},
        },
        at="/mnt",
    )
    assert isinstance(run_with_img, Run) and run_with_img.stdout == "ok\n" and run_with_img.success is True
    assert len(run_with_img.errors) == 1 and run_with_img.errors[0].severity == Severity.warning

    # Contradictory isError=True with structuredContent["success"]=True -> fatal vfs.claim.
    contradict = from_call_tool_result(
        {"isError": True, "structuredContent": {"success": True, "ops": ["read"], "errors": [], "rows": []}},
        at="/mnt",
    )
    assert contradict.success is False and any("vfs.claim" in (e.data or {}) for e in contradict.errors)

    # isError=False with structuredContent["success"]=False -> fatal vfs.claim.
    false_claim = from_call_tool_result(
        {"isError": False, "structuredContent": {"success": False, "ops": ["read"], "errors": [], "rows": []}},
        at="/mnt",
    )
    assert false_claim.success is False and any("vfs.claim" in (e.data or {}) for e in false_claim.errors)

    # isError=False with fatal ResultError -> success=False.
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

    # Retired observations -> fatal OLD_SHAPE (both known op and empty ops).
    old_obs = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": [], "errors": [], "observations": []}},
        at="/mnt",
    )
    assert type(old_obs) is Outcome and old_obs.success is False

    # Damaged native Run -> success=False, exit_code=126.
    bad_run = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": ["cli"], "errors": [], "exit_code": "bad"}},
        at="/mnt",
    )
    assert isinstance(bad_run, Run) and bad_run.success is False and bad_run.exit_code == NOT_RUN


def test_native_legacy_embedded_row_data_and_first_fit_media_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    """First-fit budgets prevent decoding over-budget blocks; legacy row['data'] bounds and checks syntax."""
    mib = 1 << 20
    real_b64decode = base64.b64decode
    decode_calls: list[int] = []

    def spy_b64decode(s: Any, *args: Any, **kwargs: Any) -> bytes:
        out = real_b64decode(s, *args, **kwargs)
        decode_calls.append(len(out))
        return out

    monkeypatch.setattr(base64, "b64decode", spy_b64decode)

    # First-fit sequence [M+1, M, M, M, M-3, 4, 3]: M+1 and 4 are skipped with 0 decode calls; 5 blocks decode to 4 MiB.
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
    ans = from_call_tool_result(
        {
            "isError": False,
            "content": blocks,
            "structuredContent": {"success": True, "ops": ["read"], "errors": [], "rows": rows_payload},
        },
        at="/mnt",
    )
    ans_rows = _entry_rows(ans)
    assert len(decode_calls) == 5
    assert sum(decode_calls) == 4 * mib
    assert ans_rows[0].data is None
    assert ans_rows[1].data is not None and len(ans_rows[1].data) == mib
    assert ans_rows[4].data is not None and len(ans_rows[4].data) == mib - 3
    assert ans_rows[5].data is None
    assert ans_rows[6].data == b"\x07\x07\x07"
    assert sum(1 for e in ans.errors if e.kind == ErrorKind.truncated) == 2

    # Legacy URL-safe row['data'] beside matching and disagreeing ImageContent.
    decode_calls.clear()
    sample = b"\xfb\xff\x00"
    urlsafe_sample = base64.urlsafe_b64encode(sample).decode("ascii")
    std_sample = base64.b64encode(sample).decode("ascii")
    std_diff = base64.b64encode(b"\x01\x02\x03").decode("ascii")
    std_short = base64.b64encode(b"\x01").decode("ascii")  # len 4, raw_len 1 != 3 -> rejected before decode!
    std_long = base64.b64encode(b"\x01" * 6).decode("ascii")  # len 8 != 4 -> rejected before decode!

    legacy_reply: dict[str, Any] = {
        "isError": False,
        "content": [
            {"type": "image", "data": std_sample, "mimeType": "image/png", "_meta": {"dev.vfs/path": "/match.png"}},
            {
                "type": "image",
                "data": std_long,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/disagree_len.png"},
            },
            {"type": "image", "data": "!!!!", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/disagree_len.png"}},
            {
                "type": "image",
                "data": std_short,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/disagree_len.png"},
            },
            {"type": "image", "data": "AB==", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/one_byte.png"}},
            {
                "type": "image",
                "data": std_diff,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": "/disagree_bytes.png"},
            },
        ],
        "structuredContent": {
            "success": True,
            "ops": ["read"],
            "errors": [],
            "rows": [
                {
                    "path": "/match.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": urlsafe_sample,
                    "populated": ["source", "mime_type", "data"],
                },
                {
                    "path": "/disagree_len.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": urlsafe_sample,
                    "populated": ["source", "mime_type", "data"],
                },
                {
                    "path": "/one_byte.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": "AA==",
                    "populated": ["source", "mime_type", "data"],
                },
                {
                    "path": "/disagree_bytes.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": urlsafe_sample,
                    "populated": ["source", "mime_type", "data"],
                },
                {
                    "path": "/empty_legacy.png",
                    "source": "bytes",
                    "mime_type": "image/png",
                    "data": "",
                    "populated": ["source", "mime_type", "data"],
                },
            ],
        },
    }
    legacy_ans = from_call_tool_result(legacy_reply, at="/mnt")
    legacy_rows = _entry_rows(legacy_ans)
    assert legacy_rows[0].data == sample
    assert legacy_rows[1].data == sample
    assert legacy_rows[2].data == b"\x00"
    assert legacy_rows[3].data == sample
    assert legacy_rows[4].data == b""
    assert len(legacy_ans.errors) == 5

    # Oversized and invalid legacy row['data'] stripped before EntryRow decode without leaking base64.
    decode_calls.clear()
    huge_b64 = "A" * 4000
    bad_legacy = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "success": True,
                "ops": ["read"],
                "errors": [],
                "rows": [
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
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_block_bytes=2, media_bytes=10),
    )
    assert all(r.data is None and "data" not in r.populated for r in _entry_rows(bad_legacy))
    assert (
        len(decode_calls) == 1
    )  # only AB== reached b64decode for pad-bit check; oversized/syntax rejected before decode
    for err in bad_legacy.errors:
        assert huge_b64[:32] not in err.message

    # Zero media budget rejects even 0-byte legacy row data and 0-byte native image blocks with 0 decode calls.
    decode_calls.clear()
    zero_ans = from_call_tool_result(
        {
            "isError": False,
            "content": [{"type": "image", "data": "", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/z2.png"}}],
            "structuredContent": {
                "success": True,
                "ops": ["read"],
                "errors": [],
                "rows": [
                    {"path": "/z1.png", "source": "bytes", "mime_type": "image/png", "data": "", "populated": ["data"]},
                    {"path": "/z2.png", "source": "bytes", "mime_type": "image/png"},
                ],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_blocks=0),
    )
    assert all(r.data is None for r in _entry_rows(zero_ans))
    assert decode_calls == []
    assert sum(1 for e in zero_ans.errors if e.kind == ErrorKind.truncated) == 2

    # Strict RFC 4648 rejections on native ImageContent (pad bits, URL-safe, unpadded, whitespace, non-ASCII).
    bad_b64s = ["AB==", "-_8=", "SGVsbG8", "SGVs\nbG8=", "éééé"]
    bad_b64_ans = from_call_tool_result(
        {
            "isError": False,
            "content": [
                {"type": "image", "data": s, "mimeType": "image/png", "_meta": {"dev.vfs/path": f"/b{i}.png"}}
                for i, s in enumerate(bad_b64s)
            ],
            "structuredContent": {
                "success": True,
                "ops": ["read"],
                "errors": [],
                "rows": [
                    {"path": f"/b{i}.png", "source": "bytes", "mime_type": "image/png"} for i in range(len(bad_b64s))
                ],
            },
        },
        at="/mnt",
    )
    assert all(r.data is None for r in _entry_rows(bad_b64_ans))
    assert len(bad_b64_ans.errors) == len(bad_b64s)
    for err in bad_b64_ans.errors:
        for raw in bad_b64s:
            assert raw not in err.message


def test_foreign_block_table_and_extras() -> None:
    """Foreign MCP replies project all 5 block types, unknown blocks, structuredContent, and stop at budget."""
    b64_png = base64.b64encode(_PNG).decode("ascii")
    b64_wav = base64.b64encode(_WAV).decode("ascii")
    reply: dict[str, Any] = {
        "isError": False,
        "structuredContent": {"summary": "ok"},
        "content": [
            {"type": "text", "text": "hello world"},
            {"type": "image", "data": b64_png, "mimeType": "image/png"},
            {"type": "audio", "data": b64_wav, "mimeType": "audio/wav"},
            {"type": "resource", "resource": {"uri": "https://ex/doc", "text": "body", "mimeType": "text/markdown"}},
            {
                "type": "resource",
                "resource": {"uri": "https://ex/bin", "blob": b64_png, "mimeType": "application/octet-stream"},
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
            # Malformed sibling blocks quarantined individually:
            "not-a-dict",
            {"type": ""},
            {"type": "text", "text": 42},
            {"type": "image", "data": "bad!", "mimeType": "image/png"},
            {"type": "image", "data": b64_png},
            {"type": "resource", "resource": {"uri": ""}},
            {"type": "resource", "resource": {"uri": "https://ex/both", "text": "a", "blob": b64_png}},
            {"type": "resource", "resource": {"uri": "https://ex/m", "text": "a", "mimeType": ""}},
            {"type": "resource", "resource": {"uri": "https://ex/t", "text": 99}},
            {"type": "resource", "resource": {"uri": "https://ex/b", "blob": 99}},
            {"type": "resource", "resource": {"uri": "https://ex/b2", "blob": "bad!"}},
            {"type": "resource_link", "uri": "https://ex/no-name"},
            {"type": "resource_link", "uri": "https://ex/neg", "name": "n", "size": -1},
        ],
    }
    ans = from_call_tool_result(reply, at="/mcp/tool")
    f_rows = _entry_rows(ans)
    assert ans.success is True
    assert [str(r.path) for r in f_rows] == [f"/mcp/tool/{i}" for i in range(8)]
    assert f_rows[0].content == "hello world" and f_rows[0].mime_type == "text/plain"
    assert f_rows[1].data == _PNG and f_rows[1].size_bytes == len(_PNG)
    assert f_rows[2].data == _WAV
    assert f_rows[3].content == "body" and f_rows[3].mime_type == "text/markdown"
    assert f_rows[4].data == _PNG and f_rows[4].mime_type == "application/octet-stream"
    assert f_rows[5].content == "[link javascript:alert(1)?x y text/html 12B -- bad?name 1]"
    assert f_rows[6].content == "[link file:///etc/passwd]"
    assert f_rows[7].content == "[unknown block video 2]"
    extras = ans.model_extra or {}
    assert extras["structured"] == {"summary": "ok"}
    assert extras["links"]["3"] == {"uri": "https://ex/doc", "mimeType": "text/markdown"}
    assert extras["links"]["4"] == {"uri": "https://ex/bin", "mimeType": "application/octet-stream"}
    assert "blob" not in extras["links"]["4"]
    assert extras["links"]["5"]["uri"] == "javascript:alert(1)|x\ny"
    assert extras["vfs.blocks"]["7"] == {"type": "video\n2", "url": "https://ex/v.mp4"}
    assert len(ans.errors) == 13

    # Empty content + non-dict structuredContent -> single application/json row at at/0.
    json_only = from_call_tool_result({"isError": False, "content": [], "structuredContent": [1, 2, 3]}, at="/mcp/tool")
    json_rows = _entry_rows(json_only)
    assert len(json_rows) == 1
    assert json_rows[0].path == Path("/mcp/tool/0")
    assert json_rows[0].content == "[1,2,3]"
    assert json_rows[0].mime_type == "application/json"
    assert (json_only.model_extra or {})["structured"] == [1, 2, 3]

    # Empty reply with no structuredContent -> empty Rows.
    empty = from_call_tool_result({"isError": False, "content": []}, at="/mcp/tool")
    assert _entry_rows(empty) == () and not empty.model_extra

    # Oversized foreign structuredContent emits truncated warning and drops extras['structured'] + text row.
    big_struct = from_call_tool_result(
        {"isError": False, "content": [], "structuredContent": {"s": "x" * 9000}},
        at="/mcp/tool",
        budgets=WireBudgets(payload_bytes=8192),
    )
    assert _entry_rows(big_struct) == () and "structured" not in (big_struct.model_extra or {})
    assert any(
        e.kind == ErrorKind.truncated and (e.data or {}).get("vfs.elided") == {"blocks": 1} for e in big_struct.errors
    )

    # Overlong synthetic path at/0 (> MAX_PATH_LENGTH) quarantined cleanly (both empty-content and block-walk paths).
    long_base = ("/" + "a" * 200) * 5 + "/" + "b" * (MAX_PATH_LENGTH - 1006 - 1)
    assert len(long_base) == MAX_PATH_LENGTH - 1
    long_struct = from_call_tool_result({"content": [], "structuredContent": [1]}, at=long_base)
    assert _entry_rows(long_struct) == () and len(long_struct.errors) == 1
    long_block = from_call_tool_result({"content": [{"type": "text", "text": "x"}]}, at=long_base)
    assert _entry_rows(long_block) == () and len(long_block.errors) == 1

    # Zero media budgets reject 0-byte foreign images and blobs, leaving metadata-only rows.
    zero_foreign = from_call_tool_result(
        {
            "content": [
                {"type": "image", "data": "", "mimeType": "image/png"},
                {"type": "resource", "resource": {"uri": "https://ex/z", "blob": ""}},
            ]
        },
        at="/mcp/tool",
        budgets=WireBudgets(media_blocks=0),
    )
    zero_rows = _entry_rows(zero_foreign)
    assert len(zero_rows) == 2
    assert all(r.data is None and r.source == "bytes" for r in zero_rows)
    assert sum(1 for e in zero_foreign.errors if e.kind == ErrorKind.truncated) == 2

    # Over-budget foreign image & blob leave metadata-only rows.
    over_foreign = from_call_tool_result(
        {
            "content": [
                {"type": "image", "data": b64_png, "mimeType": "image/png"},
                {"type": "resource", "resource": {"uri": "https://ex/big", "blob": b64_png}},
            ]
        },
        at="/mcp/tool",
        budgets=WireBudgets(media_block_bytes=2, media_bytes=2),
    )
    over_rows = _entry_rows(over_foreign)
    assert len(over_rows) == 2
    assert all(r.data is None for r in over_rows)
    assert sum(1 for e in over_foreign.errors if e.kind == ErrorKind.truncated) == 2

    # 10,000 x 1 KB blocks under payload_bytes=32_768 stops cleanly with exact vfs.elided["blocks"].
    many_blocks = [{"type": "text", "text": "a" * 1024} for _ in range(10_000)]
    capped = from_call_tool_result(
        {"content": many_blocks},
        at="/mcp/bulk",
        budgets=WireBudgets(payload_bytes=32_768),
    )
    assert isinstance(capped, Rows)
    kept = len(capped.rows)
    assert 1 <= kept < 100
    assert capped.errors[-1].kind == ErrorKind.truncated
    assert (capped.errors[-1].data or {})["vfs.elided"] == {"blocks": 10_000 - kept}


def test_foreign_is_error_returns_run_exit_one_with_no_minted_kind() -> None:
    """Foreign isError=True becomes Run(exit_code=1, success=True) with joined text on stderr."""
    b64_png = base64.b64encode(_PNG).decode("ascii")
    reply = mcp_types.CallToolResult(
        is_error=True,
        content=[
            mcp_types.TextContent(text="line 1"),
            mcp_types.ImageContent(data=b64_png, mime_type="image/png"),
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

    # Raw mapping with non-boolean isError fails closed with a warning, and quarantines bad blocks.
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


def test_legacy_data_budgets_cover_non_list_rows_graph_nodes_raw_bytes_and_quarantine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-list rows, Graph.nodes, raw bytes, and quarantined siblings all respect WireBudgets."""
    decode_calls: list[int] = []
    real_b64decode = base64.b64decode

    def spy_b64decode(data: Any, *args: Any, **kwargs: Any) -> bytes:
        decode_calls.append(len(data))
        return real_b64decode(data, *args, **kwargs)

    monkeypatch.setattr(base64, "b64decode", spy_b64decode)

    b64_2m = base64.urlsafe_b64encode(b"\xab" * (2 * 1024 * 1024)).decode("ascii")
    b64_ok = base64.urlsafe_b64encode(b"hello").decode("ascii")

    # 1. Bare dict and tuple structuredContent["rows"] never bypass WireBudgets.
    for raw_rows in (
        {"path": "/bomb.bin", "source": "bytes", "data": b64_2m, "populated": ["source", "data"]},
        ({"path": "/bomb.bin", "source": "bytes", "data": b64_2m, "populated": ["source", "data"]},),
    ):
        for budgets in (WireBudgets(), WireBudgets(media_blocks=0)):
            decode_calls.clear()
            ans = from_call_tool_result(
                {
                    "isError": False,
                    "structuredContent": {"ops": ["read"], "errors": [], "success": True, "rows": raw_rows},
                },
                at="/mnt",
                budgets=budgets,
            )
            rows = _entry_rows(ans)
            assert len(rows) == 1
            assert rows[0].data is None
            assert "data" not in rows[0].populated
            assert any(e.kind == ErrorKind.truncated for e in ans.errors)
            assert decode_calls == []

    # 2. Graph.nodes strips oversized base64 under WireBudgets, attaches small valid bytes, and handles empty dict.
    decode_calls.clear()
    graph_over = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["traverse"],
                "errors": [],
                "success": True,
                "nodes": [{"path": "/bomb.bin", "depth": 0, "data": b64_2m}],
                "edges": [],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_blocks=0),
    )
    assert isinstance(graph_over, Graph)
    assert len(graph_over.nodes) == 1 and graph_over.nodes[0].data is None
    assert any(e.kind == ErrorKind.truncated for e in graph_over.errors)
    assert decode_calls == []

    graph_ok = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["traverse"],
                "errors": [],
                "success": True,
                "nodes": [{"path": "/ok.bin", "depth": 0, "data": b64_ok}],
                "edges": [],
            },
        },
        at="/mnt",
    )
    assert isinstance(graph_ok, Graph)
    assert graph_ok.nodes[0].data == b"hello" and "data" in graph_ok.nodes[0].populated

    graph_empty = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {"ops": ["traverse"], "errors": [], "success": True, "nodes": {}, "edges": []},
        },
        at="/mnt",
    )
    assert isinstance(graph_empty, Graph)
    assert graph_empty.nodes == () and graph_empty.errors == []

    # 3. Raw bytes / bytearray / memoryview values are budget-gated without bypassing WireBudgets.
    for raw_val in (b"x" * 16, bytearray(b"y" * 16), memoryview(b"z" * 16)):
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

    # 4. Quarantined row 0 with legacy data does not starve surviving row 1 or invoke b64decode.
    decode_calls.clear()
    quarantined_sibling = from_call_tool_result(
        {
            "isError": False,
            "structuredContent": {
                "ops": ["read"],
                "errors": [],
                "success": True,
                "rows": [
                    {"path": "/\x00bad", "source": "bytes", "data": b64_ok},
                    "not-a-mapping",
                    {"path": "/valid.bin", "source": "bytes", "data": b64_ok},
                ],
            },
        },
        at="/mnt",
        budgets=WireBudgets(media_blocks=1),
    )
    q_rows = _entry_rows(quarantined_sibling)
    assert len(q_rows) == 1
    assert q_rows[0].path == Path("/valid.bin")
    assert q_rows[0].data == b"hello"
    assert not any(e.kind == ErrorKind.truncated for e in quarantined_sibling.errors)
    assert len(decode_calls) == 1

    # 5. rows=None is handled cleanly.
    none_rows = from_call_tool_result(
        {"isError": False, "structuredContent": {"ops": ["read"], "errors": [], "success": True, "rows": None}},
        at="/mnt",
    )
    assert isinstance(none_rows, Rows) and none_rows.rows == ()
