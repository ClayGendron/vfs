"""What bounds one run of a program: the figures it is handed, its live counts, its place, and how each end is answered.

Every run here is a double of the one call of wasiverse. A run that must be stopped ends only when it is
cancelled, and a deadline that is to pass is :data:`SOON`, so no pin rests on how fast the machine is.
"""

from __future__ import annotations

import asyncio
import logging
import weakref
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Final, get_args

import pytest
from wasiverse import Completed, Errno, NotDownloaded, OutputChunk, StopReason

from tests.support.cancelled_callers import collect_what_a_closed_loop_left
from vfs.catalogue import LeftToolTasks
from vfs.deadline import Deadline
from vfs.offload import ToolPlaces
from vfs.paths import Path
from vfs.programs import limits as limits_module
from vfs.programs.limits import (
    ENDS,
    FILE_CALLS_PER_VERB_CALL,
    OPEN_FILES,
    End,
    RunBudget,
    RunEnd,
    RunMeter,
    RunRefused,
    answer_of,
    budget_for,
    stdin_refusal,
    within,
)
from vfs.result_errors import ErrorKind, classified
from vfs.shell import host as host_module
from vfs.shell.budgets import PROGRAM_MEMORY_BYTES, router_lines
from vfs.shell.host_components import DEFAULT_STDIN_BYTES

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterator, Mapping

    from vfs.shell.host import ActiveLineBudget

AWK: Final = Path("/bin/awk")
HOST_PATH: Final = "/srv/host/store/awk.wasm"
LONG: Final = 600.0
"""Seconds no test reaches: the deadline of a run that something else ends."""


@dataclass(frozen=True, slots=True)
class _Soon(Deadline):
    """A deadline that always has a moment left, so a run under it is started however slow the machine is."""

    def remaining(self) -> float:
        return 0.01


SOON: Final = _Soon(at=0.0)
"""The deadline that passes while its run waits to be cancelled."""


def done(exit_code: int | None = 0, stopped: str | None = None, stdout: bytes = b"", stderr: bytes = b"") -> Completed:
    return Completed(exit_code=exit_code, stdout=stdout, stderr=stderr, stopped=stopped, fuel_used=1)


def budget(deadline: Deadline | None = None, **changes: Any) -> RunBudget:
    return replace(budget_for(router_lines()), deadline=deadline or Deadline.after(LONG), **changes)


class Bounded:
    """One file system's places and left tasks, and the runs a test makes through ``within`` under them."""

    def __init__(self, places: int = 4) -> None:
        self.places = ToolPlaces(places)
        self.left = LeftToolTasks()

    def run(self, start: Callable[[dict[str, Any]], Any], given: RunBudget, meter: RunMeter) -> asyncio.Task[RunEnd]:
        bounded = within(start, given, meter, places=self.places, left=self.left, word="awk")
        return asyncio.create_task(bounded)


class Held:
    """A run that ends only when it is cancelled, and then only once ``settle`` is set.

    It makes *charges* verb calls, then says it is ``inside``. ``landed`` says that it settled.
    """

    def __init__(self, meter: RunMeter, *, charges: int = 0) -> None:
        self.meter = meter
        self.charges = charges
        self.inside, self.cancelled, self.settle = asyncio.Event(), asyncio.Event(), asyncio.Event()
        self.landed = False
        self.task: asyncio.Task[Any] | None = None

    async def __call__(self, keywords: Mapping[str, Any]) -> Completed:
        self.task = asyncio.current_task()
        assert [self.meter.charge() for _ in range(self.charges)] == [None] * self.charges
        self.inside.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            await self.settle.wait()
            self.landed = True
            raise
        raise AssertionError("the run was not cancelled")

    async def ended(self) -> None:
        """Let the run settle, and wait until it has."""
        self.settle.set()
        assert self.task is not None
        await asyncio.wait({self.task})
        await asyncio.sleep(0)


async def at_once(keywords: Mapping[str, Any]) -> Completed:
    return done(3, stdout=b"out", stderr=b"err")


async def turns(count: int = 5) -> None:
    """Let every task that can go on do so."""
    for _ in range(count):
        await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# The figures
# ---------------------------------------------------------------------------


@pytest.fixture
def in_a_line() -> Iterator[Callable[..., ActiveLineBudget]]:
    """What a running line publishes, set for the rest of the test."""
    tokens = []

    def running(
        limits: Mapping[str, int], fuel: int | None = None, deadline: Deadline | None = None
    ) -> ActiveLineBudget:
        active = host_module.ActiveLineBudget(limits, fuel, deadline or Deadline.never())
        tokens.append(host_module._LINE_CEILINGS.set(active))
        return active

    yield running
    for token in reversed(tokens):
        host_module._LINE_CEILINGS.reset(token)


def test_a_runs_budget_is_the_file_systems_line_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Deadline, "after", classmethod(lambda cls, seconds: cls(at=1000.0 + seconds)))
    given = {
        "fuel": 7_000,
        "deadline_ms": 2_500,
        "program_memory_bytes": 64 << 20,
        "output_bytes": 900,
        "verb_calls": 11,
        "memory_bytes": 5_000,
    }
    assert budget_for(router_lines(given)) == RunBudget(
        fuel=7_000,
        deadline=Deadline(at=1002.5),
        program_memory_bytes=64 << 20,
        output_bytes=900,
        verb_calls=11,
        file_calls=11 * FILE_CALLS_PER_VERB_CALL,
        open_files=OPEN_FILES,
        hold_bytes=5_000,
    )
    shipped = budget_for(router_lines())
    assert (shipped.fuel, shipped.verb_calls, shipped.file_calls) == (20_000_000_000, 10_000, 20_480_000)
    assert (shipped.output_bytes, shipped.hold_bytes, shipped.open_files) == (16 << 20, 64 << 20, 1_024)
    assert (shipped.program_memory_bytes, shipped.deadline) == (512 << 20, Deadline(at=1030.0))


def test_inside_a_line_a_run_takes_the_lower_of_each_and_the_sooner_deadline(
    in_a_line: Callable[..., ActiveLineBudget],
) -> None:
    lines = router_lines({"fuel": 1_000, "verb_calls": 100, "output_bytes": 500, "memory_bytes": 5_000})
    line = in_a_line({"verb_calls": 10, "output_bytes": 900, "memory_bytes": 40}, 700, Deadline(at=5.0))
    lowered = budget_for(lines)
    assert (lowered.fuel, lowered.verb_calls, lowered.output_bytes, lowered.hold_bytes) == (700, 10, 500, 40)
    assert (lowered.file_calls, lowered.deadline) == (10 * FILE_CALLS_PER_VERB_CALL, line.deadline)

    in_a_line({"output_bytes": 400})
    assert budget_for(lines).output_bytes == 400

    in_a_line({}, 5_000, Deadline(at=1e30))
    whole = budget_for(lines)
    assert (whole.fuel, whole.verb_calls, whole.output_bytes, whole.hold_bytes) == (1_000, 100, 500, 5_000)
    assert whole.deadline.at is not None and whole.deadline.at < 1e30

    in_a_line({})
    unbounded = budget_for(lines)
    assert (unbounded.fuel, unbounded.deadline.at is None) == (1_000, False)


def test_a_programs_memory_is_never_the_shells_module_memory(in_a_line: Callable[..., ActiveLineBudget]) -> None:
    in_a_line({"module_memory_bytes": 1, "program_memory_bytes": 1})
    assert budget_for(router_lines({"module_memory_bytes": 2})).program_memory_bytes == PROGRAM_MEMORY_BYTES


def test_file_calls_never_pass_the_largest_count() -> None:
    assert budget_for(router_lines({"verb_calls": (1 << 64) - 1})).file_calls == (1 << 64) - 1


def test_a_run_of_no_verb_calls_may_still_ask_for_a_file() -> None:
    """Guards a run ended at ``file_calls``, which no host sets, where the host set ``verb_calls`` to 0."""
    none = budget_for(router_lines({"verb_calls": 0}))
    assert (none.verb_calls, none.file_calls) == (0, FILE_CALLS_PER_VERB_CALL)


async def test_the_keywords_name_every_limit_and_the_meters_on_output() -> None:
    given = budget(fuel=1, program_memory_bytes=2, output_bytes=3, verb_calls=4, file_calls=5, open_files=6)
    meter = RunMeter(given)
    assert given.keywords(meter, 1.5) == {
        "max_fuel": 1,
        "timeout_s": 1.5,
        "max_memory_bytes": 2,
        "max_output_bytes": 3,
        "max_file_calls": 5,
        "max_open_files": 6,
        "on_output": meter.on_output,
    }


def test_input_past_the_bound_is_refused_and_exactly_the_bound_is_not() -> None:
    assert stdin_refusal(AWK, None) is None
    assert stdin_refusal(AWK, bytes(DEFAULT_STDIN_BYTES)) is None
    fact = stdin_refusal(AWK, bytes(DEFAULT_STDIN_BYTES + 1))
    assert fact is not None
    assert (fact.kind, fact.path) == (ErrorKind.budget_exhausted, AWK)
    assert fact.message.endswith("standard input exceeded 16777216 bytes")


# ---------------------------------------------------------------------------
# The meter
# ---------------------------------------------------------------------------


async def test_the_charge_past_the_budget_answers_edquot_and_settles_the_stop() -> None:
    meter = RunMeter(budget(verb_calls=2))
    assert [meter.charge(), meter.charge(), meter.stopped.done()] == [None, None, False]
    assert (meter.charge(), meter.stopped.result(), meter.verb_calls) == (Errno.EDQUOT, End.verb_calls, 2)


async def test_no_verb_is_charged_after_any_stop() -> None:
    """Guards a verb made by a run that its output, or its deadline, had already ended."""
    meter = RunMeter(budget(verb_calls=2, output_bytes=1))
    meter.on_output(OutputChunk("stdout", b"ab"))
    assert (meter.charge(), meter.verb_calls, meter.stopped.result()) == (Errno.EDQUOT, 0, End.output_bytes)


async def test_output_past_the_budget_across_both_streams_stops_the_run_and_keeps_the_head() -> None:
    meter = RunMeter(budget(output_bytes=5))
    meter.on_output(OutputChunk("stdout", b"abc"))
    assert not meter.stopped.done()
    meter.on_output(OutputChunk("stderr", b"def"))
    meter.on_output(OutputChunk("stdout", b"g"))
    assert meter.stopped.result() is End.output_bytes
    assert (meter.stdout, meter.stderr) == (b"abc", b"de")


async def test_output_after_any_stop_is_not_kept() -> None:
    meter = RunMeter(budget())
    meter.on_output(OutputChunk("stdout", b"a"))
    meter.stop(End.deadline)
    meter.on_output(OutputChunk("stdout", b"b"))
    assert (meter.stdout, meter.stopped.result()) == (b"a", End.deadline)


async def test_exactly_the_output_budget_is_no_stop() -> None:
    meter = RunMeter(budget(output_bytes=5))
    meter.on_output(OutputChunk("stdout", b"abc"))
    meter.on_output(OutputChunk("stderr", b"de"))
    assert (meter.stopped.done(), meter.stdout, meter.stderr) == (False, b"abc", b"de")


async def test_a_truncated_piece_stops_the_run() -> None:
    meter = RunMeter(budget(output_bytes=5))
    meter.on_output(OutputChunk("stdout", b"abcde"))
    meter.on_output(OutputChunk("stdout", b"", truncated=True))
    assert (meter.stopped.result(), meter.stdout) == (End.output_bytes, b"abcde")


# ---------------------------------------------------------------------------
# Running a bounded program
# ---------------------------------------------------------------------------


async def test_a_run_that_finishes_answers_its_completed() -> None:
    bounded, given, handed = Bounded(), budget(), []

    async def start(keywords: dict[str, Any]) -> Completed:
        handed.append(keywords)
        return await at_once(keywords)

    meter = RunMeter(given)
    ended = await bounded.run(start, given, meter)
    assert ended == RunEnd(End.exited, done(3, stdout=b"out", stderr=b"err"), None, b"out", b"err")
    [keywords] = handed
    assert 0 < keywords["timeout_s"] <= LONG
    assert keywords == given.keywords(meter, keywords["timeout_s"])


async def test_the_deadline_answers_while_the_cancelled_run_is_still_settling() -> None:
    bounded, given = Bounded(), budget(SOON)
    meter = RunMeter(given)
    meter.on_output(OutputChunk("stdout", b"before"))
    held = Held(meter)
    ended = await bounded.run(held, given, meter)
    assert (ended.end, ended.completed, ended.stdout, held.landed) == (End.deadline, None, b"before", False)
    await held.ended()
    assert held.landed


async def _by_deadline(meter: RunMeter, caller: asyncio.Task[RunEnd]) -> None:
    """Nothing is done: the run's own deadline passes."""


async def _by_meter(meter: RunMeter, caller: asyncio.Task[RunEnd]) -> None:
    meter.on_output(OutputChunk("stdout", b"", truncated=True))


async def _by_caller(meter: RunMeter, caller: asyncio.Task[RunEnd]) -> None:
    caller.cancel()


@pytest.mark.parametrize(
    ("stop", "deadline", "end"),
    [(_by_deadline, SOON, End.deadline), (_by_meter, None, End.output_bytes), (_by_caller, None, None)],
)
async def test_a_verb_in_flight_at_a_stop_settles_before_the_answer(
    stop: Callable[[RunMeter, asyncio.Task[RunEnd]], Awaitable[None]], deadline: Deadline | None, end: End | None
) -> None:
    """Guards a change that lands after the call that made it was answered."""
    bounded, given = Bounded(), budget(deadline)
    meter = RunMeter(given)
    held = Held(meter, charges=1)
    caller = bounded.run(held, given, meter)
    await held.inside.wait()
    await stop(meter, caller)
    await held.cancelled.wait()
    await turns()
    assert not caller.done()
    held.settle.set()
    await asyncio.wait({caller})
    assert (held.landed, caller.cancelled()) == (True, end is None)
    if end is not None:
        assert caller.result().end is end


async def test_a_second_cancel_during_the_wait_is_raised_once_the_run_has_ended() -> None:
    for first in (_by_meter, _by_caller):
        bounded, given = Bounded(), budget()
        meter = RunMeter(given)
        held = Held(meter, charges=1)
        caller = bounded.run(held, given, meter)
        await held.inside.wait()
        await first(meter, caller)
        await held.cancelled.wait()
        caller.cancel()
        await turns()
        assert not caller.done()
        held.settle.set()
        with pytest.raises(asyncio.CancelledError):
            await caller
        assert held.landed


async def test_a_run_that_exits_0_behind_a_stop_answers_the_stop() -> None:
    bounded, given = Bounded(), budget(verb_calls=0)
    meter = RunMeter(given)

    async def ignores(keywords: dict[str, Any]) -> Completed:
        assert meter.charge() is Errno.EDQUOT
        return done(0)

    ended = await bounded.run(ignores, given, meter)
    assert (ended.end, ended.completed) == (End.verb_calls, None)


async def test_a_run_that_raises_behind_a_stop_answers_the_stop(caplog: pytest.LogCaptureFixture) -> None:
    bounded, given = Bounded(), budget(verb_calls=0)
    meter = RunMeter(given)

    async def breaks(keywords: dict[str, Any]) -> Completed:
        meter.charge()
        raise TypeError(HOST_PATH)

    ended = await bounded.run(breaks, given, meter)
    assert (ended.end, ended.failure, caplog.records) == (End.verb_calls, None, [])


@pytest.mark.parametrize(
    ("raised", "end", "kind", "logged"),
    [
        (NotDownloaded(f"no file at {HOST_PATH}"), End.files_gone, ErrorKind.program_unavailable, []),
        (TypeError(f"bad {HOST_PATH}"), End.failed, ErrorKind.internal, ["TypeError"]),
    ],
)
async def test_a_run_that_raises_shows_no_text_and_logs_its_type(
    raised: Exception, end: End, kind: ErrorKind, logged: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    """A program whose files have gone is logged by the refusal that names it, so not here as well."""
    bounded, given = Bounded(), budget()

    async def start(keywords: dict[str, Any]) -> Completed:
        raise raised

    ended = await bounded.run(start, given, RunMeter(given))
    answer = answer_of(ended, "awk", given)
    assert (ended.end, ended.failure, answer.kind, answer.status) == (end, raised, kind, 126)
    assert HOST_PATH not in repr(answer)
    records = [record for record in caplog.records if record.name == limits_module.__name__]
    assert [record.levelno for record in records] == [logging.ERROR] * len(logged)
    for record, name in zip(records, logged, strict=True):
        assert "awk" in record.getMessage() and name in record.getMessage() and HOST_PATH in caplog.text


async def test_a_run_that_raises_keeps_what_it_had_printed() -> None:
    bounded, given = Bounded(), budget()

    async def start(keywords: dict[str, Any]) -> Completed:
        keywords["on_output"](OutputChunk("stdout", b"before"))
        keywords["on_output"](OutputChunk("stderr", b"too"))
        raise TypeError(HOST_PATH)

    ended = await bounded.run(start, given, RunMeter(given))
    assert (ended.end, ended.stdout, ended.stderr) == (End.failed, b"before", b"too")


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (
            classified(
                ErrorKind.budget_exhausted,
                AWK,
                detail="its image needs 9 bytes",
                data={"budget": "program_memory_bytes", "limit": 5},
            ),
            137,
        ),
        (classified(ErrorKind.unavailable, AWK, detail="its image could not be made", retryable=True), 126),
    ],
)
async def test_a_refusal_raised_in_start_answers_its_own_kind_and_words(
    error: Any, status: int, caplog: pytest.LogCaptureFixture
) -> None:
    bounded, given = Bounded(1), budget()

    async def start(keywords: dict[str, Any]) -> Completed:
        raise RunRefused(error)

    ended = await bounded.run(start, given, RunMeter(given))
    answer = answer_of(ended, "awk", given)
    assert (ended.end, answer.error is error, answer.kind, answer.status) == (End.refused, True, error.kind, status)
    assert (answer.data, answer.line) == (error.data, f"awk: {error.message}\n")
    assert (bounded.places.held_count, caplog.records) == (0, [])


async def test_a_run_cancelled_by_no_one_here_is_a_failure(caplog: pytest.LogCaptureFixture) -> None:
    bounded, given = Bounded(), budget()

    async def cancelled(keywords: dict[str, Any]) -> Completed:
        raise asyncio.CancelledError

    async def told(keywords: dict[str, Any]) -> Completed:
        return done(None, "cancelled", stdout=b"before")

    ended = await bounded.run(cancelled, given, RunMeter(given))
    assert (ended.end, ended.completed, type(ended.failure)) == (End.failed, None, asyncio.CancelledError)
    ended = await bounded.run(told, given, RunMeter(given))
    assert (ended.end, ended.stdout) == (End.failed, b"before")
    assert [record.levelno for record in caplog.records] == [logging.ERROR] * 2


async def test_a_cancel_of_the_caller_cancels_the_run() -> None:
    bounded, given = Bounded(), budget()
    meter = RunMeter(given)
    held = Held(meter)
    caller = bounded.run(held, given, meter)
    await held.inside.wait()
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    await held.cancelled.wait()
    assert not held.landed
    await held.ended()


async def test_a_cancelled_run_that_goes_on_is_charged_for_no_more() -> None:
    """Guards verbs called for a caller that has gone, by a run whose cancel a host's own code swallowed."""
    bounded, given = Bounded(), budget()
    meter, inside, charged = RunMeter(given), asyncio.Event(), []

    async def goes_on(keywords: dict[str, Any]) -> Completed:
        charged.append(meter.charge())
        inside.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            charged.append(meter.charge())
        return done(0)

    caller = bounded.run(goes_on, given, meter)
    await inside.wait()
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert (charged, meter.verb_calls) == ([None, Errno.EDQUOT], 1)


async def test_a_left_run_is_cancelled_when_the_file_system_closes() -> None:
    bounded, given = Bounded(), budget(SOON)
    meter = RunMeter(given)
    held = Held(meter)
    assert (await bounded.run(held, given, meter)).end is End.deadline
    await held.cancelled.wait()
    bounded.left.cancel_all()
    assert held.task is not None
    await asyncio.wait({held.task})
    assert (held.task.cancelled(), held.landed) == (True, False)


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------


async def test_a_place_is_held_until_the_run_has_settled() -> None:
    bounded, given = Bounded(1), budget(SOON)
    meter = RunMeter(given)
    held = Held(meter)
    assert (await bounded.run(held, given, meter)).end is End.deadline
    assert bounded.places.held_count == 1
    await held.ended()
    assert bounded.places.held_count == 0


async def test_a_run_cancelled_before_its_first_step_gives_its_place_back_once() -> None:
    """Guards a place given back by the run's own code, which such a run never enters."""
    places, entered = ToolPlaces(2), []

    async def body() -> None:
        entered.append(1)

    for _ in range(2):
        assert await places.acquire(Deadline.never()) is places
    task = asyncio.create_task(body())
    places.release_when_done(task)
    task.cancel()
    await asyncio.wait({task})
    await turns()
    assert (entered, places.held_count) == ([], 1)


async def test_a_start_that_raises_gives_its_place_back(caplog: pytest.LogCaptureFixture) -> None:
    bounded, given = Bounded(1), budget()

    def start(keywords: dict[str, Any]) -> Any:
        raise ValueError(HOST_PATH)

    ended = await bounded.run(start, given, RunMeter(given))
    assert (ended.end, bounded.places.held_count, len(caplog.records)) == (End.failed, 0, 1)


async def test_a_run_with_no_place_in_time_starts_nothing_and_answers_124() -> None:
    bounded, started = Bounded(1), []
    assert await bounded.places.acquire(Deadline.never()) is bounded.places
    given = budget(SOON)

    async def start(keywords: dict[str, Any]) -> Completed:
        started.append(keywords)
        return done()

    ended = await bounded.run(start, given, RunMeter(given))
    answer = answer_of(ended, "awk", given)
    assert (ended.end, started, answer.kind, answer.status) == (End.not_started, [], ErrorKind.timeout, 124)
    assert bounded.places.held_count == 1


async def test_a_place_had_with_no_time_left_starts_nothing_and_is_given_back() -> None:
    """Guards a ``timeout_s`` of 0, which wasiverse refuses, so a passed deadline would answer 126."""
    bounded, started = Bounded(1), []

    async def start(keywords: dict[str, Any]) -> Completed:
        started.append(keywords)
        return done()

    given = budget(Deadline(at=-1.0))
    ended = await bounded.run(start, given, RunMeter(given))
    assert (ended.end, started, bounded.places.held_count) == (End.not_started, [], 0)


async def test_runs_are_served_in_arrival_order() -> None:
    bounded, order = Bounded(1), []
    gates = [asyncio.Event() for _ in range(3)]

    def numbered(number: int) -> Callable[[dict[str, Any]], Any]:
        async def start(keywords: dict[str, Any]) -> Completed:
            order.append(number)
            await gates[number].wait()
            return done()

        return start

    runs = []
    for number in range(3):
        given = budget()
        runs.append(bounded.run(numbered(number), given, RunMeter(given)))
        await turns()
    assert (order, bounded.places.waiting_count) == ([0], 2)
    for number, gate in enumerate(gates):
        gate.set()
        await runs[number]
        await turns()
        assert order == list(range(min(number + 2, 3)))


@pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
def test_a_run_cut_short_by_a_closed_loop_gives_its_place_back() -> None:
    """Guards a place lost for ever to a run whose loop was closed by hand, where no callback of its task runs.

    The tasks the closed loop left are collected here, so the loop's report of them reaches no later test's log.
    """
    bounded = Bounded(1)

    async def begun() -> asyncio.Task[RunEnd]:
        given = budget()
        meter = RunMeter(given)
        held = Held(meter)
        caller = bounded.run(held, given, meter)
        await held.inside.wait()
        return caller

    async def next_run() -> RunEnd:
        given = budget(SOON)
        return await bounded.run(at_once, given, RunMeter(given))

    loop = asyncio.new_event_loop()
    cut_short = loop.run_until_complete(begun())
    loop.close()
    assert (cut_short.done(), bounded.places.held_count) == (False, 1)
    assert asyncio.run(next_run()).end is End.exited
    left = weakref.ref(cut_short)
    del cut_short, loop
    collect_what_a_closed_loop_left()
    assert left() is None


async def test_a_run_holds_its_place_across_a_wait_in_start() -> None:
    """What a run waits for in ``start`` is waited for inside its deadline, its place held meanwhile."""
    bounded, given = Bounded(1), budget(SOON)

    async def waits(keywords: dict[str, Any]) -> Completed:
        await asyncio.Event().wait()
        raise AssertionError("nothing sets the event")

    run = bounded.run(waits, given, RunMeter(given))
    await turns()
    assert bounded.places.held_count == 1
    assert (await run).end is End.deadline
    await turns()
    assert bounded.places.held_count == 0


# ---------------------------------------------------------------------------
# How each end is answered
# ---------------------------------------------------------------------------

STATUSES: Final = {
    End.fuel: (ErrorKind.budget_exhausted, 137),
    End.memory: (ErrorKind.budget_exhausted, 137),
    End.file_calls: (ErrorKind.budget_exhausted, 137),
    End.verb_calls: (ErrorKind.budget_exhausted, 137),
    End.output_bytes: (ErrorKind.budget_exhausted, 137),
    End.deadline: (ErrorKind.timeout, 124),
    End.not_started: (ErrorKind.timeout, 124),
    End.files_gone: (ErrorKind.program_unavailable, 126),
    End.failed: (ErrorKind.internal, 126),
    End.trapped: (None, 134),
}
"""The kind and the status of each end but a program's own and a refusal's, which carry theirs."""

STOP_WORDS: Final = {
    "out of fuel": End.fuel,
    "memory limit exceeded": End.memory,
    "out of file calls": End.file_calls,
    "timeout": End.deadline,
    "cancelled": End.failed,
    "uncaught exception": End.trapped,
}


def stopped(end: End, completed: Completed | None = None) -> RunEnd:
    return RunEnd(end, completed or done(None, "out of bounds memory access"), None, b"", b"")


def test_every_end_has_a_row_and_its_status_is_the_kinds() -> None:
    assert set(ENDS) == set(End) == {*STATUSES, End.exited, End.refused}
    for end, expected in STATUSES.items():
        answer = answer_of(stopped(end), "awk", budget())
        assert (answer.kind, answer.status) == expected
        assert answer.line.startswith("awk: ") and answer.line.count("\n") == 1 and answer.error is None
    own = answer_of(stopped(End.exited, done(7)), "awk", budget())
    assert (own.kind, own.status, own.data, own.error, own.line) == (None, 7, None, None, "")


async def test_every_stop_word_of_wasiverse_has_an_end() -> None:
    """Guards a stop that a later release adds and that would be read as the program's own trap."""
    [words, _] = get_args(StopReason)
    assert set(get_args(words)) == set(STOP_WORDS)
    bounded, given = Bounded(), budget()
    for word, end in {**STOP_WORDS, "out of bounds memory access": End.trapped}.items():

        async def start(keywords: dict[str, Any], word: str = word) -> Completed:
            return done(None, word, stdout=b"before")

        ended = await bounded.run(start, given, RunMeter(given))
        assert (ended.end, ended.stdout) == (end, b"before")


def test_the_answer_names_the_budget_and_its_size() -> None:
    given = budget(fuel=11, program_memory_bytes=12, file_calls=13, verb_calls=14, output_bytes=15)
    named = {
        End.fuel: ("fuel", 11),
        End.memory: ("program_memory_bytes", 12),
        End.file_calls: ("file_calls", 13),
        End.verb_calls: ("verb_calls", 14),
        End.output_bytes: ("output_bytes", 15),
    }
    for end in End:
        if end in (End.exited, End.refused):
            continue
        answer = answer_of(stopped(end), "awk", given)
        if end not in named:
            assert answer.data is None
            continue
        name, limit = named[end]
        assert answer.data == {"budget": name, "limit": limit}
        assert answer.line == f"awk: the run stopped at its {name} budget of {limit}\n"
    assert answer_of(stopped(End.deadline), "jq", given).line == "jq: the run's deadline passed\n"
    trap = answer_of(stopped(End.trapped), "jq", given)
    assert trap.line == "jq: the program trapped: out of bounds memory access\n"
