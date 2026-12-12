"""Inventory of all vfs.results.ANSWERS subclasses, their payloads, renderers, and line counts at dev 4cfbc4a."""

from __future__ import annotations

import inspect
import json
from datetime import UTC, datetime

from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit, SearchRegion
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import (
    ANSWERS,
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
from vfs.results import cut, envelope, execution, grants, graph, maintenance, paging, ranking, render
from vfs.mcp import adapter


def show_classes() -> None:
    print("=== ANSWERS mapping ===")
    by_type: dict[str, list[str]] = {}
    for op, cls in ANSWERS.items():
        by_type.setdefault(cls.__name__, []).append(op)
    for name, ops in by_type.items():
        print(f"  {name}: {ops}")

    print("\n=== Answer subclass model fields ===")
    for cls in (Outcome, Rows, Ranking, Graph, Grants, Maintenance, Run):
        fields = list(cls.model_fields.keys())
        print(f"  {cls.__name__}: {fields}")


def show_payloads_and_renders() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    samples: list[tuple[str, Outcome]] = [
        (
            "ls (Rows[EntryRow])",
            Rows[EntryRow](
                ops=("ls",),
                rows=(
                    EntryRow(path=Path("/a.txt"), kind="file", size_bytes=10),
                    EntryRow(path=Path("/dir"), kind="directory"),
                ),
                next_after=Path("/dir"),
            ),
        ),
        (
            "read (Rows[EntryRow], bytes)",
            Rows[EntryRow](
                ops=("read",),
                rows=(
                    EntryRow(
                        path=Path("/img.png"),
                        kind="file",
                        source="bytes",
                        data=b"\xfb\xff",
                        mime_type="image/png",
                        size_bytes=2,
                        version=1,
                    ),
                ),
            ),
        ),
        (
            "write single (Rows[Change])",
            Rows[Change](
                ops=("write",),
                rows=(Change(path=Path("/a.txt"), kind="file", status="created", version=1),),
            ),
        ),
        (
            "write batch (Rows[Change])",
            Rows[Change](
                ops=("write",),
                rows=(
                    Change(path=Path("/a.txt"), kind="file", status="created", version=1),
                    Change(path=Path("/b.txt"), kind="file", status="updated", version=2),
                ),
            ),
        ),
        (
            "delete batch (Rows[Change])",
            Rows[Change](
                ops=("delete",),
                rows=(
                    Change(path=Path("/a.txt"), kind="file", status="deleted"),
                    Change(path=Path("/b.txt"), kind="file", status="deleted"),
                ),
            ),
        ),
        (
            "mkedge (Rows[EdgeChange])",
            Rows[EdgeChange](
                ops=("mkedge",),
                rows=(EdgeChange(source=Path("/a.txt"), type="cites", target=Path("/b.txt"), status="created"),),
            ),
        ),
        (
            "grep (Rows[GrepHit])",
            Rows[GrepHit](
                ops=("grep",),
                rows=(
                    GrepHit(
                        path=Path("/a.txt"),
                        lines=(GrepLine(number=1, start=1, end=1, content="hello"),),
                    ),
                    GrepHit(path=Path("/empty.txt"), lines=()),
                ),
            ),
        ),
        (
            "search (Ranking)",
            Ranking(
                ops=("search",),
                rows=(
                    SearchHit(
                        path=Path("/a.txt"),
                        score=0.95,
                        regions=(SearchRegion(start=1, end=3, score=0.95, preview="hi **there**", preview_start=1, preview_end=1),),
                    ),
                ),
                legs={"lexical": 1, "vector": 0},
                lexical_stats={"n_docs": 10},
            ),
        ),
        (
            "traverse (Graph)",
            Graph(
                ops=("traverse",),
                nodes=(
                    Node(path=Path("/a.txt"), depth=0),
                    Node(path=Path("/b.txt"), depth=1),
                ),
                edges=(
                    EdgeRow(source=Path("/a.txt"), type="cites", target=Path("/b.txt"), weight=1.0),
                    EdgeRow(source=Path("/b.txt"), type="cites", target=Path("/a.txt")),
                ),
            ),
        ),
        (
            "grants (Grants)",
            Grants(
                ops=("grants",),
                grants=(
                    Grant(principal_id="alice", path_prefix="/docs", level="read", granted_by="admin", granted_at=now),
                ),
                relabel=RelabelReport(rows=10, statements=1, transactions=1),
            ),
        ),
        (
            "add_member (Grants members)",
            Grants(
                ops=("add_member",),
                members=(Membership(principal_id="alice", group_id="eng", granted_by="admin", granted_at=now),),
            ),
        ),
        (
            "rebuild (Maintenance)",
            Maintenance(
                ops=("rebuild",),
                rendering=RenderingReport(rendered=3, cached=1),
                embedding=EmbeddingReport(model="hash", embedded=5, tokens=100, requests=1),
            ),
        ),
        (
            "holds (Outcome)",
            Outcome(ops=("holds",), errors=[classified(ErrorKind.permission_denied, Path("/secret"))]),
        ),
        (
            "cli (Run)",
            Run(ops=("cli",), stdout="ok\n", stderr="", exit_code=0, statuses=((0,),), fuel_used=42),
        ),
    ]

    print("\n=== Samples: to_payload() and to_str(budget=32768) ===")
    for label, ans in samples:
        payload = ans.to_payload()
        text = ans.to_str(budget=32_768)
        print(f"\n[{label}] type={type(ans).__name__}")
        print(f"  payload keys: {list(payload.keys())}")
        print(f"  payload json ({len(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode())}B): {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}")
        print(f"  to_str ({len(text)} chars): {text!r}")


def show_base64_variant() -> None:
    print("\n=== EntryRow ser_json_bytes encoding check ===")
    row = EntryRow(path=Path("/b.bin"), kind="file", source="bytes", data=b"\xfb\xff", mime_type="application/octet-stream", size_bytes=2)
    ans = Rows[EntryRow](ops=("read",), rows=(row,))
    p_default = ans.to_payload(include_bytes=False)
    p_bytes = ans.to_payload(include_bytes=True)
    print(f"  b'\\xfb\\xff' standard base64 = +/8=, urlsafe base64 = -_8=")
    print(f"  include_bytes=False: {p_default['rows'][0]}")
    print(f"  include_bytes=True:  {p_bytes['rows'][0]}")
    rt = Rows[EntryRow].from_payload(p_bytes)
    print(f"  round-trip data == b'\\xfb\\xff': {rt.rows[0].data == b'\\xfb\\xff'}")


def show_module_lines() -> None:
    print("\n=== Relevant module line counts and key symbols ===")
    for mod in (adapter, cut, envelope, execution, render, graph, grants, ranking, maintenance, paging):
        path = inspect.getsourcefile(mod)
        lines = inspect.getsourcelines(mod)[0]
        print(f"  {path}: {len(lines)} lines")


if __name__ == "__main__":
    show_classes()
    show_payloads_and_renders()
    show_base64_variant()
    show_module_lines()
