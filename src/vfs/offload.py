"""CPU-bound work leaves the event loop: the one process pool and the hop every stage takes.

A stage that runs real CPU inside its coroutine holds the event loop
against every other caller on the host: grep's verify stage, rebuild's
chunk and posting stages, a large write's measurement and a large
read's check against its recorded hashes, edit's matching,
glob judging in storage and in the router, and the router's chained
grep and planning walk. Each hands its work to :func:`call_offloaded`
on the one pool :func:`offload_pool` makes for the whole process.
:class:`VerifyOffload` runs a compiled matcher's batches on a worker,
:func:`judge_rows` judges one stage's rows against a call's glob gates
in one hop, :func:`offloaded_per_call` is the per-call rule a write's
measurement and a read's check share, and :func:`wall_truncation` mints
the record a stage writes when its wall stops it.

Four laws govern a hop:

- **The deadline crosses absolute.** The work takes the caller's
  :class:`~vfs.deadline.Deadline` and cuts its budget when the worker
  starts, so time queued behind a busy pool shortens the budget and
  never extends the wall.
- **One batch in flight per** :class:`VerifyOffload`. A batch loop
  awaits each call before issuing the next; the wrapper refuses overlap
  loudly.
- **Cancellation is abandonment made safe.** A cancelled await returns
  at once and a worker already running finishes into the void: it
  touches no session and its results are dropped. It holds what its
  caller already holds, or one batch, bounded by
  :data:`CONTENT_BYTE_BUDGET` or one body, whichever is larger (a
  batcher that meters characters holds up to four times that in UTF-8
  bytes). No protocol-level interrupt exists.
- **A shut executor serves inline.** A caller holding an executor that
  was shut under it runs its remaining hops on the loop, never a raw
  escape. No vfs code path shuts the process pool or waits on one of
  its workers; the next :func:`offload_pool` call after a shutdown
  makes a new one.

The Rust matcher and the glob set release the GIL for a whole batch, so
their hops free the loop outright. Pure-Python work on a worker (edit's
matching, the glob atom walk, the planning walk) holds the GIL in turns,
so its hop bounds a stall at the interpreter's switch interval; a Rust
kernel is the direction for each.

These are the tree's deliberate threads, and there are no others: the
process pool; the shell's pool (:func:`shell_pool`), as wide, on which
every line's machine is made and every slice of it runs, so a line can
delay other lines and never a hop of this pool; the engine's rayon workers, a global pool the Rust kernels
start on their first parallel call, as wide as the machine, which the
Python side neither owns nor re-makes; the thread that loads or makes the
image of Python at the first run of a process, and then ends
(``vfs.programs.image``); the synchronous face's loop
thread (``vfs.sync``); the executor a local embedding provider is
constructed with; and the shell runtime's epoch thread, one per process
in the extension, which advances the WebAssembly engine's clock every
10 ms so a deadline or a cancel ends a running slice of a line; the
short-lived thread each slice of a line runs on, started by the extension
from a shell pool worker with a stack of the module's own size; and the
daemon thread each admitted plain host tool call (or offloaded large tool
check or return conversion) runs on, bounded per file system by
:class:`ToolPlaces` (:data:`TOOL_WORKERS`, 32, unless its host sets
``tool_places``) and started by :func:`run_in_tool_thread`; and the
threads each file system's programs are stepped on
(:class:`ProgramThreads`), as many as it runs programs at once, made at
its first run and ended at its close; and the threads a grammar pool
talks to its workers on (``vfs.grammar``), at most four for the length of
one slice's split.

Across a fork, a child forgets the inherited pools and makes each anew
on its first hop to it, and resets every live :class:`ToolPlaces` count to
whole since no parent thread runs in the child. The engine's pool is not covered. A forked child may
write, and may hop pure-Python work. If its parent ran a parallel
kernel before the fork, the child's own kernel calls (grep, glob,
search, and the posting builders of a rebuild) never return once a batch
is large enough to go parallel; a call over one item returns. A parse is
no such call, since it runs in a process of its own. Start workers with
``spawn`` or ``forkserver`` to avoid that.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import threading
import weakref
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple, TypeVar

from vfs.deadline import WALL_TIME_CAUSE
from vfs.models import MEASURE_OFFLOAD_BYTES, MEASURED_BODY, Entry, measure_bytes, measure_text
from vfs.results import classified
from vfs.results.kinds import ErrorKind, Severity

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence
    from concurrent.futures import Executor

    from vfs.deadline import Deadline
    from vfs.paths import Path
    from vfs.pattern_matching import Body, ContentMatcher, GlobGates
    from vfs.pattern_matching.glob import GlobRow
    from vfs.pattern_matching.grep import MatchSpan
    from vfs.results import ResultError

T = TypeVar("T")
B = TypeVar("B")
R = TypeVar("R")

# Offload pool width: available parallelism, no knob. One native call
# already saturates the cores, so wider only oversubscribes.
OFFLOAD_WORKERS: Final = os.cpu_count() or 1

# Shell pool width: as the offload pool's, since a slice of a line is CPU
# work that releases the GIL, and wider only oversubscribes.
SHELL_WORKERS: Final = os.cpu_count() or 1

# Concurrent plain host tool threads (and offloaded tool checks/conversions) a file system admits by default.
TOOL_WORKERS: Final = 32

# Bytes of bodies one hop holds at once: content is fetched, matched or
# counted, and released in batches cut to this size.
CONTENT_BYTE_BUDGET: Final = 32 * 1024 * 1024

# Item count at or past which offloaded_per_call hops to the pool even for tiny or empty bodies.
MEASURE_OFFLOAD_ITEMS: Final = 256

_log: Final = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The wall's truncation record
# ---------------------------------------------------------------------------

# How the wall's record begins, after its kind's phrase: the one text its mint and its test share.
_AT_THE_WALL: Final = f"at the {WALL_TIME_CAUSE}; "


def wall_truncation(guidance: str) -> ResultError:
    """One stage's truncation at its wall; *guidance* says what shrinks that stage's work."""
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=f"{_AT_THE_WALL}{guidance}")


def at_the_wall(record: ResultError) -> bool:
    """Whether *record* is a wall's truncation, as :func:`wall_truncation` writes it.

    A stage is cut at other budgets too, and each writes a ``truncated`` record of its own. The
    wall's is the one that says a stage stopped part way through its work, so a caller that
    treats that as a failure asks here and never reads the words itself.
    """
    return record.kind == ErrorKind.truncated and _AT_THE_WALL in record.message


# ---------------------------------------------------------------------------
# The process pool
# ---------------------------------------------------------------------------

# The one pool every hop in the process runs on, made on first use, and the lock its slot is read under.
_pool: ThreadPoolExecutor | None = None
_lock = threading.Lock()

# The pool the shell's lines run on, made on first use, its slot read under the same lock.
_shell_pool: ThreadPoolExecutor | None = None


def offload_pool() -> ThreadPoolExecutor:
    """The process pool, made on first call: ``OFFLOAD_WORKERS`` threads named ``vfs-offload``.

    The router and every storage host share it. One native call already
    saturates the machine, so a second pool over the same engine would
    buy latency and no work. The width was measured on 10 cores with
    32 MiB batches: throughput plateaus by 4 workers and holds flat at
    the core count, callers that run together queue cleanly, and only a
    width past the cores degrades.
    """
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=OFFLOAD_WORKERS, thread_name_prefix="vfs-offload")
        return _pool


def shutdown_offload_pool() -> None:
    """Shut the process pool without waiting and clear its slot; the next hop makes a new one.

    Running work finishes and queued work is served, never cancelled.
    vfs calls this nowhere: it is for a host's own teardown, and for a
    test that narrows the pool.
    """
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.shutdown(wait=False)


def shell_pool() -> ThreadPoolExecutor:
    """The shell's pool, made on first call: ``SHELL_WORKERS`` threads named ``vfs-shell``.

    Every line's machine is made and every slice of it runs here, never on
    :func:`offload_pool`. A slice that cannot yield holds its worker until
    its fuel slice ends, so a line can delay only other lines, and a verb
    that hops, as grep's verify stage and edit's matching do, never waits
    behind one. Every router in the process shares it; how many lines each
    runs at once is that router's own ``lines`` budget.
    """
    global _shell_pool
    with _lock:
        if _shell_pool is None:
            _shell_pool = ThreadPoolExecutor(max_workers=SHELL_WORKERS, thread_name_prefix="vfs-shell")
        return _shell_pool


def shutdown_shell_pool() -> None:
    """Shut the shell pool without waiting and clear its slot; the next line makes a new one."""
    global _shell_pool
    with _lock:
        pool, _shell_pool = _shell_pool, None
    if pool is not None:
        pool.shutdown(wait=False)


# ---------------------------------------------------------------------------
# The hop
# ---------------------------------------------------------------------------


async def call_offloaded(executor: Executor, work: Callable[[], T]) -> T:
    """Run *work* on *executor*, the process pool or one a test injects; the loop keeps ticking.

    The one hop every offloaded stage takes. An executor that was shut
    serves the work inline, and a caller that holds it serves *all* its
    remaining hops that way, never a raw escape.
    """
    try:
        future = executor.submit(work)
    except RuntimeError:
        return work()
    return await asyncio.wrap_future(future)


async def offloaded_per_call(
    executor: Executor, bodies: Sequence[B], work: Callable[[B], R], *, size: Callable[[B], int]
) -> list[R]:
    """*work* over *bodies* in input order: inline while under ``MEASURE_OFFLOAD_ITEMS`` and ``MEASURE_OFFLOAD_BYTES``.

    At or past either threshold the whole call takes one hop, so one
    call holds one pool thread and the loop never hashes or validates
    unbounded small/empty bodies inline; no bodies is no hop. *size*
    reads a body's length, ``len`` for a plain body.
    """
    if len(bodies) < MEASURE_OFFLOAD_ITEMS and sum(size(body) for body in bodies) < MEASURE_OFFLOAD_BYTES:
        return [work(body) for body in bodies]
    return await call_offloaded(executor, lambda: [work(body) for body in bodies])


async def measured_entry(
    path: Path, content: str | None, data: bytes | None, *, executable: bool | None = None
) -> Entry:
    """Build the :term:`entry` that a write to one path makes, stating ``executable`` as the caller gave it.

    A small body is hashed in place by the model's own validator, because the hash costs less than a hop
    to another thread. A body at or past ``MEASURE_OFFLOAD_BYTES`` is measured on the process pool first
    and handed to the validator already measured. One caller's 16 MB write then never stalls every other
    coroutine for the length of a SHA-256.
    """
    fields = {"path": str(path), "content": content, "data": data, "executable": executable}
    body: str | bytes | None = data if data is not None else content
    if body is None or len(body) < MEASURE_OFFLOAD_BYTES:
        return Entry.model_validate(fields)
    if isinstance(body, bytes):
        metrics = await call_offloaded(offload_pool(), partial(measure_bytes, body))
    else:
        metrics = await call_offloaded(offload_pool(), partial(measure_text, body))
    return Entry.model_validate(fields, context={MEASURED_BODY: metrics})


async def judge_rows(
    executor: Executor, gates: GlobGates, rows: Sequence[GlobRow], *, deadline: Deadline
) -> tuple[list[int | None], bool]:
    """Every row's verdict against *gates*, judged in one hop; and whether every row was judged.

    The hop builds the gates' native set if no earlier hop has, then
    cuts the budget from *deadline*, so time queued for a thread and
    time spent building both shorten it, and neither extends the wall.
    A build that reached the deadline answers every row unjudged
    (``None``). With no rows, or gates that hold no pattern (the ext
    facts need no engine), no hop is made: the verdicts are ``[]`` or
    ``0`` per row, and judging is complete whatever the clock reads.

    Gates with a scope also build its pairs in the same worker, one per
    covering root, and judge them against the scope's set
    (:meth:`~vfs.pattern_matching.GlobGates.judge_scope`), the deadline
    read between chunks of rows; a row not reached is unjudged.
    """
    if not rows:
        return [], True
    if not gates.has_patterns:
        return [0] * len(rows), True

    def work() -> tuple[list[int | None], bool]:
        verdicts: list[int | None] = [0] * len(rows)
        completed = True
        if gates.has_entry_patterns:
            native = gates.native(deadline)
            if native is None:
                return [None] * len(rows), False
            verdicts, completed = native.judge(rows, budget=deadline.remaining())
        if not gates.scoped:
            return verdicts, completed
        joined, paired = gates.judge_scope(rows, verdicts, deadline=deadline)
        return joined, completed and paired

    return await call_offloaded(executor, work)


class VerifyOffload:
    """One grep call's matcher, delegated to a worker per batch call.

    Minted per grep call, never shared: the one-in-flight guard is
    per-instance state, and an instance whose await was cancelled is
    abandoned with its worker — the redrive mints a fresh one.
    """

    def __init__(self, matcher: ContentMatcher, executor: Executor) -> None:
        self._matcher = matcher
        self._executor = executor
        self._in_flight = False

    async def count_lines(
        self, texts: Sequence[Body], *, cap: int | None, invert: bool, deadline: Deadline
    ) -> tuple[list[int], bool]:
        """`ContentMatcher.count_lines` off-loop, budget cut at worker start."""

        def work() -> tuple[list[int], bool]:
            return self._matcher.count_lines(texts, cap=cap, invert=invert, budget=deadline.remaining())

        return await self._run(work)

    async def hit_lines(
        self,
        texts: Sequence[Body],
        *,
        before: int,
        after: int,
        cap: int | None,
        invert: bool,
        deadline: Deadline,
    ) -> tuple[list[list[MatchSpan]], bool]:
        """`ContentMatcher.hit_lines` off-loop, budget cut at worker start."""

        def work() -> tuple[list[list[MatchSpan]], bool]:
            budget = deadline.remaining()
            return self._matcher.hit_lines(texts, before=before, after=after, cap=cap, invert=invert, budget=budget)

        return await self._run(work)

    async def _run(self, work: Callable[[], T]) -> T:
        if self._in_flight:
            raise RuntimeError("VerifyOffload holds one batch in flight; overlapping calls break the verify law")
        self._in_flight = True

        def guarded() -> T:
            # Cleared worker-side: an abandoned worker is still in flight
            # until it drains, so the guard follows the thread, not the await.
            try:
                return work()
            finally:
                self._in_flight = False

        return await call_offloaded(self._executor, guarded)


# ---------------------------------------------------------------------------
# Admitted daemon threads for host tools
# ---------------------------------------------------------------------------

_places_lock: threading.Lock = threading.Lock()
_tool_places: weakref.WeakSet[ToolPlaces] = weakref.WeakSet()


class ToolNotStartedError(TimeoutError):
    """The deadline passed before the work got a place on a tool thread, so none of it ran."""


class ToolPlaces:
    """Loop-independent count of concurrent plain tool threads admitted for one file system.

    ``limit`` is how many places there are, the host's ``tool_places``. One that is no whole number
    from 1, a ``bool`` among them, raises ``ValueError``.

    Places are handed out first-come: a place given back goes straight to the
    longest live waiter, whatever its loop, so a newcomer never takes a place
    while a waiter is queued, and a woken waiter never queues again. A waiter
    beneath a :class:`PlaceBorrow` lease waits for the lent place too, and takes
    the one that comes first. A waiter that leaves by its deadline or by
    cancellation drops out of the queue, and passes on a place handed to it
    before it ran. A place handed to a waiter whose loop closed before it ran is
    taken back by the next acquire or release.

    A second count of the same kind bounds the programs one file system runs at
    once. Such a place is held by the run's task and given back as that task ends
    (:meth:`release_when_done`), and :class:`ProgramThreads` has a thread for each.

    Guarded by its own lock so a file system may be used from one event loop
    after another, and tracked weakly so a forked child resets every live
    instance to zero held places when parent threads vanish.
    """

    def __init__(self, limit: int = TOOL_WORKERS) -> None:
        if type(limit) is not int or limit < 1:
            msg = f"tool_places is a whole number from 1, got {limit!r}: with no place no plain tool would ever run"
            raise ValueError(msg)
        self.limit = limit
        self.lock = threading.Lock()
        self._held = 0
        self._waiters: deque[_ToolWaiter] = deque()
        self._handed: list[_ToolWaiter] = []
        # The tasks that each hold one place; whoever takes one out gives its place back.
        self._tasks: set[asyncio.Task[Any]] = set()
        with _places_lock:
            _tool_places.add(self)

    @property
    def held_count(self) -> int:
        """Number of tool thread places currently held, counting those handed to a waiter not yet woken."""
        with self.lock:
            return self._held

    @property
    def waiting_count(self) -> int:
        """Number of callers currently queued waiting for a place."""
        with self.lock:
            return len(self._waiters)

    async def acquire(self, deadline: Deadline, lease: PlaceBorrow | None = None) -> ToolPlaces | PlaceBorrow | None:
        """Acquire a place within *deadline*: the one *lease* lends where that is free, else one of these.

        Returns what the place is given back to, by its ``release``, or ``None`` on timeout. With neither
        free the caller waits for both, after every caller already waiting for each, and takes the first.
        """
        loop = asyncio.get_running_loop()
        self._reclaim_stranded()
        with self.lock:
            if lease is not None and lease.claim():
                return lease
            if self._held < self.limit:
                self._held += 1
                return self
            remaining = deadline.remaining()
            if remaining is not None and remaining <= 0:
                return None
            waiter = _ToolWaiter(loop, loop.create_future(), lease)
            self._waiters.append(waiter)
            if lease is not None:
                lease.root.waiters.append(waiter)
        try:
            # Not ``wait_for``: on Python 3.11 it drops a cancel that lands as the place is handed over.
            await asyncio.wait({waiter.future}, timeout=remaining)
        except BaseException:
            self._leave(waiter)
            raise
        if not waiter.future.done():
            self._leave(waiter)
            return None
        with self.lock:
            self._handed.remove(waiter)
        return waiter.source

    def release(self) -> None:
        """Hand one held place to the longest live waiter, or return it to the count when none waits."""
        self._reclaim_stranded()
        self._hand_on()

    def release_when_done(self, task: asyncio.Task[Any]) -> None:
        """Give back the place held for *task* once, as it ends, however it ends and whether or not it ever ran.

        A task left unfinished on a loop that was closed never ends. Its place is
        taken back by the next acquire or release.
        """
        with self.lock:
            self._tasks.add(task)
        task.add_done_callback(self._task_ended)

    def take_back(self, lease: PlaceBorrow) -> None:
        """Hand the place *lease* lent to the longest live waiter beneath it, or end the loan when none waits."""
        if self._hand_on(lease):
            return
        with self.lock:
            give_back, lease.give_back = lease.give_back, None
        if give_back is not None:
            give_back()

    def _hand_on(self, lease: PlaceBorrow | None = None) -> bool:
        """Pass one held place, or the one *lease* lent, to its front live waiter; ``False`` where none waits.

        A waiter whose loop closed or who left is dropped. One whose lease has ended leaves the
        queue of the lent place alone, and keeps its turn in the queue of the file system's places.
        """
        while True:
            with self.lock:
                queue = self._waiters if lease is None else lease.waiters
                waiter = None
                while queue and waiter is None:
                    front = queue.popleft()
                    if not (front.loop.is_closed() or front.future.done()) and (lease is None or front.may_borrow()):
                        waiter = front
                if waiter is None:
                    if lease is None:
                        self._held = max(0, self._held - 1)
                    else:
                        lease.active = False
                    return False
                self._unqueue(waiter)
                waiter.source = self if lease is None else lease
                self._handed.append(waiter)
            try:
                waiter.loop.call_soon_threadsafe(_wake_tool_waiter, waiter.future)
            except RuntimeError:  # pragma: no cover - loop closed between is_closed() and call_soon_threadsafe
                with self.lock:
                    self._handed.remove(waiter)
                continue
            return True

    def _leave(self, waiter: _ToolWaiter) -> None:
        """Take *waiter* out of its queues, passing on the place if one was already handed to it."""
        with self.lock:
            source = waiter.source
            if source is None:
                self._unqueue(waiter)
                return
            if waiter not in self._handed:  # its loop closed and the place was already taken back
                return
            self._handed.remove(waiter)
        source.release()

    def _unqueue(self, waiter: _ToolWaiter) -> None:
        """Take *waiter* out of each queue it stands in; the lock is held."""
        lent = () if waiter.lease is None else (waiter.lease.root.waiters,)
        for queue in (self._waiters, *lent):
            with suppress(ValueError):
                queue.remove(waiter)

    def _task_ended(self, task: asyncio.Task[Any]) -> None:
        """Give back the place *task* held, unless it was already taken back."""
        with self.lock:
            if task not in self._tasks:
                return
            self._tasks.remove(task)
        self.release()

    def _reclaim_stranded(self) -> None:
        """Pass on every place whose holder's loop closed: a waiter handed one it never took, or a task cut short."""
        with self.lock:
            stranded = [w for w in self._handed if w.loop.is_closed()]
            for waiter in stranded:
                self._handed.remove(waiter)
            cut_short = [task for task in self._tasks if task.get_loop().is_closed()]
            self._tasks.difference_update(cut_short)
        for waiter in stranded:
            assert waiter.source is not None
            waiter.source.release()
        for _ in cut_short:
            self._hand_on()

    def _reset_after_fork(self) -> None:  # pragma: no cover - runs only in a forked child
        """Reset lock, held count, waiters and tasks in a forked child where no parent thread or loop runs."""
        self.lock = threading.Lock()
        self._held = 0
        self._waiters = deque()
        self._handed = []
        self._tasks = set()


class PlaceBorrow:
    """Single-borrow lease on one held :class:`ToolPlaces` slot while its owning plain thread is blocked.

    A lease with a *parent* is the hop of an ``async`` tool body: it lends its parent's slot to
    the body's nested plain calls, one at a time, until it is revoked as the body ends. The first
    lease of the chain, its ``root``, holds the slot's state: whether it is lent, and who waits for
    it. A slot the owner retires while it is lent goes back when the borrower releases it, never
    twice. Everything here is guarded by the lock of *places*.
    """

    __slots__ = ("active", "give_back", "parent", "places", "revoked", "root", "waiters")

    def __init__(self, places: ToolPlaces, parent: PlaceBorrow | None = None) -> None:
        self.places = places
        self.parent = parent
        self.root: PlaceBorrow = self if parent is None else parent.root
        self.revoked = False
        self.active = False
        self.give_back: Callable[[], None] | None = None
        self.waiters: deque[_ToolWaiter] = deque()

    def live(self) -> bool:
        """Whether neither this lease nor one above it has ended; the lock is held."""
        lease: PlaceBorrow | None = self
        while lease is not None and not lease.revoked:
            lease = lease.parent
        return lease is None

    def claim(self) -> bool:
        """Claim the slot if it is still live and not lent to another call; the lock is held."""
        if self.root.active or not self.live():
            return False
        self.root.active = True
        return True

    def try_acquire(self) -> bool:
        """Claim the borrowed slot if it is still live and not currently borrowed by another thread."""
        with self.places.lock:
            return self.claim()

    def release(self) -> None:
        """Return the borrowed slot, to a call that waits beneath the lease or to an owner that retired meanwhile."""
        self.places.take_back(self.root)

    def revoke(self) -> None:
        """Prevent any further borrowing once the owner has finished or its body has ended."""
        with self.places.lock:
            self.revoked = True

    def retire(self, give_back: Callable[[], None]) -> None:
        """Revoke the lease and run *give_back* now, or when the slot's current borrower releases it."""
        with self.places.lock:
            self.revoked = True
            if self.active:
                self.give_back = give_back
                return
        give_back()


_HELD_TOOL_PLACES: Final[ContextVar[tuple[PlaceBorrow, ...]]] = ContextVar("vfs_held_tool_places", default=())


@contextmanager
def held_tool_place(places: ToolPlaces) -> Generator[PlaceBorrow]:
    """Bind a single-borrow lease on *places* for the enclosing blocked plain tool thread."""
    borrow = PlaceBorrow(places)
    token = _HELD_TOOL_PLACES.set((*_HELD_TOOL_PLACES.get(), borrow))
    try:
        yield borrow
    finally:
        _HELD_TOOL_PLACES.reset(token)


@contextmanager
def forwarded_tool_place(places: ToolPlaces) -> Generator[PlaceBorrow | None]:
    """Bind, for an async tool body, a hop lease on the nearest lease on *places*, or none if there is none.

    The caller revokes the yielded hop when the body ends, so nothing the body leaves running
    borrows its caller's slot afterwards.
    """
    held = _HELD_TOOL_PLACES.get()
    nearest = _nearest_lease(held, places)
    hop = PlaceBorrow(places, parent=nearest) if nearest is not None else None
    rest = tuple(b for b in held if b.places is not places)
    token = _HELD_TOOL_PLACES.set(rest if hop is None else (*rest, hop))
    try:
        yield hop
    finally:
        _HELD_TOOL_PLACES.reset(token)


async def run_in_tool_thread(
    places: ToolPlaces,
    work: Callable[[], T],
    deadline: Deadline,
    *,
    logger: logging.Logger = _log,
    on_drop: Callable[[T], None] | None = None,
    lends: PlaceBorrow | None = None,
    name: str | None = None,
) -> T:
    """Run *work* on a dedicated daemon thread admitted by *places*, returning by *deadline*.

    The worker runs *work* inside a copy of the caller's ``contextvars`` context
    so call identity, session scope, and depth remain visible. When the caller
    holds an active, unborrowed :class:`PlaceBorrow` lease on *places* (entered
    via :func:`held_tool_place`, or forwarded through an ``async`` body by
    :func:`forwarded_tool_place`), one nested plain call at a time borrows that
    place without awaiting a second slot. Concurrent calls from spawned threads
    acquire their own slots from *places*, and one that finds none free runs on
    whichever comes first, a slot or the lent place. *lends* is the lease *work*
    lends to its own nested calls: the slot goes back only once no nested call
    borrows it.

    Raises :class:`ToolNotStartedError`, a ``TimeoutError``, if *deadline*
    passes before *work* got a place, and ``TimeoutError`` if it passes while
    *work* runs. When the caller leaves, by its deadline or by cancellation,
    while *work* is running, the thread continues and gives its place back when
    it finishes: one ``WARNING`` on *logger* says so, naming the tool *name*
    where one is given, and any late value or exception is dropped (passing a
    late value to *on_drop* if provided) and logged at ``DEBUG`` on *logger*.
    """
    lease = _nearest_lease(_HELD_TOOL_PLACES.get(), places)
    place = await places.acquire(deadline, lease)
    if place is None:
        raise ToolNotStartedError

    def _release_place() -> None:
        if lends is None:
            place.release()
        else:
            lends.retire(place.release)

    remaining = deadline.remaining()
    if remaining is not None and remaining <= 0:
        _release_place()
        raise ToolNotStartedError

    loop = asyncio.get_running_loop()
    done: asyncio.Future[_ThreadOutcome] = loop.create_future()
    caller_ctx = contextvars.copy_context()
    work_ended = threading.Event()

    def _worker() -> None:
        outcome: _ThreadOutcome
        try:
            value = caller_ctx.run(work)
        except BaseException as exc:
            outcome = _ThreadOutcome(ok=False, payload=exc)
        else:
            outcome = _ThreadOutcome(ok=True, payload=value)
        finally:
            work_ended.set()
            _release_place()
        if loop.is_closed():
            if outcome.ok and on_drop is not None:
                on_drop(outcome.payload)
            logger.debug("tool thread finished after its event loop closed; dropping late result")
            return
        try:
            loop.call_soon_threadsafe(_deliver_tool_result, done, outcome, logger, on_drop)
        except RuntimeError:  # pragma: no cover - loop closed between is_closed() and call_soon_threadsafe
            if outcome.ok and on_drop is not None:
                on_drop(outcome.payload)
            logger.debug("tool thread finished after its event loop closed; dropping late result")

    thread = threading.Thread(target=_worker, name="vfs-tool", daemon=True)
    try:
        thread.start()
    except BaseException:  # pragma: no cover - OS thread creation failure
        _release_place()
        raise

    try:
        # Not ``wait_for``: on Python 3.11 it drops a cancel that lands as the outcome is delivered.
        await asyncio.wait({done}, timeout=remaining)
        if not done.done():
            raise TimeoutError
    except (TimeoutError, asyncio.CancelledError):
        if not done.cancel():
            _deliver_tool_result(done, done.result(), logger, on_drop)
        if not work_ended.is_set():
            _warn_place_outlives_call(logger, name)
        raise
    outcome = done.result()
    if outcome.ok:
        return outcome.payload
    raise outcome.payload


# ---------------------------------------------------------------------------
# The threads of the programs a file system runs
# ---------------------------------------------------------------------------

_program_threads: weakref.WeakSet[ProgramThreads] = weakref.WeakSet()


class ProgramThreads:
    """The threads one file system's programs are stepped on, ``limit`` of them, named ``vfs-program``.

    A program takes one step at a time and holds its thread until the step ends. With as many threads as the file
    system runs programs, a step never waits behind another run's, on this file system or on another, so a run
    that is stopped ends as soon as its own step does.

    The threads are made at the first run. :meth:`close` ends them without waiting, once no run is under way, so a
    run that outlives its file system's close takes its last steps on them.
    """

    def __init__(self, limit: int) -> None:
        self.limit = limit
        # Reentrant: a run left on a closed loop leaves when it is collected, which may be while the lock is held.
        self.lock = threading.RLock()
        self._pool: ThreadPoolExecutor | None = None
        self._runs = 0
        self._closed = False
        with _places_lock:
            _program_threads.add(self)

    @contextmanager
    def lent(self) -> Generator[ThreadPoolExecutor]:
        """The threads for one run, which are not shut before it leaves."""
        with self.lock:
            self._runs += 1
            if self._pool is None:
                self._pool = ThreadPoolExecutor(max_workers=self.limit, thread_name_prefix="vfs-program")
            pool = self._pool
        try:
            yield pool
        finally:
            with self.lock:
                if self._pool is pool:  # it is not in a forked child, which counts no run of its parent's
                    self._runs -= 1
                    self._shut_if_done()

    def close(self) -> None:
        """End the threads now, or as the last run under way leaves; a second call does no harm."""
        with self.lock:
            self._closed = True
            self._shut_if_done()

    def _shut_if_done(self) -> None:
        """Shut the pool of a closed file system that no run is on; the lock is held."""
        if self._closed and not self._runs and self._pool is not None:
            pool, self._pool = self._pool, None
            pool.shutdown(wait=False)

    def _reset_after_fork(self) -> None:  # pragma: no cover - runs only in a forked child
        """Drop the lock, the pool and the runs a forked child inherited, whose threads it does not have."""
        self.lock = threading.RLock()
        self._pool = None
        self._runs = 0


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _nearest_lease(held: tuple[PlaceBorrow, ...], places: ToolPlaces) -> PlaceBorrow | None:
    """Return the innermost lease in *held* on *places*, or ``None``."""
    return next((b for b in reversed(held) if b.places is places), None)


class _ToolWaiter:
    """One queued waiter for a :class:`ToolPlaces` slot on its own event loop, or for the one *lease* lends.

    ``source`` is what the place is given back to, once one was handed to it.
    """

    __slots__ = ("future", "lease", "loop", "source")

    def __init__(
        self, loop: asyncio.AbstractEventLoop, future: asyncio.Future[None], lease: PlaceBorrow | None = None
    ) -> None:
        self.loop = loop
        self.future = future
        self.lease = lease
        self.source: ToolPlaces | PlaceBorrow | None = None

    def may_borrow(self) -> bool:
        """Whether the lease it waits beneath still lends; the lock of its places is held."""
        return self.lease is not None and self.lease.live()


class _ThreadOutcome(NamedTuple):
    """Tagged result handed from a tool daemon thread back to its caller's loop."""

    ok: bool
    payload: Any


def _wake_tool_waiter(waiter: asyncio.Future[None]) -> None:
    """Wake *waiter*, which holds the place handed to it, unless it already left and passed the place on."""
    if not waiter.done():
        waiter.set_result(None)


def _warn_place_outlives_call(logger: logging.Logger, name: str | None) -> None:
    """Log the one ``WARNING`` for a tool thread whose caller left while it runs and keeps its place."""
    tail = "outlived its call; its thread keeps one of the file system's places until it returns"
    if name is None:
        logger.warning("a tool thread %s", tail)
    else:
        logger.warning("tool %s %s", name, tail)


def _deliver_tool_result(
    done: asyncio.Future[_ThreadOutcome],
    outcome: _ThreadOutcome,
    logger: logging.Logger,
    on_drop: Callable[[Any], None] | None,
) -> None:
    """Resolve *done* with a tool thread's outcome, or log and drop it if the caller already left."""
    if done.done():
        if outcome.ok:
            if on_drop is not None:
                on_drop(outcome.payload)
            logger.debug("tool thread returned after deadline or cancellation; dropping late value")
        else:
            logger.debug(
                "tool thread raised %s after deadline or cancellation; dropping late error",
                type(outcome.payload).__name__,
            )
        return
    done.set_result(outcome)


def _before_fork() -> None:  # pragma: no cover - fork hook
    """Quiesce ``_places_lock`` before ``os.fork()`` so the child never sees a set it guards mid-mutation."""
    _places_lock.acquire()


def _after_fork_in_parent() -> None:  # pragma: no cover - fork hook
    """Release ``_places_lock`` in the parent after ``os.fork()``."""
    _places_lock.release()


def _forget_pool() -> None:  # pragma: no cover - runs only in a forked child; pinned by a subprocess test
    """Drop the pools and the lock a forked child inherited; its first hop to each makes one of its own.

    The inherited executors' threads do not exist in the child, so they are
    dropped without a shutdown; a lock another thread held at the fork is
    replaced; every live :class:`ToolPlaces` is reset to zero held places, and
    every live :class:`ProgramThreads` to no pool and no run.
    """
    global _pool, _shell_pool, _lock, _places_lock
    _pool = None
    _shell_pool = None
    _lock = threading.Lock()
    _places_lock = threading.Lock()
    for places in list(_tool_places):
        places._reset_after_fork()
    for threads in list(_program_threads):
        threads._reset_after_fork()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(before=_before_fork, after_in_parent=_after_fork_in_parent, after_in_child=_forget_pool)
