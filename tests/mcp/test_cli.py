"""Tests for ``vfs.mcp.cli``: schema, strict validation, and integer deadline tightening."""

from __future__ import annotations

import asyncio
import importlib
import sys
from typing import Any

import mcp_types
import mcp_types.methods
import pytest

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline
from vfs.mcp.adapter import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS
from vfs.mcp.cli import (
    CLI_DESCRIPTION,
    CLI_INPUT_SCHEMA,
    CLI_TOOL_NAME,
    WIRE_DEADLINE_MS,
    call_cli,
    cli_tool_definition,
    tighten_deadline_ms,
    validate_cli_arguments,
)
from vfs.results import ErrorKind, Run
from vfs.shell import host as host_module

ALL_REVISIONS = sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS)
ALICE = Authority.on_behalf_of({Principal("alice")}, actor=Principal("service:mcp", kind="service"))


async def test_list_and_validate_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    assert CLI_TOOL_NAME == "cli"
    assert CLI_INPUT_SCHEMA == {
        "type": "object",
        "additionalProperties": False,
        "required": ["line"],
        "properties": {
            "line": {"type": "string"},
            "cwd": {"type": "string", "default": "/"},
            "timeout_ms": {"type": "integer", "minimum": 1},
        },
    }
    assert "Bash line" in CLI_DESCRIPTION
    assert "10000 ms" in CLI_DESCRIPTION
    assert "A final plain cat of one image can return it inline within the media budget." in CLI_DESCRIPTION

    for revision in ALL_REVISIONS:
        tool = cli_tool_definition(revision=revision)
        assert tool.name == "cli"
        assert tool.description == CLI_DESCRIPTION
        assert tool.annotations is None
        assert tool.input_schema == CLI_INPUT_SCHEMA
        assert (tool.output_schema is not None) == (revision in STRUCTURED_REVISIONS)
        listed = mcp_types.ListToolsResult(tools=[tool], ttl_ms=0, cache_scope="private")
        wire = mcp_types.methods.serialize_server_result(
            "tools/list", revision, listed.model_dump(by_alias=True, exclude_none=True)
        )
        assert wire["tools"][0]["name"] == "cli"

    fs = AsyncVirtualFileSystem()
    cli_calls: list[dict[str, Any]] = []
    stat_calls: list[str] = []

    orig_cli = fs.cli
    orig_stat = fs.stat

    async def spy_cli(line: str, **kwargs: Any) -> Run:
        cli_calls.append({"line": line, **kwargs})
        return await orig_cli(line, **kwargs)

    async def spy_stat(*args: Any, **kwargs: Any) -> Any:
        stat_calls.append(str(args or kwargs))
        return await orig_stat(*args, **kwargs)

    monkeypatch.setattr(fs, "cli", spy_cli)
    monkeypatch.setattr(fs, "stat", spy_stat)

    # Valid inputs: empty line, multiline line, relative cwd canonicalization (zero stat probes).
    assert validate_cli_arguments({"line": ""}) == ("", "/", None)
    assert validate_cli_arguments({"line": "echo a\necho b", "cwd": "notes/sub", "timeout_ms": 500}) == (
        "echo a\necho b",
        "/notes/sub",
        500,
    )
    assert stat_calls == []

    # Invalid argument shapes: every one refuses exit 2 vfs.invalid with zero fs.cli dispatches.
    bad_payloads: list[object] = [
        None,
        "echo hi",
        ["echo hi"],
        {},
        {"command": "echo hi"},
        {"line": "echo hi", "argv": ["echo"]},
        {"line": "echo hi", "workdir": "/"},
        {"line": "echo hi", "authority": "system"},
        {"line": "echo hi", "session": "s1"},
        {"line": "echo hi", "stdin": "abc"},
        {"line": "echo hi", "limits": {"verb_calls": 1}},
        {"line": None},
        {"line": 123},
        {"line": "bad\ud800surrogate"},
        {"line": "echo hi", "cwd": None},
        {"line": "echo hi", "cwd": 42},
        {"line": "echo hi", "cwd": "/bad\ud800dir"},
        {"line": "echo hi", "cwd": "/bad\x00dir"},
        {"line": "echo hi", "timeout_ms": None},
        {"line": "echo hi", "timeout_ms": True},
        {"line": "echo hi", "timeout_ms": False},
        {"line": "echo hi", "timeout_ms": 1.5},
        {"line": "echo hi", "timeout_ms": 0},
        {"line": "echo hi", "timeout_ms": -1},
        {"line": "echo hi", "timeout_ms": "100"},
    ]
    for bad in bad_payloads:
        validated = validate_cli_arguments(bad)
        assert isinstance(validated, Run), f"expected refusal for {bad!r}"
        assert validated.success is False
        assert validated.exit_code == 2
        assert [e.kind for e in validated.errors] == [ErrorKind.invalid]
        # Never echo secret input values in error details.
        assert "\ud800" not in (validated.errors[0].message or "")

        reply = await call_cli(fs, bad, authority=ALICE, revision="2025-11-25")
        assert reply.is_error is True
        assert reply.structured_content is not None
        assert reply.structured_content["exit_code"] == 2
    assert cli_calls == []
    assert stat_calls == []
    await fs.close()


async def test_timeout_only_tightens_host_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    assert WIRE_DEADLINE_MS == 10_000
    assert tighten_deadline_ms(None, 30_000) == 10_000
    assert tighten_deadline_ms(1, 30_000) == 1
    assert tighten_deadline_ms(10_000, 30_000) == 10_000
    assert tighten_deadline_ms(10_001, 30_000) == 10_000
    assert tighten_deadline_ms(10**1000, 30_000) == 10_000
    assert tighten_deadline_ms(None, 7_500) == 7_500
    assert tighten_deadline_ms(9_000, 7_500) == 7_500
    assert tighten_deadline_ms(2_500, 7_500) == 2_500

    # Verify exact forwarded limits={"deadline_ms": ...} on host with deadline_ms=7_500.
    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 7_500, "lines": 1})
    forwarded: list[dict[str, int]] = []
    orig_cli = fs.cli

    async def spy_cli(line: str, **kwargs: Any) -> Run:
        forwarded.append(dict(kwargs["limits"]))
        return Run(ops=("cli",), stdout="", stderr="", exit_code=0)

    monkeypatch.setattr(fs, "cli", spy_cli)
    for req in (None, 1, 7_500, 10_001, 10**1000):
        args: dict[str, Any] = {"line": "true"} if req is None else {"line": "true", "timeout_ms": req}
        reply = await call_cli(fs, args, authority=ALICE, revision="2025-11-25")
        assert reply.is_error is False
    assert forwarded == [
        {"deadline_ms": 7_500},
        {"deadline_ms": 1},
        {"deadline_ms": 7_500},
        {"deadline_ms": 7_500},
        {"deadline_ms": 7_500},
    ]

    # Single deadline governs turns queue wait: hold the single turn and expire immediately -> exit 124, vfs.timeout.
    monkeypatch.setattr(fs, "cli", orig_cli)
    verb_calls: list[str] = []
    orig_read = fs.read

    async def spy_read(*args: Any, **kwargs: Any) -> Any:
        verb_calls.append("read")
        return await orig_read(*args, **kwargs)

    monkeypatch.setattr(fs, "read", spy_read)
    await fs._lines.turns.acquire()
    try:
        # Patch Deadline.after to return an already-expired deadline so no wall-clock sleep is needed.
        orig_after = Deadline.after
        monkeypatch.setattr(host_module.Deadline, "after", classmethod(lambda _cls, _secs: orig_after(0.0)))
        timed_out = await call_cli(fs, {"line": "cat /a", "timeout_ms": 100}, authority=ALICE, revision="2025-11-25")
    finally:
        fs._lines.turns.release()
    assert timed_out.is_error is True
    assert timed_out.structured_content is not None
    assert timed_out.structured_content["exit_code"] == 124
    assert timed_out.structured_content["errors"][0]["kind"] == "vfs.timeout"
    assert verb_calls == []
    await fs.close()


async def test_cli_sleep_deadline_expires_cleanly() -> None:
    # Sanity check real execution timeout without asserting elapsed wall-clock time.
    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 50})
    try:
        reply = await call_cli(fs, {"line": "sleep 5", "timeout_ms": 20}, authority=ALICE, revision="2025-11-25")
        assert reply.is_error is True
        assert reply.structured_content is not None
        assert reply.structured_content["exit_code"] == 124
        assert reply.structured_content["errors"][-1]["kind"] == "vfs.timeout"
    finally:
        await fs.close()


async def test_cli_cancellation_propagates() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        task = asyncio.create_task(call_cli(fs, {"line": "sleep 5"}, authority=ALICE, revision="2025-11-25"))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        await fs.close()


async def test_cli_unknown_surrogate_and_huge_keys_project_cleanly() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        surrogate_reply = await call_cli(fs, {"line": "echo hi", "\ud800": "x"}, authority=ALICE, revision="2025-11-25")
        assert surrogate_reply.is_error is True
        assert surrogate_reply.structured_content is not None
        assert surrogate_reply.structured_content["errors"][0]["kind"] == "vfs.invalid"
        assert "\ud800" not in surrogate_reply.structured_content["errors"][0]["message"]

        huge_reply = await call_cli(fs, {"line": "echo hi", "k" * 10_000: "x"}, authority=ALICE, revision="2025-11-25")
        assert huge_reply.is_error is True
        assert huge_reply.structured_content is not None
        msg = huge_reply.structured_content["errors"][0]["message"]
        assert len(msg) < 200 and "..." in msg
    finally:
        await fs.close()


def test_cli_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    monkeypatch.delitem(sys.modules, "vfs.mcp.cli", raising=False)
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        importlib.import_module("vfs.mcp.cli")
