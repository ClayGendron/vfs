"""Per-call identity and ambient context for the call log and mount change links.

Every call entering a kernel receives a time-ordered 16-byte ULID from
:func:`ulid_at`, carried on a :class:`Call` inside a task-local context
variable. Storages read :func:`current_call_id` to stamp the call id on
version rows, rights history rows, and trash history rows inside each
change's own transaction.

This module imports only the standard library and ``python-ulid``, so every
layer of the package may read the active call without upward imports.
"""

from __future__ import annotations

import os
import threading
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, NamedTuple

from ulid import ULID

if TYPE_CHECKING:
    from collections.abc import Generator

_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_MAX_ULID_MS: Final = (1 << 48) - 1
_RAND_79_MASK: Final = (1 << 79) - 1
_RAND_80_MASK: Final = (1 << 80) - 1

_GENERATORS: Final[weakref.WeakSet[MonotonicUlid]] = weakref.WeakSet()


class MonotonicUlid:
    """Thread-safe ULID generator strictly rising within each millisecond."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_ms = -1
        self._last_rand = 0
        _GENERATORS.add(self)

    def reset_after_fork(self) -> None:
        """Replace the lock and clear cached state so a forked child draws fresh entropy."""
        self._lock = threading.Lock()
        self._last_ms = -1
        self._last_rand = 0

    def at(self, instant: datetime) -> str:
        """Mint a 26-character ULID from *instant* in UTC, strictly rising within the same millisecond."""
        ms = _epoch_ms(instant)
        with self._lock:
            if ms == self._last_ms:
                next_rand = (self._last_rand + 1) & _RAND_80_MASK
                if next_rand == 0:
                    ms = min(ms + 1, _MAX_ULID_MS)
                    self._last_ms = ms
                self._last_rand = next_rand
            else:
                self._last_ms = ms
                self._last_rand = int.from_bytes(os.urandom(10), "big") & _RAND_79_MASK
            rand = self._last_rand
        return str(ULID.from_bytes(ms.to_bytes(6, "big") + rand.to_bytes(10, "big")))


def _reset_generators_after_fork() -> None:
    """Reset every live :class:`MonotonicUlid` after ``os.fork()``."""
    for generator in list(_GENERATORS):
        generator.reset_after_fork()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_generators_after_fork)


_CALL_ULIDS: Final = MonotonicUlid()


@dataclass(slots=True)
class Call:
    """One in-flight call on a kernel with its identity, parent, labels, and touched mounts."""

    call_id: str
    parent_call_id: str | None
    kernel: object
    session_owner_id: str | None = None
    session_id: str | None = None
    turn_id: str | None = None
    turn_number: int | None = None
    job_id: str | None = None
    request_key: str | None = None
    client: str | None = None
    mounts: set[str] = field(default_factory=set)

    def note_mount(self, mount_path: str) -> None:
        """Record that this call reached the mount at *mount_path*."""
        self.mounts.add(mount_path)


class SessionLabel(NamedTuple):
    """What a call through a session names: the session, and the turn its handle was in when the call began.

    ``turn_id`` is ``None`` and ``turn_number`` is 0 for a call made outside any turn.
    """

    owner_id: str
    id: str
    turn_id: str | None
    turn_number: int


_CURRENT_CALL: Final[ContextVar[Call | None]] = ContextVar("vfs_current_call", default=None)
_CURRENT_SESSION: Final[ContextVar[tuple[object | None, SessionLabel] | None]] = ContextVar(
    "vfs_current_session", default=None
)
_CURRENT_CLIENT: Final[ContextVar[str | None]] = ContextVar("vfs_current_client", default=None)


def ulid_at(instant: datetime) -> str:
    """Mint a 26-character ULID from *instant* in UTC, strictly rising within the same millisecond.

    The 48-bit millisecond timestamp comes directly from *instant* without
    clamping past timestamps upward. Calls generated within the same millisecond
    increment their 80-bit random suffix under a lock so primary-key order stays
    deterministic.
    """
    return _CALL_ULIDS.at(instant)


def floor_ulid(instant: datetime) -> str:
    """Return the lowest ULID at *instant*'s millisecond (zero random bits); older milliseconds sort strictly below."""
    ms = _epoch_ms(instant)
    return str(ULID.from_bytes(ms.to_bytes(6, "big") + b"\x00" * 10))


def current_call() -> Call | None:
    """Return the active :class:`Call` for the current task, or ``None`` outside a kernel call."""
    return _CURRENT_CALL.get()


def current_call_id() -> str | None:
    """Return the active call's ULID string, or ``None`` when no kernel call is running."""
    active = _CURRENT_CALL.get()
    return None if active is None else active.call_id


def note_current_mount(kernel: object, mount_path: str) -> None:
    """Record *mount_path* on the active call when that call belongs to *kernel*."""
    active = _CURRENT_CALL.get()
    if active is not None and active.kernel is kernel:
        active.note_mount(mount_path)


@contextmanager
def call_scope(call: Call) -> Generator[Call]:
    """Bind *call* as the active call for the duration of the block and restore the prior one on exit."""
    token = _CURRENT_CALL.set(call)
    try:
        yield call
    finally:
        _CURRENT_CALL.reset(token)


@contextmanager
def session_scope(label: SessionLabel, *, kernel: object | None = None) -> Generator[None]:
    """Bind *label* (optionally scoped to *kernel*) for the duration of the block."""
    token = _CURRENT_SESSION.set((kernel, label))
    try:
        yield
    finally:
        _CURRENT_SESSION.reset(token)


@contextmanager
def no_session_scope() -> Generator[None]:
    """Bind no session for the duration of the block, so a change the kernel makes there is no session's change."""
    token = _CURRENT_SESSION.set(None)
    try:
        yield
    finally:
        _CURRENT_SESSION.reset(token)


def current_session(kernel: object | None = None) -> SessionLabel | None:
    """Return the active session's label matching *kernel*, or ``None`` when none applies."""
    bound = _CURRENT_SESSION.get()
    if bound is None:
        return None
    owner, label = bound
    if owner is None or kernel is None or owner is kernel:
        return label
    return None


@contextmanager
def client_scope(client: str | None) -> Generator[None]:
    """Bind the reported MCP *client* label for the duration of the block."""
    token = _CURRENT_CLIENT.set(client)
    try:
        yield
    finally:
        _CURRENT_CLIENT.reset(token)


def current_client() -> str | None:
    """Return the active reported MCP client label, or ``None`` outside a served call."""
    return _CURRENT_CLIENT.get()


def _epoch_ms(instant: datetime) -> int:
    """Exact UTC milliseconds since the Unix epoch, clamped to the 48-bit ULID range."""
    utc = instant.replace(tzinfo=UTC) if instant.tzinfo is None else instant.astimezone(UTC)
    delta = utc - _EPOCH
    ms = delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000
    return min(max(ms, 0), _MAX_ULID_MS)
