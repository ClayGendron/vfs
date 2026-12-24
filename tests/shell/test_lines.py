"""A router bounds the lines it runs at once, and runs their slices on a pool of their own.

A line past the router's ``lines`` budget waits for its turn under its own deadline, holding no
worker and no machine; the turn is given back on every way a line ends; a verb that offloads never
waits behind a line. Each pin counts machines made, requests sent and hops taken, never seconds.
"""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.base_doubles import NO_TOOLS
from vfs import AsyncVirtualFileSystem, VirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline
from vfs.offload import OFFLOAD_WORKERS, SHELL_WORKERS, offload_pool, shell_pool
from vfs.results import ErrorKind
from vfs.shell import host as host_module
from vfs.shell import run_line
from vfs.shell.line_turns import runs_inside

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from concurrent.futures import ThreadPoolExecutor

    from vfs.results import Run

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


async def _until(predicate: Callable[[], bool]) -> None:
    """Turn the loop until ``predicate`` holds, and fail if it never does."""
    for _ in range(100_000):
        if predicate():
            return
        await asyncio.sleep(0.001)
    assert predicate()


class _Hops:
    """Each executor a line's hops went to: ``made`` for the machine's construction, ``slices`` for each step."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.made: list[Any] = []
        self.slices: list[Any] = []
        real_hop = host_module.call_offloaded

        async def counted(executor: Any, work: Callable[[], Any]) -> Any:
            constructing = getattr(work, "func", None) is host_module._started
            (self.made if constructing else self.slices).append(executor)
            return await real_hop(executor, work)

        monkeypatch.setattr(host_module, "call_offloaded", counted)


class _Asked:
    """Each router a line asked its rights question of: the line's first act once it holds its turn."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.routers: list[Any] = []
        original = AsyncVirtualFileSystem._shell_words_held
        asked = self

        async def counted(self: Any, *, authority: Authority) -> Any:
            asked.routers.append(self)
            return await original(self, authority=authority)

        monkeypatch.setattr(AsyncVirtualFileSystem, "_shell_words_held", counted)


class _Gate:
    """Every request a line's host answers waits here; ``inside`` counts the requests that arrived."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, fail: BaseException | None = None) -> None:
        self.inside = 0
        self.open = asyncio.Event()
        original = host_module._Host.answer
        gate = self

        async def held(self: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
            gate.inside += 1
            await gate.open.wait()
            if fail is not None:
                raise fail
            return await original(self, op, args)

        monkeypatch.setattr(host_module._Host, "answer", held)


def timed_out(result: Run) -> None:
    assert result.success is False
    assert result.exit_code == 124
    assert result.errors[-1].kind == ErrorKind.timeout


# ---------------------------------------------------------------------------
# The bound
# ---------------------------------------------------------------------------


async def test_a_router_runs_at_most_its_lines_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    hops = _Hops(monkeypatch)
    gate = _Gate(monkeypatch)
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 2})
    lines = [asyncio.create_task(fs.cli("cat /x", authority=ADA)) for _ in range(3)]
    await _until(lambda: gate.inside == 2)
    assert len(hops.made) == 2, "the line past the bound made no machine while two lines held their turns"
    gate.open.set()
    results = await asyncio.gather(*lines)
    assert len(hops.made) == 3, "the waiting line ran once a turn came back"
    assert [result.stderr for result in results] == [results[0].stderr] * 3
    assert all(result.exit_code not in {124, 137} for result in results)


async def test_a_line_whose_deadline_passes_while_it_waits_makes_nothing_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hops = _Hops(monkeypatch)
    turns = asyncio.Semaphore(1)
    await turns.acquire()
    fs = AsyncVirtualFileSystem()
    # The turn is never given back while the line waits, so only its deadline can end it.
    result = await run_line(fs, "echo made > /made.txt", ADA, deadline=Deadline.after(0.05), turns=turns)
    timed_out(result)
    assert (hops.made, hops.slices, result.stdout, result.statuses) == ([], [], "", ())
    assert (await fs.stat("/made.txt", authority=SYSTEM)).success is False
    turns.release()
    assert not turns.locked(), "the line that timed out waiting took no turn"
    assert (await run_line(fs, "echo after", ADA, turns=turns)).stdout == "after\n"


async def test_waiting_lines_take_their_turns_in_arrival_order_and_spend_nothing_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs = AsyncVirtualFileSystem()
    # The fewest verb calls a lone ``cat /x`` ends within: a waited line given exactly these must end too.
    calls = 0
    while (await run_line(fs, "cat /x", ADA, limits={"verb_calls": calls})).exit_code == 137:
        calls += 1
    alone = await run_line(fs, "cat /x", ADA, limits={"verb_calls": calls})
    gate = _Gate(monkeypatch)
    turns = asyncio.Semaphore(1)
    order: list[str] = []

    async def line(name: str) -> Run:
        result = await run_line(fs, "cat /x", ADA, turns=turns, limits={"verb_calls": calls})
        order.append(name)
        return result

    first = asyncio.create_task(line("first"))
    await _until(lambda: gate.inside == 1)
    waiting = [asyncio.create_task(line(name)) for name in ("b", "c", "d")]
    await asyncio.sleep(0)
    gate.open.set()
    results = [await first, *await asyncio.gather(*waiting)]
    assert order == ["first", "b", "c", "d"]
    seen = [(result.exit_code, result.stderr, result.fuel_used) for result in results]
    assert seen == [(alone.exit_code, alone.stderr, alone.fuel_used)] * 4, "the wait spends no fuel and no verb call"


# ---------------------------------------------------------------------------
# The turn comes back on every way a line ends
# ---------------------------------------------------------------------------


# Loop turns a woken line needs to reach its machine's hop: no await lies between the two but the wake.
HANDED_ON_TICKS = 100


async def _ticked(predicate: Callable[[], bool]) -> bool:
    """Whether ``predicate`` holds within ``HANDED_ON_TICKS`` turns of the loop, no clock read."""
    for _ in range(HANDED_ON_TICKS):
        if predicate():
            return True
        await asyncio.sleep(0)
    return predicate()


async def _ends_and_hands_on(
    monkeypatch: pytest.MonkeyPatch, first: Callable[[asyncio.Semaphore], Awaitable[Any]]
) -> Run:
    """Start ``first`` on the only turn, queue a line behind it, and return that line's answer.

    The line behind must ask its rights question, its first act on the turn, within a counted number
    of loop turns of ``first`` ending, so a turn never given back fails here and waits out no deadline.
    """
    asked = _Asked(monkeypatch)
    turns = asyncio.Semaphore(1)
    holder = asyncio.ensure_future(first(turns))
    await asyncio.sleep(0)
    fs = AsyncVirtualFileSystem()
    behind = asyncio.create_task(run_line(fs, "echo after", ADA, turns=turns))
    await asyncio.sleep(0)
    assert turns.locked(), "the first line holds the only turn"
    await asyncio.gather(holder, return_exceptions=True)
    if not await _ticked(lambda: fs in asked.routers):
        behind.cancel()
        pytest.fail("the line behind never took the turn the first line ended with")
    return await behind


async def test_the_turn_comes_back_after_a_line_that_ran(monkeypatch: pytest.MonkeyPatch) -> None:
    async def ran(turns: asyncio.Semaphore) -> None:
        assert (await run_line(AsyncVirtualFileSystem(), "echo one", ADA, turns=turns)).stdout == "one\n"

    assert (await _ends_and_hands_on(monkeypatch, ran)).stdout == "after\n"


async def test_the_turn_comes_back_after_a_line_refused_at_its_start(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refused(turns: asyncio.Semaphore) -> None:
        result = await run_line(AsyncVirtualFileSystem(), "echo (", ADA, turns=turns)
        assert result.errors[-1].kind == ErrorKind.syntax

    assert (await _ends_and_hands_on(monkeypatch, refused)).stdout == "after\n"


async def test_the_turn_comes_back_after_a_line_a_budget_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    async def spent(turns: asyncio.Semaphore) -> None:
        result = await run_line(AsyncVirtualFileSystem(), "cat /x", ADA, limits={"verb_calls": 0}, turns=turns)
        assert result.exit_code == 137

    assert (await _ends_and_hands_on(monkeypatch, spent)).stdout == "after\n"


async def test_the_turn_comes_back_after_a_line_its_deadline_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    _Gate(monkeypatch)

    async def stopped(turns: asyncio.Semaphore) -> None:
        # The gate is never opened, so only the deadline ends this line.
        timed_out(await run_line(AsyncVirtualFileSystem(), "cat /x", ADA, deadline=Deadline.after(0.05), turns=turns))

    assert (await _ends_and_hands_on(monkeypatch, stopped)).stdout == "after\n"


async def test_the_turn_comes_back_after_a_line_its_caller_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = _Gate(monkeypatch)

    async def cancelled(turns: asyncio.Semaphore) -> None:
        line = asyncio.create_task(run_line(AsyncVirtualFileSystem(), "cat /x", ADA, turns=turns))
        await _until(lambda: gate.inside == 1)
        line.cancel()
        with pytest.raises(asyncio.CancelledError):
            await line

    assert (await _ends_and_hands_on(monkeypatch, cancelled)).stdout == "after\n"


async def test_the_turn_comes_back_after_a_verb_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = _Gate(monkeypatch, fail=RuntimeError("the storage broke"))
    gate.open.set()

    async def raised(turns: asyncio.Semaphore) -> None:
        with pytest.raises(RuntimeError, match="the storage broke"):
            await run_line(AsyncVirtualFileSystem(), "cat /x", ADA, turns=turns)

    assert (await _ends_and_hands_on(monkeypatch, raised)).stdout == "after\n"


# ---------------------------------------------------------------------------
# The budget is the host's, and each router's own
# ---------------------------------------------------------------------------


def test_lines_defaults_to_four_a_core_and_is_a_host_budget_only() -> None:
    assert host_module.RUNNING_LINES == 4 * SHELL_WORKERS
    assert host_module.host_budgets()["lines"] == host_module.RUNNING_LINES
    assert host_module.host_budgets({"lines": 3})["lines"] == 3
    hosts = {"lines", "deadline_ms", "program_memory_bytes", "program_runs"}
    assert host_module.BUDGETS | hosts == host_module.HOST_BUDGETS
    assert "lines" not in host_module.LOWERABLE


async def test_a_cli_call_that_names_lines_is_invalid() -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 8})
    for asked in (1, 8, 9):
        result = await fs.cli("echo hi", limits={"lines": asked}, authority=ADA)
        assert (result.exit_code, [error.kind for error in result.errors]) == (2, [ErrorKind.invalid])
        assert "lines" in (result.errors[0].message or "")


@pytest.mark.parametrize("lines", [0, -1, True, 1.5])
def test_a_router_that_admits_no_line_is_refused_at_construction(lines: Any) -> None:
    with pytest.raises(ValueError, match="lines"):
        AsyncVirtualFileSystem(shell_budgets={"lines": lines})
    with pytest.raises(ValueError, match="lines"):
        VirtualFileSystem(shell_budgets={"lines": lines})


async def test_two_routers_each_admit_their_own_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = _Gate(monkeypatch)
    held = AsyncVirtualFileSystem(shell_budgets={"lines": 1})
    other = AsyncVirtualFileSystem(shell_budgets={"lines": 1})
    line = asyncio.create_task(held.cli("cat /x", authority=ADA))
    await _until(lambda: gate.inside == 1)
    assert (await other.cli("echo free", authority=ADA)).stdout == "free\n"
    gate.open.set()
    assert (await line).exit_code not in {124, 137}


async def test_a_line_nested_in_a_line_runs_on_its_callers_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1})
    ok = await fs.write(path="/x", content="x", authority=SYSTEM)
    assert ok.success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    asked = _Asked(monkeypatch)
    nested: list[Run] = []
    stat = fs.stat

    async def nesting(*args: Any, **kwargs: Any) -> Any:
        before = len(asked.routers)
        inner = asyncio.ensure_future(fs.cli("echo inner", authority=ADA))
        # A nested line that waited for its caller's turn would never ask its rights question here.
        if not await _ticked(lambda: len(asked.routers) > before):
            inner.cancel()
            pytest.fail("the nested line waited for the turn its own caller holds")
        nested.append(await inner)
        return await stat(*args, **kwargs)

    monkeypatch.setattr(fs, "stat", nesting)
    outer = await fs.cli("test -e /x && echo outer", authority=ADA)
    assert (outer.exit_code, outer.stdout) == (0, "outer\n")
    assert [run.stdout for run in nested] == ["inner\n"]
    assert (await fs.cli("echo after", authority=ADA)).stdout == "after\n", "the outer turn came back once"


async def test_a_line_leaves_no_turn_held_in_its_callers_context(monkeypatch: pytest.MonkeyPatch) -> None:
    hops = _Hops(monkeypatch)
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1})
    turns = fs._lines.turns
    assert (await fs.cli("echo one", authority=ADA)).stdout == "one\n"
    assert not runs_inside(turns), "the line's turn ended with the line"
    await turns.acquire()
    made = len(hops.made)
    # The only turn is held by hand, so a second line of this task must wait, and only its deadline ends it.
    result = await run_line(fs, "echo two", ADA, deadline=Deadline.after(0.05), turns=turns)
    timed_out(result)
    assert (len(hops.made), result.stdout) == (made, ""), "the second line made no machine"
    turns.release()


# ---------------------------------------------------------------------------
# The shell's pool
# ---------------------------------------------------------------------------


async def test_a_line_makes_its_machine_and_runs_each_slice_on_the_shell_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hops = _Hops(monkeypatch)
    line = "i=0; while (( i < 200 )); do i=$((i+1)); done; echo $i"
    result = await run_line(AsyncVirtualFileSystem(), line, ADA, limits={"fuel_slice": 100_000})
    assert result.stdout == "200\n"
    assert len(hops.slices) > 1, "the line ran more than one slice"
    assert {id(executor) for executor in [*hops.made, *hops.slices]} == {id(shell_pool())}
    assert shell_pool() is not offload_pool()


async def test_a_verb_that_offloads_returns_while_every_shell_worker_is_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/a.txt", content="a needle here\n", authority=SYSTEM)).success
    shell, offload = shell_pool(), offload_pool()
    hops: list[str] = []
    release = threading.Event()
    started = threading.Barrier(SHELL_WORKERS + 1)

    def hold() -> None:
        started.wait()
        release.wait()

    held = [shell.submit(hold) for _ in range(SHELL_WORKERS)]
    try:
        started.wait()
        real_submit = offload.submit

        def to_shell(*args: Any, **kwargs: Any) -> Any:
            hops.append("shell")
            raise AssertionError("a verb hopped to the shell pool, whose every worker a line holds")

        def to_offload(*args: Any, **kwargs: Any) -> Any:
            hops.append("offload")
            return real_submit(*args, **kwargs)

        monkeypatch.setattr(shell, "submit", to_shell)
        monkeypatch.setattr(offload, "submit", to_offload)
        result = await fs.grep("needle", allow_scan=True, output_mode="count", globs_not=NO_TOOLS, authority=SYSTEM)
    finally:
        release.set()
    assert result.success is True, result.errors
    assert [str(row.path) for row in result.rows] == ["/a.txt"]
    assert hops.count("offload") >= 1 and "shell" not in hops
    for future in held:
        future.result()


def test_the_shell_pool_is_as_wide_as_the_offload_pool() -> None:
    pool: ThreadPoolExecutor = shell_pool()
    assert SHELL_WORKERS == OFFLOAD_WORKERS
    assert pool._max_workers == SHELL_WORKERS
    assert pool is shell_pool()
