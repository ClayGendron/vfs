"""Real programs that meet the limits of a run: what ends each, its status, and what it had printed."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Final, NamedTuple

import pytest

from tests.support.caller_files import ANN, Recorded, put
from vfs import AsyncVirtualFileSystem
from vfs.catalogue import LeftToolTasks
from vfs.deadline import Deadline
from vfs.offload import ToolPlaces
from vfs.programs.caller_files import WINDOW_BYTES, CallerFiles, caller_mount
from vfs.programs.limits import End, Ended, RunEnd, RunMeter, answer_of, budget_for, within
from vfs.programs.store import shared_wasiverse
from vfs.result_errors import ErrorKind
from vfs.shell.budgets import router_lines

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

A: Final = "/work/a.txt"
LONG: Final = 600.0
"""Seconds no run here lasts: the deadline of one that something else ends."""

READS_FOR_EVER: Final = 'BEGIN{print "hi"; fflush(); while (1) {getline x < "/work/a.txt"; close("/work/a.txt")}}'
MAKE_AND_SUM: Final = """
import pandas
frame = pandas.read_csv("/work/rows.csv")
print(len(frame), int(frame["n"].sum()))
"""


class Bounded(NamedTuple):
    """One run under its budget: how it ended, what its caller is answered, and the router it asked."""

    ended: RunEnd
    answer: Ended
    router: Recorded
    meter: RunMeter


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


async def _run(fs: AsyncVirtualFileSystem, word: str, *args: str, alter: Any = None, **changes: Any) -> Bounded:
    given = replace(budget_for(router_lines()), **{"deadline": Deadline.after(LONG), **changes})
    meter = RunMeter(given)
    router: Any = Recorded(fs, alter)
    files = CallerFiles(router, ANN, charge=meter.charge, hold_bytes=given.hold_bytes)
    places = ToolPlaces(1)
    ended = await within(
        lambda keywords: shared_wasiverse().run_async(word, list(args), mounts=[caller_mount(files)], **keywords),
        given,
        meter,
        places=places,
        left=LeftToolTasks(),
        word=word,
    )
    if ended.completed is not None:
        assert ended.completed.files.faults == ()
        assert (ended.stdout, ended.stderr) == (meter.stdout, meter.stderr)
    assert meter.verb_calls == len(router.asked)
    return Bounded(ended, answer_of(ended, word, given), router, meter)


@pytest.mark.programs("awk")
async def test_awk_meets_each_limit_as_the_table_says(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    loops = 'BEGIN{print "hi"; fflush(); while (1) ;}'

    fuel = await _run(fs, "awk", loops, fuel=50_000_000)
    assert (fuel.ended.end, fuel.answer.status, fuel.ended.stdout) == (End.fuel, 137, b"hi\n")
    assert fuel.answer.line == "awk: the run stopped at its fuel budget of 50000000\n"

    loop = await _run(fs, "awk", loops, deadline=Deadline.after(1))
    assert (loop.ended.end, loop.answer.kind, loop.answer.status) == (End.deadline, ErrorKind.timeout, 124)

    calls = await _run(fs, "awk", READS_FOR_EVER, verb_calls=20)
    assert (calls.ended.end, calls.answer.status, calls.ended.stdout) == (End.verb_calls, 137, b"hi\n")
    assert len(calls.router.asked) == 20

    prints = await _run(fs, "awk", 'BEGIN{while (1) print "x"}', output_bytes=1_001)
    assert (prints.ended.end, prints.answer.status) == (End.output_bytes, 137)
    assert prints.ended.stdout == (b"x\n" * 501)[:1_001]

    files = await _run(fs, "awk", READS_FOR_EVER, file_calls=20)
    assert (files.ended.end, files.answer.status) == (End.file_calls, 137)


@pytest.mark.programs("awk")
async def test_a_verb_in_flight_at_the_deadline_is_cancelled_and_no_other_starts(fs: AsyncVirtualFileSystem) -> None:
    """The deadline is made longer until the program has got as far as its second read, so no machine is too slow."""
    await put(fs, A)
    reads: list[str] = []

    async def hold_the_second(verb: str, path: str, answer: Any) -> Any:
        if verb != "read":
            return answer
        reads.append("asked")
        if reads == ["asked", "asked"]:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                reads.append("cancelled")
                raise
        return answer

    for seconds in (1, 5, 25, 125):
        reads.clear()
        held = await _run(fs, "awk", READS_FOR_EVER, alter=hold_the_second, deadline=Deadline.after(seconds))
        if len(reads) > 1:
            break
    assert (held.ended.end, held.answer.status, held.ended.stdout) == (End.deadline, 124, b"hi\n")
    assert reads == ["asked", "asked", "cancelled"]
    assert held.router.verbs["read"] == 2


@pytest.mark.programs("awk")
async def test_awk_reads_past_a_window_under_a_lowered_verb_budget(fs: AsyncVirtualFileSystem) -> None:
    """Guards a count of file calls so low that a small line's program ends inside its first window."""
    line = "x" * 1_023 + "\n"
    await put(fs, "/work/big.txt", line * (3 * WINDOW_BYTES // len(line)))
    lowered = budget_for(router_lines({"verb_calls": 3}))
    done = await _run(
        fs, "awk", "END{print NR}", "/work/big.txt", verb_calls=lowered.verb_calls, file_calls=lowered.file_calls
    )
    assert (done.ended.end, done.answer.status, done.ended.stdout) == (End.exited, 0, b"3072\n")
    assert done.router.verbs == {"read": 3}


@pytest.mark.programs("awk")
async def test_awk_that_recurses_without_end_answers_134(fs: AsyncVirtualFileSystem) -> None:
    done = await _run(fs, "awk", "function f(n){return f(n+1)+1} BEGIN{f(1)}")
    assert (done.ended.end, done.answer.kind, done.answer.status) == (End.trapped, None, 134)
    assert done.answer.line == "awk: the program trapped: out of bounds memory access\n"


@pytest.mark.programs("jq", "perl")
async def test_jq_past_its_memory_answers_137_and_perl_its_own_status(fs: AsyncVirtualFileSystem) -> None:
    jq = await _run(fs, "jq", "-n", "[range(10000000)] | length", program_memory_bytes=16 << 20)
    assert (jq.ended.end, jq.answer.status) == (End.memory, 137)
    assert jq.answer.data == {"budget": "program_memory_bytes", "limit": 16 << 20}

    perl = await _run(fs, "perl", "-e", '$x = "a" x (1 << 28); print length $x', program_memory_bytes=64 << 20)
    assert (perl.ended.end, perl.answer.kind, perl.answer.data) == (End.exited, None, None)
    assert perl.answer.status not in (0, 137)


@pytest.mark.slow
@pytest.mark.programs("python")
async def test_pandas_reads_a_csv_within_the_default_budget(fs: AsyncVirtualFileSystem) -> None:
    rows = 100_000
    await put(fs, "/work/rows.csv", "n,name\n" + "".join(f"{n},row {n}\n" for n in range(rows)))
    done = await _run(fs, "python3", "-c", MAKE_AND_SUM)
    assert (done.ended.end, done.answer.status) == (End.exited, 0), done.ended.stderr
    assert done.ended.stdout == f"{rows} {rows * (rows - 1) // 2}\n".encode()
