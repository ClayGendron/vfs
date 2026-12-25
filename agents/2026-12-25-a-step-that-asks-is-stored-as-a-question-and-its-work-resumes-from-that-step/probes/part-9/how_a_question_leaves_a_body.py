"""How a question asked inside a tool's body leaves that body, for each shape a body may have, and what the exec then answers.

Run with: uv run --no-sync python <this file>. In-memory SQLite. `interrupt` is put on both contexts by this probe:
it marks the running tool as stopped and raises a private BaseException. Every context verb raises it too once the
tool is marked. "today" is what the exec answers with nothing more; "looked at" is with one look at the mark after
the body has ended. It prints answers and counts, never a time.
"""

import asyncio
import logging
from contextvars import ContextVar

from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Principal, ToolContext, base, tool, tool_context
from vfs.results import ErrorKind, Run, classified, refused
from vfs.results.execution import run_of

ANN = Authority.of(Principal("ann"))
SYS = Authority.system()


class WorkStopped(BaseException):
    """The candidate signal."""


class Thing:
    def __init__(self) -> None:
        self.over = None
        self.asked = 0
        self.verbs = 0


RUNNING: ContextVar[Thing | None] = ContextVar("running", default=None)
things: list[Thing] = []
look = False


def thing_of(state) -> Thing:
    return state._call_context[RUNNING]


async def stop(state) -> Run:
    thing = thing_of(state)
    if thing.over is None:
        thing.asked += 1
        thing.over = refused("exec", classified(ErrorKind.policy_denied, detail="WAITS"))
    return Run(ops=("exec",))


real_async, real_sync = tool_context._run_async, tool_context._run_sync


async def run_async(state, op, answer_type, factory):
    if thing_of(state).over is not None:
        raise WorkStopped
    if op != "interrupt":
        thing_of(state).verbs += 1
    got = await real_async(state, op, answer_type, factory)
    if thing_of(state).over is not None:
        raise WorkStopped
    return got


def run_sync(state, op, answer_type, factory):
    if thing_of(state).over is not None:
        raise WorkStopped
    if op != "interrupt":
        thing_of(state).verbs += 1
    got = real_sync(state, op, answer_type, factory)
    if thing_of(state).over is not None:
        raise WorkStopped
    return got


tool_context._run_async, tool_context._run_sync = run_async, run_sync


async def ask_async(self):
    return await run_async(self._state, "interrupt", Run, lambda: stop(self._state))


def ask_sync(self):
    return run_sync(self._state, "interrupt", Run, lambda: stop(self._state))


AsyncToolContext.interrupt = ask_async
ToolContext.interrupt = ask_sync
real_exec = base.answer_bin_exec


async def answer(found, **kw):
    thing = Thing()
    things.append(thing)
    token = RUNNING.set(thing)
    try:
        got = await real_exec(found, **kw)
    finally:
        RUNNING.reset(token)
    if look and thing.over is not None:
        return base.ExecStreams((), run_of(thing.over))
    return got


base.answer_bin_exec = answer


@tool
def plain(*, ctx: ToolContext) -> str:
    """Ask."""
    ctx.interrupt()
    return "went on"


@tool
def plain_except_exception(*, ctx: ToolContext) -> str:
    """Ask."""
    try:
        ctx.interrupt()
    except Exception:
        pass
    return "went on"


@tool
def plain_bare_except(*, ctx: ToolContext) -> str:
    """Ask."""
    try:
        ctx.interrupt()
    except:  # noqa: E722
        pass
    return "went on"


@tool
def plain_swallows_and_writes(*, ctx: ToolContext) -> str:
    """Ask."""
    try:
        ctx.interrupt()
    except BaseException:
        pass
    ctx.write(path="/w/after.txt", content="x")
    return "went on"


@tool
async def an_async_one(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    await ctx.interrupt()
    return "went on"


@tool
async def async_bare_except(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    try:
        await ctx.interrupt()
    except:  # noqa: E722
        pass
    return "went on"


@tool
async def async_finally_returns(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    try:
        await ctx.interrupt()
    finally:
        return "went on"  # noqa: B012


@tool
async def async_gather(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    await asyncio.gather(ctx.interrupt(), ctx.interrupt(), ctx.stat("/w"))
    return "went on"


@tool
async def async_gather_kept(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    got = await asyncio.gather(ctx.interrupt(), ctx.stat("/w"), return_exceptions=True)
    return str(len(got))


@tool
async def async_task_group(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    async with asyncio.TaskGroup() as group:
        group.create_task(ctx.interrupt())
        group.create_task(ctx.stat("/w"))
    return "went on"


@tool
async def async_wait_for(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    await asyncio.wait_for(ctx.interrupt(), 5)
    return "went on"


@tool(deadline=0.3)
async def async_goes_on_past_its_deadline(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    try:
        await ctx.interrupt()
    except BaseException:
        pass
    await asyncio.Event().wait()
    return "went on"


@tool
async def async_swallows_and_writes(*, ctx: AsyncToolContext) -> str:
    """Ask."""
    try:
        await ctx.interrupt()
    except BaseException:
        pass
    await ctx.write(path="/w/after.txt", content="x")
    return "went on"


TOOLS = [v for v in list(globals().values()) if type(v).__name__ == "Tool"]


def short(run) -> str:
    text = (run.stdout or run.stderr or (run.failures[0].message if run.failures else "")).strip()
    return f"{run.exit_code} {text[:48]!r}"


async def main() -> None:
    global look
    errors: list[str] = []

    class Heard(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            errors.append(record.levelname)

    logging.getLogger("vfs.tools").addHandler(Heard())
    logging.getLogger("vfs.tools").propagate = False
    fs = AsyncVirtualFileSystem(default_authority=SYS)
    for made in TOOLS:
        fs.add_tool(made)
    await fs.mkdir("/w", authority=ANN)
    for made in TOOLS:
        ends = []
        for look in (False, True):
            errors.clear()
            things.clear()
            ends.append(short(await fs.exec(f"/bin/{made.name}", authority=ANN)))
        thing = things[-1]
        print(f"{made.name}: today {ends[0]}; looked at {ends[1]}; asked {thing.asked}, verbs sent {thing.verbs}, logged {errors}")
    print("the file written after the question is there:", (await fs.stat("/w/after.txt", authority=ANN)).success)
    await fs.close()


asyncio.run(main())
