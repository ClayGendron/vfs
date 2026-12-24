"""SPIKE. The host's side of the grammar workers: one body a round trip, several workers, blocking pipes.

    with GrammarPool(library, width=4) as pool:
        answers = pool.ask([request("c", 2048, "python", body), ...])

An answer is a frame of rows, or a `Fault` naming why the body has none. The pool counts what it did.
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import signal
import struct
import subprocess
import sys
import threading
import time
import weakref
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

PROTOCOL = 25
STACK = 8 << 20
HEAP = 256 << 20
READS = 1 << 19
DEADLINE = 10.0
HEAP_EXIT = 77

# The child imports the extension by its file and nothing else of vfs. It outlives a signal sent to its group.
BOOTSTRAP = (
    "import sys,_signal as s\n"
    "for n in ('SIGINT','SIGTERM','SIGHUP'):\n"
    " if hasattr(s,n): s.signal(getattr(s,n),s.SIG_IGN)\n"
    "try:\n"
    " import resource; resource.setrlimit(resource.RLIMIT_CORE,(0,0))\n"
    "except ImportError:\n"
    " import msvcrt as m; m.SetErrorMode(m.SEM_FAILCRITICALERRORS|m.SEM_NOGPFAULTERRORBOX|m.SEM_NOOPENFILEERRORBOX)\n"
    "sys.path.append(sys.argv[1])\n"
    "import _native; _native.grammar_worker(*map(int,sys.argv[2:]))"
)
_INTERPRETER = re.compile(r"python(w)?[0-9.]*t?(\.exe)?", re.IGNORECASE)


class Fault(NamedTuple):
    """Why one body has no rows: `died`, `memory`, `deadline`, `reads`, `declined`, `garbled` or `no-worker`."""

    why: str
    status: int | None = None


class CannotStart(Exception):
    """No worker can be started on this host."""


def interpreter() -> str | None:
    """The Python a worker runs on, or None where the host is no plain Python: never the host's own program."""
    if getattr(sys, "frozen", False):
        return None
    base = getattr(sys, "_base_executable", None) if sys.platform == "win32" else None
    beside = Path(sys.exec_prefix, "python.exe" if sys.platform == "win32" else f"bin/python3.{sys.version_info[1]}")
    for found in (base, sys.executable, str(beside)):
        if found and _INTERPRETER.fullmatch(Path(found).name) and Path(found).exists():
            return found
    return None


def request(op: str, chunk_size: int, grammar: str, body: bytes) -> bytes:
    name = grammar.encode()
    head = struct.pack("<cIB", op.encode(), chunk_size, len(name))
    return struct.pack("<I", len(head) + len(name) + len(body)) + head + name + body


def spans(answer: bytes, length: int) -> list[tuple[int, int, int, int, bool]] | None:
    """The span rows of an answer, or None where they do not cut a body of *length*: a worker is not believed."""
    if len(answer) % 20:
        return None
    rows = [(a, b, c, d, bool(e)) for a, b, c, d, e in struct.iter_unpack("<5I", answer)]
    at = rows[0][0] if rows else 0
    for start, end, *_ in rows:
        if start != at or end < start or end > length:
            return None
        at = end
    return rows


class _Lane:
    """One worker's place: its process, and when the body in it was sent."""

    def __init__(self) -> None:
        self.child: subprocess.Popen[bytes] | None = None
        self.sent: float | None = None
        self.late = False


class GrammarPool:
    def __init__(
        self,
        library: str,
        *,
        width: int | None = None,
        deadline: float = DEADLINE,
        clock: Callable[[], float] = time.monotonic,
        command: list[str] | None = None,
        limits: tuple[int, int, int] = (STACK, HEAP, READS),
    ) -> None:
        library = str(Path(library).resolve())
        self.width = width or os.cpu_count() or 1
        self.deadline, self.clock = deadline, clock
        self.command = command
        if command is None and (python := interpreter()) is not None:
            self.command = [python, "-I", "-S", "-c", BOOTSTRAP, library, *map(str, limits)]
        self.home = library
        self.counts: Counter[str] = Counter()
        self.seconds: list[tuple[float, int]] = []  # SPIKE: each body's time and size, for the choice of a deadline
        self.refused: str | None = None if self.command else "the host is no plain Python"
        self._lanes = [_Lane() for _ in range(self.width)]
        self._changed = threading.Condition()
        self._using = threading.Lock()
        self._closed = False
        _pools.add(self)

    def __enter__(self) -> GrammarPool:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """End every worker by closing its stdin, and reap it."""
        with self._changed:
            self._closed = True
            children = [lane.child for lane in self._lanes if lane.child is not None]
            for child in children:
                child.kill()
        with self._using:
            for lane in self._lanes:
                self._reap(lane)

    def ask(self, requests: Sequence[bytes]) -> list[bytes | Fault]:
        """Every request's answer, in order. One call at a time; the calling thread keeps the deadline."""
        out: list[bytes | Fault] = [Fault("no-worker")] * len(requests)
        with self._using:
            work = iter(enumerate(requests))
            lanes = self._lanes[: min(self.width, len(requests))]
            threads = [threading.Thread(target=self._drive, args=(lane, work, out), daemon=True) for lane in lanes]
            for thread in threads:
                thread.start()
            self._watch(lanes, threads)
        return out

    def _watch(self, lanes: list[_Lane], threads: list[threading.Thread]) -> None:
        with self._changed:
            while any(thread.is_alive() for thread in threads) and self.counts["lanes"] < len(threads):
                now = self.clock()
                for lane in lanes:
                    if lane.sent is not None and not lane.late and now - lane.sent >= self.deadline:
                        lane.late = True
                        lane.child.kill()
                waits = [lane.sent + self.deadline - now for lane in lanes if lane.sent is not None and not lane.late]
                self._changed.wait(max(min(waits), 0.0) if waits else self.deadline)
            self.counts["lanes"] = 0
        for thread in threads:
            thread.join()

    def _drive(self, lane: _Lane, work: object, out: list[bytes | Fault]) -> None:
        # A dead worker's pipe answers EPIPE and never a signal, even where the host left SIGPIPE at its default.
        if hasattr(signal, "pthread_sigmask"):
            signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGPIPE})
        try:
            while True:
                with self._changed:
                    item = next(work, None)
                if item is None or self.refused or self._closed:
                    return
                index, frame = item
                try:
                    out[index] = self._one(lane, frame)
                except CannotStart as error:
                    self.refused = str(error)
                    return
        finally:
            with self._changed:
                self.counts["lanes"] += 1
                self._changed.notify()

    def _one(self, lane: _Lane, frame: bytes) -> bytes | Fault:
        if lane.child is None:
            self._start(lane)
        child = lane.child
        with self._changed:
            lane.sent, lane.late = self.clock(), False
            self.counts["round_trips"] += 1
            self.counts["bytes_out"] += len(frame)
            self._changed.notify()
        answer, at = None, time.perf_counter()
        with contextlib.suppress(OSError):
            _write(child, frame)
            answer = _read(child)
        self.seconds.append((time.perf_counter() - at, len(frame)))
        with self._changed:
            lane.sent = None
        if lane.late or answer is None:
            status = self._reap(lane)
            why = "deadline" if lane.late else "memory" if status == HEAP_EXIT else "died"
            self.counts[why] += 1
            return Fault(why, status)
        self.counts["bytes_in"] += len(answer) + 4
        if answer[:1] == b"\0":
            return answer[1:]
        why = {b"\1": "declined", b"\2": "reads"}.get(answer[:1], "garbled")
        self.counts[why] += 1
        return Fault(why)

    def _start(self, lane: _Lane) -> None:
        extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        try:
            child = subprocess.Popen(
                self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                bufsize=0, cwd=self.home, **extra,
            )  # fmt: skip
        except OSError as error:
            transient = error.errno in {errno.EAGAIN, errno.ENOMEM, errno.EMFILE, errno.ENFILE}
            raise CannotStart(f"{'for now' if transient else 'ever'}: {error}") from error
        with self._changed:
            lane.child, lane.sent, lane.late = child, self.clock(), False
            self.counts["started"] += 1
            self._changed.notify()
        hello = None
        with contextlib.suppress(OSError):
            hello = _read(child)
        with self._changed:
            lane.sent = None
        if hello != struct.pack("<I", PROTOCOL):
            status = self._reap(lane)
            raise CannotStart(f"the worker answered {hello!r} and ended with {status}")

    def _reap(self, lane: _Lane) -> int | None:
        child, lane.child = lane.child, None
        if child is None:
            return None
        child.stdin.close()
        child.stdout.close()
        child.kill()
        return child.wait()


def _write(child: subprocess.Popen[bytes], frame: bytes) -> None:
    view = memoryview(frame)
    while view:
        view = view[child.stdin.write(view) :]


def _read(child: subprocess.Popen[bytes]) -> bytes | None:
    head = _exactly(child, 4)
    return None if head is None else _exactly(child, struct.unpack("<I", head)[0])


def _exactly(child: subprocess.Popen[bytes], count: int) -> bytes | None:
    parts = bytearray()
    while len(parts) < count:
        piece = child.stdout.read(min(count - len(parts), 1 << 20))
        if not piece:
            return None
        parts += piece
    return bytes(parts)


_pools: weakref.WeakSet[GrammarPool] = weakref.WeakSet()


def _let_go() -> None:
    """In a forked child: close the copies of the workers' pipes, so a worker still ends with the host that owns it."""
    for pool in list(_pools):
        for lane in pool._lanes:
            if lane.child is not None:
                lane.child.stdin.close()
                lane.child.stdout.close()
                lane.child.returncode = 0
                lane.child = None
        pool._closed = True


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_let_go)
