"""What a call is told of a retry where it may already have changed something, on the tree and on the prototype.

It prints the kind, the flag and what ``render`` puts at the end of each line, for: a shell line its deadline stops
after it appended to a file, sent twice; the same line with no time to start; a program stopped by its deadline
before and after it started; a storage whose transport fails under ``stat``, ``write`` and ``exec``; an HTTP
refusal of a sent MCP call by status; an MCP tool that ran and whose block could not be saved; and a line that
ends by itself after a verb inside it met a dropped transport.

Run it from a checkout of the tree, or from a copy with ``part_2_prototype.diff`` applied and its ``src`` first on
``PYTHONPATH``. It imports the MCP doubles of ``tests/mcp_servers/test_reply.py``.
"""

from __future__ import annotations

import asyncio
import base64
from typing import Any

import pytest
from mcp import types

from tests.mcp_servers.test_reply import _make_server, _patch_server
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.mcp_servers.transport import HttpObservation, classify_call_error, require_mcp_sdk
from vfs.paths import Path
from vfs.programs.limits import ENDS, End, Ended, RunEnd
from vfs.programs.words import _error_of
from vfs.results import ErrorKind, ResultError, classified, refused
from vfs.storage.dispatch import dispatch_storage
from vfs.storage.protocol import SupportsExec, SupportsMutation, TransportError

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
LINE = "echo landed >> /log; while true; do cat /log >/dev/null; done"


def show(what: str, errors: Any) -> None:
    for error in errors:
        said = f"{error.kind} {error.severity} retryable={error.retryable} class={error.retry_class}"
        print(f"{what:58} {said}  {error.message}")


async def _dropped(*_: Any, **__: Any) -> Any:
    raise TransportError("the peer went away")


def dropped_storage() -> Any:
    """A storage with `stat` and every method of the write and the exec protocols, whose transport fails after each was sent."""
    names = {name for kind in (SupportsMutation, SupportsExec) for name in dir(kind) if not name.startswith("_")}
    return type("Dropped", (), dict.fromkeys({"stat", *names}, staticmethod(_dropped)))()


async def lines() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        await fs.write(path="/log", content="", authority=SYSTEM)
        await fs.grant("/", "ann", "manage", authority=SYSTEM)
        await fs.cli("true", authority=ANN)  # the first line of a process compiles the machine
        for send in (1, 2):
            run = await fs.cli(LINE, limits={"deadline_ms": 15_000}, authority=ANN)
            show(f"a line stopped part way, send {send}", run.errors)
        body = (await fs.read("/log", authority=SYSTEM)).one().content
        print(f"{'  the file holds':58} {body.split()}")
        early = await fs.cli("echo x", limits={"deadline_ms": 1}, authority=ANN)
        show("a line stopped before its machine was made", early.errors)
        real = fs.read

        async def dropped(*args: Any, **kwargs: Any) -> Any:
            if "/gone" in map(str, (*args, *kwargs.values())):
                failed = classified(ErrorKind.backend_unavailable, Path("/gone"), detail="dropped", retryable=True)
                return refused("read", failed)
            return await real(*args, **kwargs)

        await fs.write(path="/gone", content="x", authority=SYSTEM)
        fs.read = dropped  # ty: ignore[invalid-assignment]
        run = await fs.cli("echo landed >> /log; cat /gone; echo after", authority=ANN)
        print(f"{'a line that ended by itself':58} success={run.success} exit={run.exit_code}")
        show("  a verb inside it that met a dropped transport", run.errors)
    finally:
        await fs.close()


def programs() -> None:
    for end in (End.not_started, End.deadline):
        row = ENDS[end]
        answer = Ended(row.kind, row.status or 0, None, None, f"python: {row.words}\n")
        error = _error_of(RunEnd(end, None, None, b"", b""), answer, Path("/bin/python"), "python")
        show(f"a program whose end is {end.name}", [error])


async def storages() -> None:
    for op in ("stat", "write", "exec"):
        answer = await dispatch_storage(dropped_storage(), op, ANN, {})  # ty: ignore[invalid-argument-type]
        assert isinstance(answer, ResultError)
        show(f"a transport that failed under {op}", [answer])


def statuses() -> None:
    for status in (400, 404, 408, 429):
        obs = HttpObservation(is_http=True, status_code=status, had_session_id=True)
        said = classify_call_error(require_mcp_sdk(), RuntimeError("x"), obs)
        flag = getattr(said, "retryable", "no such field")
        print(f"{f'a sent tool call answered {status}':58} {said.error_kind} retryable={flag}")


async def blocks() -> None:
    ran: list[int] = []

    def image(_: dict[str, Any]) -> types.CallToolResult:
        ran.append(1)
        data = base64.b64encode(b"one").decode()
        return types.CallToolResult(content=[types.ImageContent(type="image", data=data, mime_type="image/png")])

    async def failing(*_: Any, **__: Any) -> Any:
        return refused("write", classified(ErrorKind.unavailable, detail="the store failed", retryable=True))

    with pytest.MonkeyPatch.context() as patch:
        _patch_server(patch, lambda _t: _make_server({"image": image}))
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("srv", "https://srv.example/mcp")
            await fs.grant("/mcp/srv/tools", "ann", "contribute", authority=SYSTEM)
            session = await fs.session("s1", principal="ann")
            patch.setattr(fs, "write", failing)
            run = await session.exec("/mcp/srv/tools/image")
            print(f"{'a tool that ran, its block not saved':58} success={run.success} the tool ran {len(ran)} time")
            show("  its warning", run.errors)
        finally:
            await fs.close()


async def main() -> None:
    await lines()
    programs()
    await storages()
    statuses()
    await blocks()


if __name__ == "__main__":
    asyncio.run(main())
