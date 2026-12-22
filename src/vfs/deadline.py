"""The deadline every bounded stage takes: one absolute instant, read through one value.

The law: a relative budget becomes an absolute instant once, at a
stage's entry, and the time left is derived from that instant wherever
it is needed. A stage never carries seconds around and never adds them
to the clock a second time, so time spent queued for a worker, or spent
in an earlier step, shortens what is left and never extends the wall.

    deadline = Deadline.after(WALL_TIME_BUDGET)   # at the stage's entry
    for chunk in deadline.chunks(rows):           # one clock read per chunk
        ...
    budget = deadline.remaining()                 # cut where a worker starts

A deadline is passed as an argument and never stored on a long-lived
object. This module reads the clock for every stage that bounds its
work, so a test drives all of them through one fake clock patched here.
It imports the standard library only: every layer of the package may
take a deadline, so it sits beneath them all.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from itertools import islice
from time import monotonic
from typing import TYPE_CHECKING, Final, TypeVar

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator

# Spelled pre-PEP-695: type-parameter syntax is 3.12+, above the floor.
T = TypeVar("T")

# The wall every row-matching stage runs under, in seconds: storage grep,
# glob and search by default, and each of the router's matching stages.
WALL_TIME_BUDGET: Final = 10.0

# The wall's cause in a truncation record, the same words at every site that writes it.
WALL_TIME_CAUSE: Final = "wall-time budget"

# Items a loop takes between two reads of the clock. A stage names a size of
# its own only with a comment saying how long one of its items can take.
CHECK_EVERY: Final = 64

_ROW_CEILING: Final[ContextVar[int | None]] = ContextVar("vfs_row_ceiling", default=None)


@dataclass(frozen=True, slots=True)
class VerbCeilings:
    """Ambient wire upper bounds on expensive verb parameters, each ``None`` when uncapped."""

    glob_max_count: int | None = None
    search_limit: int | None = None
    traverse_limit: int | None = None
    traverse_depth: int | None = None
    versions_limit: int | None = None
    read_bytes: int | None = None
    batch_items: int | None = None
    edit_bytes: int | None = None


@dataclass(slots=True)
class ReadBudget:
    """Mutable byte ledger shared across every mount of one batch ``read(paths=...)`` call."""

    limit: int
    used: int = 0
    truncated: bool = False

    def charge(self, size: int) -> bool:
        """Debit *size* bytes when within ``limit`` (always admitting the first non-empty body); else mark truncated."""
        if self.used > 0 and self.used + size > self.limit:
            self.truncated = True
            return False
        self.used += size
        return True


_DEFAULT_VERB_CEILINGS: Final = VerbCeilings()
_VERB_CEILINGS: Final[ContextVar[VerbCeilings | None]] = ContextVar("vfs_verb_ceilings", default=None)
_READ_BUDGET: Final[ContextVar[ReadBudget | None]] = ContextVar("vfs_read_budget", default=None)
_STORED_PATH_BUDGET: Final[ContextVar[int | None]] = ContextVar("vfs_stored_path_budget", default=None)
_INTERNAL_READ: Final[ContextVar[bool]] = ContextVar("vfs_internal_read", default=False)
_EXEC_DEPTH: Final[ContextVar[int]] = ContextVar("vfs_exec_depth", default=0)


def current_exec_depth() -> int:
    """Return the active nesting depth of ``exec`` calls (tools and scripts), ``0`` outside ``exec``."""
    return _EXEC_DEPTH.get()


@contextmanager
def exec_depth() -> Generator[int]:
    """Increment the active ``exec`` nesting depth by one for the duration of this block."""
    depth = _EXEC_DEPTH.get() + 1
    token = _EXEC_DEPTH.set(depth)
    try:
        yield depth
    finally:
        _EXEC_DEPTH.reset(token)


def current_row_ceiling() -> int | None:
    """Return the active ambient row ceiling for unpaged wire reads, or ``None`` when uncapped."""
    return _ROW_CEILING.get()


@contextmanager
def row_ceiling(limit: int | None) -> Generator[None]:
    """Tighten the ambient row ceiling to *limit* for the duration of this block."""
    token = _ROW_CEILING.set(_tighter(_ROW_CEILING.get(), limit))
    try:
        yield
    finally:
        _ROW_CEILING.reset(token)


def current_stored_path_budget() -> int | None:
    """Return the active mount-local stored-path byte ceiling, or ``None`` when uncapped by a mount."""
    return _STORED_PATH_BUDGET.get()


@contextmanager
def stored_path_budget(limit: int | None) -> Generator[None]:
    """Tighten the ambient mount-local stored-path byte ceiling to *limit* for the duration of this block."""
    token = _STORED_PATH_BUDGET.set(_tighter(_STORED_PATH_BUDGET.get(), limit))
    try:
        yield
    finally:
        _STORED_PATH_BUDGET.reset(token)


def is_internal_read() -> bool:
    """Whether the active read is a server-side transfer fetch exempt from wire read-byte truncation."""
    return _INTERNAL_READ.get()


@contextmanager
def internal_read() -> Generator[None]:
    """Exempt server-side transfer reads from ambient wire ``read_bytes`` truncation."""
    token = _INTERNAL_READ.set(True)
    try:
        yield
    finally:
        _INTERNAL_READ.reset(token)


def current_verb_ceilings() -> VerbCeilings:
    """Return the active ambient wire ceilings for bounded verbs."""
    return _VERB_CEILINGS.get() or _DEFAULT_VERB_CEILINGS


@contextmanager
def verb_ceilings(
    *,
    glob_max_count: int | None = None,
    search_limit: int | None = None,
    traverse_limit: int | None = None,
    traverse_depth: int | None = None,
    versions_limit: int | None = None,
    read_bytes: int | None = None,
    batch_items: int | None = None,
    edit_bytes: int | None = None,
) -> Generator[None]:
    """Tighten ambient wire ceilings for bounded verbs, lists, reads, and edits."""
    cur = current_verb_ceilings()
    nxt = VerbCeilings(
        glob_max_count=_tighter(cur.glob_max_count, glob_max_count),
        search_limit=_tighter(cur.search_limit, search_limit),
        traverse_limit=_tighter(cur.traverse_limit, traverse_limit),
        traverse_depth=_tighter(cur.traverse_depth, traverse_depth),
        versions_limit=_tighter(cur.versions_limit, versions_limit),
        read_bytes=_tighter(cur.read_bytes, read_bytes),
        batch_items=_tighter(cur.batch_items, batch_items),
        edit_bytes=_tighter(cur.edit_bytes, edit_bytes),
    )
    token = _VERB_CEILINGS.set(nxt)
    try:
        yield
    finally:
        _VERB_CEILINGS.reset(token)


@contextmanager
def no_reply_ceilings() -> Generator[None]:
    """Lift the ambient row ceiling and every verb ceiling for the duration of this block.

    A door that sends a verb's answer as its reply bounds the verb by them. A tool's
    own calls answer the tool and are no reply, so the context a tool runs in is made
    under this block, and only what the tool returns is cut for the door.
    """
    rows, verbs = _ROW_CEILING.set(None), _VERB_CEILINGS.set(None)
    try:
        yield
    finally:
        _VERB_CEILINGS.reset(verbs)
        _ROW_CEILING.reset(rows)


def current_read_budget() -> ReadBudget | None:
    """Return the active shared byte ledger for an in-flight batch ``read``, or ``None``."""
    return _READ_BUDGET.get()


@contextmanager
def read_budget(limit: int) -> Generator[ReadBudget]:
    """Install a fresh shared :class:`ReadBudget` capped at *limit* for one batch ``read``."""
    budget = ReadBudget(limit=limit)
    token = _READ_BUDGET.set(budget)
    try:
        yield budget
    finally:
        _READ_BUDGET.reset(token)


@dataclass(frozen=True, slots=True)
class Deadline:
    """An absolute instant on the monotonic clock before which a stage must finish, or none.

    Built at a stage's entry by :meth:`after` or :meth:`never`; a test
    builds one that has already passed as ``Deadline(at=-1.0)``.
    """

    at: float | None

    @classmethod
    def after(cls, seconds: float) -> Deadline:
        """The deadline *seconds* from now, the clock read once."""
        return cls(at=monotonic() + seconds)

    @classmethod
    def never(cls) -> Deadline:
        """No deadline: it never expires, has no budget to cut, and reads no clock."""
        return cls(at=None)

    def remaining(self) -> float | None:
        """The seconds left, never negative; ``None`` when there is no deadline."""
        if self.at is None:
            return None
        return max(0.0, self.at - monotonic())

    def expired(self) -> bool:
        """Whether the clock is strictly past the instant; never, with no deadline."""
        return self.at is not None and monotonic() > self.at

    def chunks(self, items: Iterable[T], size: int = CHECK_EVERY) -> Iterator[list[T]]:
        """*items* in lists of at most *size*, the clock read once before each, stopping at the deadline.

        The iterable is consumed a chunk at a time and never
        materialized. The stop carries no signal: a caller that must
        know whether every item was reached counts what it consumed
        against what it gave.
        """
        iterator = iter(items)
        while not self.expired():
            chunk = list(islice(iterator, size))
            if not chunk:
                return
            yield chunk


@dataclass(frozen=True, slots=True)
class Stopwatch:
    """Elapsed time from one instant in whole nanoseconds, read from this module's clock."""

    started: float

    @classmethod
    def start(cls) -> Stopwatch:
        """Start timing now by reading the module's monotonic clock once."""
        return cls(started=monotonic())

    def elapsed_ns(self) -> int:
        """Whole nanoseconds elapsed since :meth:`start`, never negative."""
        return max(0, round((monotonic() - self.started) * 1_000_000_000))


def clock_millis() -> int:
    """This module's monotonic clock in whole milliseconds, from no fixed start: two readings measure
    what ran between them, as a shell's ``timeout`` measures each call it starts."""
    return int(monotonic() * 1000)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _tighter(current: int | None, requested: int | None) -> int | None:
    """Tighten an optional ceiling *current* by *requested*, never raising an active cap."""
    return requested if current is None else (current if requested is None else min(current, requested))
