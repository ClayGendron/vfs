"""Prototype row-indexed Block/Cut, wire structuredContent lockstep, 4 MiB byte ceiling, and 5-revision checks."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, NamedTuple

import mcp_types
import mcp_types.methods
import mcp_types.version

from vfs.models import Change, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit, SearchRegion
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Grant, Grants, Graph, Maintenance, Membership, Outcome, Ranking, RelabelReport, RenderingReport, Rows
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.paging import resume_key


class IndexedBlock(NamedTuple):
    text: str
    rows: int
    paths: tuple[str, ...]
    indices: tuple[int, ...] = ()
    # For Graph: edges finished by this block (indices into graph.edges); indices holds node indices
    edge_indices: tuple[int, ...] = ()


class IndexedBody(NamedTuple):
    blocks: list[IndexedBlock]
    separator: str

    @property
    def text(self) -> str:
        return self.separator.join(b.text for b in self.blocks)


class IndexedCut(NamedTuple):
    text: str
    characters_removed: int
    rows_remaining: int
    shown: frozenset[str]
    kept_indices: tuple[int, ...]
    kept_edge_indices: tuple[int, ...]
    open_line: bool = False


def compact_json_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def cut_whole_blocks(body: IndexedBody, allowance: int, *, allow_partial_line: bool) -> IndexedCut:
    kept_text: list[str] = []
    kept_idx: list[int] = []
    kept_edge_idx: list[int] = []
    used = 0
    rows = 0
    shown: set[str] = set()
    open_line = False
    for block in body.blocks:
        start = used + (len(body.separator) if kept_text else 0)
        if start + len(block.text) <= allowance:
            kept_text.append(block.text)
            used = start + len(block.text)
            rows += block.rows
            shown.update(block.paths)
            kept_idx.extend(block.indices)
            kept_edge_idx.extend(block.edge_indices)
            open_line = not block.text.endswith("\n")
            continue
        if allow_partial_line:
            lines = block.text.split("\n")
            if block.text.endswith("\n"):
                lines.pop()
            end = -1
            length = -1
            room = allowance - start
            for line in lines[:-1]:
                length += 1 + len(line)
                if length > room:
                    break
                end = length
            if end >= 0:
                kept_text.append(block.text[:end])
                open_line = True
        break
    text = body.separator.join(kept_text)
    total_rows = sum(b.rows for b in body.blocks)
    total_len = sum(len(b.text) for b in body.blocks) + len(body.separator) * max(0, len(body.blocks) - 1)
    # Preserve input order and deduplicate
    return IndexedCut(
        text,
        total_len - len(text),
        total_rows - rows,
        frozenset(shown),
        tuple(sorted(set(kept_idx))),
        tuple(sorted(set(kept_edge_idx))),
        open_line,
    )


def probe_10k_ls() -> None:
    print("=== Prototype: 10,000-file ls lockstep ===")
    rows = tuple(
        EntryRow(path=Path(f"/files/doc_{i:05d}.txt"), kind="file", size_bytes=i * 10, version=1)
        for i in range(10_000)
    )
    ans = Rows[EntryRow](ops=("ls",), rows=rows, next_after=None)
    # Build indexed path-list blocks (sorted by path, tracking original index)
    indexed = sorted(enumerate(ans.rows), key=lambda pair: pair[1].path)
    blocks = [IndexedBlock(str(r.path), 1, (str(r.path),), (i,)) for i, r in indexed]
    body = IndexedBody(blocks, "\n")
    hint = "set limit, or list a subdirectory"

    for pageable in (False, True):
        drawn = body.text
        paths = [p for b in blocks for p in b.paths]
        marker_max = f"[output truncated: {len(drawn)} characters removed, {len(rows)} rows remaining; {hint}]"
        more_max = f"more: after={max(paths, key=len)}" if pageable else ""
        reservation = 1 + len(marker_max) + (2 + len(more_max) if more_max else 0)
        cut = cut_whole_blocks(body, max(0, RENDER_CHARACTER_BUDGET - reservation), allow_partial_line=False)
        next_key = resume_key(paths, cut.shown) if (pageable and cut.rows_remaining) else None
        kept_rows = tuple(ans.rows[i] for i in cut.kept_indices)
        elided_count = len(ans.rows) - len(kept_rows)
        first_omitted_idx = next(i for i in range(len(ans.rows)) if i not in set(cut.kept_indices))
        first_omitted_path = str(ans.rows[first_omitted_idx].path)

        marker = f"[output truncated: {cut.characters_removed} characters removed, {cut.rows_remaining} rows remaining; {hint}]"
        text = f"{cut.text}\n{marker}"
        if next_key is not None:
            text = f"{text}\n\nmore: after={next_key}"

        shown_ans = ans.model_copy(update={"rows": kept_rows, "next_after": Path(next_key) if next_key else None})
        payload = shown_ans.to_payload(include_bytes=False, max_errors=100)
        elided_data = {"vfs.elided": {"rows": elided_count, "first": first_omitted_path}}
        warning = classified(ErrorKind.truncated, severity=Severity.warning, detail=hint, data=elided_data)
        payload["errors"].append(json.loads(warning.model_dump_json(exclude_none=True)))

        text_lines = cut.text.split("\n")
        payload_paths = [r["path"] for r in payload["rows"]]
        assert text_lines == payload_paths, "1:1 mismatch!"
        payload_bytes = compact_json_bytes(payload)
        print(
            f"  pageable={pageable}: text={len(text)} chars, kept={len(kept_rows)}, elided={elided_count}, "
            f"first={first_omitted_path}, next_after={payload.get('next_after')}, compact_json={payload_bytes:,}B"
        )
        # Validate across all 5 revisions!
        reply_struct = mcp_types.CallToolResult(
            content=[mcp_types.TextContent(text=text)],
            structured_content=payload,
            is_error=not ans.success,
        )
        reply_text = mcp_types.CallToolResult(
            content=[mcp_types.TextContent(text=text)],
            structured_content=None,
            is_error=not ans.success,
        )
        for rev in sorted(mcp_types.version.KNOWN_PROTOCOL_VERSIONS):
            rep = reply_struct if rev in {"2025-06-18", "2025-11-25", "2026-07-28"} else reply_text
            dumped = rep.model_dump(by_alias=True, mode="json", exclude_none=True)
            serialized = mcp_types.methods.serialize_server_result("tools/call", rev, dumped)
            has_sc = "structuredContent" in serialized
            assert has_sc == (rev in {"2025-06-18", "2025-11-25", "2026-07-28"})
    print("  All 5 MCP revisions validated OK!")


def probe_tree_order_vs_path_order() -> None:
    print("\n=== Prototype: tree drawing order vs path order ===")
    # In tree drawing order: /t/a (dir), /t/a/b.md (child of a), /t/a-c.md (sibling after a)
    # In lexicographical path order: /t/a < /t/a-c.md < /t/a/b.md (because '-' (45) < '/' (47)!)
    rows = (
        EntryRow(path=Path("/t/a"), kind="directory"),
        EntryRow(path=Path("/t/a-c.md"), kind="file"),
        EntryRow(path=Path("/t/a/b.md"), kind="file"),
    )
    ans = Rows[EntryRow](ops=("tree",), rows=rows)
    print("  rendered tree:\n" + ans.to_str())
    # If cut keeps /t/a and /t/a/b.md but omits /t/a-c.md:
    shown_paths = frozenset({"/t/a", "/t/a/b.md"})
    key = resume_key([str(r.path) for r in rows], shown_paths)
    print(f"  if /t/a and /t/a/b.md kept and /t/a-c.md omitted -> resume_key = {key!r} (must be '/t/a' so '/t/a-c.md' is not skipped!)")


def probe_4mib_ceiling() -> None:
    print("\n=== Prototype: 4 MiB structured JSON ceiling ===")
    # A row whose rendered text is tiny (ls path-only -> 12 chars), but whose structured row carries a huge unprojected content field!
    big_content = "x" * (1_500_000)  # 1.5 MiB ASCII
    rows = tuple(
        EntryRow(path=Path(f"/big_{i}.txt"), kind="file", content=big_content, size_bytes=len(big_content))
        for i in range(4)
    )
    ans = Rows[EntryRow](ops=("ls",), rows=rows)
    text_uncut = ans.to_str(budget=32_768)
    full_payload = ans.to_payload(include_bytes=False)
    full_bytes = compact_json_bytes(full_payload)
    print(f"  4 rows of 1.5 MiB content with ls path-only: text={len(text_uncut)} chars, full structured JSON={full_bytes:,}B (> 4 MiB = {4 << 20:,}B!)")

    # Escape-heavy JSON test: control char \x01 becomes \u0001 (6 bytes per char!)
    esc_content = "\x01" * (500_000)
    esc_row = EntryRow(path=Path("/esc.txt"), kind="file", content=esc_content)
    esc_bytes = compact_json_bytes(json.loads(esc_row.model_dump_json(exclude_none=True)))
    print(f"  500k \\x01 chars -> compact JSON row size = {esc_bytes:,}B (6x expansion!)")

    # Incremental byte-fit over the 4 big rows under 4 MiB:
    budget_bytes = 4 << 20
    # Base envelope overhead (conservative reservation for envelope + elided warning)
    base_bytes = compact_json_bytes({"success": True, "ops": ["ls"], "rows": [], "errors": []})
    kept = []
    used = base_bytes
    for i, r in enumerate(rows):
        row_dict = json.loads(r.without_bytes().model_dump_json(exclude_none=True))
        row_size = compact_json_bytes(row_dict) + (1 if kept else 0)
        if used + row_size <= budget_bytes - 512:  # 512B reserved for elided warning
            kept.append(i)
            used += row_size
        else:
            break
    print(f"  Incremental 4 MiB fit kept {len(kept)} of 4 rows in {used:,}B (omitted {4 - len(kept)} rows)")


def probe_all_answer_types_5_revisions() -> None:
    print("\n=== Validate all 7 Answer classes across all 5 MCP revisions ===")
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    answers: list[tuple[str, Outcome]] = [
        ("Rows[EntryRow]", Rows[EntryRow](ops=("ls",), rows=(EntryRow(path=Path("/a.txt"), kind="file"),))),
        ("Rows[Change]", Rows[Change](ops=("write",), rows=(Change(path=Path("/a.txt"), kind="file", status="created"),))),
        ("Rows[GrepHit]", Rows[GrepHit](ops=("grep",), rows=(GrepHit(path=Path("/a.txt"), lines=(GrepLine(number=1, start=1, end=1, content="hi"),)),))),
        ("Ranking", Ranking(ops=("search",), rows=(SearchHit(path=Path("/a.txt"), score=0.9, regions=()),), legs={"lexical": 1})),
        ("Graph", Graph(ops=("traverse",), nodes=(Node(path=Path("/a.txt"), depth=0),), edges=(EdgeRow(source=Path("/a.txt"), type="ref", target=Path("/a.txt")),))),
        ("Grants", Grants(ops=("grants",), grants=(Grant(principal_id="u", path_prefix="/", level="read", granted_at=now),), relabel=RelabelReport(rows=1, statements=1))),
        ("Grants(members)", Grants(ops=("add_member",), members=(Membership(principal_id="u", group_id="g"),))),
        ("Maintenance", Maintenance(ops=("rebuild",), rendering=RenderingReport(rendered=1))),
        ("Outcome", Outcome(ops=("holds",), errors=[classified(ErrorKind.permission_denied, Path("/x"))])),
    ]
    for name, ans in answers:
        payload = ans.to_payload(include_bytes=False, max_errors=100)
        text = ans.to_str(budget=32_768, max_errors=100)
        for rev in sorted(mcp_types.version.KNOWN_PROTOCOL_VERSIONS):
            sc = payload if rev in {"2025-06-18", "2025-11-25", "2026-07-28"} else None
            rep = mcp_types.CallToolResult(content=[mcp_types.TextContent(text=text)], structured_content=sc, is_error=not ans.success)
            dumped = rep.model_dump(by_alias=True, mode="json", exclude_none=True)
            out = mcp_types.methods.serialize_server_result("tools/call", rev, dumped)
            assert ("structuredContent" in out) == (sc is not None)
        print(f"  {name}: validated on all 5 revisions ({compact_json_bytes(payload)}B structured)")


if __name__ == "__main__":
    probe_10k_ls()
    probe_tree_order_vs_path_order()
    probe_4mib_ceiling()
    probe_all_answer_types_5_revisions()
