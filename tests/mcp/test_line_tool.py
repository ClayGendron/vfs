"""Tests for ``vfs.mcp.line_tool``: schema, strict validation, and integer deadline tightening."""

from __future__ import annotations

import asyncio
import base64
import importlib
import sys
from typing import TYPE_CHECKING, Any

import mcp_types
import mcp_types.methods
import pytest
from sqlalchemy import select

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline, verb_ceilings
from vfs.mcp import line_tool as line_tool_mod
from vfs.mcp import verb_tool as verb_tool_mod
from vfs.mcp.line_tool import (
    CLI_DESCRIPTION,
    CLI_INPUT_SCHEMA,
    CLI_TOOL_NAME,
    WIRE_DEADLINE_MS,
    call_cli,
    cli_tool_definition,
    tighten_deadline_ms,
    validate_cli_arguments,
)
from vfs.mcp.reply import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS, Revision
from vfs.results import ErrorKind, Run
from vfs.shell import host as host_module
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

ALL_REVISIONS = sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS)
SYSTEM = Authority.system()
ALICE = Authority.on_behalf_of({Principal("alice")}, actor=Principal("service:mcp", kind="service"))
PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

BAD_CLI_PAYLOADS: list[object] = [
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


@pytest.fixture
async def cli_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    """Fresh in-memory filesystem for MCP ``cli`` tests, closed after each test."""
    fs = AsyncVirtualFileSystem()
    try:
        yield fs
    finally:
        await fs.close()


def test_cli_tool_metadata_constants() -> None:
    assert CLI_TOOL_NAME == "cli"
    assert WIRE_DEADLINE_MS == 10_000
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


def test_the_cli_description_says_output_past_the_reply_is_not_saved() -> None:
    """Guards the sentence a model reads before it writes a line: a long command is redirected to a file first."""
    told = "Output past the reply is cut and not saved: narrow it with head, tail or sed -n, or redirect it to a file."
    assert CLI_DESCRIPTION.endswith(told)
    assert "Use head, tail or sed -n to narrow large output." not in CLI_DESCRIPTION


@pytest.mark.parametrize("revision", ALL_REVISIONS)
def test_cli_tool_definition_matches_revision(revision: Revision) -> None:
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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"line": ""}, ("", "/", None)),
        (
            {"line": "echo a\necho b", "cwd": "notes/sub", "timeout_ms": 500},
            ("echo a\necho b", "/notes/sub", 500),
        ),
    ],
    ids=["empty_line", "multiline_with_relative_cwd"],
)
async def test_validate_cli_arguments_accepts_valid_inputs_without_stat(
    cli_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
    raw: dict[str, Any],
    expected: tuple[str, str, int | None],
) -> None:
    stat_calls: list[str] = []
    orig_stat = cli_fs.stat

    async def spy_stat(*args: Any, **kwargs: Any) -> Any:
        stat_calls.append(str(args or kwargs))
        return await orig_stat(*args, **kwargs)

    monkeypatch.setattr(cli_fs, "stat", spy_stat)
    assert validate_cli_arguments(raw) == expected
    assert stat_calls == []


@pytest.mark.parametrize("payload", BAD_CLI_PAYLOADS)
def test_validate_cli_arguments_refuses_invalid_payload(payload: object) -> None:
    validated = validate_cli_arguments(payload)
    assert isinstance(validated, Run), f"expected refusal for {payload!r}"
    assert validated.success is False
    assert validated.exit_code == 2
    assert [e.kind for e in validated.errors] == [ErrorKind.invalid]
    # Never echo secret or surrogate input values in error details.
    assert "\ud800" not in (validated.errors[0].message or "")


# The check above meets every bad payload; two show that its refusal ends the call.
@pytest.mark.parametrize("payload", [None, {"line": "echo hi", "argv": ["echo"]}])
async def test_call_cli_refuses_invalid_payload_without_dispatch(
    cli_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
    payload: object,
) -> None:
    cli_calls: list[dict[str, Any]] = []
    stat_calls: list[str] = []
    orig_cli = cli_fs.cli
    orig_stat = cli_fs.stat

    async def spy_cli(line: str, **kwargs: Any) -> Run:
        cli_calls.append({"line": line, **kwargs})
        return await orig_cli(line, **kwargs)

    async def spy_stat(*args: Any, **kwargs: Any) -> Any:
        stat_calls.append(str(args or kwargs))
        return await orig_stat(*args, **kwargs)

    monkeypatch.setattr(cli_fs, "cli", spy_cli)
    monkeypatch.setattr(cli_fs, "stat", spy_stat)

    reply = await call_cli(cli_fs, payload, authority=ALICE, revision="2025-11-25")
    assert reply.is_error is True
    assert reply.structured_content is not None
    assert reply.structured_content["exit_code"] == 2
    assert cli_calls == []
    assert stat_calls == []


@pytest.mark.parametrize(
    ("requested", "host_limit", "expected"),
    [
        (None, 30_000, 10_000),
        (1, 30_000, 1),
        (10_000, 30_000, 10_000),
        (10_001, 30_000, 10_000),
        (10**1000, 30_000, 10_000),
        (None, 7_500, 7_500),
        (9_000, 7_500, 7_500),
        (2_500, 7_500, 2_500),
    ],
)
def test_tighten_deadline_ms_never_loosens_budget(
    requested: int | None,
    host_limit: int,
    expected: int,
) -> None:
    assert tighten_deadline_ms(requested, host_limit) == expected


@pytest.mark.parametrize(
    ("timeout_ms", "expected_ms"),
    [
        (None, 7_500),
        (1, 1),
    ],
)
async def test_call_cli_forwards_tightened_deadline_limit(
    monkeypatch: pytest.MonkeyPatch,
    timeout_ms: int | None,
    expected_ms: int,
) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 7_500, "lines": 1})
    forwarded: list[dict[str, int]] = []

    async def spy_cli(line: str, **kwargs: Any) -> Run:
        forwarded.append(dict(kwargs["limits"]))
        return Run(ops=("cli",), stdout="", stderr="", exit_code=0)

    monkeypatch.setattr(fs, "cli", spy_cli)
    try:
        args: dict[str, Any] = {"line": "true"} if timeout_ms is None else {"line": "true", "timeout_ms": timeout_ms}
        reply = await call_cli(fs, args, authority=ALICE, revision="2025-11-25")
        assert reply.is_error is False
        assert forwarded == [{"deadline_ms": expected_ms}]
    finally:
        await fs.close()


async def test_call_cli_queue_wait_times_out_before_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 7_500, "lines": 1})
    verb_calls: list[str] = []
    orig_read = fs.read

    async def spy_read(*args: Any, **kwargs: Any) -> Any:
        verb_calls.append("read")
        return await orig_read(*args, **kwargs)

    monkeypatch.setattr(fs, "read", spy_read)
    try:
        await fs._lines.turns.acquire()
        try:
            # Patch Deadline.after to return an already-expired deadline so no wall-clock sleep is needed.
            orig_after = Deadline.after
            monkeypatch.setattr(host_module.Deadline, "after", classmethod(lambda _cls, _secs: orig_after(0.0)))
            timed_out = await call_cli(
                fs, {"line": "cat /a", "timeout_ms": 100}, authority=ALICE, revision="2025-11-25"
            )
        finally:
            fs._lines.turns.release()
        assert timed_out.is_error is True
        assert timed_out.structured_content is not None
        assert timed_out.structured_content["exit_code"] == 124
        assert timed_out.structured_content["errors"][0]["kind"] == "vfs.timeout"
        assert verb_calls == []
    finally:
        await fs.close()


async def test_call_cli_projects_terminal_binary_capture_inline(cli_fs: AsyncVirtualFileSystem) -> None:
    assert (await cli_fs.write(path="/pixel.png", data=PIXEL_PNG, authority=SYSTEM)).success
    reply = await call_cli(cli_fs, {"line": "cat /pixel.png"}, authority=ALICE, revision="2025-11-25")
    assert reply.is_error is False
    assert reply.structured_content is not None
    assert reply.structured_content["stdout"] == "[binary /pixel.png image/png 68B v1]\n"
    assert any(isinstance(block, mcp_types.ImageContent) for block in reply.content)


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


async def test_cli_cancellation_propagates(cli_fs: AsyncVirtualFileSystem) -> None:
    task = asyncio.create_task(call_cli(cli_fs, {"line": "sleep 5"}, authority=ALICE, revision="2025-11-25"))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_cli_unknown_surrogate_key_is_scrubbed(cli_fs: AsyncVirtualFileSystem) -> None:
    reply = await call_cli(cli_fs, {"line": "echo hi", "\ud800": "x"}, authority=ALICE, revision="2025-11-25")
    assert reply.is_error is True
    assert reply.structured_content is not None
    assert reply.structured_content["errors"][0]["kind"] == "vfs.invalid"
    assert "\ud800" not in reply.structured_content["errors"][0]["message"]


async def test_cli_unknown_huge_key_is_truncated(cli_fs: AsyncVirtualFileSystem) -> None:
    reply = await call_cli(cli_fs, {"line": "echo hi", "k" * 10_000: "x"}, authority=ALICE, revision="2025-11-25")
    assert reply.is_error is True
    assert reply.structured_content is not None
    msg = reply.structured_content["errors"][0]["message"]
    assert len(msg) < 200 and "..." in msg


def test_cli_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    monkeypatch.delitem(sys.modules, "vfs.mcp.line_tool", raising=False)
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        importlib.import_module("vfs.mcp.line_tool")


async def test_cli_mkedge_stamps_agent_or_user_provenance_never_system() -> None:
    """MCP ``cli`` ``edge add`` records ``agent`` for service actors and ``user`` for human actors, never ``system``."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        for name in ("/a.md", "/b.md", "/c.md"):
            assert (await fs.write(path=name, content="x", authority=SYSTEM)).success
        svc_reply = await call_cli(
            fs, {"line": "mkedge -t relates /a.md /b.md"}, authority=ALICE, revision="2025-11-25"
        )
        assert svc_reply.is_error is False
        human = Authority.of(Principal("alice"))
        human_reply = await call_cli(
            fs, {"line": "mkedge -t cites /a.md /c.md"}, authority=human, revision="2025-11-25"
        )
        assert human_reply.is_error is False
        async with storage._host.session_factory() as session:
            edges = storage._host.tables.edges
            rows = (
                (await session.execute(select(edges.c.edge_type, edges.c.provenance).where(edges.c.edge_type != "fs")))
                .mappings()
                .all()
            )
        by_type = {row["edge_type"]: row["provenance"] for row in rows}
        assert by_type == {"relates": "agent", "cites": "user"}
    finally:
        await fs.close()


async def test_cli_find_still_prints_rows_and_warns_at_row_ceiling(
    cli_fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``find`` over MCP ``cli`` still outputs matched paths and warns cleanly when hitting the row ceiling."""
    for i in range(6):
        assert (await cli_fs.write(path=f"/many/f{i}.txt", content="x", parents=True, authority=SYSTEM)).success
    monkeypatch.setattr(line_tool_mod, "WIRE_LIST_ROWS", 3)
    reply = await call_cli(cli_fs, {"line": "find /many -type f"}, authority=ALICE, revision="2025-11-25")
    assert reply.structured_content is not None
    lines = [line for line in reply.structured_content["stdout"].splitlines() if line]
    assert len(lines) == 3
    assert reply.structured_content["exit_code"] == 1
    assert "3-row ceiling" in reply.structured_content["stderr"]
    assert "limit and after" not in reply.structured_content["stderr"]


async def test_cli_enforces_wire_search_traverse_and_versions_ceilings(cli_fs: AsyncVirtualFileSystem) -> None:
    """MCP ``cli`` refuses unbounded or oversized search, traverse, and versions parameters."""
    assert (await cli_fs.write(path="/a.md", content="hello world", authority=SYSTEM)).success
    assert (await cli_fs.write(path="/b.md", content="neighbor", authority=SYSTEM)).success
    assert (await cli_fs.mkedge(source="/a.md", target="/b.md", edge_type="cites", authority=SYSTEM)).success

    refused_lines = [
        ("glob -n 50000 '*'", "glob.max_count"),
        ("search -n 2147483647 hello", "search.limit"),
        ("traverse -d all outbound /a.md", "traverse.depth"),
        ("traverse -d 20 outbound /a.md", "traverse.depth"),
        ("traverse -n 2000 outbound /a.md", "traverse.limit"),
        ("versions -n 2000 /a.md", "versions.limit"),
    ]
    for line, expected in refused_lines:
        reply = await call_cli(cli_fs, {"line": line}, authority=ALICE, revision="2025-11-25")
        assert reply.structured_content is not None, line
        assert reply.structured_content["exit_code"] != 0, (line, reply.structured_content)
        assert expected in reply.structured_content["stderr"], (line, reply.structured_content)

    # Lawful values within wire ceilings continue to succeed normally.
    for line in ("glob -n 5 '*'", "search -n 5 hello", "traverse -d 2 -n 10 outbound /a.md", "versions -n 5 /a.md"):
        ok = await call_cli(cli_fs, {"line": line}, authority=ALICE, revision="2025-11-25")
        assert ok.is_error is False, (line, ok.structured_content)
        assert ok.structured_content is not None and ok.structured_content["exit_code"] == 0, line

    # Direct traverse with unbounded limit=None is also refused under an ambient traverse_limit ceiling.
    with verb_ceilings(traverse_limit=10):
        unbounded = await cli_fs.traverse("outbound", "/a.md", limit=None, authority=ALICE)
    assert unbounded.success is False
    assert unbounded.errors[0].kind is ErrorKind.invalid
    assert "traverse.limit" in unbounded.errors[0].message


async def test_cli_enforces_files_from_batch_item_ceiling(
    cli_fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--files-from`` over MCP ``cli`` refuses path lists exceeding ``WIRE_MAX_BATCH_ITEMS``."""
    assert (
        await cli_fs.write(path="/list.txt", content="\n".join(f"/f{i}.txt" for i in range(6)) + "\n", authority=SYSTEM)
    ).success
    monkeypatch.setattr(verb_tool_mod, "WIRE_MAX_BATCH_ITEMS", 3)
    reply = await call_cli(
        cli_fs, {"line": "search --files-from=/list.txt hello"}, authority=ALICE, revision="2025-11-25"
    )
    assert reply.structured_content is not None
    assert reply.structured_content["exit_code"] == 2
    assert "3-item wire limit" in reply.structured_content["stderr"]
