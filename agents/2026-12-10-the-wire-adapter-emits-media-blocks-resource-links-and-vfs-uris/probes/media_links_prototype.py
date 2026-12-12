"""Prototype media block, resource link, budget, elision, and legacy downgrade logic."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import mcp_types
from mcp_types.methods import serialize_server_result

from vfs.models import EntryRow, Node
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Graph, Rows
from vfs.results.render import is_bytes_sourced, render_placeholder

MEDIA_BLOCK_BUDGET = 8
MEDIA_BLOCK_BYTE_BUDGET = 1 << 20  # 1 MiB
MEDIA_BYTE_BUDGET = 4 << 20  # 4 MiB
LINK_BUDGET = 64
PAYLOAD_BYTE_BUDGET = 4 << 20  # 4 MiB
RENDER_CHARACTER_BUDGET = 32_768
PAYLOAD_ERROR_BUDGET = 100

ACCEPTED_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
STRUCTURED_REVISIONS = frozenset({"2025-06-18", "2025-11-25", "2026-07-28"})
TEXT_ONLY_REVISIONS = frozenset({"2024-11-05", "2025-03-26"})

RUN_PREFIX = "/.vfs/run"


def vfs_uri(path: Path) -> str:
    return "vfs://" + quote(str(path), safe="/", encoding="utf-8", errors="strict")


def base_mime(mime_type: str) -> str:
    return mime_type.split(";", 1)[0].strip().lower()


def compact_json_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def is_run_path(path: Path) -> bool:
    s = str(path)
    return s == RUN_PREFIX or s.startswith(RUN_PREFIX + "/")


def is_trash_path(path: Path) -> bool:
    s = str(path)
    return s == "/.vfs/trash" or s.startswith("/.vfs/trash/")


@dataclass(frozen=True, slots=True)
class WireBudgets:
    text: int = RENDER_CHARACTER_BUDGET
    payload_bytes: int = PAYLOAD_BYTE_BUDGET
    max_errors: int = PAYLOAD_ERROR_BUDGET
    media_blocks: int = MEDIA_BLOCK_BUDGET
    media_block_bytes: int = MEDIA_BLOCK_BYTE_BUDGET
    media_bytes: int = MEDIA_BYTE_BUDGET
    links: int = LINK_BUDGET


def classify_row(row: EntryRow) -> str:
    """Return classification: 'none' | 'image' | 'audio' | 'link_only'."""
    # Directory / non-file / trash / version evidence: none
    if row.kind is not None and row.kind != "file":
        return "none"
    if is_trash_path(row.path):
        return "none"
    # Must have fetched data (in mask and non-null; b"" is fetched!) AND fetched mime_type (in mask and non-null)
    if "data" not in row.populated or row.data is None:
        return "none"
    if "mime_type" not in row.populated or row.mime_type is None:
        return "none"
    mime = base_mime(row.mime_type)
    if not mime:
        return "none"
    if mime == "image/svg+xml" or mime.startswith("text/"):
        return "none"
    if mime in ACCEPTED_IMAGE_MIMES:
        return "image"
    if mime.startswith("audio/"):
        return "audio"
    return "link_only"


def project_media_and_links(
    kept_rows: list[EntryRow],
    *,
    revision: str,
    budgets: WireBudgets,
    encode_fn=base64.b64encode,
) -> tuple[list[mcp_types.ContentBlock], dict[str, int], list[EntryRow]]:
    """Walk kept_rows once in input order; return (extra_blocks, media_elided, suppressed_rows_needing_placeholder)."""
    structured = revision in STRUCTURED_REVISIONS
    blocks: list[mcp_types.ContentBlock] = []
    elided: dict[str, int] = {}
    suppressed_legacy: list[EntryRow] = []

    # Detect duplicate paths among kept_rows for dev.vfs/row disambiguation
    path_counts: dict[str, int] = {}
    for r in kept_rows:
        p = str(r.path)
        path_counts[p] = path_counts.get(p, 0) + 1

    media_count = 0
    media_raw_bytes = 0
    link_count = 0
    meta_bytes_used = 0
    meta_budget = budgets.payload_bytes  # Independent allowance equal to budgets.payload_bytes (source Decision 6)

    media_elided_count = 0
    links_elided_count = 0

    def build_meta(row: EntryRow, kept_pos: int) -> dict[str, Any] | None:
        if not structured:
            # 2024-11-05 and 2025-03-26 predate content-block _meta and structuredContent
            return None
        meta: dict[str, Any] = {"dev.vfs/path": str(row.path)}
        if "version" in row.populated and row.version is not None:
            meta["dev.vfs/version"] = row.version
        if path_counts[str(row.path)] > 1:
            meta["dev.vfs/row"] = kept_pos
        return meta

    def try_emit_link(row: EntryRow, kept_pos: int, *, suppressed_audio: bool = False) -> None:
        nonlocal link_count, links_elided_count, meta_bytes_used
        # Omit fallback link for /.vfs/run/ until T2 serves run records
        if is_run_path(row.path):
            return
        if not structured:
            # Legacy revisions suppress links; record row for fallback placeholder check
            suppressed_legacy.append(row)
            return
        if link_count >= budgets.links:
            links_elided_count += 1
            return
        meta = build_meta(row, kept_pos)
        annotations = None
        if "updated_at" in row.populated and row.updated_at is not None:
            annotations = mcp_types.Annotations(last_modified=row.updated_at.isoformat())
        mime = row.mime_type if ("mime_type" in row.populated and row.mime_type is not None) else None
        size = row.size_bytes if ("size_bytes" in row.populated and row.size_bytes is not None) else None
        link = mcp_types.ResourceLink(
            uri=vfs_uri(row.path),
            name=row.path.name or "/",
            description=render_placeholder(row),
            mime_type=mime,
            size=size,
            annotations=annotations,
            meta=meta,
        )
        wire_size = compact_json_bytes(link.model_dump(by_alias=True, mode="json", exclude_none=True))
        if meta_bytes_used + wire_size > meta_budget:
            links_elided_count += 1
            return
        meta_bytes_used += wire_size
        link_count += 1
        blocks.append(link)

    for kept_pos, row in enumerate(kept_rows):
        cls = classify_row(row)
        if cls == "none":
            continue
        if cls == "link_only":
            try_emit_link(row, kept_pos)
            continue

        # cls in ("image", "audio")
        assert row.data is not None and row.mime_type is not None
        if cls == "audio" and not structured:
            # Legacy revisions suppress audio and links
            suppressed_legacy.append(row)
            continue

        raw_len = len(row.data)
        fits_media = (
            media_count < budgets.media_blocks
            and raw_len <= budgets.media_block_bytes
            and media_raw_bytes + raw_len <= budgets.media_bytes
        )
        if fits_media:
            meta = build_meta(row, kept_pos)
            # Charge block metadata excluding base64 body against independent metadata budget
            skeleton: dict[str, Any] = {"type": cls, "data": "", "mimeType": row.mime_type}
            if meta is not None:
                skeleton["_meta"] = meta
            meta_cost = compact_json_bytes(skeleton)
            if meta_bytes_used + meta_cost <= meta_budget:
                encoded = encode_fn(row.data).decode("ascii")
                block: mcp_types.ContentBlock
                if cls == "image":
                    block = mcp_types.ImageContent(data=encoded, mime_type=row.mime_type, meta=meta)
                else:
                    block = mcp_types.AudioContent(data=encoded, mime_type=row.mime_type, meta=meta)
                meta_bytes_used += meta_cost
                media_count += 1
                media_raw_bytes += raw_len
                blocks.append(block)
                continue

        # Did not inline as media: count as media elided (if media budget was non-zero or always? Let's test!)
        media_elided_count += 1
        try_emit_link(row, kept_pos)

    if media_elided_count:
        elided["media"] = media_elided_count
    if links_elided_count:
        elided["links"] = links_elided_count
    return blocks, elided, suppressed_legacy


# --- Test 1: 10,000 images (assuming Landing 2 kept 2,969 rows for path-only ls) ---
encode_calls = 0


def spy_b64encode(b: bytes) -> bytes:
    global encode_calls
    encode_calls += 1
    return base64.b64encode(b)


ten_k_kept = [
    EntryRow(
        path=Path(f"/{i:05d}.png"),
        kind="file",
        source="bytes",
        mime_type="image/png",
        size_bytes=2,
        version=1,
        data=b"\xfb\xff",
    )
    for i in range(2969)
]
blocks_10k, elided_10k, _ = project_media_and_links(
    ten_k_kept, revision="2025-11-25", budgets=WireBudgets(), encode_fn=spy_b64encode
)
img_blocks = [b for b in blocks_10k if isinstance(b, mcp_types.ImageContent)]
link_blocks = [b for b in blocks_10k if isinstance(b, mcp_types.ResourceLink)]
print(f"Test 1 (2,969 kept of 10,000 images):")
print(f"  encode_calls={encode_calls} (expected 8)")
print(f"  images={len(img_blocks)}, links={len(link_blocks)}, elided={elided_10k}")
assert encode_calls == 8
assert len(img_blocks) == 8
assert len(link_blocks) == 64
assert img_blocks[0].data == "+/8="
assert elided_10k == {"media": 2969 - 8, "links": 2969 - 8 - 64}

# --- Test 2: First-fit byte budget [M+1, M, M, M, M-3, 4, 3] ---
M = 1 << 20
sizes = [M + 1, M, M, M, M - 3, 4, 3]
ff_rows = [
    EntryRow(
        path=Path(f"/img_{i}.png"),
        kind="file",
        source="bytes",
        mime_type="image/png",
        size_bytes=s,
        version=1,
        data=b"\x00" * s,
    )
    for i, s in enumerate(sizes)
]
encode_calls = 0
blocks_ff, elided_ff, _ = project_media_and_links(
    ff_rows, revision="2026-07-28", budgets=WireBudgets(), encode_fn=spy_b64encode
)
ff_imgs = [b.meta["dev.vfs/path"] for b in blocks_ff if isinstance(b, mcp_types.ImageContent) and b.meta]
ff_links = [b.meta["dev.vfs/path"] for b in blocks_ff if isinstance(b, mcp_types.ResourceLink) and b.meta]
ff_raw_total = sum(len(base64.b64decode(b.data)) for b in blocks_ff if isinstance(b, mcp_types.ImageContent))
print(f"\nTest 2 (first-fit [M+1, M, M, M, M-3, 4, 3]):")
print(f"  encode_calls={encode_calls}, raw_total={ff_raw_total} (4MiB={4<<20})")
print(f"  inlined={ff_imgs}")
print(f"  linked={ff_links}")
print(f"  elided={elided_ff}")
assert encode_calls == 5
assert ff_raw_total == 4 << 20
assert ff_imgs == ["/img_1.png", "/img_2.png", "/img_3.png", "/img_4.png", "/img_6.png"]
assert ff_links == ["/img_0.png", "/img_5.png"]
assert elided_ff == {"media": 2}

# --- Test 3: Mixed types, parameters, empty bytes, SVG, text/*, trash, /.vfs/run/, duplicate paths ---
ts = datetime(2026, 12, 10, 10, 0, 0, tzinfo=UTC)
mixed_rows = [
    EntryRow(path=Path("/a.txt"), kind="file", source="text", mime_type="text/plain", content="hi", version=1),
    EntryRow(path=Path("/no_data.png"), kind="file", source="bytes", mime_type="image/png", size_bytes=10, version=1),
    EntryRow(path=Path("/no_mime.bin"), kind="file", data=b"\x01\x02", version=1),
    EntryRow(path=Path("/param.png"), kind="file", source="bytes", mime_type="Image/PNG; charset=binary", size_bytes=2, version=1, data=b"\xfb\xff"),
    EntryRow(path=Path("/empty.webp"), kind="file", source="bytes", mime_type="image/webp", size_bytes=0, version=1, data=b""),
    EntryRow(path=Path("/clip.mp3"), kind="file", source="bytes", mime_type="AUDIO/MPEG; bitrate=128", size_bytes=3, version=2, data=b"ID3", updated_at=ts),
    EntryRow(path=Path("/logo.svg"), kind="file", source="bytes", mime_type="image/svg+xml", size_bytes=5, version=1, data=b"<svg/>"),
    EntryRow(path=Path("/raw.txt"), kind="file", source="bytes", mime_type="text/csv; charset=utf-8", size_bytes=3, version=1, data=b"a,b"),
    EntryRow(path=Path("/movie.mp4"), kind="file", source="bytes", mime_type="video/mp4", size_bytes=999, version=4, data=b"mp4", updated_at=ts),
    EntryRow(path=Path("/scan.tiff"), kind="file", source="bytes", mime_type="image/tiff", size_bytes=8, version=1, data=b"II*\x001234"),
    EntryRow(path=Path("/dir"), kind="directory"),
    EntryRow(path=Path("/.vfs/trash/old.png"), kind="file", source="bytes", mime_type="image/png", size_bytes=2, version=1, data=b"\x01\x02"),
    EntryRow(path=Path("/.vfs/run/1/stdout"), kind="file", source="bytes", mime_type="video/mp4", size_bytes=3, version=1, data=b"mp4"),
    EntryRow(path=Path("/.vfs/run/2/stdout"), kind="file", source="bytes", mime_type="image/png", size_bytes=2, version=1, data=b"\x01\x02"),
    # Duplicate path at two versions -> dev.vfs/row required
    EntryRow(path=Path("/dup.gif"), kind="file", source="bytes", mime_type="image/gif", size_bytes=2, version=1, data=b"G1"),
    EntryRow(path=Path("/dup.gif"), kind="file", source="bytes", mime_type="image/gif", size_bytes=2, version=2, data=b"G2"),
]
blocks_mix, elided_mix, _ = project_media_and_links(mixed_rows, revision="2025-11-25", budgets=WireBudgets())
print("\nTest 3 (mixed answer on 2025-11-25):")
for b in blocks_mix:
    print(" ", b.model_dump(by_alias=True, mode="json", exclude_none=True))
print(f"  elided={elided_mix}")

# Validate the whole reply across 2025-06-18, 2025-11-25, 2026-07-28
reply_mix = mcp_types.CallToolResult(
    content=[mcp_types.TextContent(text="mixed"), *blocks_mix],
    structured_content={"success": True, "ops": ["read"], "rows": [], "errors": []},
    is_error=False,
)
wire_mix = reply_mix.model_dump(by_alias=True, mode="json", exclude_none=True)
for rev in sorted(STRUCTURED_REVISIONS):
    out = serialize_server_result("tools/call", rev, wire_mix)
    assert len(out["content"]) == 1 + len(blocks_mix)
print("  Validated mixed reply on all 3 STRUCTURED_REVISIONS OK!")

# --- Test 4: Legacy revision downgrade (2024-11-05 and 2025-03-26) ---
for rev in sorted(TEXT_ONLY_REVISIONS):
    blocks_leg, elided_leg, suppressed = project_media_and_links(mixed_rows, revision=rev, budgets=WireBudgets())
    types_leg = [b.type for b in blocks_leg]
    assert all(t == "image" for t in types_leg), f"Legacy emitted non-image: {types_leg}"
    assert all(b.meta is None for b in blocks_leg), "Legacy image should omit _meta"
    print(f"\nTest 4 (legacy {rev}): blocks={len(blocks_leg)} types={set(types_leg)} suppressed={[str(r.path) for r in suppressed]} elided={elided_leg}")
    reply_leg = mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text="legacy"), *blocks_leg],
        structured_content=None,
        is_error=False,
    )
    out = serialize_server_result("tools/call", rev, reply_leg.model_dump(by_alias=True, mode="json", exclude_none=True))
    assert "structuredContent" not in out
print("  Validated legacy replies on both TEXT_ONLY_REVISIONS OK!")

# --- Test 5: Zero budgets disable channels cleanly ---
blocks_zero, elided_zero, _ = project_media_and_links(
    mixed_rows, revision="2025-11-25", budgets=WireBudgets(media_blocks=0, links=0)
)
assert blocks_zero == []
print(f"\nTest 5 (media_blocks=0, links=0): blocks={blocks_zero}, elided={elided_zero}")

# --- Test 6: Merging vfs.elided with Landing 2's row truncation warning ---
l2_elided: dict[str, Any] = {"rows": 7031, "first": "/02969.png"}
merged_elided = {**l2_elided, **elided_10k}
warning = classified(ErrorKind.truncated, severity=Severity.warning, detail="set limit, or list a subdirectory", data={"vfs.elided": merged_elided})
print("\nTest 6 (merged vfs.elided warning):")
print(" ", json.dumps(json.loads(warning.model_dump_json(exclude_none=True)), ensure_ascii=False))
