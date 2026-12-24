"""The grammar workers: every parse of text a caller wrote runs in a child process that may die.

A grammar's scanner and the parser's core are C code. A fault of theirs
ends the process it happens in, and with it the work of every caller. So
vfs never parses in the process that imports it. A **worker** is a child
Python that loads the engine's extension by its file and nothing else of
vfs. It takes one body at a time, answers with the places of what it found,
and holds nothing that is lost when it ends. The host is the process that
imports vfs, and there is no setting that parses in the host.

A :class:`GrammarPool` is the host's side. It drives at most
:data:`GRAMMAR_LANES` workers, each on a thread of its own, over blocking
pipes, so it needs no event loop and works beside any.

    pool = GrammarPool()
    try:
        [refs] = pool.markdown_refs([b"See [the spec](spec.md)."])
    finally:
        pool.stop()
        pool.close()

**The answers.** A body has its rows, or a :class:`Fault` that says why it
has none, or :class:`NoWorker` where this host can start no worker at all.
The culprit of a death is the body that was in the worker. It is never sent
again. A worker is not believed: an answer holds places and no text, and
the engine checks each against the host's own copy of the body.

**Four bounds** hold a parse, and each is seen where it is kept.

- The stack of the parsing thread, :data:`STACK_BYTES`. An overflow ends
  the worker, and the fault is ``died``.
- The live heap of the parser, :data:`HEAP_BYTES`. Past it the worker ends
  itself, and the fault is ``memory``. The count leaves out Python's own
  heap in the worker, the copies of the body and its places, and memory a
  scanner takes past the parser's allocator, so a worker's peak was
  measured at 351 MB.
- The reads of the lexer, :data:`READS`, counted for the whole request.
  Past them the parse stops, the worker lives, and the fault is ``reads``.
  This bound gives a file one answer on every machine. It does not see a
  scanner that loops inside one call.
- The time one request takes, :data:`DEADLINE_SECONDS`, kept by the host.
  Past it the host ends the worker, and the fault is ``deadline``. It is
  the backstop for what the counts do not see.

**The life of a pool** is one index pass. A lane starts its worker when it
is about to take a body, so a pass with nothing to parse starts none.
:meth:`GrammarPool.stop` ends every worker and never blocks, and
:meth:`GrammarPool.close` waits until they are gone. A host that dies
closes the pipes, and that ends the workers.

**What a worker does not do.** It contains a fault and is no sandbox: it
runs as the host's user, with the host's files, network and environment. A
body can also be faulted for a cause that is not its own. A machine so
loaded that the deadline passes, a host paused for longer than the
deadline, and a worker ended from outside each look like the body's fault.
"""

from __future__ import annotations

import errno
import math
import os
import re
import signal
import struct
import subprocess
import sys
import threading
import weakref
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Generic, Literal, NamedTuple, TypedDict, TypeVar

from vfs.deadline import Deadline
from vfs.native import EXPECTED_PROTOCOL, extension

if sys.platform != "win32":
    import fcntl

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import IO

T = TypeVar("T")

GRAMMAR_LANES: Final = 4
"""The most workers one pool drives, fewer on a machine with fewer cores.

It is a ceiling on processes and no cap on a corpus. The largest peak of a
worker over the hostile bodies tried was 351 MB, so four hold 1.4 GB at
worst, and after 40 MB of ordinary files a worker kept 172 MB. Four split
about 4,000 files of 4 KB a second, and the nightly batch brings 50 a
second. A deployment that measures a rebuild of every file as too slow, on
a machine with the cores and the memory, is the reason to raise it. The
ceiling is a pool's: a host that runs passes on several file systems side
by side multiplies it.
"""

STACK_BYTES: Final = 8 << 20
"""The stack of a worker's parsing thread.

It is stated because a main thread has 8 MB on Linux and macOS, and 1 MB on
Windows.
"""

HEAP_BYTES: Final = 256 << 20
"""The most live heap the parser may hold. An ordinary file held 141 MB at most."""

READS: Final = 1 << 19
"""The most reads of 1 KB the lexer may make in one request. An ordinary file made 377,615 at most."""

DEADLINE_SECONDS: Final = 10.0
"""The most seconds one request, or a worker's start, may take.

It is longer than :data:`READS` takes to act, so the clock does not decide
what the count should. It lets the slowest ordinary file of 41,329 finish
with 8 other busy processes on four cores.
"""

MAX_BODY_BYTES: Final = 1 << 31
"""The most text one request may carry, well inside the four bytes that hold a frame's length.

A longer one is never sent and has the fault ``reads``, since it is over
what :data:`READS` lets any parse read.
"""

BOOTSTRAP: Final = """\
import sys, _signal as s
for name in ("SIGINT", "SIGTERM", "SIGHUP"):
    if hasattr(s, name):
        s.signal(getattr(s, name), s.SIG_IGN)
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
except ImportError:
    import msvcrt as m
    m.SetErrorMode(m.SEM_FAILCRITICALERRORS | m.SEM_NOGPFAULTERRORBOX | m.SEM_NOOPENFILEERRORBOX)
from importlib.util import module_from_spec, spec_from_file_location
spec = spec_from_file_location("_native", sys.argv[1])
native = module_from_spec(spec)
spec.loader.exec_module(native)
native.grammar_worker(*map(int, sys.argv[2:]))
"""
"""What a worker's Python runs.

A signal sent to the host's whole group does not end it, a death leaves no
core file and raises no dialog, and the extension is loaded by its file, so
no directory joins the import path.
"""

# The answer of a parse that stopped at its count of reads.
_STOPPED: Final = b"\x02"

# Windows' own number, which its subprocess module alone names.
_CREATE_NO_WINDOW: Final = 0x08000000

# Darwin's ``F_SETNOSIGPIPE``, for a Python whose fcntl module does not name it.
_SET_NO_SIGPIPE: Final = 73

_PLAIN_PYTHON: Final = r"python(w?)([0-9.]*t?)(\.exe)?"

Why = Literal["died", "memory", "reads", "deadline", "garbled"]


# ---------------------------------------------------------------------------
# What a body is asked, and what it is answered
# ---------------------------------------------------------------------------


class SpanRow(NamedTuple):
    """One chunk span: byte offsets into the body, lines counted from 1, and whether it is over one chunk."""

    start: int
    end: int
    line_start: int
    line_end: int
    oversized: bool


class ReferenceRow(NamedTuple):
    """One Markdown reference: its destination as written, and the line it stands on folded to one bounded line."""

    dest: str
    context: str


class ImportRow(NamedTuple):
    """One Python import statement: module paths, imported names, leading dots, and the statement folded."""

    modules: list[str]
    names: list[str]
    level: int
    context: str


class Fault(NamedTuple):
    """Why one body has no rows: how its parse ended.

    ``died`` is a worker that ended, by an abort, a stack overflow or a kill
    from outside. ``memory`` and ``reads`` are the parser's two counts,
    ``deadline`` is the host's clock, and ``garbled`` is an answer that does
    not fit the body. Where the host reaps every child itself, a ``memory``
    is told as ``died``.
    """

    why: Why


class NoWorker(NamedTuple):
    """This host can start no worker, and *reason* says why in words that hold no path."""

    reason: str


class WorkerShortage(RuntimeError):  # noqa: N818 - it names the state the pool is in
    """A pool that had a worker can start no other, so what was asked is unanswered and may be asked again."""


class PoolStopped(RuntimeError):  # noqa: N818 - it names the state the pool is in
    """The pool was stopped while it was asked, or before."""


@dataclass(frozen=True, slots=True)
class Request(Generic[T]):
    """One body's question: the operation, the text by part with its grammar, and how an answer becomes rows.

    Build one with :func:`chunk_request`, :func:`reference_request` or
    :func:`import_request`.
    """

    operation: bytes
    parts: tuple[tuple[str, bytes], ...]
    chunk_size: int
    rows: Callable[[bytes], T | None]

    @property
    def frame(self) -> bytes:
        """The request as the worker reads it, its length first."""
        pieces = [struct.pack("<cII", self.operation, self.chunk_size, len(self.parts))]
        for grammar, text in self.parts:
            name = grammar.encode()
            pieces += [bytes([len(name)]), name, struct.pack("<I", len(text)), text]
        return b"".join([struct.pack("<I", sum(map(len, pieces))), *pieces])

    @property
    def size(self) -> int:
        """The bytes of its text."""
        return sum(len(text) for _grammar, text in self.parts)

    @property
    def answer_cap(self) -> int:
        """The most bytes a sound answer can take.

        Places stand in order, do not overlap and hold a byte each, so a part
        has at most one place of eight bytes for each byte of its text.
        """
        return 9 + 5 * len(self.parts) + 8 * self.size


def chunk_request(parts: Sequence[tuple[bytes, str]], chunk_size: int) -> Request[list[list[SpanRow] | None]]:
    """Ask for the chunk spans of a body, given as ``(text, grammar)`` parts that share one set of bounds.

    A file is one part, and a notebook has one for each cell. The rows are a
    list of spans for each part, ``None`` for a part whose grammar the engine
    does not know.
    """
    texts = [text for text, _grammar in parts]

    def rows(answer: bytes) -> list[list[SpanRow] | None] | None:
        found = extension().cut_spans(texts, answer, chunk_size)
        return found and [None if spans is None else [SpanRow(*span) for span in spans] for spans in found]

    return Request(b"c", tuple((grammar, text) for text, grammar in parts), chunk_size, rows)


def reference_request(body: bytes) -> Request[list[ReferenceRow]]:
    """Ask for the references of a Markdown body, in document order."""

    def rows(answer: bytes) -> list[ReferenceRow] | None:
        found = extension().cut_references(body, answer)
        return found and [ReferenceRow(*row) for row in found]

    return Request(b"r", (("", body),), 0, rows)


def import_request(body: bytes) -> Request[list[ImportRow]]:
    """Ask for the import statements of a Python body, in source order."""

    def rows(answer: bytes) -> list[ImportRow] | None:
        found = extension().cut_imports(body, answer)
        return found and [ImportRow(*row) for row in found]

    return Request(b"i", (("", body),), 0, rows)


# ---------------------------------------------------------------------------
# The Python a worker runs on
# ---------------------------------------------------------------------------


class Bounds(NamedTuple):
    """What a worker holds itself to, in the order of its command line."""

    stack: int = STACK_BYTES
    heap: int = HEAP_BYTES
    reads: int = READS


def interpreter() -> str | None:
    """Return the Python a worker runs on, or ``None`` where this host has none.

    It is a file named as a plain Python that this process may execute, and
    never a host application's own program: an application that embeds
    Python can be what ``sys.executable`` names, and to start that would be
    to start the application again. A frozen application has none. Windows
    takes the Python behind a virtual environment's launcher, and the
    console program beside a windowed one, since a windowed program shows a
    failed assertion in a dialog that waits for a click.
    """
    if getattr(sys, "frozen", False):
        return None
    windows = sys.platform == "win32"
    beside = "python.exe" if windows else f"bin/python{sys.version_info[0]}.{sys.version_info[1]}"
    base = getattr(sys, "_base_executable", None) if windows else None
    for candidate in (base, sys.executable, Path(sys.base_exec_prefix, beside)):
        path = _plain_python(Path(candidate or ""))
        if path is not None and path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def worker_command(python: str, bounds: Bounds) -> list[str]:
    """Return the command line of a worker on *python*, the extension's file and the bounds its last arguments."""
    return [python, "-I", "-S", "-c", BOOTSTRAP, str(_extension_file()), *map(str, bounds)]


class StartOptions(TypedDict):
    """The options of a worker's start that one platform or another decides."""

    stderr: int
    cwd: str
    creationflags: int


def start_options() -> StartOptions:
    """Return how a worker is started on this platform, beside its command and its two pipes.

    Its errors go nowhere, its working directory is the extension's own, so
    it holds no directory of a caller open, and on Windows it has no console
    window.
    """
    return {
        "stderr": subprocess.DEVNULL,
        "cwd": str(_extension_file().parent),
        "creationflags": _CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    }


# ---------------------------------------------------------------------------
# The pool
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class PoolCounts:
    """What a pool did, by counts: the bodies sent, the workers started, and the faults by kind."""

    round_trips: int = 0
    started: int = 0
    faults: Counter[Why] = field(default_factory=Counter)


@dataclass(slots=True, eq=False)
class _Lane:
    """One worker's place: its process, the deadline of what it is doing, and whether that passed."""

    child: subprocess.Popen[bytes] | None = None
    deadline: Deadline | None = None
    late: bool = False
    closed: bool = False


class _Work:
    """One call's requests, handed out in order under the pool's lock, and their answers."""

    def __init__(self, requests: Sequence[Request[Any]], seconds: float | None, first: int) -> None:
        self.requests = requests
        self.answers: list[Any] = [None] * len(requests)
        self.next = 0
        self.spent = False
        self._seconds = seconds
        self._first = first
        self._deadline = Deadline.never()

    @property
    def left(self) -> bool:
        """Whether a request waits to be handed out."""
        return self.next < len(self.requests) and not self.spent

    def take(self) -> int | None:
        """The next request's place, or ``None`` where none is left or the call's seconds have passed."""
        if self.left and self.next >= self._first and self._deadline.remaining() == 0.0:
            self.spent = True
        if not self.left:
            return None
        if self.next == 0 and self._seconds is not None:
            self._deadline = Deadline.after(self._seconds)
        self.next += 1
        return self.next - 1


class _CannotStart(Exception):  # noqa: N818 - it carries a reason to the thread that asks
    """No worker was started, and the message is the reason an operator reads."""


class GrammarPool:
    """The workers of one index pass, and the calls that ask them.

    ``lanes`` is how many workers it may drive, :data:`GRAMMAR_LANES` or the
    machine's cores by default, whichever is fewer. ``bounds`` is
    what a worker holds itself to, and ``request_seconds`` replaces
    :data:`DEADLINE_SECONDS`. ``command`` replaces a worker's whole command
    line.

    One call runs at a time, and a second waits for the first. End a pool
    with :meth:`stop` and then :meth:`close`. ``refusal`` is why this pool
    can start no worker, once it has found that out, and ``counts`` is what
    it did.
    """

    def __init__(
        self,
        *,
        lanes: int | None = None,
        bounds: Bounds | None = None,
        request_seconds: float | None = None,
        command: Sequence[str] | None = None,
    ) -> None:
        self.counts = PoolCounts()
        self.refusal: str | None = None
        self._bounds = Bounds() if bounds is None else bounds
        self._seconds = DEADLINE_SECONDS if request_seconds is None else request_seconds
        self._command = None if command is None else list(command)
        self._lanes = [_Lane() for _ in range(lanes or min(GRAMMAR_LANES, os.cpu_count() or 1))]
        self._had_worker = False
        self._stopped = False
        self._running = 0
        self._reason = ""
        self._broken: Exception | None = None
        # The state above is read and written under this lock, and a change to it wakes the watcher.
        self._changed = threading.Condition()
        self._using = threading.Lock()
        _pools.add(self)

    # -- Asking -------------------------------------------------------------

    def chunk_spans(
        self, bodies: Sequence[tuple[bytes, str]], *, chunk_size: int
    ) -> list[list[SpanRow] | Fault | NoWorker | None]:
        """Return the chunk spans of each UTF-8 ``(body, grammar)``, ``None`` where the engine knows no such grammar."""
        answers = self.ask([chunk_request([body], chunk_size) for body in bodies])
        return [answer[0] if isinstance(answer, list) else answer for answer in answers]

    def markdown_refs(self, bodies: Sequence[bytes]) -> list[list[ReferenceRow] | Fault | NoWorker | None]:
        """Return the references of each UTF-8 Markdown body, in document order."""
        return self.ask([reference_request(body) for body in bodies])

    def python_imports(self, bodies: Sequence[bytes]) -> list[list[ImportRow] | Fault | NoWorker | None]:
        """Return the import statements of each UTF-8 Python body, a statement with a syntax error left out.

        One row stands for each ``import``, ``from`` or future-import
        statement at any depth, in source order. Text in a string, a
        docstring or a comment is never one. Paths and names are as
        written, an alias dropped, and are not NFKC-normalised as Python
        normalises them. The grammar accepts a few forms Python refuses,
        such as a dotted name after ``from … import``, so a name may hold
        a dot. A changed body is parsed here and again by the chunker.
        """
        return self.ask([import_request(body) for body in bodies])

    def ask(
        self, requests: Sequence[Request[T]], *, seconds: float | None = None, first: int = 1
    ) -> list[T | Fault | NoWorker | None]:
        """Return each request's rows, or why it has none, in the order asked.

        If ``seconds`` is given, no request is handed out once they have
        passed since the first was, and each one left is answered ``None``.
        The ``first`` requests are handed out whatever the time. A request
        already handed out runs to its own end.

        The call blocks its thread. It raises :class:`WorkerShortage` where
        the pool had a worker and can start no other, and
        :class:`PoolStopped` where the pool is stopped.
        """
        if not requests:
            return []
        with self._using:
            if not self._ready():
                assert self.refusal is not None
                return [NoWorker(self.refusal)] * len(requests)
            work = _Work(requests, seconds, first)
            lanes = [lane for lane in self._lanes if not lane.closed][: len(requests)]
            self._run(lanes, partial(self._drive, work=work))
            if work.left:
                raise WorkerShortage(self._reason)
            return work.answers

    def able(self) -> bool:
        """Return whether this host can start a worker, starting the pool's first one to find out."""
        with self._using:
            return self._ready()

    # -- Ending -------------------------------------------------------------

    def stop(self) -> None:
        """End every worker without waiting for it, and refuse what is asked from now on.

        A call that waits in :meth:`ask` raises :class:`PoolStopped`.
        """
        with self._changed:
            self._stopped = True
            for lane in self._lanes:
                if lane.child is not None:
                    _kill(lane.child)
            self._changed.notify_all()

    def close(self) -> None:
        """Stop the pool and wait until every worker and every thread of it is gone."""
        self.stop()
        with self._using:
            for lane in self._lanes:
                self._reap(lane)

    # -- The thread that asks -------------------------------------------------

    def _ready(self) -> bool:
        """Whether the pool has had a worker; the first one is started alone, so a host with none tries once."""
        if self._stopped:
            raise PoolStopped
        if not self._had_worker and self.refusal is None:
            if self._command is None:
                python = interpreter()
                if python is not None:
                    self._command = worker_command(python, self._bounds)
            if self._command is None:
                self.refusal = "the host has no plain Python to run a worker on"
            else:
                self._run(self._lanes[:1], self._start)
                self.refusal = None if self._had_worker else self._reason
        return self._had_worker

    def _run(self, lanes: Sequence[_Lane], act: Callable[[_Lane], None]) -> None:
        """Run *act* on a thread for each lane, keep their deadlines, and return when all have ended.

        A thread the system will not start leaves the pool narrower for this call.
        """
        threads: list[threading.Thread] = []
        try:
            for lane in lanes:
                thread = threading.Thread(target=self._guarded, args=(lane, act), name="vfs-grammar", daemon=True)
                with self._changed:
                    self._running += 1
                try:
                    thread.start()
                except RuntimeError:
                    with self._changed:
                        self._running -= 1
                    self._reason = "the system started no thread for a worker"
                    break
                threads.append(thread)
            self._watch(lanes)
        except BaseException:
            self.stop()
            raise
        finally:
            for thread in threads:
                thread.join()
        broken, self._broken = self._broken, None
        if broken is not None:
            raise broken
        if self._stopped:
            raise PoolStopped

    def _watch(self, lanes: Sequence[_Lane]) -> None:
        """End each worker whose deadline has passed, until every lane's thread has ended."""
        with self._changed:
            while self._running:
                nearest = None
                for lane in lanes:
                    remaining = None if lane.deadline is None or lane.late else lane.deadline.remaining()
                    # At the instant itself nothing remains and the deadline has not expired, so the time left decides.
                    if remaining == 0.0:
                        lane.late = True
                        assert lane.child is not None
                        _kill(lane.child)
                    elif remaining is not None:
                        nearest = remaining if nearest is None else min(nearest, remaining)
                self._wait(nearest)

    def _wait(self, seconds: float | None) -> None:
        """Wait, with the lock held, until something changes or *seconds* pass; ``None`` waits for a change alone."""
        self._changed.wait(None if seconds == math.inf else seconds)

    # -- A lane's thread --------------------------------------------------------

    def _guarded(self, lane: _Lane, act: Callable[[_Lane], None]) -> None:
        """Run *act*, keeping what it raises for the thread that asks."""
        # A write to a worker that ended is then an error on Linux, where a host left the signal at its default too.
        if hasattr(signal, "pthread_sigmask"):
            signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGPIPE})
        try:
            act(lane)
        except _CannotStart as error:
            lane.closed = True
            self._reason = str(error)
        except PoolStopped:
            self._reap(lane)
        except Exception as error:
            self._broken = error
            with self._changed:
                lane.deadline = None
            # The rest of an answer may still be in the pipe, and the next body must not read it as its own.
            self._reap(lane)
        finally:
            with self._changed:
                self._running -= 1
                self._changed.notify_all()

    def _drive(self, lane: _Lane, *, work: _Work) -> None:
        """Take one request after another and answer each, starting the lane's worker where it has none that lives."""
        while work.left:
            if lane.child is not None and lane.child.poll() is not None:
                self._reap(lane)
            if lane.child is None:
                self._start(lane)
            with self._changed:
                index = work.take()
                if index is None:
                    return
                if work.requests[index].size > MAX_BODY_BYTES:
                    self.counts.faults["reads"] += 1
                    work.answers[index] = Fault("reads")
                    continue
                self._begin(lane)
                self.counts.round_trips += 1
            work.answers[index] = self._answered(lane, work.requests[index])

    def _begin(self, lane: _Lane) -> None:
        """Mint the deadline of what *lane* is about to do and wake the watcher; the lock is held."""
        if self._stopped:
            raise PoolStopped
        lane.deadline, lane.late = Deadline.after(self._seconds), False
        self._changed.notify_all()

    def _answered(self, lane: _Lane, request: Request[Any]) -> Any:
        """The rows of *request*, or its fault; a worker that gave no sound answer is ended."""
        child = lane.child
        assert child is not None
        answer = _exchange(child, request.frame, request.answer_cap)
        # A worker that ended is waited for with its deadline still kept, so one that only closed its pipe is ended.
        status = child.wait() if answer is None else None
        with self._changed:
            lane.deadline = None
            if self._stopped:
                raise PoolStopped
        rows = None if answer is None else request.rows(answer)
        if rows is not None and not lane.late:
            return rows
        why: Why = "garbled"
        if lane.late:
            why = "deadline"
        elif answer is None:
            why = "memory" if status == extension().GRAMMAR_HEAP_STATUS else "died"
        elif answer == _STOPPED:
            why = "reads"
        if why != "reads":
            self._reap(lane)
        with self._changed:
            self.counts.faults[why] += 1
        return Fault(why)

    def _start(self, lane: _Lane) -> None:
        """Start *lane*'s worker and read its hello; raise the reason where none comes."""
        assert self._command is not None
        try:
            child = subprocess.Popen(
                self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, **start_options()
            )
        except (OSError, RuntimeError) as error:
            name = errno.errorcode.get(getattr(error, "errno", None) or 0, type(error).__name__)
            raise _CannotStart(f"the system started no worker process ({name})") from error
        with self._changed:
            lane.child = child
            self.counts.started += 1
            self._begin(lane)
        _raise_no_sigpipe(child)
        hello = _exchange(child, b"", 8)
        with self._changed:
            lane.deadline = None
            if self._stopped:
                raise PoolStopped
        if hello == struct.pack("<II", EXPECTED_PROTOCOL, child.pid):
            self._had_worker = True
            return
        self._reap(lane)
        if lane.late:
            raise _CannotStart("a worker process did not answer in time")
        if hello is None:
            raise _CannotStart("a worker process ended before it answered")
        raise _CannotStart("a worker process answered as another version or another process")

    def _reap(self, lane: _Lane) -> None:
        """End *lane*'s worker, if it has one, and wait until it is gone."""
        child, lane.child = lane.child, None
        if child is None:
            return
        _kill(child)
        for pipe in (child.stdin, child.stdout):
            assert pipe is not None
            pipe.close()
        child.wait()

    def _let_go(self) -> None:  # pragma: no cover - runs only in a forked child; pinned by a subprocess test
        """In a forked child, close the copies of the pipes, so a worker still ends with the host that owns it.

        It takes no lock, since another thread of the parent could have held one at the fork.
        """
        self._changed = threading.Condition()
        self._using = threading.Lock()
        self._stopped = True
        self.refusal = None
        for lane in self._lanes:
            child, lane.child = lane.child, None
            if child is not None:
                # The worker is the parent's child, so this process neither waits for it nor warns of it.
                child.returncode = 0
                for pipe in (child.stdin, child.stdout):
                    if pipe is not None:
                        pipe.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _extension_file() -> Path:
    """The extension this process loaded, so the worker holds the same build."""
    return Path(extension().__file__).absolute()


def _plain_python(path: Path) -> Path | None:
    """*path* where it is named as a plain Python, the console program for a windowed one, else ``None``."""
    named = re.fullmatch(_PLAIN_PYTHON, path.name, re.IGNORECASE if sys.platform in ("win32", "darwin") else 0)
    if named is None:
        return None
    windowed, version, _suffix = named.groups()
    return path.with_name(f"python{version}.exe") if windowed else path


def _kill(child: subprocess.Popen[bytes]) -> None:
    """End *child*; one that is already ending is no error, though Windows may answer as if it were."""
    with suppress(OSError):
        child.kill()


def _raise_no_sigpipe(child: subprocess.Popen[bytes]) -> None:
    """On Darwin, have a write to *child* after it ended be an error and no signal.

    Darwin sends SIGPIPE to the process, where Linux sends it to the thread
    that wrote, so a thread that blocks the signal does not hold it there.
    """
    if sys.platform == "darwin":
        assert child.stdin is not None
        fcntl.fcntl(child.stdin.fileno(), getattr(fcntl, "F_SETNOSIGPIPE", _SET_NO_SIGPIPE), 1)


def _exchange(child: subprocess.Popen[bytes], frame: bytes, cap: int) -> bytes | None:
    """Send *frame* and read one frame back, or ``None`` where the worker ended.

    A frame longer than *cap* is read as an empty one, which no check
    passes, before any byte of it is taken.
    """
    assert child.stdin is not None and child.stdout is not None
    try:
        left = memoryview(frame)
        while left:
            left = left[child.stdin.write(left) :]
        head = _exactly(child.stdout, 4)
        if head is None:
            return None
        (length,) = struct.unpack("<I", head)
        return b"" if length > cap else _exactly(child.stdout, length)
    except OSError:
        return None


def _exactly(pipe: IO[bytes], count: int) -> bytes | None:
    """The next *count* bytes of *pipe*, or ``None`` where it ends before them."""
    read = bytearray()
    while len(read) < count:
        piece = pipe.read(count - len(read))
        if not piece:
            return None
        read += piece
    return bytes(read)


# Every live pool, so a forked child can let go of the workers it does not own.
_pools: weakref.WeakSet[GrammarPool] = weakref.WeakSet()


def _let_go_of_pools() -> None:  # pragma: no cover - runs only in a forked child; pinned by a subprocess test
    for pool in list(_pools):
        pool._let_go()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_let_go_of_pools)
