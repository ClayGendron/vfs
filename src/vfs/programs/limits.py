"""What bounds one run of a program, and how each way it ends is answered.

A program is code its caller wrote, and nothing in it stops itself. A run is handed the budgets of a shell line,
each where the file system's host set it, and inside a running line no more than that line's own. Its verb calls and
its output are counted here as they are made, so it ends at its last one and never runs on:

    budget = budget_for(lines)
    meter = RunMeter(budget)
    files = CallerFiles(router, authority, charge=meter.charge, hold_bytes=budget.hold_bytes)

    async def start(keywords: dict[str, Any]) -> Completed:
        return await shared_wasiverse().run_async("jq", ["."], mounts=[caller_mount(files)], **keywords)

    ended = await within(start, budget, meter, places=lines.run_places, left=left, word="jq")
    answer = answer_of(ended, "jq", budget)

**A run ends within its budgets, and its caller is answered then.** :func:`within` waits for the first of three: the
run, the first budget its meter finds spent, and the deadline. The last two cancel the run. One that has called a
verb is then waited for, so no change lands after the answer; one that has not is let go, since a program that is
still being compiled cannot be hurried and can change nothing.

**A run inside a line is handed the line's ceilings afresh**, as a script the line starts is, and not what the line
has left of them. The deadline alone is shared, so no run outlives its line.

**A file system runs a few programs at once**, ``program_runs`` of them, because each holds memory of the host's.
One more waits for its place, in order of arrival, inside its own deadline.

:data:`ENDS` is the one table of what each end answers. A budget that is spent is 137, a deadline that passed 124,
and a fault of vfs's own 126, as they are for a line; a program that crashed is 134, as a shell reports one.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from wasiverse import Errno, NotDownloaded

from vfs.deadline import Deadline
from vfs.result_errors import ErrorKind, classified
from vfs.results.execution import exit_status
from vfs.shell.host import active_line_budget
from vfs.shell.host_components import DEFAULT_STDIN_BYTES

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Mapping

    from wasiverse import Completed, OutputChunk

    from vfs.catalogue import LeftToolTasks
    from vfs.offload import ToolPlaces
    from vfs.paths import Path
    from vfs.result_errors import ResultError
    from vfs.shell.budgets import RouterLines

logger = logging.getLogger(__name__)

FILE_CALLS_PER_VERB_CALL: Final = 2_048
"""The file calls a run may make for each verb call it may make.

A verb call fetches 1 MiB of a file, which the programs that read in the smallest pieces take in 1,024 file calls.
Twice that leaves room for the calls that open and close files, so a program that reads in order spends its verb
calls first. This count ends the program whose file calls ask for no verb.
"""

OPEN_FILES: Final = 1_024
"""The files one run holds open at once. The next open fails, and the program goes on."""

TRAP_STATUS: Final = 134
"""The status of a program that crashed: 128 and the number of ``SIGABRT``, as a shell reports one."""

_LARGEST_COUNT: Final = (1 << 64) - 1


# ---------------------------------------------------------------------------
# The figures of one run
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunBudget:
    """What one run may spend. ``deadline`` is an instant, made before the run waits for its place.

    ``fuel`` counts instructions. ``output_bytes`` bounds the two streams together, and ``hold_bytes`` the files
    the run has written and not yet saved. ``verb_calls`` counts the verbs its file calls ask for, and
    ``file_calls`` every file call, answered from memory or not.
    """

    fuel: int
    deadline: Deadline
    program_memory_bytes: int
    output_bytes: int
    verb_calls: int
    file_calls: int
    open_files: int
    hold_bytes: int

    def keywords(self, meter: RunMeter, timeout_s: float) -> dict[str, Any]:
        """Every limit as wasiverse takes it, so no default of its own decides one, and *meter*'s ``on_output``."""
        return {
            "max_fuel": self.fuel,
            "timeout_s": timeout_s,
            "max_memory_bytes": self.program_memory_bytes,
            "max_output_bytes": self.output_bytes,
            "max_file_calls": self.file_calls,
            "max_open_files": self.open_files,
            "on_output": meter.on_output,
        }


def budget_for(lines: RouterLines) -> RunBudget:
    """The budget of a run that starts now: the file system's, *lines*, and inside a line the lower of each.

    ``program_memory_bytes`` is the file system's alone, since the memory a line is held to is its own machine's.
    """
    budgets = lines.budgets
    fuel, deadline = budgets.fuel, Deadline.after(budgets.deadline_ms / 1000)
    ceilings: Mapping[str, int] = {}
    if (line := active_line_budget()) is not None:
        ceilings = line.limits
        fuel = fuel if line.fuel is None else min(fuel, line.fuel)
        if line.deadline.at is not None and deadline.at is not None and line.deadline.at < deadline.at:
            deadline = line.deadline
    verb_calls = min(budgets.verb_calls, ceilings.get("verb_calls", budgets.verb_calls))
    return RunBudget(
        fuel=fuel,
        deadline=deadline,
        program_memory_bytes=budgets.program_memory_bytes,
        output_bytes=min(budgets.output_bytes, ceilings.get("output_bytes", budgets.output_bytes)),
        verb_calls=verb_calls,
        # With no verb call to make, the run still reaches its first and ends at the budget a host set.
        file_calls=min(FILE_CALLS_PER_VERB_CALL * max(1, verb_calls), _LARGEST_COUNT),
        open_files=OPEN_FILES,
        hold_bytes=min(budgets.memory_bytes, ceilings.get("memory_bytes", budgets.memory_bytes)),
    )


def stdin_refusal(path: Path, stdin: bytes | None) -> ResultError | None:
    """The refusal of *stdin* larger than a line may hand a command, at *path*, or ``None`` where it fits."""
    if stdin is None or len(stdin) <= DEFAULT_STDIN_BYTES:
        return None
    detail = f"standard input exceeded {DEFAULT_STDIN_BYTES} bytes"
    return classified(ErrorKind.budget_exhausted, path, detail=detail)


# ---------------------------------------------------------------------------
# The ways a run ends, and what each answers
# ---------------------------------------------------------------------------


class End(StrEnum):
    """One way a run of a program ends."""

    exited = "exited"
    fuel = "fuel"
    memory = "memory"
    file_calls = "file_calls"
    verb_calls = "verb_calls"
    output_bytes = "output_bytes"
    deadline = "deadline"
    not_started = "not_started"
    files_gone = "files_gone"
    refused = "refused"
    failed = "failed"
    trapped = "trapped"


class EndAnswer(NamedTuple):
    """What an end answers: its kind, its status, the field of :class:`RunBudget` that was spent, and its words.

    ``status`` is ``None`` where the run brings its own, and ``words`` may name ``{budget}``, ``{limit}`` and
    ``{trap}``.
    """

    kind: ErrorKind | None
    status: int | None
    budget: str | None = None
    words: str = ""


def _spent(budget: str) -> EndAnswer:
    """The row of an end at *budget*, worded as a line's own is."""
    words = "the run stopped at its {budget} budget of {limit}"
    return EndAnswer(ErrorKind.budget_exhausted, exit_status(ErrorKind.budget_exhausted), budget, words)


def _refusal(kind: ErrorKind, words: str) -> EndAnswer:
    """The row of an end that is a refusal of *kind* and of no budget."""
    return EndAnswer(kind, exit_status(kind), None, words)


ENDS: Final[Mapping[End, EndAnswer]] = MappingProxyType(
    {
        End.exited: EndAnswer(None, None),
        End.fuel: _spent("fuel"),
        End.memory: _spent("program_memory_bytes"),
        End.file_calls: _spent("file_calls"),
        End.verb_calls: _spent("verb_calls"),
        End.output_bytes: _spent("output_bytes"),
        End.deadline: _refusal(ErrorKind.timeout, "the run's deadline passed"),
        End.not_started: _refusal(ErrorKind.timeout, "the run's deadline passed before it started"),
        End.files_gone: _refusal(ErrorKind.program_unavailable, "its program is not in this application's store"),
        End.refused: EndAnswer(None, None),
        End.failed: _refusal(ErrorKind.internal, "the run failed inside vfs; the host's log holds the cause"),
        End.trapped: EndAnswer(None, TRAP_STATUS, None, "the program trapped: {trap}"),
    }
)
"""What each end answers. ``exited`` has the program's own status and no words, and ``refused`` all of its refusal's."""

_STOP_ENDS: Final[Mapping[str | None, End]] = MappingProxyType(
    {
        None: End.exited,
        "out of fuel": End.fuel,
        "memory limit exceeded": End.memory,
        "out of file calls": End.file_calls,
        "timeout": End.deadline,
        "cancelled": End.failed,
    }
)
"""The end of each word wasiverse stops a run with; any other word is a trap's, and the program's own failure."""


class RunRefused(Exception):  # noqa: N818 - it carries a refusal, and nothing broke
    """Raised inside a run's ``start`` where something known only there forbids the run, with what its caller is told.

    Whoever raises it has logged what the host needs.
    """

    def __init__(self, error: ResultError) -> None:
        super().__init__(error.message)
        self.error = error


class RunEnd(NamedTuple):
    """How a run ended, and what it wrote before it did.

    ``completed`` is wasiverse's own answer, where the run ended by itself. ``failure`` is what it raised instead,
    whose text is for the host's log alone.
    """

    end: End
    completed: Completed | None
    failure: BaseException | None
    stdout: bytes
    stderr: bytes


class Ended(NamedTuple):
    """What the caller of a run is answered.

    ``error`` is the refusal a refused run carried. ``line`` goes after what the program wrote to standard error,
    and is empty for a program that ended by itself.
    """

    kind: ErrorKind | str | None
    status: int
    data: Mapping[str, Any] | None
    error: ResultError | None
    line: str


def answer_of(ended: RunEnd, word: str, budget: RunBudget) -> Ended:
    """What the caller who typed *word* is answered for *ended*, a run under *budget*."""
    if isinstance(ended.failure, RunRefused):
        error = ended.failure.error
        return Ended(error.kind, exit_status(error.kind), error.data, error, f"{word}: {error.message}\n")
    row = ENDS[ended.end]
    if row.status is None:
        assert ended.completed is not None and ended.completed.exit_code is not None
        return Ended(row.kind, ended.completed.exit_code, None, None, "")
    data = None if row.budget is None else {"budget": row.budget, "limit": getattr(budget, row.budget)}
    trap = None if ended.completed is None else ended.completed.stopped
    return Ended(row.kind, row.status, data, None, f"{word}: {row.words.format(**(data or {}), trap=trap)}\n")


# ---------------------------------------------------------------------------
# The live counts of one run
# ---------------------------------------------------------------------------


class RunMeter:
    """One run's verb calls and output as they are made, and the first stop that ended it.

    It is made on the loop the run runs on. ``stopped`` is settled once, by whichever stop comes first; from then
    on every charge is refused and no output is kept.
    """

    def __init__(self, budget: RunBudget) -> None:
        self._verb_budget = budget.verb_calls
        self._output_budget = budget.output_bytes
        self._kept = {"stdout": bytearray(), "stderr": bytearray()}
        self.verb_calls = 0
        self.stopped: asyncio.Future[End] = asyncio.get_running_loop().create_future()

    @property
    def stdout(self) -> bytes:
        """What the program wrote to standard output, up to the stop."""
        return bytes(self._kept["stdout"])

    @property
    def stderr(self) -> bytes:
        """What the program wrote to standard error, up to the stop."""
        return bytes(self._kept["stderr"])

    def stop(self, end: End) -> None:
        """Settle the stop as *end*, unless one came sooner."""
        if not self.stopped.done():
            self.stopped.set_result(end)

    def charge(self) -> Errno | None:
        """Count one verb call and answer ``None``, or stop the run and answer the errno of a spent allowance."""
        if self.verb_calls >= self._verb_budget:
            self.stop(End.verb_calls)
        if self.stopped.done():
            return Errno.EDQUOT
        self.verb_calls += 1
        return None

    def on_output(self, chunk: OutputChunk) -> None:
        """Keep one piece of output, cut to the room that is left, and stop the run where it does not fit."""
        if self.stopped.done():
            return
        room = self._output_budget - sum(map(len, self._kept.values()))
        self._kept[chunk.stream] += chunk.data[:room]
        if len(chunk.data) > room or chunk.truncated:
            self.stop(End.output_bytes)


# ---------------------------------------------------------------------------
# Running a bounded program
# ---------------------------------------------------------------------------


async def within(
    start: Callable[[dict[str, Any]], Coroutine[Any, Any, Completed]],
    budget: RunBudget,
    meter: RunMeter,
    *,
    places: ToolPlaces,
    left: LeftToolTasks,
    word: str,
) -> RunEnd:
    """Run what *start* starts, bounded by *budget* and *meter*, and answer how it ended.

    *start* is handed the keywords of :meth:`RunBudget.keywords` and makes the one call of wasiverse with them. What
    a run must wait for first is awaited in it too, inside the deadline and holding the place. It charges *meter*
    for nothing itself, since the count says whether a verb may be in flight.

    The place, one of *places*, is held until the run has let go of its memory, which may be after the answer. A
    run that is let go is kept by *left*, which cancels it when the file system closes. A cancel of the caller
    cancels the run, and is raised once a verb in flight has settled.
    """
    if await places.acquire(budget.deadline) is None:
        return RunEnd(End.not_started, None, None, b"", b"")
    seconds = budget.deadline.remaining()
    assert seconds is not None
    if seconds <= 0:
        places.release()
        return RunEnd(End.not_started, None, None, b"", b"")
    task = asyncio.create_task(_started(start, budget.keywords(meter, seconds)))
    places.release_when_done(task)
    try:
        await asyncio.wait({task, meter.stopped}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
        if not task.done():
            meter.stop(End.deadline)
    except asyncio.CancelledError:
        # No one reads this end: it refuses each later verb of a run whose cancel a host's own code swallows.
        meter.stop(End.failed)
        await _let_go(task, meter, left, word)
        raise
    if meter.stopped.done():
        await _let_go(task, meter, left, word)
        return RunEnd(meter.stopped.result(), None, None, meter.stdout, meter.stderr)
    return _end_of(task, meter, word)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _started(
    start: Callable[[dict[str, Any]], Coroutine[Any, Any, Completed]], keywords: dict[str, Any]
) -> Completed:
    """The run itself, entered inside its task so that a *start* that raises ends as any other run does."""
    return await start(keywords)


async def _let_go(task: asyncio.Task[Completed], meter: RunMeter, left: LeftToolTasks, word: str) -> None:
    """Cancel *task*, and wait until it has ended where it has called a verb, whose change may be landing.

    A cancel that arrives during the wait is raised after it. An error of a run that was stopped is dropped.
    """
    task.cancel()
    if not task.done() and not meter.verb_calls:
        left.track(task, word)
        return
    cancelled: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError as exc:
            cancelled = exc
    if not task.cancelled():
        task.exception()
    if cancelled is not None:
        raise cancelled


def _end_of(task: asyncio.Task[Completed], meter: RunMeter, word: str) -> RunEnd:
    """How *task*, a run that nothing stopped, ended; a fault of vfs's own is told to the host's log."""
    failure = asyncio.CancelledError() if task.cancelled() else task.exception()
    if failure is None:
        completed = task.result()
        end = _STOP_ENDS.get(completed.stopped, End.trapped)
        if end is End.failed:
            logger.error("%s: the run was cancelled, and not by vfs", word)
        return RunEnd(end, completed, None, completed.stdout, completed.stderr)
    if isinstance(failure, RunRefused):
        end = End.refused
    elif isinstance(failure, NotDownloaded):
        end = End.files_gone
    else:
        end = End.failed
        logger.error("%s: the run failed with %s", word, type(failure).__name__, exc_info=failure)
    return RunEnd(end, None, failure, meter.stdout, meter.stderr)
