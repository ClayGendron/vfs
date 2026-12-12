"""Probe mcp_types==2.3.0 content block models and revision serialization."""

from __future__ import annotations

import base64
import importlib.metadata
import json
from datetime import UTC, datetime

import mcp_types
from mcp_types.methods import serialize_server_result
from mcp_types.version import KNOWN_PROTOCOL_VERSIONS

print(f"mcp-types version: {importlib.metadata.version('mcp-types')}")
print(f"KNOWN_PROTOCOL_VERSIONS: {sorted(KNOWN_PROTOCOL_VERSIONS)}")

for cls in (
    mcp_types.TextContent,
    mcp_types.ImageContent,
    mcp_types.AudioContent,
    mcp_types.ResourceLink,
    mcp_types.EmbeddedResource,
    mcp_types.Annotations,
    mcp_types.CallToolResult,
):
    fields = {
        name: (str(info.annotation), info.alias, info.is_required())
        for name, info in cls.model_fields.items()
    }
    print(f"\n{cls.__name__} fields:")
    for k, v in fields.items():
        print(f"  {k}: annotation={v[0]} alias={v[1]} required={v[2]}")

# Check all 5 revisions with ImageContent, AudioContent, ResourceLink, Annotations, _meta
png_b64 = base64.b64encode(b"\xfb\xff").decode("ascii")
assert png_b64 == "+/8="

img = mcp_types.ImageContent(
    data=png_b64,
    mime_type="image/png",
    meta={"dev.vfs/path": "/photos/a.png", "dev.vfs/version": 3},
)
img_empty = mcp_types.ImageContent(
    data="",
    mime_type="image/png",
    meta={"dev.vfs/path": "/photos/empty.png"},
)
img_no_meta = mcp_types.ImageContent(
    data=png_b64,
    mime_type="image/png",
)
audio = mcp_types.AudioContent(
    data=png_b64,
    mime_type="audio/mpeg",
    meta={"dev.vfs/path": "/audio/clip.mp3", "dev.vfs/version": 1},
)
ts = datetime(2026, 12, 10, 12, 34, 56, tzinfo=UTC).isoformat()
link = mcp_types.ResourceLink(
    uri="vfs:///a%20b/c%23d%3Fe%2520f/%C3%A9/%E6%97%A5%E6%9C%AC%E8%AA%9E.mp4",
    name="日本語.mp4",
    description="[binary /a b/c#d?e%20f/é/日本語.mp4 video/mp4 10485760B v2]",
    mime_type="video/mp4",
    size=10_485_760,
    annotations=mcp_types.Annotations(last_modified=ts),
    meta={"dev.vfs/path": "/a b/c#d?e%20f/é/日本語.mp4", "dev.vfs/version": 2, "dev.vfs/row": 0},
)

print("\n--- Serialized single blocks (by_alias=True, mode='json', exclude_none=True) ---")
for label, blk in [
    ("img", img),
    ("img_empty", img_empty),
    ("img_no_meta", img_no_meta),
    ("audio", audio),
    ("link", link),
]:
    print(f"{label}: {json.dumps(blk.model_dump(by_alias=True, mode='json', exclude_none=True), ensure_ascii=False)}")

cases = {
    "text+image(_meta)": mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text="[binary /photos/a.png image/png 2B v3]"), img],
        is_error=False,
    ),
    "text+image(no _meta)": mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text="[binary /photos/a.png image/png 2B v3]"), img_no_meta],
        is_error=False,
    ),
    "text+image(empty data)": mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text="[binary /photos/empty.png image/png 0B v?]"), img_empty],
        is_error=False,
    ),
    "text+audio": mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text="[binary /audio/clip.mp3 audio/mpeg 2B v1]"), audio],
        is_error=False,
    ),
    "text+resource_link": mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text=link.description or ""), link],
        is_error=False,
    ),
    "text+all+structured": mcp_types.CallToolResult(
        content=[mcp_types.TextContent(text="body"), img, audio, link],
        structured_content={"success": True, "ops": ["read"], "rows": [], "errors": []},
        is_error=False,
    ),
}

print("\n--- serialize_server_result matrix across all 5 revisions ---")
for case_name, reply in cases.items():
    wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
    row = []
    for rev in sorted(KNOWN_PROTOCOL_VERSIONS):
        try:
            out = serialize_server_result("tools/call", rev, wire)
            has_rt = "resultType" in out
            has_sc = "structuredContent" in out
            types = [b.get("type") for b in out.get("content", [])]
            row.append(f"{rev}:OK(types={types},sc={has_sc},rt={has_rt})")
        except Exception as exc:
            row.append(f"{rev}:ERR({type(exc).__name__}: {exc})")
    print(f"\n[{case_name}]")
    for item in row:
        print(f"  {item}")

print("\n--- Negative validation checks via serialize_server_result ---")
negatives = {
    "video_block": {
        "content": [{"type": "video", "data": png_b64, "mimeType": "video/mp4"}],
        "isError": False,
    },
    "image_no_mime": {
        "content": [{"type": "image", "data": png_b64}],
        "isError": False,
    },
    "audio_no_mime": {
        "content": [{"type": "audio", "data": png_b64}],
        "isError": False,
    },
    "link_no_name": {
        "content": [{"type": "resource_link", "uri": "vfs:///a.bin"}],
        "isError": False,
    },
    "link_no_uri": {
        "content": [{"type": "resource_link", "name": "a.bin"}],
        "isError": False,
    },
}
for name, payload in negatives.items():
    for rev in ("2025-11-25", "2026-07-28"):
        try:
            serialize_server_result("tools/call", rev, payload)
            print(f"  {name} @ {rev}: ACCEPTED (unexpected)")
        except Exception as exc:
            print(f"  {name} @ {rev}: REJECTED ({type(exc).__name__})")

# Inspect mcp_types internal revision dispatch
import inspect
print("\n--- serialize_server_result implementation inspection ---")
print(inspect.getsource(serialize_server_result))
