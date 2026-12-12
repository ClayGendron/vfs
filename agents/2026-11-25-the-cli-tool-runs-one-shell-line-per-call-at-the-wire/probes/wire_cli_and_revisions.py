"""Prototype cli input validation, integer deadline tightening, and 5-revision MCP serialization."""

from __future__ import annotations

import asyncio
from typing import Any

import mcp_types
from mcp_types.methods import serialize_server_result

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.deadline import WALL_TIME_BUDGET
from vfs.mcp.adapter import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS, to_call_tool_result
from vfs.paths import resolve_path
from vfs.result_errors import ErrorKind, classified
from vfs.results import Run
from vfs.shell.host import refused_line

ALLOWED_KEYS = frozenset({"line", "cwd", "timeout_ms"})
WIRE_DEADLINE_MS = int(WALL_TIME_BUDGET * 1000)


def _has_surrogate(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def validate_cli_arguments(arguments: object) -> tuple[str, str, int | None] | Run:
    """Strictly validate wire arguments for `cli` with zero coercion and zero directory probes."""
    if not isinstance(arguments, dict):
        return refused_line(classified(ErrorKind.invalid, detail="arguments must be a JSON object"))
    unknown = sorted(k for k in arguments if k not in ALLOWED_KEYS)
    if unknown:
        return refused_line(classified(ErrorKind.invalid, detail=f"unknown argument(s): {', '.join(unknown)}"))
    if "line" not in arguments:
        return refused_line(classified(ErrorKind.invalid, detail="missing required argument: line"))
    line = arguments["line"]
    if type(line) is not str or _has_surrogate(line):
        return refused_line(classified(ErrorKind.invalid, detail="line must be a valid Unicode string"))
    cwd = "/"
    if "cwd" in arguments:
        raw_cwd = arguments["cwd"]
        if type(raw_cwd) is not str or _has_surrogate(raw_cwd):
            return refused_line(classified(ErrorKind.invalid, detail="cwd must be a valid Unicode string"))
        resolved = resolve_path(raw_cwd, mutation=False)
        if resolved.path is None:
            return refused_line(classified(ErrorKind.invalid, detail=f"invalid cwd: {resolved.error}"))
        cwd = str(resolved.path)
    timeout_ms: int | None = None
    if "timeout_ms" in arguments:
        raw_timeout = arguments["timeout_ms"]
        if type(raw_timeout) is not int or raw_timeout < 1:
            return refused_line(classified(ErrorKind.invalid, detail="timeout_ms must be a positive integer"))
        timeout_ms = raw_timeout
    return line, cwd, timeout_ms


def tighten_deadline_ms(
    requested_ms: int | None,
    host_deadline_ms: int,
    wire_ceiling_ms: int = WIRE_DEADLINE_MS,
) -> int:
    """Exact integer minimum: requested (when present), host ceiling, and wire ceiling."""
    ceiling = min(host_deadline_ms, wire_ceiling_ms)
    return ceiling if requested_ms is None else min(requested_ms, ceiling)


async def main() -> None:
    print("=== 1. Input validation matrix ===")
    invalid_cases: list[tuple[str, Any]] = [
        ("non-dict", ["echo", "hi"]),
        ("missing line", {}),
        ("null line", {"line": None}),
        ("int line", {"line": 42}),
        ("surrogate line", {"line": "\ud800"}),
        ("extra command", {"line": "true", "command": "true"}),
        ("extra argv", {"line": "true", "argv": ["true"]}),
        ("extra authority", {"line": "true", "authority": "system"}),
        ("extra workdir", {"line": "true", "workdir": "/"}),
        ("extra session", {"line": "true", "session": "s1"}),
        ("null cwd", {"line": "true", "cwd": None}),
        ("bad cwd control", {"line": "true", "cwd": "/a\x00b"}),
        ("null timeout", {"line": "true", "timeout_ms": None}),
        ("bool timeout True", {"line": "true", "timeout_ms": True}),
        ("bool timeout False", {"line": "true", "timeout_ms": False}),
        ("float timeout", {"line": "true", "timeout_ms": 100.5}),
        ("zero timeout", {"line": "true", "timeout_ms": 0}),
        ("negative timeout", {"line": "true", "timeout_ms": -5}),
    ]
    for label, payload in invalid_cases:
        out = validate_cli_arguments(payload)
        assert isinstance(out, Run) and not out.success and out.exit_code == 2
        assert str(out.errors[0].kind) == "vfs.invalid"
        print(f"  REJECT {label:20s} -> exit={out.exit_code} kind={out.errors[0].kind} msg={out.errors[0].message}")

    valid_cases = [
        ("empty line", {"line": ""}),
        ("multiline", {"line": "a=1\necho $a"}),
        ("relative cwd", {"line": "pwd", "cwd": "notes/sub/.."}),
        ("huge timeout", {"line": "true", "timeout_ms": 10**1000}),
    ]
    for label, payload in valid_cases:
        out = validate_cli_arguments(payload)
        assert isinstance(out, tuple)
        print(f"  ACCEPT {label:20s} -> cwd={out[1]!r} timeout_ms_type={type(out[2]).__name__}")

    print("\n=== 2. Integer deadline tightening ===")
    for req, host_cap, expected in [
        (None, 30_000, 10_000),
        (None, 7_500, 7_500),
        (1, 30_000, 1),
        (10_000, 30_000, 10_000),
        (10_001, 30_000, 10_000),
        (10**1000, 7_500, 7_500),
        (5_000, 7_500, 5_000),
        (8_000, 7_500, 7_500),
    ]:
        got = tighten_deadline_ms(req, host_cap)
        assert got == expected, (req, host_cap, got, expected)
    print("  All 8 tightening cases exact (including 10**1000 without float overflow).")

    print("\n=== 3. 5-revision serialization via mcp_types ===")
    alice = Authority.on_behalf_of({Principal("alice")}, actor=Principal("mcp", "service"))
    fs = AsyncVirtualFileSystem()
    try:
        await fs.grant("/", "alice", "read_write", authority=Authority.system())
        runs = {
            "ok_0": await fs.cli("echo ok", authority=alice),
            "false_1": await fs.cli("false", authority=alice),
            "exit_124": await fs.cli("exit 124", authority=alice),
            "syntax_2": await fs.cli("echo )", authority=alice),
            "refused_arg": refused_line(classified(ErrorKind.invalid, detail="unknown argument(s): argv")),
        }
    finally:
        await fs.close()

    all_revs = sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS)
    for rev in all_revs:
        for name, run in runs.items():
            reply = to_call_tool_result(run, revision=rev)
            wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
            serialized = serialize_server_result("tools/call", rev, wire)
            has_struct = "structuredContent" in serialized
            assert has_struct == (rev in STRUCTURED_REVISIONS)
            assert serialized.get("isError", False) == (not run.success)
        print(f"  revision {rev}: all {len(runs)} replies validated cleanly")

    print("\n=== 4. Inspect syntax error wire text on dev@4cfbc4a ===")
    syn_reply = to_call_tool_result(runs["syntax_2"], revision="2025-11-25")
    print("  syntax_2 wire text:\n" + syn_reply.content[0].text)
    print("  syntax_2 structured errors:", syn_reply.structured_content["errors"])  # type: ignore[index]

    print("\n=== 5. Tool descriptor & terminal ImageContent across all 5 revisions ===")
    import base64

    tool = mcp_types.Tool(
        name="cli",
        description="Run one Bash line against VFS.",
        input_schema={
            "type": "object",
            "properties": {
                "line": {"type": "string"},
                "cwd": {"type": "string", "default": "/"},
                "timeout_ms": {"type": "integer", "minimum": 1},
            },
            "required": ["line"],
            "additionalProperties": False,
        },
    )
    img = mcp_types.ImageContent(
        data=base64.b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii"),
        mime_type="image/png",
        meta={"dev.vfs/path": "/notes/pixel.png", "dev.vfs/version": 1},
    )
    for rev in all_revs:
        list_payload: dict[str, Any] = {"tools": [tool.model_dump(by_alias=True, mode="json", exclude_none=True)]}
        if rev == "2026-07-28":
            list_payload.update({"resultType": "complete", "ttlMs": 0, "cacheScope": "private"})
        listed = serialize_server_result("tools/list", rev, list_payload)
        assert listed["tools"][0]["name"] == "cli"

        img_reply = mcp_types.CallToolResult(
            content=[mcp_types.TextContent(text="[binary /notes/pixel.png image/png 68B v1]\n"), img],
            structured_content=(
                {
                    "success": True,
                    "ops": ["cli"],
                    "errors": [],
                    "stdout": "[binary /notes/pixel.png image/png 68B v1]\n",
                    "stderr": "",
                    "exit_code": 0,
                    "statuses": [[0]],
                    "fuel_used": 100,
                }
                if rev in STRUCTURED_REVISIONS
                else None
            ),
            is_error=False,
        )
        wire = img_reply.model_dump(by_alias=True, mode="json", exclude_none=True)
        out = serialize_server_result("tools/call", rev, wire)
        assert [b["type"] for b in out["content"]] == ["text", "image"]
        assert ("structuredContent" in out) == (rev in STRUCTURED_REVISIONS)
    print(f"  All {len(all_revs)} revisions validated tools/list (cli) and [TextContent, ImageContent] reply.")


if __name__ == "__main__":
    asyncio.run(main())
