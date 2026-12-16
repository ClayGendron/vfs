"""A stream a call through a session prints past its reply is saved whole in the session's folder.

Every count is of characters, rows, files, writes or policy steps, and none reads a clock.
"""

from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import mcp.types as types
import pytest
from mcp.server.lowlevel.server import Server

from mcp import Client
from tests.support.base_doubles import RecorderStorage, RunnerStorage
from vfs import decisions
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.deadline import exec_depth
from vfs.decisions import Decision, policy
from vfs.mcp_servers import owner as owner_module
from vfs.results import ErrorKind, Run, Severity
from vfs.results.execution import REPLY_CHARACTERS, SavedBlock, SavedStream
from vfs.steps import Line, Mutation, WriteStep
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.session import AsyncSession

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
FOLDER = "/tmp/ann/thread-7"
LONG = "seq 1 20000"
BOTH = "seq 1 20000; seq 1 9000 >&2"
STEM = "k5v2p7m3q4x4c3d2n6b2r7t5wa"
NARROW = "narrow the command or redirect it to a file"


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


def spied_writes(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Every ``write`` the kernel is asked for from here on, by its keywords."""
    calls: list[dict[str, Any]] = []
    real = fs.write

    async def write(*args: Any, **kwargs: Any) -> Any:
        calls.append({"entries": args[0] if args else kwargs.get("entries"), **kwargs})
        return await real(*args, **kwargs)

    monkeypatch.setattr(fs, "write", write)
    return calls


def marker_of(stream: str) -> str:
    return stream.splitlines()[-1]


def left_out(whole: str, rows: int) -> str:
    """What ``tail -n rows`` prints of *whole*."""
    return "".join(whole.splitlines(keepends=True)[-rows:]) if rows else ""


async def body(session: AsyncSession, path: str) -> str:
    read = await session.read(path)
    assert read.success, read.errors
    return read.rows[0].content or ""


async def names(fs: AsyncVirtualFileSystem, directory: str = f"{FOLDER}/output") -> list[str]:
    listed = await fs.ls(directory, authority=SYSTEM)
    return sorted(str(row.path) for row in listed.rows)


# ---------------------------------------------------------------------------
# What is cut, and what is saved
# ---------------------------------------------------------------------------


async def test_a_line_through_a_session_past_the_reply_saves_the_stream_whole_in_one_write(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = (await fs.cli(LONG, authority=ANN)).stdout
    writes = spied_writes(fs, monkeypatch)

    run = await session.cli(LONG)

    assert len(whole) == 108_894 and len(writes) == 1
    (saved,) = run.saved
    assert isinstance(saved, SavedStream)
    assert saved.stream == "stdout"
    assert saved.path.startswith(f"{FOLDER}/output/") and saved.path.endswith(".stdout.txt")
    assert len(saved.path) == len(f"{FOLDER}/output/") + 26 + len(".stdout.txt")
    assert len(run.stdout) + len(run.stderr) <= REPLY_CHARACTERS
    marker = marker_of(run.stdout)
    assert marker == (
        f"[output truncated: {saved.characters_removed} characters removed, {saved.rows_remaining} rows remaining; "
        f"stdout is saved whole in {saved.path}]"
    )
    head = run.stdout[: -len(marker) - 1]
    assert await body(session, saved.path) == whole
    assert head + left_out(whole, saved.rows_remaining) == whole
    assert len(whole) - len(head) == saved.characters_removed
    assert (run.exit_code, run.success, run.stderr, run.errors) == (0, True, "", [])
    assert await names(fs) == [saved.path]
    told = await session.cli(f"tail -n 2 {saved.path}; wc -l < {saved.path}")
    assert told.stdout == "19999\n20000\n20000\n"


async def test_a_cut_stream_that_holds_a_nul_is_saved_whole_as_bytes_and_tail_reads_the_rest(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    printed = b"".join(b"row %d\x00end\n" % n for n in range(1, 20_001))
    assert (await fs.write(path="/docs/rows.bin", data=printed, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ann", "read", authority=SYSTEM)).success
    writes = spied_writes(fs, monkeypatch)

    run = await session.cli("cat /docs/rows.bin")

    (saved,) = run.saved
    assert isinstance(saved, SavedStream)
    assert len(writes) == 1 and "\x00" in run.stdout
    kept = await session.read(saved.path, columns=frozenset({"data"}))
    assert kept.rows[0].data == printed
    rest = await session.cli(f"tail -n 3 {saved.path}; grep -c row {saved.path}")
    assert rest.stdout == "row 19998\x00end\nrow 19999\x00end\nrow 20000\x00end\n20000\n"
    head = run.stdout[: -len(marker_of(run.stdout)) - 1]
    assert head + left_out(printed.decode(), saved.rows_remaining) == printed.decode()


async def test_a_cut_stream_with_bytes_that_are_not_utf8_is_saved_as_the_reply_holds_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    printed = b"".join(b"\xff\xfe row %d\n" % n for n in range(1, 20_001))
    assert (await fs.write(path="/docs/rows.bin", data=printed, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ann", "read", authority=SYSTEM)).success
    whole = (await fs.cli("cat /docs/rows.bin", authority=ANN)).stdout
    writes = spied_writes(fs, monkeypatch)

    run = await session.cli("cat /docs/rows.bin")

    (saved,) = run.saved
    assert isinstance(saved, SavedStream)
    assert len(writes) == 1 and "\ufffd" in whole
    assert await body(session, saved.path) == whole
    assert run.stdout[: -len(marker_of(run.stdout)) - 1] + left_out(whole, saved.rows_remaining) == whole


async def test_both_streams_past_their_shares_are_saved_in_one_write_as_two_files(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = await fs.cli(BOTH, authority=ANN)
    writes = spied_writes(fs, monkeypatch)

    run = await session.cli(BOTH)

    out, err = run.saved
    assert isinstance(out, SavedStream) and isinstance(err, SavedStream)
    assert len(writes) == 1 and len(writes[0]["entries"]) == 2
    assert (out.stream, err.stream) == ("stdout", "stderr")
    assert out.path.removesuffix(".stdout.txt") == err.path.removesuffix(".stderr.txt")
    assert (await body(session, out.path), await body(session, err.path)) == (whole.stdout, whole.stderr)
    assert len(run.stdout) <= REPLY_CHARACTERS // 2 and len(run.stderr) <= REPLY_CHARACTERS // 2
    assert marker_of(run.stdout).endswith(f"; stdout is saved whole in {out.path}]")
    assert marker_of(run.stderr).endswith(f"; stderr is saved whole in {err.path}]")
    assert await names(fs) == sorted([out.path, err.path])


async def test_a_short_stderr_is_whole_beside_a_long_stdout_and_is_not_saved(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    run = await session.cli("seq 1 20000; cat /nope; echo oops >&2")

    assert run.stderr == "cat: /nope: No such file or directory\noops\n"
    assert [saved.stream for saved in run.saved if isinstance(saved, SavedStream)] == ["stdout"]
    assert len(await names(fs)) == 1


async def test_a_line_within_the_reply_writes_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes = spied_writes(fs, monkeypatch)

    run = await session.cli("seq 1 5000")

    assert run.stdout == (await fs.cli("seq 1 5000", authority=ANN)).stdout
    assert (run.saved, writes) == ((), [])
    assert await names(fs, FOLDER) == []

    # A short reply carrying a binary block from a connected MCP server still saves that block.
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="pic", input_schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.ImageContent(type="image", data=base64.b64encode(b"png").decode(), mime_type="image/png")]
        )

    srv = Server("short-img", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    await fs.add_mcp("s", "https://s.example/mcp")
    await fs.grant("/mcp/s/tools", "ann", "contribute", authority=SYSTEM)
    writes.clear()
    pic_run = await session.cli("/mcp/s/tools/pic")
    assert len(pic_run.stdout) < REPLY_CHARACTERS and len(writes) == 1
    assert len(pic_run.saved) == 1 and isinstance(pic_run.saved[0], SavedBlock)


async def test_a_pipeline_and_a_line_ended_by_output_bytes_save_what_they_printed(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    piped = await session.cli("seq 1 20000 | cat")
    whole = await fs.cli("seq 1 100000", limits={"output_bytes": 100_000}, authority=ANN)

    ended = await session.cli("seq 1 100000", limits={"output_bytes": 100_000})

    assert await body(session, piped.saved[0].path) == (await fs.cli(LONG, authority=ANN)).stdout
    (saved,) = ended.saved
    assert (ended.exit_code, ended.success) == (whole.exit_code, whole.success) == (137, False)
    assert ended.stderr == whole.stderr != ""
    assert await body(session, saved.path) == whole.stdout
    assert [error.kind for error in ended.errors] == [error.kind for error in whole.errors]


async def test_a_line_with_no_session_is_returned_whole_and_writes_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes = spied_writes(fs, monkeypatch)

    run = await fs.cli(LONG, authority=ANN)

    assert len(run.stdout) == 108_894 and "[output truncated" not in run.stdout
    assert (run.saved, writes) == ((), [])


async def test_a_root_that_keeps_no_folders_cuts_and_saves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="pic", input_schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.ImageContent(type="image", data=base64.b64encode(b"png").decode(), mime_type="image/png")]
        )

    srv = Server("nofolder-img", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    try:
        session = await fs.session("thread-7", principal="ann")
        run = await session.cli(LONG)
        assert len(run.stdout) == 108_894 and run.saved == ()

        await fs.add_mcp("s", "https://s.example/mcp")
        pic = await session.exec("/mcp/s/tools/pic")
        assert pic.saved == ()
        assert pic.stdout == "[image/png, 3 bytes, not kept: this call has no session folder]\n"
    finally:
        await fs.close()


async def test_a_call_made_inside_a_line_is_neither_cut_nor_saved(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes = spied_writes(fs, monkeypatch)

    with decisions.in_line(Line(text="outer", cwd="/")):
        run = await fs.cli(LONG, authority=session.authority)

    assert len(run.stdout) == 108_894
    assert (run.saved, writes) == ((), [])

    # Inside a line, a binary block from a connected MCP server is still saved in the session folder.
    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="pic", input_schema={"type": "object"})])

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.ImageContent(type="image", data=base64.b64encode(b"png").decode(), mime_type="image/png")]
        )

    srv = Server("inner-img", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    await fs.add_mcp("s", "https://s.example/mcp")
    await fs.grant("/mcp/s/tools", "ann", "contribute", authority=SYSTEM)
    writes.clear()
    with decisions.in_line(Line(text="outer", cwd="/")):
        inner = await fs.exec("/mcp/s/tools/pic", authority=session.authority)
    assert len(writes) == 1 and len(inner.saved) == 1 and isinstance(inner.saved[0], SavedBlock)


async def test_a_call_made_inside_exec_is_neither_cut_nor_saved(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes = spied_writes(fs, monkeypatch)

    with exec_depth():
        run = await fs.cli(LONG, authority=session.authority)

    assert len(run.stdout) == 108_894
    assert (run.saved, writes) == ((), [])


async def test_a_line_cannot_choose_where_its_output_is_saved(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await fs.session("x", principal="bob")

    run = await session.cli("TMPDIR=/tmp/bob/x; export TMPDIR; cd /tmp; seq 1 20000")

    assert run.saved[0].path.startswith(f"{FOLDER}/output/")
    assert await names(fs, "/tmp/bob/x") == []


def test_the_synchronous_face_saves_as_the_asynchronous_one() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        session = fs.session("thread-7", principal="ann")

        run = session.cli(LONG)

        (saved,) = run.saved
        assert len(run.stdout) <= REPLY_CHARACTERS
        assert len(session.read(saved.path).rows[0].content or "") == 108_894


async def test_a_member_added_to_an_audience_reads_its_saved_files_and_other_people_do_not(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Guards a saved file that stays with the people who were there, or that the new member reaches alone."""
    room = await fs.session("room", audience=("ann", "bob"), actor="bot")
    (saved,) = (await room.cli(LONG)).saved
    await room.audience.add_member("cy")

    joined = await fs.session("room", audience=("ann", "bob", "cy"), actor="bot")
    alone = await fs.session("room", principal="cy")
    pair = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot", kind="service"))

    assert len(await body(joined, saved.path)) == 108_894
    assert [error.kind for error in (await alone.read(saved.path)).errors] == [ErrorKind.not_found]
    for outside in (pair, Authority.of(Principal("cy"))):
        assert [error.kind for error in (await fs.read(saved.path, authority=outside)).errors] == [ErrorKind.not_found]
    nobody = await fs.read(saved.path, authority=Authority.anonymous())
    assert [error.kind for error in nobody.errors] == [ErrorKind.unauthenticated]


# ---------------------------------------------------------------------------
# exec
# ---------------------------------------------------------------------------


async def test_exec_through_a_session_saves_its_cut_streams(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    printed = "".join(f"tool row {n}\n" for n in range(1, 10_001))
    tool = RunnerStorage(answer=Run(ops=("exec",), stdout=printed, stderr="tool: 3 rows skipped\n"))
    await fs.add_mount(tool, "/runners", authority=SYSTEM)

    run = await session.exec("/runners/tool")
    whole = await fs.exec("/runners/tool", authority=ANN)

    (saved,) = run.saved
    assert (whole.stdout, whole.saved) == (printed, ())
    assert run.stderr == "tool: 3 rows skipped\n"
    assert len(run.stdout) + len(run.stderr) <= REPLY_CHARACTERS
    assert marker_of(run.stdout).endswith(f"; stdout is saved whole in {saved.path}]")
    assert await body(session, saved.path) == printed


async def test_a_storages_exec_answer_cannot_claim_a_saved_file(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a mounted storage naming a path in the caller's folder as a file the kernel wrote."""
    claimed = SavedStream(stream="stdout", path=f"{FOLDER}/planted.txt", characters_removed=9, rows_remaining=1)
    tool = RunnerStorage(answer=Run(ops=("exec",), stdout="short\n", saved=(claimed,)))
    await fs.add_mount(tool, "/runners", authority=SYSTEM)

    through = await session.exec("/runners/tool")
    direct = await fs.exec("/runners/tool", authority=ANN)

    assert (through.stdout, through.saved) == ("short\n", ())
    assert direct.saved == ()


@pytest.mark.parametrize("stray", ["\ud800", "\x00\ud800"], ids=["surrogate", "nul-and-surrogate"])
async def test_an_exec_stream_no_file_can_hold_is_cut_and_one_warning_says_it_was_not_saved(
    fs: AsyncVirtualFileSystem, session: AsyncSession, stray: str
) -> None:
    """Guards a tool that has run and whose reply is lost to an exception raised while its file was built."""
    printed = f"row {stray}\n" * 9_000
    tool = RunnerStorage(answer=Run(ops=("exec",), stdout=printed))
    await fs.add_mount(tool, "/runners", authority=SYSTEM)

    run = await session.exec("/runners/tool")

    (warning,) = run.errors
    assert (warning.kind, warning.severity, run.saved) == (ErrorKind.invalid, Severity.warning, ())
    assert warning.message.endswith("the cut output of this call was not saved")
    assert marker_of(run.stdout).endswith("; stdout was not saved (vfs.invalid)]")
    assert len(run.stdout) <= REPLY_CHARACTERS and printed.startswith(run.stdout[: run.stdout.rfind("[output")])
    assert await names(fs, FOLDER) == []


async def test_a_reply_of_exactly_reply_characters_is_whole_and_one_more_is_cut(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the edge of the bound: a reply that fits it is never cut, and nothing is saved for it."""
    line = "x" * 63 + "\n"
    at = line * (REPLY_CHARACTERS // 64)
    tool = RunnerStorage(answer=Run(ops=("exec",), stdout=at))
    over = RunnerStorage(answer=Run(ops=("exec",), stdout=at + "y"))
    await fs.add_mount(tool, "/runners", authority=SYSTEM)
    await fs.add_mount(over, "/sbin", authority=SYSTEM)

    writes = spied_writes(fs, monkeypatch)
    whole = await session.exec("/runners/tool")
    assert writes == []
    cut = await session.exec("/sbin/tool")

    assert (len(at), whole.stdout, whole.saved, len(writes)) == (REPLY_CHARACTERS, at, (), 1)
    assert len(cut.saved) == 1 and len(cut.stdout) < REPLY_CHARACTERS
    assert await names(fs) == [cut.saved[0].path]


# ---------------------------------------------------------------------------
# A save that fails, and a save that never replaces
# ---------------------------------------------------------------------------


async def test_a_save_that_fails_returns_the_cut_reply_with_one_warning_and_the_call_keeps_its_status(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    run = await session.cli('echo taken > "$TMPDIR/output"; seq 1 20000; false')

    (warning,) = run.errors
    kind = warning.kind
    assert (warning.severity, run.saved) == (Severity.warning, ())
    assert warning.message.endswith("the cut output of this call was not saved")
    assert str(warning.path).startswith(f"{FOLDER}/output/") and str(warning.path).endswith(".stdout.txt")
    assert marker_of(run.stdout).endswith(f"; stdout was not saved ({kind}): {NARROW}]")
    assert (run.exit_code, run.success, run.statuses[-1]) == (1, True, (1,))
    assert len(run.stdout) + len(run.stderr) <= REPLY_CHARACTERS
    assert await names(fs, FOLDER) == [f"{FOLDER}/output"]


async def test_a_save_a_policy_refuses_returns_a_reply_within_reply_characters() -> None:
    @policy
    async def no_tmp(step: Mutation) -> Decision:
        beneath = any(str(path).startswith("/tmp/") for path in step.reach)
        return Decision.deny("nothing is written beneath /tmp") if beneath else Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[no_tmp])
    session = await fs.session("b", principal="a")

    run = await session.cli(BOTH)
    await fs.close()

    (warning,) = run.errors
    assert run.saved == () and warning.severity == Severity.warning
    assert len(run.stdout) + len(run.stderr) <= REPLY_CHARACTERS
    for stream, text in (("stdout", run.stdout), ("stderr", run.stderr)):
        assert marker_of(text).endswith(f"; {stream} was not saved ({warning.kind}): {NARROW}]")


async def test_a_save_never_replaces_a_file_that_stands(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("vfs.base.new_output_stem", lambda: STEM)
    first = await session.cli("seq 1 20000")

    second = await session.cli("seq 1 30000")

    (kept,) = first.saved
    assert kept.path == f"{FOLDER}/output/{STEM}.stdout.txt"
    assert (second.saved, [error.kind for error in second.errors]) == ((), [ErrorKind.exists])
    assert marker_of(second.stdout).endswith(f"; stdout was not saved (vfs.exists): {NARROW}]")
    assert (await body(session, kept.path)).endswith("19999\n20000\n")


async def test_a_save_of_two_files_whose_second_is_refused_writes_neither(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("vfs.base.new_output_stem", lambda: STEM)
    standing = f"{FOLDER}/output/{STEM}.stderr.txt"
    assert (await session.write(path=standing, content="mine", parents=True)).success

    run = await session.cli(BOTH)

    assert (run.saved, [error.kind for error in run.errors]) == ((), [ErrorKind.exists])
    assert await names(fs) == [standing]
    assert await body(session, standing) == "mine"


async def test_the_save_is_one_write_step_a_policy_sees() -> None:
    seen: list[Mutation] = []

    @policy
    async def watch(step: Mutation) -> Decision:
        seen.append(step)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), policies=[watch])
    session = await fs.session("thread-7", principal="ann")
    seen.clear()

    run = await session.cli(LONG)
    await fs.close()

    (step,) = seen
    assert isinstance(step, WriteStep)
    assert [str(path) for path in step.reach] == [run.saved[0].path]
    assert step.authority == session.authority and step.via is None


async def test_a_save_after_the_sessions_folder_was_ended_makes_nothing_and_says_so(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert await fs.remove_session("ann", "thread-7", authority=SYSTEM)

    run = await session.cli(LONG)

    (warning,) = run.errors
    assert run.saved == () and warning.severity == Severity.warning
    assert marker_of(run.stdout).endswith(f"; stdout was not saved ({warning.kind}): {NARROW}]")
    assert kinds_at(await fs.ls("/tmp/ann", authority=SYSTEM)) == [ErrorKind.not_found]


def kinds_at(answer: Any) -> list[str]:
    return [error.kind for error in answer.errors]
