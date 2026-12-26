"""Which call waits on which statement: each call of a file system, each wait on ``BEGIN IMMEDIATE`` and the wait on the
tools' start, with its begin and length in seconds. ``START_WAIT_MS`` sets the bound the suite otherwise removes.
Loaded with ``-p held_writer``; prints at the end of the run."""
from __future__ import annotations
import asyncio, os, time, traceback
import greenlet, pytest
from aiosqlite import core
from vfs import base

T0, OUT = [time.perf_counter()], []


def spans(kind, name, real):
    async def timed(self, *a, **k):
        began = time.perf_counter()
        try:
            return await real(self, *a, **k)
        finally:
            OUT.append((began - T0[0], time.perf_counter() - began, kind, name))
    return timed


for verb in ("read", "grep", "glob", "search", "ls", "edit", "write", "close"):
    setattr(base.AsyncVirtualFileSystem, verb, spans("call", verb, getattr(base.AsyncVirtualFileSystem, verb)))
base.AsyncVirtualFileSystem._tools_ready = spans("wait", "_tools_ready", base.AsyncVirtualFileSystem._tools_ready)
_execute = core.Connection._execute


async def execute(self, fn, *a, **k):
    began = time.perf_counter()
    task = asyncio.current_task()
    failed = ""
    try:
        return await _execute(self, fn, *a, **k)
    except Exception as exc:
        failed = f" -> {exc}"
        raise
    finally:
        if "BEGIN IMMEDIATE" in str(a):
            g = greenlet.getcurrent()
            while g.parent is not None:
                g = g.parent
            coro, frames = task.get_coro(), []
            while coro is not None and len(frames) < 30:
                frame = getattr(coro, "cr_frame", None) or getattr(coro, "gi_frame", None)
                if frame and "src/vfs" in frame.f_code.co_filename:
                    frames.append(f"{frame.f_code.co_name}:{frame.f_lineno}")
                coro = getattr(coro, "cr_await", None) or getattr(coro, "gi_yieldfrom", None)
            OUT.append((began - T0[0], time.perf_counter() - began, "sql", "BEGIN IMMEDIATE" + failed + " task of " + " > ".join(frames[:6])))


core.Connection._execute = execute


@pytest.fixture(autouse=True)
def _start_wait(monkeypatch, request):
    if "START_WAIT_MS" in os.environ:
        monkeypatch.setattr(base, "TOOLS_START_WAIT_MS", float(os.environ["START_WAIT_MS"]))
    T0[0] = time.perf_counter()
    OUT.append((0, 0, "test", request.node.nodeid))


def pytest_terminal_summary(terminalreporter):
    group = []
    for row in [*OUT, (0, 0, "test", "")]:
        if row[2] == "test":
            for at, took, kind, name in sorted(group):
                if took >= 0.05 or kind == "call":
                    terminalreporter.write_line(f"  at {at:6.2f} s  took {took:6.2f} s  {kind:5} {name}")
            group = []
            terminalreporter.write_line(row[3])
        else:
            group.append(row)
