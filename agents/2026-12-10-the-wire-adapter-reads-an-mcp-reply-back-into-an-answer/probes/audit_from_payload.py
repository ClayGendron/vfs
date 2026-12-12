"""Probe 1: Audit all 7 Outcome subclasses' from_payload on dev@4cfbc4a and inspect mcp_types."""

from __future__ import annotations

import base64
import json
from typing import Any

import mcp_types
from pydantic import ValidationError

from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, Node, SearchHit
from vfs.paths import Path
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
)


def section(title: str) -> None:
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def inspect_answer(label: str, ans: Outcome) -> None:
    errs = [(str(e.kind), str(e.severity), e.message, e.data) for e in ans.errors]
    extras = dict(ans.model_extra or {})
    summary: dict[str, Any] = {
        "type": type(ans).__name__,
        "success": ans.success,
        "ops": ans.ops,
        "errors_count": len(ans.errors),
        "errors": errs,
        "extras": extras,
    }
    if isinstance(ans, Run):
        summary.update(
            stdout=ans.stdout,
            stderr=ans.stderr,
            exit_code=ans.exit_code,
            statuses=ans.statuses,
            fuel_used=ans.fuel_used,
        )
    elif isinstance(ans, Ranking):
        summary.update(rows=len(ans.rows), next_after=ans.next_after, legs=ans.legs, lexical_stats=ans.lexical_stats)
    elif isinstance(ans, Rows):
        summary.update(rows=len(ans.rows), next_after=ans.next_after)
    elif isinstance(ans, Graph):
        summary.update(nodes=len(ans.nodes), edges=len(ans.edges))
    elif isinstance(ans, Grants):
        summary.update(grants=ans.grants, members=ans.members, relabel=ans.relabel)
    elif isinstance(ans, Maintenance):
        summary.update(rendering=ans.rendering, embedding=ans.embedding)
    print(f"  [{label}] -> {summary}")


def main() -> None:
    section("1. ANSWERS inventory")
    print(f"  Total ops in ANSWERS: {len(ANSWERS)}")
    by_cls: dict[str, list[str]] = {}
    for op, cls in ANSWERS.items():
        by_cls.setdefault(cls.__name__, []).append(op)
    for cname, ops in by_cls.items():
        print(f"    {cname}: {ops}")

    section("2. Reproduce live Run.from_payload bug on dev@4cfbc4a")
    run_cases: list[tuple[str, Any]] = [
        ("bad exit_code='boom' + stdout='out'", {"ops": ["exec"], "exit_code": "boom", "stdout": "out"}),
        ("out-of-range exit_code=256 + stdout='out'", {"ops": ["cli"], "exit_code": 256, "stdout": "out"}),
        ("negative exit_code=-1 + stdout='out'", {"ops": ["cli"], "exit_code": -1, "stdout": "out"}),
        ("bool exit_code=True", {"ops": ["cli"], "exit_code": True, "stdout": "out"}),
        ("bad stdout=123 + exit_code=1", {"ops": ["exec"], "stdout": 123, "exit_code": 1}),
        ("bad stderr=['x'] + exit_code=1", {"ops": ["exec"], "stderr": ["x"], "exit_code": 1}),
        ("bad statuses='nope' + exit_code=1", {"ops": ["cli"], "statuses": "nope", "exit_code": 1}),
        ("bad fuel_used='many' + exit_code=1", {"ops": ["cli"], "fuel_used": "many", "exit_code": 1}),
        ("bad ops=42 + exit_code=1", {"ops": 42, "exit_code": 1, "stdout": "out"}),
        ("missing ops + exit_code=1", {"exit_code": 1, "stdout": "out"}),
        ("success=False with no errors", {"ops": ["exec"], "success": False, "exit_code": 0}),
        ("success=True with fatal error", {"ops": ["exec"], "success": True, "errors": [{"kind": "vfs.invalid", "message": "bad"}]}),
        ("old shape observations", {"ops": ["exec"], "observations": []}),
        ("non-mapping list", ["not", "a", "dict"]),
        ("malformed error item", {"ops": ["exec"], "exit_code": 0, "errors": [{"bad": 1}]}),
    ]
    for label, payload in run_cases:
        inspect_answer(label, Run.from_payload(payload))

    section("3. Audit ALL OTHER 6 Outcome subclasses with damaged fields")
    other_cases: list[tuple[str, type[Outcome], Any]] = [
        # Outcome
        ("Outcome bad ops=123", Outcome, {"ops": 123}),
        ("Outcome unknown extra", Outcome, {"ops": ["holds"], "future_field": 42}),
        ("Outcome missing ops", Outcome, {"errors": []}),
        ("Outcome success=False no errors", Outcome, {"ops": ["holds"], "success": False}),
        ("Outcome old observations", Outcome, {"ops": ["holds"], "observations": []}),
        # Rows[EntryRow]
        ("Rows[EntryRow] bad next_after='\\x00' + valid row", Rows[EntryRow], {"ops": ["ls"], "rows": [{"path": "/a.txt"}], "next_after": "/\x00bad"}),
        ("Rows[EntryRow] bad ops=123 + valid row", Rows[EntryRow], {"ops": 123, "rows": [{"path": "/a.txt"}]}),
        ("Rows[EntryRow] 1 bad row + 1 valid row", Rows[EntryRow], {"ops": ["ls"], "rows": [{"path": "/\x00bad"}, {"path": "/ok.txt"}]}),
        ("Rows[EntryRow] legacy urlsafe base64 data", Rows[EntryRow], {"ops": ["read"], "rows": [{"path": "/a.bin", "data": "-_8="}]}),
        ("Rows[EntryRow] standard base64 +/8= in row.data", Rows[EntryRow], {"ops": ["read"], "rows": [{"path": "/a.bin", "data": "+/8="}]}),
        ("Rows[EntryRow] invalid base64 in row.data", Rows[EntryRow], {"ops": ["read"], "rows": [{"path": "/a.bin", "data": "!!!notb64!!!"}]}),
        ("Rows[EntryRow] bad rows='not-list'", Rows[EntryRow], {"ops": ["ls"], "rows": "not-a-list"}),
        # Rows[Change], Rows[EdgeChange], Rows[GrepHit]
        ("Rows[Change] bad status + valid sibling", Rows[Change], {"ops": ["write"], "rows": [{"path": "/a", "status": "bogus"}, {"path": "/b", "status": "created"}]}),
        ("Rows[EdgeChange] bad path!=source + valid sibling", Rows[EdgeChange], {"ops": ["mkedge"], "rows": [{"path": "/x", "source": "/a", "type": "ref", "target": "/b", "status": "created"}, {"source": "/a", "type": "ref", "target": "/b", "status": "created"}]}),
        ("Rows[GrepHit] bad count='x' + valid sibling", Rows[GrepHit], {"ops": ["grep"], "rows": [{"path": "/a", "count": "bad"}, {"path": "/b", "count": 2}]}),
        # Ranking
        ("Ranking bad legs='not-dict' + valid hit", Ranking, {"ops": ["search"], "rows": [{"path": "/a", "score": 0.5}], "legs": "not-a-dict"}),
        ("Ranking bad lexical_stats=123 + valid hit", Ranking, {"ops": ["search"], "rows": [{"path": "/a", "score": 0.5}], "lexical_stats": 123}),
        ("Ranking bad score='nan-str'", Ranking, {"ops": ["search"], "rows": [{"path": "/a", "score": "not-a-float"}]}),
        ("Ranking null score -> NaN", Ranking, {"ops": ["search"], "rows": [{"path": "/a", "score": None}]}),
        # Graph
        ("Graph bad ops=123 + valid node", Graph, {"ops": 123, "nodes": [{"path": "/a", "depth": 0}], "edges": []}),
        ("Graph old shape 'rows' key", Graph, {"ops": ["traverse"], "rows": [{"path": "/a"}]}),
        ("Graph 1 bad node + 1 valid node", Graph, {"ops": ["traverse"], "nodes": [{"path": "/a"}, {"path": "/b", "depth": 1}], "edges": []}),
        # Grants
        ("Grants bad ops=123 + valid grant", Grants, {"ops": 123, "grants": [{"principal_id": "u:1", "path_prefix": "/"}]}),
        ("Grants bad relabel + valid grant", Grants, {"ops": ["set_posture"], "grants": [{"principal_id": "u:1", "path_prefix": "/"}], "relabel": {"rows": "bad"}}),
        ("Grants bad grants='not-list'", Grants, {"ops": ["grants"], "grants": "not-list"}),
        # Maintenance
        ("Maintenance bad rendering + valid embedding", Maintenance, {"ops": ["rebuild"], "rendering": {"rendered": "bad"}, "embedding": {"model": "m1", "embedded": 3}}),
        ("Maintenance bad ops=123 + valid rendering", Maintenance, {"ops": 123, "rendering": {"rendered": 2}}),
    ]
    for label, cls, payload in other_cases:
        inspect_answer(label, cls.from_payload(payload))

    section("4. Check EntryRow.data URL-safe vs standard base64 decoding")
    for b64_str in ("-_8=", "+/8=", "SGVsbG8=", ""):
        try:
            r = EntryRow.model_validate({"path": "/a.bin", "data": b64_str})
            print(f"  EntryRow data={b64_str!r} -> {r.data!r} (populated={sorted(r.populated)})")
        except ValidationError as exc:
            print(f"  EntryRow data={b64_str!r} -> ValidationError: {exc.errors()[0]['msg']}")

    section("5. Inspect mcp_types CallToolResult & ContentBlock types")
    print(f"  mcp_types version: {mcp_types.__name__}")
    for cls_name in (
        "CallToolResult",
        "TextContent",
        "ImageContent",
        "AudioContent",
        "ResourceLink",
        "EmbeddedResource",
        "TextResourceContents",
        "BlobResourceContents",
        "Annotations",
    ):
        cls = getattr(mcp_types, cls_name)
        fields = {k: (v.alias, str(v.annotation)) for k, v in cls.model_fields.items()}
        print(f"  {cls_name}: {fields}")

    # Test CallToolResult.model_dump(by_alias=True) and unknown block handling
    sample = mcp_types.CallToolResult(
        content=[
            mcp_types.TextContent(text="hello"),
            mcp_types.ImageContent(data="+/8=", mime_type="image/png", meta={"dev.vfs/path": "/a.png"}),
            mcp_types.AudioContent(data="AAAA", mime_type="audio/mpeg"),
            mcp_types.ResourceLink(uri="vfs:///a.mp4", name="a.mp4", mime_type="video/mp4", size=100),
            mcp_types.EmbeddedResource(
                resource=mcp_types.TextResourceContents(uri="https://example.com/r", text="body", mime_type="text/plain")
            ),
            mcp_types.EmbeddedResource(
                resource=mcp_types.BlobResourceContents(uri="https://example.com/b", blob="+/8=", mime_type="application/octet-stream")
            ),
        ],
        structured_content={"foo": "bar"},
        is_error=False,
    )
    dumped = sample.model_dump(by_alias=True, mode="json", exclude_none=True)
    print(f"  Sample CallToolResult wire JSON:\n    {json.dumps(dumped, indent=2)}")

    # Check if CallToolResult rejects unknown block types
    try:
        mcp_types.CallToolResult.model_validate({"content": [{"type": "video", "url": "https://x"}]})
        print("  CallToolResult accepted unknown block type")
    except ValidationError as exc:
        print(f"  CallToolResult rejected unknown block type: {exc.errors()[0]['msg']}")


if __name__ == "__main__":
    main()
