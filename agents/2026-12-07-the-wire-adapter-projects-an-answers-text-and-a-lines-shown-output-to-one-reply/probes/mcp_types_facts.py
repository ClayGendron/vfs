"""What the package mcp-types 2.3.0 offers the adapter: its revisions, its block types, and a per-revision check.

Run from the worktree, in an environment of its own so the project is not changed:
    uv run --no-project --with mcp-types==2.3.0 python agents/2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/probes/mcp_types_facts.py
"""

import importlib.metadata as md
import sys

import mcp_types
import pydantic
from mcp_types import methods, version

print("mcp-types", md.version("mcp-types"), "licence", md.metadata("mcp-types").get("License-Expression") or md.metadata("mcp-types").get("License"))
print("requires", md.requires("mcp-types"))
print("pydantic", pydantic.VERSION)
print("known revisions", version.KNOWN_PROTOCOL_VERSIONS)
print("handshake revisions", version.HANDSHAKE_PROTOCOL_VERSIONS, "modern", version.MODERN_PROTOCOL_VERSIONS)
print("ContentBlock arms", [t.__name__ for t in mcp_types.ContentBlock.__args__])
print("modules loaded under mcp_types", sorted(m for m in sys.modules if m.startswith("mcp_types")))

text = mcp_types.TextContent(text="/a.txt\n")
image = mcp_types.ImageContent(data="iVBORw0KGgo=", mime_type="image/png")
audio = mcp_types.AudioContent(data="AAAA", mime_type="audio/wav")
link = mcp_types.ResourceLink(uri="vfs:///a%20b.bin", name="a b.bin", mime_type="application/octet-stream", size=3)
result = mcp_types.CallToolResult(
    content=[text, image, audio, link], structured_content={"success": True, "ops": ["ls"], "rows": [], "errors": []}, is_error=False
)
wire = result.model_dump(by_alias=True, mode="json", exclude_none=True)
print("dumped keys", sorted(wire), "block types", [b["type"] for b in wire["content"]])

for rev in version.KNOWN_PROTOCOL_VERSIONS:
    try:
        out = methods.serialize_server_result("tools/call", rev, wire)
        print(rev, "accepted; kept keys", sorted(out), "blocks", [b["type"] for b in out["content"]])
    except Exception as exc:  # report, never stop: the probe states what each revision does
        print(rev, "refused:", type(exc).__name__, str(exc).splitlines()[0])

bad_image = {"content": [{"type": "image", "data": "AAAA"}], "isError": False}
nameless_link = {"content": [{"type": "resource_link", "uri": "vfs:///a"}], "isError": False}
video = {"content": [{"type": "video", "data": "AAAA", "mimeType": "video/mp4"}], "isError": False}
for label, data in (("image without mimeType", bad_image), ("link without name", nameless_link), ("video block", video)):
    for rev in ("2025-06-18", "2026-07-28"):
        try:
            methods.validate_server_result("tools/call", rev, data)
            print(label, rev, "accepted")
        except Exception as exc:  # report the refusal
            print(label, rev, "refused:", type(exc).__name__)

for rev in ("2025-06-18", "2026-07-28"):
    try:
        methods.validate_server_result("tools/call", rev, {"content": [], "structuredContent": [1, 2], "isError": False})
        print("array structuredContent", rev, "accepted")
    except Exception as exc:  # report the refusal
        print("array structuredContent", rev, "refused:", type(exc).__name__)
