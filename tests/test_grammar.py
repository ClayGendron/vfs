"""The grammar workers: every way a parse ends names its body and leaves the host and the other bodies whole.

A test reads a state or a count and never a time. Where one needs a worker
that misbehaves, a stand-in speaks the worker's protocol from a few lines of
Python. Where one needs time to pass, the clock and the pool's wait are the
test's own.
"""

from __future__ import annotations

import errno
import math
import re
import signal
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.hostile_bodies import ABORTS, FILLS_THE_HEAP, OVERFLOWS, READS_ON, STALLS, prose
from tests.support.oracles.links import markdown_refs as oracle_refs
from vfs import deadline as deadline_module
from vfs import grammar
from vfs.grammar import (
    DEADLINE_SECONDS,
    HEAP_BYTES,
    READS,
    STACK_BYTES,
    Bounds,
    Fault,
    GrammarPool,
    NoWorker,
    PoolStopped,
    WorkerShortage,
    chunk_request,
    interpreter,
    reference_request,
    start_options,
    worker_command,
)
from vfs.native import EXPECTED_PROTOCOL

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

CHUNK: Final = 2048
ORDINARY: Final = b"def f(x):\n    return x + 1\n\n\n" * 200
ORDINARY_CODE: Final = (ORDINARY, "python")

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGPIPE, no fork and no group signals")

# ---------------------------------------------------------------------------
# Pools, stand-ins and clocks
# ---------------------------------------------------------------------------

_SPEAKS: Final = """\
import os, struct, sys
out, given = sys.stdout.buffer, sys.stdin.buffer
def send(frame):
    out.write(struct.pack("<I", len(frame)) + frame)
    out.flush()
def take():
    return given.read(struct.unpack("<I", given.read(4))[0])
"""
_HELLO: Final = f"send(struct.pack('<II', {EXPECTED_PROTOCOL}, os.getpid()))\n"
NEVER_ANSWERS: Final = _HELLO + "given.read()"
NEVER_SAYS_HELLO: Final = "given.read()"


def stand_in(code: str) -> list[str]:
    """The command of a child that speaks the worker's frames and does *code*."""
    python = interpreter()
    assert python is not None
    return [python, "-I", "-S", "-c", _SPEAKS + code]


def answering(answer: bytes) -> list[str]:
    """The command of a child that gives every request the same *answer*."""
    return stand_in(_HELLO + f"while True:\n    take()\n    send({answer!r})")


@pytest.fixture
def make_pool() -> Iterator[Callable[..., GrammarPool]]:
    """A maker of pools, one lane each unless told otherwise, each ended at teardown."""
    made: list[GrammarPool] = []

    def make(lanes: int = 1, **options: Any) -> GrammarPool:
        made.append(pool := GrammarPool(lanes=lanes, **options))
        return pool

    yield make
    for pool in made:
        pool.close()


class Clock:
    """A clock that stands until the pool's wait, which this replaces, moves it on by the seconds it was asked for.

    It moves only once *flying* says so, and until then the wait is the pool's own.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, pool: GrammarPool, flying: Callable[[], bool]) -> None:
        self.now = 0.0
        self.moves: list[float] = []
        wait = pool._wait

        def step(seconds: float | None) -> None:
            if seconds is None or not flying():
                wait(None)
                return
            self.moves.append(seconds)
            self.now += seconds

        monkeypatch.setattr(deadline_module, "monotonic", lambda: self.now)
        monkeypatch.setattr(pool, "_wait", step)


def child_of(pool: GrammarPool, lane: int = 0) -> subprocess.Popen[bytes]:
    child = pool._lanes[lane].child
    assert child is not None
    return child


def end_worker(pool: GrammarPool) -> None:
    """End the first lane's idle worker and wait until it is gone."""
    child_of(pool).kill()
    child_of(pool).wait()


def in_a_child(code: str) -> subprocess.CompletedProcess[str]:
    """Run *code* in a Python of its own, since a regression there would end the test run."""
    command = [sys.executable, "-W", "ignore", "-c", code]
    return subprocess.run(command, capture_output=True, text=True, check=False)


# ---------------------------------------------------------------------------
# Each way a parse ends
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hostile", "bounds", "why", "starts"),
    [
        pytest.param(ABORTS, Bounds(), "died", 2, id="abort"),
        pytest.param(OVERFLOWS, Bounds(), "died", 2, id="overflow"),
        pytest.param(FILLS_THE_HEAP, Bounds(), "memory", 2, id="memory"),
        pytest.param(READS_ON, Bounds(reads=2_000), "reads", 1, id="reads"),
    ],
)
def test_each_ending_names_its_body(make_pool, hostile, bounds, why, starts) -> None:
    """Guards a fault told of a neighbour, a worker not replaced, and one replaced for a parse that only stopped."""
    pool = make_pool(bounds=bounds)
    before, faulted, after = pool.chunk_spans(
        [ORDINARY_CODE, (hostile.body, hostile.grammar), ORDINARY_CODE], chunk_size=CHUNK
    )
    assert faulted == Fault(why)
    assert before == after and len(before) > 1
    assert (pool.counts.round_trips, pool.counts.started, dict(pool.counts.faults)) == (3, starts, {why: 1})


@pytest.mark.parametrize("ending", ["deadline", "outside"])
def test_a_stalled_worker_that_is_ended_names_its_body(make_pool, monkeypatch, ending: str) -> None:
    """The body is truly in a parse: the clock moves, or the worker is ended, only once it is in flight."""
    pool = make_pool(request_seconds=DEADLINE_SECONDS)
    if ending == "deadline":
        Clock(monkeypatch, pool, lambda: pool.counts.round_trips == 2 and not pool.counts.faults)
    else:
        wait = pool._wait

        def end_it_in_flight(seconds: float | None) -> None:
            if pool.counts.round_trips == 2 and not pool.counts.faults:
                child_of(pool).kill()
            wait(None)

        monkeypatch.setattr(pool, "_wait", end_it_in_flight)
    before, faulted, after = pool.chunk_spans(
        [ORDINARY_CODE, (STALLS.body, STALLS.grammar), ORDINARY_CODE], chunk_size=CHUNK
    )
    assert faulted == Fault("deadline" if ending == "deadline" else "died")
    assert before == after and len(before) > 1
    assert (pool.counts.round_trips, pool.counts.started) == (3, 2)


def test_the_shipped_bounds_reach_a_worker(make_pool) -> None:
    pool = make_pool()
    assert pool.able()
    assert pool._command[-3:] == [str(STACK_BYTES), str(HEAP_BYTES), str(READS)]
    assert (STACK_BYTES, HEAP_BYTES, READS, DEADLINE_SECONDS) == (8 << 20, 256 << 20, 524_288, 10.0)


def test_a_worker_that_died_idle_blames_no_body(make_pool) -> None:
    pool = make_pool()
    [first] = pool.chunk_spans([ORDINARY_CODE], chunk_size=CHUNK)
    end_worker(pool)
    assert pool.chunk_spans([ORDINARY_CODE], chunk_size=CHUNK) == [first]
    assert (pool.counts.started, dict(pool.counts.faults)) == (2, {})


def test_a_worker_that_ends_while_it_is_sent_a_body_names_it(make_pool) -> None:
    pool = make_pool(command=stand_in(_HELLO + "given.read(1)"))
    assert pool.markdown_refs([b"x" * (1 << 20)] * 2) == [Fault("died")] * 2
    assert pool.counts.started == 2


def test_many_lanes_name_every_culprit(make_pool) -> None:
    pool = make_pool(lanes=4)
    bodies = [(ABORTS.body, ABORTS.grammar) if at % 8 == 3 else ORDINARY_CODE for at in range(256)]
    answers = pool.chunk_spans(bodies, chunk_size=CHUNK)
    assert [at for at, answer in enumerate(answers) if answer == Fault("died")] == list(range(3, 256, 8))
    assert all(answer == answers[0] for at, answer in enumerate(answers) if at % 8 != 3)
    assert pool.counts.round_trips == 256
    assert 32 <= pool.counts.started <= 36


def test_a_deadline_ends_a_worker_that_never_answers(make_pool, monkeypatch) -> None:
    """The clock stops at the exact instant, which a deadline that must be past would wait at for ever."""
    pool = make_pool(command=stand_in(NEVER_ANSWERS), request_seconds=10.0)
    clock = Clock(monkeypatch, pool, lambda: pool.counts.round_trips == 1)
    assert pool.markdown_refs([b"[a](b.md)"]) == [Fault("deadline")]
    assert (pool.counts.started, dict(pool.counts.faults)) == (1, {"deadline": 1})
    assert (clock.moves, clock.now) == ([10.0], 10.0)


def test_a_clock_that_stands_ends_nothing(make_pool, monkeypatch) -> None:
    pool = make_pool(lanes=2, request_seconds=1e-9)
    Clock(monkeypatch, pool, lambda: False)
    answers = pool.chunk_spans([ORDINARY_CODE] * 8, chunk_size=CHUNK)
    assert all(answer == answers[0] for answer in answers) and isinstance(answers[0], list)
    assert dict(pool.counts.faults) == {}


# ---------------------------------------------------------------------------
# The count of reads
# ---------------------------------------------------------------------------


def test_a_count_gives_one_answer_whatever_the_order(make_pool) -> None:
    bodies = [ORDINARY_CODE] * 4 + [(READS_ON.body, READS_ON.grammar)] * 2 + [ORDINARY_CODE] * 4
    bodies = [(body + b"\n" * at, grammar_name) for at, (body, grammar_name) in enumerate(bodies)]
    pool = make_pool(bounds=Bounds(reads=2_000))
    forward = pool.chunk_spans(bodies, chunk_size=CHUNK)
    backward = pool.chunk_spans(bodies[::-1], chunk_size=CHUNK)
    assert forward == backward[::-1]
    assert [at for at, answer in enumerate(forward) if answer == Fault("reads")] == [4, 5]


def test_a_stopped_parse_leaves_the_next_body_alone(make_pool) -> None:
    ordinary = (b"local x = 1\n" * 400, "lua")
    pool, fresh = make_pool(bounds=Bounds(reads=2_000)), make_pool()
    stopped, after = pool.chunk_spans([(READS_ON.body, "lua"), ordinary], chunk_size=CHUNK)
    assert stopped == Fault("reads")
    assert [after] == fresh.chunk_spans([ordinary], chunk_size=CHUNK)
    assert pool.counts.started == 1


def test_a_notebooks_cells_share_one_request(make_pool) -> None:
    """Guards a count kept for each part: every cell alone stays under a bound that the forty pass together."""
    pool = make_pool(bounds=Bounds(reads=2_000))
    cells = [(prose(3 * 1024).encode(), "lua")] * 40
    assert all(isinstance(answer, list) for answer in pool.chunk_spans(cells, chunk_size=CHUNK))
    sent = pool.counts.round_trips
    assert pool.ask([chunk_request(cells, CHUNK)]) == [Fault("reads")]
    assert pool.counts.round_trips == sent + 1


# ---------------------------------------------------------------------------
# An answer is checked, and a sound one passes
# ---------------------------------------------------------------------------


def _answer(*places: tuple[int, int], count: int | None = None) -> bytes:
    held = b"".join(struct.pack("<II", *place) for place in places)
    return struct.pack("<BBI", 0, 1, len(places) if count is None else count) + held


_CUT: Final = "aé bcd".encode()


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(_answer((0, 3), (4, 7)), id="a gap"),
        pytest.param(_answer((0, 3), (2, 7)), id="an overlap"),
        pytest.param(_answer((0, 1), (1, 3), (3, 7)), id="two neighbours that fit one chunk"),
        pytest.param(_answer((0, 0), (0, 7)), id="an empty span"),
        pytest.param(_answer((0, 3), (3, 8)), id="past the end"),
        pytest.param(_answer((3, 0)), id="ends before it starts"),
        pytest.param(_answer((0, 2), (2, 7)), id="inside a character"),
        pytest.param(_answer((1, 7)), id="text left out before"),
        pytest.param(_answer((0, 3), (3, 6)), id="text left out after"),
        pytest.param(_answer(), id="no spans for text"),
        pytest.param(_answer((0, 7), count=2), id="fewer rows than counted"),
        pytest.param(_answer((0, 7)) + b"\0", id="more than was counted"),
        pytest.param(b"", id="nothing"),
        pytest.param(b"\x07", id="no such status"),
    ],
)
def test_an_answer_that_does_not_cut_the_body_is_garbled(make_pool, answer: bytes) -> None:
    pool = make_pool(command=answering(answer))
    assert pool.chunk_spans([(_CUT, "python")] * 2, chunk_size=3) == [Fault("garbled")] * 2
    assert (pool.counts.started, dict(pool.counts.faults)) == (2, {"garbled": 2})


def test_the_sound_form_of_a_stand_ins_answer_passes(make_pool) -> None:
    pool = make_pool(command=answering(_answer((0, 3), (3, 7))))
    assert pool.chunk_spans([(_CUT, "python")], chunk_size=3) == [[(0, 3, 1, 1, False), (3, 7, 1, 1, True)]]


def test_references_out_of_order_are_garbled(make_pool) -> None:
    pool = make_pool(command=answering(_answer((3, 4), (0, 1))))
    assert pool.markdown_refs([b"a/b/c"]) == [Fault("garbled")]


def test_an_import_outside_its_statement_is_garbled(make_pool) -> None:
    row = struct.pack("<IIBIIIII", 0, 8, 1, 0, 1, 1, 8, 9)
    pool = make_pool(command=answering(_answer(count=1) + row))
    assert pool.python_imports([b"import a\nb"]) == [Fault("garbled")]


def test_an_answer_over_its_cap_is_refused_before_it_is_read(make_pool) -> None:
    """The stand-in states a length one past the cap and sends no byte of it, so a host that read on would hang."""
    cap = reference_request(b"a/b").answer_cap
    assert cap == 9 + 5 + 8 * 3
    says = f"take()\nout.write(struct.pack('<I', {cap + 1}))\nout.flush()\ngiven.read()"
    pool = make_pool(command=stand_in(_HELLO + says))
    assert pool.markdown_refs([b"a/b"]) == [Fault("garbled")]


@pytest.mark.parametrize(
    ("text", "language"),
    [
        pytest.param("\ufeff" + "x = 1\n" * 600, "python", id="a byte order mark"),
        pytest.param("\\\n" + "int x;\n" * 600, "c", id="a continued line first"),
        pytest.param("\u200b" + "let x = 1;\n" * 600, "javascript", id="a zero-width space first"),
        pytest.param(" \n" * 3_000, "json", id="white space"),
        pytest.param("a: 1\n%b\nc: 2\n" + "d: 3\n" * 600, "yaml", id="a tree that ends early"),
    ],
)
def test_a_sound_answer_is_never_garbled(make_pool, text: str, language: str) -> None:
    """Each body is cut whole: what no span holds is white space or a byte order mark."""
    pool = make_pool()
    [spans] = pool.chunk_spans([(text.encode(), language)], chunk_size=CHUNK)
    assert dict(pool.counts.faults) == {}
    held = b"".join(text.encode()[span.start : span.end] for span in spans).decode()
    assert text.replace(held, "", 1).strip("\ufeff \n") == ""


def test_an_answer_carries_no_text(make_pool) -> None:
    text = "`/` " * (16 * 1024)
    asked = reference_request(text.encode())
    lengths: list[int] = []

    def rows(answer: bytes) -> Any:
        lengths.append(len(answer))
        return asked.rows(answer)

    [refs] = make_pool().ask([grammar.Request(asked.operation, asked.parts, asked.chunk_size, rows)])
    assert lengths == [6 + 8 * 16 * 1024]
    assert refs == oracle_refs(text)
    assert len({id(ref.context) for ref in refs}) == 1


# The nesting depth the Markdown block scanner can save its state for is 254 open blocks; each body here opens more.
DEEP_MARKDOWN: Final = {"quotes-300": "> " * 300, "quotes-2000": "> " * 2000, "lists-2000": "- " * 2000}


class TestMarkdownNesting:
    """A body nested past the scanner's cap parses, and its worker lives."""

    @pytest.mark.parametrize("name", sorted(DEEP_MARKDOWN))
    def test_deep_nesting_ends_no_worker(self, make_pool, name: str) -> None:
        pool = make_pool()
        body = f"{DEEP_MARKDOWN[name]}[l](a.md)\n".encode()
        [refs], [spans] = pool.markdown_refs([body]), pool.chunk_spans([(body, "markdown")], chunk_size=64)
        assert [ref.dest for ref in refs] == ["a.md"]
        assert (spans[0].start, spans[-1].end) == (0, len(body))
        assert (pool.counts.started, dict(pool.counts.faults)) == (1, {})


DEEP_PYTHON: Final = {
    "blocks-2000": (
        "import first\n" + "".join(" " * depth + "if x:\n" for depth in range(2000)) + " " * 2000 + "import deep\n",
        ["first", "deep"],
    ),
    "parens-10000": ("import first\nx = " + "(" * 10000 + "1" + ")" * 10000 + "\nimport last\n", ["first", "last"]),
}


class TestPythonNesting:
    """A deeply nested Python body parses, and its worker lives."""

    @pytest.mark.parametrize("name", sorted(DEEP_PYTHON))
    def test_deep_nesting_ends_no_worker(self, make_pool, name: str) -> None:
        pool = make_pool()
        body, expected = DEEP_PYTHON[name]
        [rows] = pool.python_imports([body.encode()])
        assert [row.modules[0] for row in rows] == expected
        assert (pool.counts.started, dict(pool.counts.faults)) == (1, {})


def test_a_grammar_the_engine_does_not_know_has_no_rows_and_no_fault(make_pool) -> None:
    pool = make_pool()
    unknown, known = pool.chunk_spans([(ORDINARY, "no_such_grammar"), ORDINARY_CODE], chunk_size=CHUNK)
    assert unknown is None and known is not None
    assert dict(pool.counts.faults) == {}


# ---------------------------------------------------------------------------
# A call's seconds
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("passes_at", "first", "sent"), [(2, 1, 2), (1, 2, 2), (1, 1, 1), (6, 1, 5)])
def test_a_spent_slice_hands_out_no_body(make_pool, monkeypatch, passes_at: int, first: int, sent: int) -> None:
    """The clock passes the call's second once *passes_at* bodies are sent; the first entry's requests go out anyway."""
    pool = make_pool()
    assert pool.able()
    monkeypatch.setattr(deadline_module, "monotonic", lambda: 0.0 if pool.counts.round_trips < passes_at else 5.0)
    answers = pool.ask([reference_request(b"[a](b.md)")] * 5, seconds=1.0, first=first)
    assert answers == [[("b.md", "[a](b.md)")]] * sent + [None] * (5 - sent)
    assert pool.counts.round_trips == sent


def test_nothing_asked_starts_nothing(make_pool) -> None:
    pool = make_pool()
    assert pool.ask([]) == []
    assert pool.counts.started == 0


# ---------------------------------------------------------------------------
# The Python a worker runs on
# ---------------------------------------------------------------------------


def _program(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    path.chmod(0o755)
    return path


@pytest.fixture
def host_python(monkeypatch, tmp_path) -> Callable[..., None]:
    """Set what this host says of itself: its platform, its programs, and the directory its Python stands in."""

    def say(*, platform: str = "linux", executable: Path | None = None, base: Path | None = None) -> None:
        monkeypatch.setattr(sys, "platform", platform)
        monkeypatch.setattr(sys, "executable", str(executable) if executable else None)
        monkeypatch.setattr(sys, "_base_executable", str(base) if base else None, raising=False)
        monkeypatch.setattr(sys, "base_exec_prefix", str(tmp_path / "prefix"))

    return say


@pytest.mark.parametrize("host", ["frozen", "embedded", "a directory", "nothing named"])
def test_no_interpreter_starts_nothing(make_pool, monkeypatch, tmp_path, host_python, host: str) -> None:
    """Guards an application started again by its own index pass."""
    programs = {"frozen": _program(tmp_path / "python3"), "embedded": _program(tmp_path / "uwsgi")}
    (tmp_path / "held" / "python").mkdir(parents=True)
    programs["a directory"] = tmp_path / "held" / "python"
    host_python(executable=programs.get(host))
    monkeypatch.setattr(sys, "frozen", host == "frozen", raising=False)
    assert interpreter() is None
    pool = make_pool()
    assert pool.markdown_refs([b"[a](b.md)"] * 2) == [NoWorker(pool.refusal)] * 2
    assert "Python" in pool.refusal and pool.counts.started == 0
    assert not pool.able()


def test_an_embedding_host_takes_the_python_beside_its_library(tmp_path, host_python) -> None:
    host_python(executable=_program(tmp_path / "uwsgi"))
    beside = _program(tmp_path / "prefix" / "bin" / f"python{sys.version_info[0]}.{sys.version_info[1]}")
    assert interpreter() == str(beside)


def test_windows_takes_the_console_python(tmp_path, host_python) -> None:
    """The base executable goes before the launcher, and a windowed program is answered by the console one beside it."""
    launcher, console = _program(tmp_path / "venv" / "python.exe"), _program(tmp_path / "base" / "python.exe")
    host_python(platform="win32", executable=launcher, base=_program(tmp_path / "base" / "PythonW.exe"))
    assert interpreter() == str(console)
    freed = _program(tmp_path / "base" / "python3.13t.exe")
    host_python(platform="win32", executable=launcher, base=tmp_path / "base" / "pythonw3.13t.exe")
    assert interpreter() == str(freed)
    host_python(platform="win32", base=tmp_path / "gone" / "python.exe")
    assert interpreter() is None
    beside = _program(tmp_path / "prefix" / "python.exe")
    assert interpreter() == str(beside)


@pytest.mark.parametrize(("platform", "flags"), [("linux", 0), ("darwin", 0), ("win32", 0x08000000)])
def test_the_start_options_of_each_platform(monkeypatch, platform: str, flags: int) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    assert start_options() == {
        "stderr": subprocess.DEVNULL,
        "cwd": str(Path(grammar.extension().__file__).parent),
        "creationflags": flags,
    }


def test_the_worker_is_the_direct_child(make_pool) -> None:
    """The process id a worker says is the one its host holds, so ending the child ends the worker."""
    pool = make_pool()
    assert pool.able()
    pipe = subprocess.PIPE
    with subprocess.Popen(pool._command, stdin=pipe, stdout=pipe, **start_options()) as child:
        assert child.stdout is not None
        assert struct.unpack("<III", child.stdout.read(12)) == (8, EXPECTED_PROTOCOL, child.pid)


def test_the_stack_is_the_stated_one(make_pool) -> None:
    """Comments nested 30,720 deep parse on the stated stack, and end a worker given a stack of 256 KiB.

    So the size a worker is given is the size its parse has. What a level takes is the compiler's to choose, and
    256 KiB is under nine bytes a level. An ordinary body parses on it first, so the fault is the nesting's.
    """
    levels = 30 * 1024
    body = ("(*" * levels + "*)" * levels + "\nlet x = 1\n").encode()
    [spans] = make_pool().chunk_spans([(body, "ocaml")], chunk_size=CHUNK)
    assert isinstance(spans, list)
    small = make_pool(bounds=Bounds(stack=256 << 10))
    ordinary, nested = small.chunk_spans([(b"let x = 1\n" * 400, "ocaml"), (body, "ocaml")], chunk_size=CHUNK)
    assert isinstance(ordinary, list) and nested == Fault("died")


@posix_only
def test_a_worker_leaves_no_core_file(tmp_path) -> None:
    """The bootstrap loads a file that says its limit where the extension would be."""
    file = tmp_path / "says.py"
    file.write_text(
        "import resource\ndef grammar_worker(*_bounds):\n    print(resource.getrlimit(resource.RLIMIT_CORE))\n"
    )
    python = interpreter()
    assert python is not None
    command = [
        str(file) if part == str(grammar._extension_file()) else part for part in worker_command(python, Bounds())
    ]
    ran = subprocess.run(command, capture_output=True, text=True, check=False)
    assert (ran.returncode, ran.stdout.strip()) == (0, "(0, 0)"), ran.stderr


# ---------------------------------------------------------------------------
# A worker that cannot be started
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "hello",
    [
        pytest.param(f"send(struct.pack('<II', {EXPECTED_PROTOCOL + 1}, os.getpid()))", id="another protocol"),
        pytest.param(f"send(struct.pack('<II', {EXPECTED_PROTOCOL}, os.getpid() + 1))", id="another process"),
    ],
)
def test_a_worker_of_another_protocol_is_refused(make_pool, hello: str) -> None:
    pool = make_pool(command=stand_in(hello + "\ngiven.read()"))
    assert pool.markdown_refs([b"[a](b.md)"]) == [NoWorker(pool.refusal)]
    assert "another version" in pool.refusal
    assert (pool.counts.started, pool.counts.round_trips) == (1, 0)


def test_a_worker_that_ends_before_its_hello_is_refused(make_pool) -> None:
    pool = make_pool(command=stand_in(""))
    assert pool.markdown_refs([b"[a](b.md)"]) == [NoWorker(pool.refusal)]
    assert "ended before it answered" in pool.refusal
    assert (pool.counts.started, pool.counts.round_trips) == (1, 0)


# One errno stands for the rest, which are looked up for the text alone.
CANNOT: Final = ["EAGAIN", "interpreter", "hello", "thread"]


def _prevent_starts(monkeypatch: pytest.MonkeyPatch, pool: GrammarPool, cause: str) -> list[int]:
    """Make every start from now on fail for *cause*, and answer a list that grows with each one tried."""
    tried: list[int] = []

    def refuse(*_args: object, **_options: object) -> None:
        tried.append(1)
        if cause in ("interpreter", "thread"):
            raise RuntimeError("the interpreter is ending, or the system has no thread")
        raise OSError(getattr(errno, cause), "a message that names /a/path")

    def waits_for_hello() -> bool:
        if pool.counts.started > before:
            tried.append(1)
        return bool(tried)

    if cause == "hello":
        pool._command = stand_in(NEVER_SAYS_HELLO)
        before = pool.counts.started
        Clock(monkeypatch, pool, waits_for_hello)
    elif cause == "thread":
        monkeypatch.setattr(threading.Thread, "start", refuse)
    else:
        monkeypatch.setattr(subprocess, "Popen", refuse)
    return tried


@pytest.mark.parametrize("cause", CANNOT)
def test_a_pool_that_never_had_a_worker_answers_none(make_pool, monkeypatch, cause: str) -> None:
    """Every failure to start the first worker is one of a host that has none, and it is tried once."""
    pool = make_pool(lanes=3, request_seconds=10.0)
    tried = _prevent_starts(monkeypatch, pool, cause)
    assert pool.markdown_refs([b"[a](b.md)"] * 3) == [NoWorker(pool.refusal)] * 3
    assert pool.markdown_refs([b"[a](b.md)"]) == [NoWorker(pool.refusal)]
    assert len(tried) == 1
    assert "/" not in pool.refusal and re.match(r"(a worker process|the system started no) ", pool.refusal)


@pytest.mark.parametrize("cause", CANNOT)
def test_a_pool_that_had_a_worker_raises_a_shortage(make_pool, monkeypatch, cause: str) -> None:
    pool = make_pool(request_seconds=10.0)
    assert pool.markdown_refs([b"[a](b.md)"]) == [[("b.md", "[a](b.md)")]]
    end_worker(pool)
    _prevent_starts(monkeypatch, pool, cause)
    with pytest.raises(WorkerShortage):
        pool.markdown_refs([b"[a](b.md)"])
    assert pool.refusal is None


def test_a_lane_that_cannot_start_leaves_the_pool_narrower(make_pool, monkeypatch) -> None:
    pool = make_pool(lanes=3)
    assert pool.able()
    tried = _prevent_starts(monkeypatch, pool, "EAGAIN")
    for _ in range(2):
        assert pool.markdown_refs([b"[a](b.md)"] * 40) == [[("b.md", "[a](b.md)")]] * 40
    assert pool.counts.started == 1
    assert len(tried) <= 2


# ---------------------------------------------------------------------------
# The life of a pool
# ---------------------------------------------------------------------------


def test_a_worker_holds_no_directory_of_the_caller(make_pool, monkeypatch, tmp_path) -> None:
    held = tmp_path / "held"
    held.mkdir()
    monkeypatch.chdir(held)
    pool = make_pool()
    assert pool.able()
    monkeypatch.chdir(tmp_path)
    held.rmdir()
    assert not held.exists()


def test_closing_leaves_no_process_and_no_thread() -> None:
    before = threading.active_count()
    pool = GrammarPool(lanes=4)
    pool.chunk_spans([ORDINARY_CODE] * 16, chunk_size=CHUNK)
    children = [lane.child for lane in pool._lanes if lane.child is not None]
    assert children and all(child.returncode is None for child in children)
    pool.close()
    assert all(child.returncode is not None for child in children)
    assert threading.active_count() == before


def _stopped_by(pool: GrammarPool, when: threading.Event) -> threading.Thread:
    """A thread that stops *pool* once *when* is set."""

    def stop() -> None:
        when.wait()
        pool.stop()

    thread = threading.Thread(target=stop)
    thread.start()
    return thread


def test_a_stop_ends_an_ask_that_waits(make_pool, monkeypatch) -> None:
    pool, flying = make_pool(command=stand_in(NEVER_ANSWERS)), threading.Event()
    wait = pool._wait

    def note(seconds: float | None) -> None:
        if pool.counts.round_trips:
            flying.set()
        wait(seconds)

    monkeypatch.setattr(pool, "_wait", note)
    stopper = _stopped_by(pool, flying)
    with pytest.raises(PoolStopped):
        pool.markdown_refs([b"[a](b.md)"] * 3)
    stopper.join()
    assert (pool.counts.started, pool.counts.round_trips) == (1, 1)
    with pytest.raises(PoolStopped):
        pool.able()


def test_a_stop_that_meets_a_start_ends_the_new_worker(make_pool, monkeypatch) -> None:
    """The stop comes after the system made the process and before the lane has told the pool of it."""
    pool = make_pool()
    started: list[Any] = []
    popen = subprocess.Popen

    def hold(*args: Any, **options: Any) -> Any:
        started.append(child := popen(*args, **options))
        pool.stop()
        return child

    monkeypatch.setattr(subprocess, "Popen", hold)
    with pytest.raises(PoolStopped):
        pool.markdown_refs([b"[a](b.md)"])
    assert len(started) == 1 and started[0].returncode is not None
    assert pool.counts.round_trips == 0


def test_a_stop_ends_a_worker_that_has_not_said_hello(make_pool, monkeypatch) -> None:
    """Guards a host that ends while its first worker starts, told as a host that can start none."""
    pool = make_pool(command=stand_in(NEVER_SAYS_HELLO))
    wait = pool._wait

    def stop_it_starting(seconds: float | None) -> None:
        if pool.counts.started:
            pool.stop()
        wait(None)

    monkeypatch.setattr(pool, "_wait", stop_it_starting)
    with pytest.raises(PoolStopped):
        pool.able()
    assert pool.refusal is None


def test_a_stop_between_two_bodies_sends_no_other(make_pool, monkeypatch) -> None:
    pool = make_pool()
    answered = pool._answered

    def then_stop(*args: Any) -> Any:
        rows = answered(*args)
        pool.stop()
        return rows

    monkeypatch.setattr(pool, "_answered", then_stop)
    with pytest.raises(PoolStopped):
        pool.markdown_refs([b"[a](b.md)"] * 3)
    assert pool.counts.round_trips == 1


def test_a_defect_in_a_lane_reaches_the_caller(make_pool) -> None:
    """Guards an error of the host's own code read as a shortage of workers, which a caller would retry for ever."""

    def broken(answer: bytes) -> None:
        raise LookupError(len(answer))

    asked = reference_request(b"[a](b.md)")
    with pytest.raises(LookupError):
        make_pool().ask([grammar.Request(asked.operation, asked.parts, asked.chunk_size, broken)])


def test_a_lane_that_fails_in_mid_answer_starts_the_next_body_afresh(make_pool, monkeypatch) -> None:
    """Guards the rest of one body's answer being read as the answer of the next."""
    pool = make_pool()
    assert pool.able()

    def starved(*_args: Any) -> bytes:
        raise MemoryError

    with monkeypatch.context() as patch:
        patch.setattr(grammar, "_exactly", starved)
        with pytest.raises(MemoryError):
            pool.markdown_refs([b"[a](b.md)"])
    assert pool.markdown_refs([b"plain words, no link"]) == [[]]
    assert pool.counts.started == 2


def test_an_answer_that_comes_as_its_deadline_passes_is_dropped(make_pool, monkeypatch) -> None:
    """The host has ended that worker already, so the next body must not be sent to it."""
    pool = make_pool()
    [first] = pool.markdown_refs([b"[a](b.md)"])
    exchange = grammar._exchange

    def too_late(*args: Any) -> bytes | None:
        answer = exchange(*args)
        pool._lanes[0].late = True
        return answer

    with monkeypatch.context() as patch:
        patch.setattr(grammar, "_exchange", too_late)
        assert pool.markdown_refs([b"[a](b.md)"]) == [Fault("deadline")]
    assert pool.markdown_refs([b"[a](b.md)"]) == [first]
    assert (pool.counts.started, dict(pool.counts.faults)) == (2, {"deadline": 1})


def test_a_body_longer_than_a_frame_can_hold_is_never_sent(make_pool, monkeypatch) -> None:
    """Guards a length that does not fit its four bytes; the limit is put low so the test needs no such body."""
    monkeypatch.setattr(grammar, "MAX_BODY_BYTES", 100)
    pool = make_pool()
    short, over, parted = b"[a](b.md)", b"x" * 101, ((b"x" * 51, "python"), (b"x" * 51, "python"))
    [first, refused, last] = pool.markdown_refs([short, over, short])
    assert first == last and isinstance(first, list) and refused == Fault("reads")
    assert pool.ask([chunk_request(parted, CHUNK)]) == [Fault("reads")]
    assert (pool.counts.round_trips, pool.counts.started, dict(pool.counts.faults)) == (2, 1, {"reads": 2})


def test_an_interrupted_wait_stops_the_pool_and_joins_its_threads(make_pool, monkeypatch) -> None:
    """The interrupt comes with a body in flight that no worker answers, so only the stop can end its thread."""
    before = threading.active_count()
    pool = make_pool(command=stand_in(NEVER_ANSWERS), request_seconds=math.inf)
    assert pool.able()
    wait = pool._wait

    def interrupt(seconds: float | None) -> None:
        if pool.counts.round_trips:
            raise KeyboardInterrupt
        wait(seconds)

    monkeypatch.setattr(pool, "_wait", interrupt)
    with pytest.raises(KeyboardInterrupt):
        pool.markdown_refs([b"[a](b.md)"])
    assert (pool.counts.round_trips, threading.active_count()) == (1, before)


# ---------------------------------------------------------------------------
# A host that dies, forks, or is sent a signal
# ---------------------------------------------------------------------------

# The worker shares the host's stderr, so the pipe the test reads ends only when both are gone. A word is one write,
# since a print can be two and the words of two processes then mix.
_HOST: Final = """
import os, sys, threading
from vfs import grammar
options = grammar.start_options
grammar.start_options = lambda: {{**options(), "stderr": None}}
pool = grammar.GrammarPool(lanes=1, bounds=grammar.Bounds(reads=1 << 40), request_seconds=1e9)
wait = pool._wait
def flying(seconds):
    if pool.counts.round_trips:
        {then}
        os.write(1, b"flying\\n")
    wait(None)
pool._wait = flying
stall = b"It's not the ledger. " * 100_000
pool.chunk_spans([(stall, "lua")], chunk_size=2048)
"""


def _killed_in_flight(then: str) -> subprocess.Popen[bytes]:
    """A host killed in the middle of a parse of minutes, after it did *then*."""
    command = [sys.executable, "-W", "ignore", "-c", _HOST.format(then=then)]
    host = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert host.stdout is not None
    said = host.stdout.readline().strip()
    host.kill()
    host.wait()
    assert said == b"flying"
    return host


def test_a_worker_ends_with_its_host() -> None:
    """The read of the pipe blocks until every process that holds it has gone, the worker among them."""
    with _killed_in_flight("pass") as host:
        assert host.stderr is not None
        assert host.stderr.read() == b""


@posix_only
def test_a_forked_child_does_not_keep_a_worker() -> None:
    """The forked child lives on until the test closes its stdin, and it holds no copy of the worker's pipes."""
    forks = "if os.fork() == 0: os.close(2); os.write(1, b'forked\\n'); os.read(0, 1); os._exit(0)"
    command = [sys.executable, "-W", "ignore", "-c", _HOST.format(then=forks)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as host:
        assert host.stdout is not None and host.stderr is not None
        said = [host.stdout.readline().strip() for _line in range(2)]
        host.kill()
        assert (sorted(said), host.stderr.read()) == ([b"flying", b"forked"], b"")


@posix_only
def test_a_dead_worker_raises_no_sigpipe() -> None:
    """The host's SIGPIPE is at its default, as where an application embeds Python, and the worker ends mid-write."""
    leaves = stand_in(_HELLO + "given.read(1)")
    ran = in_a_child(
        "import signal\n"
        "from vfs.grammar import GrammarPool\n"
        "signal.signal(signal.SIGPIPE, signal.SIG_DFL)\n"
        f"pool = GrammarPool(lanes=1, command={leaves!r})\n"
        "print(pool.markdown_refs([b'x' * (1 << 20)]))\n"
        "pool.close()\n"
    )
    assert (ran.returncode, ran.stdout.strip()) == (0, "[Fault(why='died')]"), ran.stderr


@posix_only
@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_a_darwin_pipe_is_told_to_raise_no_sigpipe(make_pool, monkeypatch, platform: str) -> None:
    """Darwin signals the process and not the thread that wrote, so there the pipe is told, before its first body."""
    told: list[tuple[int, int, int]] = []
    pool = make_pool()

    def record(descriptor: int, command: int, value: int) -> None:
        assert pool.counts.round_trips == 0
        told.append((descriptor, command, value))

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr("vfs.grammar.fcntl.fcntl", record)
    assert isinstance(pool.markdown_refs([b"[a](b.md)"])[0], list)
    stdin = child_of(pool).stdin
    assert stdin is not None
    assert told == ([(stdin.fileno(), 73, 1)] if platform == "darwin" else [])


@posix_only
def test_a_signal_to_the_group_ends_no_worker(make_pool) -> None:
    pool = make_pool()
    [first] = pool.markdown_refs([b"[a](b.md)"])
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        child_of(pool).send_signal(getattr(signal, name))
    assert pool.markdown_refs([b"[a](b.md)"]) == [first]
    assert pool.counts.started == 1
