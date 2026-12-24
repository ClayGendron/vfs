"""Which turn a line runs on when a tool started it, and how many lines that lets run at once.

A router runs ``lines`` lines at once, each on a turn the router shares out.
A line holds its turn while it waits for a tool, and a plain tool holds its
place while it waits for a line. So a plain tool has one turn of its own for
its lines, and a line has one for the lines of the ``async`` tools it starts.

The tests count lines, and never read a clock. A line counts as begun when it
asks which words its caller holds, the first thing it does on its turn.
"""

from __future__ import annotations

import asyncio
import threading
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.cancelled_callers import turns_of_the_loop
from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Run, ToolContext, tool
from vfs.authority import Principal
from vfs.shell import host
from vfs.shell.line_turns import take_turn, tool_call

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

ANN = Authority.of(Principal("ann"))
SYSTEM = Authority.system()


class _Lines:
    """The lines asked for, those that began, and those that began and have not ended."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[str] = []
        self.began: list[str] = []
        self.running = 0
        this: ContextVar[str] = ContextVar("this_line")
        line_run, words_held = host._line_run, AsyncVirtualFileSystem._shell_words_held

        async def counted(fs: Any, line: str, *args: Any, **kwargs: Any) -> Any:
            self.asked.append(line)
            before = len(self.began)
            token = this.set(line)
            try:
                return await line_run(fs, line, *args, **kwargs)
            finally:
                this.reset(token)
                self.running -= line in self.began[before:]

        async def begun(fs: Any, **kwargs: Any) -> Any:
            self.began.append(this.get())
            self.running += 1
            return await words_held(fs, **kwargs)

        monkeypatch.setattr(host, "_line_run", counted)
        monkeypatch.setattr(AsyncVirtualFileSystem, "_shell_words_held", begun)

    async def until(self, holds: Callable[[], bool]) -> None:
        """Wait until *holds*, then as long again as a line that was handed a turn needs to begin."""
        while not holds():
            await asyncio.sleep(0.001)
        await turns_of_the_loop()


class _Holds:
    """An ``async`` tool, which holds no place, whose line ends once its name is let go."""

    def __init__(self) -> None:
        self._let_go: dict[str, asyncio.Event] = {}

        @tool
        async def hold(name: str) -> str:
            await self._event(name).wait()
            return f"{name}\n"

        self.tool = hold

    def _event(self, name: str) -> asyncio.Event:
        return self._let_go.setdefault(name, asyncio.Event())

    def let_go(self, *names: str) -> None:
        for name in names:
            self._event(name).set()


def _at_once(call: Callable[[int], Run], count: int) -> str:
    """What *count* calls printed, each made on a thread of its own."""
    printed: list[str] = []
    threads = [threading.Thread(target=lambda n=n: printed.append(call(n).stdout)) for n in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return "".join(printed)


async def _free(turns: asyncio.Semaphore) -> int:
    """How many turns can be taken with no wait; each is given back."""
    taken = 0
    while not turns.locked():
        await turns.acquire()
        taken += 1
    for _ in range(taken):
        turns.release()
    return taken


# ---------------------------------------------------------------------------
# A tool's line never waits for a line that waits for the tool
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("through", ["its context", "the file system it closes over"])
async def test_a_tool_that_holds_a_place_runs_its_line_beside_a_line_that_waits_for_the_place(through: str) -> None:
    """Mutant: a tool keeps its place while its line waits for a turn whose line waits for the tool's place."""
    entered, go = threading.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1}, tool_places=1)

    @tool
    def runs_a_line(ctx: ToolContext) -> str:
        entered.set()
        go.wait(timeout=60.0)
        if through == "its context":
            return ctx.cli("echo hi").stdout
        return asyncio.run_coroutine_threadsafe(fs.cli("echo hi", authority=ANN), loop).result().stdout

    @tool
    def quick() -> str:
        return "quick\n"

    fs.add_tool(runs_a_line)
    fs.add_tool(quick)
    tooled = asyncio.create_task(fs.exec("/bin/runs_a_line", authority=ANN))
    assert await asyncio.to_thread(entered.wait, 30.0)
    lined = asyncio.create_task(fs.cli("quick", authority=ANN))
    while not fs._tool_places.waiting_count:
        assert not lined.done()
        await asyncio.sleep(0.001)
    go.set()
    answers = await asyncio.gather(tooled, lined)
    assert [(ran.exit_code, ran.stdout) for ran in answers] == [(0, "hi\n"), (0, "quick\n")]
    assert (await _free(fs._lines.turns), fs._tool_places.held_count) == (1, 0)
    await fs.close()


@pytest.mark.parametrize("name", ["plain_down", "async_down"])
@pytest.mark.parametrize("start", ["line", "exec"])
async def test_tools_and_lines_that_start_one_another_end_on_one_turn_and_one_place(name: str, start: str) -> None:
    """Mutant: a line beneath the one turn waits for it, or for the turn of a tool higher up its own chain."""

    @tool
    def plain_down(depth: int, ctx: ToolContext) -> str:
        return ctx.cli(f"plain_down {depth - 1}").stdout if depth else "bottom\n"

    @tool
    async def async_down(depth: int, ctx: AsyncToolContext) -> str:
        return (await ctx.cli(f"async_down {depth - 1}")).stdout if depth else "bottom\n"

    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1}, tool_places=1)
    fs.add_tool(plain_down)
    fs.add_tool(async_down)
    asked = fs.cli(f"{name} 5", authority=ANN) if start == "line" else fs.exec(f"/bin/{name}", ["5"], authority=ANN)
    ran = await asked
    assert (ran.exit_code, ran.stdout) == (0, "bottom\n")
    assert (await _free(fs._lines.turns), fs._tool_places.held_count) == (1, 0)
    await fs.close()


# ---------------------------------------------------------------------------
# How many lines run at once
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("started", "running"),
    [
        ("exec many", 3),
        ("exec many_scripts", 3),
        ("exec many_through_async_tools", 3),
        ("exec many_async", 2),
        ("line many", 3),
        ("line many_scripts", 3),
        ("line many_through_async_tools", 3),
        ("line many_async", 3),
    ],
)
async def test_the_lines_a_tool_starts_run_on_the_shared_turns_and_one_more(
    monkeypatch: pytest.MonkeyPatch, started: str, running: int
) -> None:
    """Mutant: a tool runs as many machines as it starts lines, because a line above it holds a turn.

    ``running`` counts the line that ran the tool, where there is one. An ``async`` tool holds no
    place, so one that no line and no plain tool called has no turn beyond the shared two.
    """
    lines, holds, count = _Lines(monkeypatch), _Holds(), 12

    @tool
    async def one_line(ctx: AsyncToolContext) -> str:
        return (await ctx.cli("hold x")).stdout

    @tool
    def many(ctx: ToolContext) -> str:
        return _at_once(lambda _n: ctx.cli("hold x"), count)

    @tool
    def many_scripts(ctx: ToolContext) -> str:
        return _at_once(lambda _n: ctx.exec("/holds.sh"), count)

    @tool
    def many_through_async_tools(ctx: ToolContext) -> str:
        return _at_once(lambda _n: ctx.exec("/bin/one_line"), count)

    @tool
    async def many_async(ctx: AsyncToolContext) -> str:
        return "".join(ran.stdout for ran in await asyncio.gather(*(ctx.cli("hold x") for _ in range(count))))

    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 2})
    for each in (holds.tool, one_line, many, many_scripts, many_through_async_tools, many_async):
        fs.add_tool(each)
    script = "#!/bin/bash\nhold x\n"
    assert (await fs.write(path="/holds.sh", content=script, executable=True, authority=SYSTEM)).success
    how, name = started.split()
    ran = asyncio.create_task(fs.cli(name, authority=ANN) if how == "line" else fs.exec(f"/bin/{name}", authority=ANN))
    above = 1 if how == "line" else 0
    await lines.until(lambda: len(lines.asked) == count + above or ran.done())
    assert (lines.running, len(lines.asked)) == (running, count + above)
    holds.let_go("x")
    assert (await ran).stdout == "x\n" * count
    assert (await _free(fs._lines.turns), lines.running) == (2, 0)
    await fs.close()


async def test_what_a_plain_tool_returns_to_be_awaited_has_no_turn_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: a call keeps its own turn once its thread has given its place back, and nothing bounds such calls."""
    lines, holds = _Lines(monkeypatch), _Holds()
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1})

    @tool
    def later() -> Any:
        async def body() -> str:
            return (await fs.cli("hold x", authority=ANN)).stdout

        return body()

    fs.add_tool(holds.tool)
    fs.add_tool(later)
    calls = [asyncio.create_task(fs.exec("/bin/later", authority=ANN)) for _ in range(4)]
    await lines.until(lambda: len(lines.asked) == 4)
    assert lines.running == 1
    holds.let_go("x")
    assert [ran.stdout for ran in await asyncio.gather(*calls)] == ["x\n"] * 4
    await fs.close()


async def test_a_task_left_by_a_tool_of_a_line_that_ended_waits_for_a_shared_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: a line that ended still lends the turn it held, or its own, to what its tool left running."""
    lines, holds, left = _Lines(monkeypatch), _Holds(), []
    go = asyncio.Event()
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1})

    @tool
    async def leaves() -> str:
        async def after() -> Run:
            await go.wait()
            return await fs.cli("hold late", authority=ANN)

        left.append(asyncio.create_task(after()))
        return "left\n"

    fs.add_tool(holds.tool)
    fs.add_tool(leaves)
    assert (await fs.cli("leaves", authority=ANN)).stdout == "left\n"
    other = asyncio.create_task(fs.cli("hold other", authority=ANN))
    await lines.until(lambda: "hold other" in lines.began)
    go.set()
    await lines.until(lambda: "hold late" in lines.asked)
    assert "hold late" not in lines.began
    holds.let_go("other", "late")
    assert [(await each).stdout for each in (other, *left)] == ["other\n", "late\n"]
    await fs.close()


async def test_a_tool_has_no_turn_of_its_own_in_another_file_system(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: a tool of one file system runs a line in another beyond the lines that one's host allows."""
    lines, holds = _Lines(monkeypatch), _Holds()
    loop = asyncio.get_running_loop()
    fs, bounded = AsyncVirtualFileSystem(), AsyncVirtualFileSystem(shell_budgets={"lines": 1})

    @tool
    def reaches_over() -> str:
        return asyncio.run_coroutine_threadsafe(bounded.cli("hold late", authority=ANN), loop).result().stdout

    fs.add_tool(reaches_over)
    bounded.add_tool(holds.tool)
    other = asyncio.create_task(bounded.cli("hold other", authority=ANN))
    await lines.until(lambda: "hold other" in lines.began)
    reaching = asyncio.create_task(fs.exec("/bin/reaches_over", authority=ANN))
    await lines.until(lambda: "hold late" in lines.asked)
    assert "hold late" not in lines.began
    holds.let_go("other", "late")
    assert [(await each).stdout for each in (other, reaching)] == ["other\n", "late\n"]
    await fs.close()
    await bounded.close()


# ---------------------------------------------------------------------------
# Which turn comes first
# ---------------------------------------------------------------------------


class _ToolOfLines:
    """A file system with one shared turn, and a plain tool in it whose thread starts a line when it is told to."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.lines, self.holds = _Lines(monkeypatch), _Holds()
        self.fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1})
        self._context: asyncio.Future[ToolContext] = asyncio.get_running_loop().create_future()
        self._finish = threading.Event()
        loop = asyncio.get_running_loop()

        @tool
        def starter(ctx: ToolContext) -> None:
            loop.call_soon_threadsafe(self._context.set_result, ctx)
            self._finish.wait(timeout=60.0)

        self.fs.add_tool(self.holds.tool)
        self.fs.add_tool(starter)
        self._running = asyncio.create_task(self.fs.exec("/bin/starter", authority=ANN))

    async def tools_line(self, name: str, **limits: Any) -> asyncio.Task[Run]:
        """Start ``hold <name>`` as the tool, on a thread of its own, and wait until it has asked for its turn."""
        ctx = await self._context
        started = asyncio.create_task(asyncio.to_thread(ctx.cli, f"hold {name}", **limits))
        await self.lines.until(lambda: f"hold {name}" in self.lines.asked)
        return started

    async def callers_line(self, name: str) -> asyncio.Task[Run]:
        """Start ``hold <name>`` as a caller beside the tool, and wait until it has asked for its turn."""
        started = asyncio.create_task(self.fs.cli(f"hold {name}", authority=ANN))
        await self.lines.until(lambda: f"hold {name}" in self.lines.asked)
        return started

    def began(self) -> list[str]:
        return [line.removeprefix("hold ") for line in self.lines.began]

    async def ends(self) -> None:
        """Let the tool return, and hold every turn to be back."""
        self._finish.set()
        assert (await self._running).success
        assert (await _free(self.fs._lines.turns), self.lines.running) == (1, 0)
        await self.fs.close()


@pytest.mark.parametrize("ends", ["on_the_shared_turn", "on_its_own_turn"])
async def test_a_tools_line_takes_whichever_turn_comes_first(monkeypatch: pytest.MonkeyPatch, ends: str) -> None:
    """Mutant: a tool's line that finds no turn waits for one of the two, and the other comes and goes unused."""
    world = _ToolOfLines(monkeypatch)
    started = [await world.tools_line(name) for name in ("on_the_shared_turn", "on_its_own_turn", "third")]
    assert world.began() == ["on_the_shared_turn", "on_its_own_turn"]
    world.holds.let_go(ends)
    await world.lines.until(lambda: "third" in world.began() or all(line.done() for line in started[:2]))
    assert world.began()[2:] == ["third"]
    fourth = await world.tools_line("fourth")
    assert world.began()[3:] == [], "the third line took one turn and not both"
    world.holds.let_go("on_the_shared_turn", "on_its_own_turn", "third", "fourth")
    assert [ran.exit_code for ran in await asyncio.gather(*started, fourth)] == [0] * 4
    await world.ends()


async def test_a_tools_line_waits_behind_the_lines_that_came_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: a tool's line overtakes a caller's in the queue for the shared turn, or is overtaken there."""
    world = _ToolOfLines(monkeypatch)
    started = [await world.tools_line("shared"), await world.tools_line("own")]
    started += [await world.callers_line("before"), await world.tools_line("tools"), await world.callers_line("after")]
    assert world.began() == ["shared", "own"]
    for ending, begins in (("shared", "before"), ("before", "tools"), ("tools", "after")):
        world.holds.let_go(ending)
        await world.lines.until(lambda begins=begins: begins in world.began())
        assert world.began()[-1] == begins
    assert world.began() == ["shared", "own", "before", "tools", "after"]
    world.holds.let_go("own", "after")
    assert [ran.exit_code for ran in await asyncio.gather(*started)] == [0] * 5
    await world.ends()


async def test_a_tools_line_whose_deadline_passes_as_it_waits_keeps_no_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutant: a line that waits for both turns and gives up leaves a claim on one behind."""
    world = _ToolOfLines(monkeypatch)
    started = [await world.tools_line("shared"), await world.tools_line("own")]
    late = await world.tools_line("late", limits={"deadline_ms": 20})
    assert ((await late).exit_code, world.began()) == (124, ["shared", "own"])
    world.holds.let_go("shared", "own")
    assert [ran.exit_code for ran in await asyncio.gather(*started)] == [0, 0]
    again = [await world.tools_line("again"), await world.tools_line("and_again")]
    assert world.began()[2:] == ["again", "and_again"], "both turns were given back"
    world.holds.let_go("again", "and_again")
    assert [ran.exit_code for ran in await asyncio.gather(*again)] == [0, 0]
    await world.ends()


@pytest.mark.parametrize("by", ["cancel", "deadline"])
@pytest.mark.parametrize("ticks", range(5))
@pytest.mark.parametrize("comes", [("shared",), ("own",), ("shared", "own")])
async def test_a_turn_that_comes_as_a_line_leaves_goes_to_the_next_one_once(
    comes: Sequence[str], ticks: int, by: str
) -> None:
    """Mutant: a turn that was on its way to a line as it left is kept by nobody, or is given back twice.

    ``ticks`` is how many turns the loop makes between the turn's release and the line's leaving, so the
    line leaves before the turn is seen, as it is seen, and after it was taken.
    """
    shared = asyncio.Semaphore(1)
    taken: list[asyncio.Semaphore] = []
    scopes: list[asyncio.Timeout] = []

    async def leaves() -> None:
        async with asyncio.timeout(None) as scope:
            scopes.append(scope)
            taken.append(await take_turn(shared))

    with tool_call(shared, holds_place=True) as mine:
        turns = {"shared": shared, "own": mine.turn}
        assert [await take_turn(shared), await take_turn(shared)] == list(turns.values())
        waiting = asyncio.create_task(leaves())
        await turns_of_the_loop()
        behind = {name: asyncio.create_task(turn.acquire()) for name, turn in turns.items()}
        await turns_of_the_loop()
        for name in comes:
            turns[name].release()
        for _ in range(ticks):
            await asyncio.sleep(0)
        if by == "cancel":
            waiting.cancel()
        elif not waiting.done():
            scopes[0].reschedule(asyncio.get_running_loop().time())
        await asyncio.wait([waiting])
        await turns_of_the_loop()
        kept = {name for name, turn in turns.items() if turn in taken}
        passed_on = {name for name, next_one in behind.items() if next_one.done()}
        assert (kept | passed_on, kept & passed_on) == (set(comes), set())
        for turn in turns.values():
            turn.release()
        await turns_of_the_loop()
        for name, next_one in behind.items():
            assert next_one.done()
            if name not in passed_on:
                turns[name].release()
        assert {name: await _free(turn) for name, turn in turns.items()} == {"shared": 1, "own": 1}


def test_a_tools_line_that_would_wait_on_a_second_loop_raises_and_keeps_no_turn() -> None:
    """Mutant: the refusal of a shared turn that belongs to another loop is lost while the line waits for its own."""
    shared = asyncio.Semaphore(1)

    async def first_loop() -> None:
        await shared.acquire()
        waiter = asyncio.create_task(shared.acquire())
        await turns_of_the_loop()
        waiter.cancel()
        await asyncio.wait([waiter])

    async def second_loop() -> None:
        with tool_call(shared, holds_place=True) as mine:
            assert await take_turn(shared) is mine.turn
            with pytest.raises(RuntimeError, match="different event loop"):
                await take_turn(shared)
            mine.turn.release()
            await turns_of_the_loop()
            assert await _free(mine.turn) == 1

    asyncio.run(first_loop())
    asyncio.run(second_loop())
