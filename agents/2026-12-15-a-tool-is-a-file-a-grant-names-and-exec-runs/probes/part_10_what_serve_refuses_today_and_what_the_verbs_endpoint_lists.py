"""What `serve` on `dev` refuses at its start for a posture beneath `/.vfs/bin`, and what `/mcp/verbs` lists.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_10_what_serve_refuses_today_and_what_the_verbs_endpoint_lists.py

Written for part 10. No tool is registered on `dev`, so the probe shows what the check that exists says
about the postures that would let a caller with no name call one.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority
from vfs.mcp.schemas import input_schema, tool_annotations, verb_tools
from vfs.ops import AGENT_OPS

SYSTEM = Authority.system()
ANONYMOUS = Authority.anonymous()
TOOL = "/.vfs/bin/publish"
CASES: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("a default file system", ()),
    ("root read", (("/", "read"),)),
    ("root read, the head contribute", (("/", "read"), ("/.vfs/bin", "contribute"))),
    ("root read, the tool contribute", (("/", "read"), (TOOL, "contribute"))),
    ("root read, the tool add", (("/", "read"), (TOOL, "add"))),
    ("root read, the meta root read_write", (("/", "read"), ("/.vfs", "read_write"))),
    ("root contribute, the head read", (("/", "contribute"), ("/.vfs/bin", "read"))),
    ("root none, the tool read", (("/", "none"), (TOOL, "read"))),
)


async def main() -> None:
    print("what open_mounts reports, and whether a caller with no name holds contribute at the tool's path:")
    for name, postures in CASES:
        fs = AsyncVirtualFileSystem()
        for path, level in postures:
            answer = await fs.set_posture(path, level, authority=SYSTEM)
            assert answer.success, (name, path, [error.message for error in answer.errors])
        held = await fs.mounts()[0].storage.holds(path=TOOL, level="contribute", authority=ANONYMOUS)
        opened = await fs.open_mounts()
        shown = [(mount.mount, mount.postures, mount.unverified) for mount in opened]
        print(f"  {name}: holds contribute {held.success}; open_mounts {shown}")

    print("\nthe verbs endpoint:")
    fs = AsyncVirtualFileSystem()
    caps = fs.capabilities()
    print(f"  exec in AGENT_OPS: {'exec' in AGENT_OPS}; exec in capabilities: {'exec' in caps}")
    listed = [tool.name for tool in verb_tools(caps, revision="2025-11-25")]
    print(f"  listed today: exec {'exec' in listed}, of {len(listed)} tools")
    listed = [tool.name for tool in verb_tools(caps | {"exec"}, revision="2025-11-25")]
    print(f"  listed with exec in the capabilities: exec {'exec' in listed}, of {len(listed)} tools")
    schema = input_schema("exec")
    print(f"  exec takes: {sorted(schema['properties'])}; required {schema.get('required')}")
    print(f"  exec stdin: {schema['properties']['stdin']}")
    print(f"  exec annotations: {tool_annotations('exec', revision='2025-11-25')}")


asyncio.run(main())
