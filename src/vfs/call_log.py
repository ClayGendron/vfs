"""Per-call logging for the kernel, writing one ``vfs_calls`` row behind each verb, shell line, and mount change.

Every routed op in :data:`~vfs.ops.ALL_OPS`, ``cli`` in :data:`~vfs.ops.FRONT_METHODS`,
and the three mount-table mutations in :data:`MOUNT_METHODS` enters through :func:`logs_calls`.
Each call mints a ULID in :mod:`vfs.call_ids`, times its duration with :class:`~vfs.deadline.Stopwatch`,
summarizes its caller, mounts, paths, and outcome, and buffers one record on the kernel store via
``put_behind``. No statement is sent before the call returns, and any logging failure is counted as
dropped without altering the call's answer, exception, or cancellation.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import logging
import os
import socket
import weakref
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, TypeVar

from vfs.authority import Authority, effective_caller, lawful_name, owner_key
from vfs.call_ids import (
    Call,
    call_scope,
    current_call,
    current_client,
    current_session_id,
    ulid_at,
)
from vfs.deadline import Stopwatch
from vfs.kernel_store.calls import SUBJECTS_FIELD, CallFlushSnapshot, calls_kind
from vfs.ops import ALL_OPS, FRONT_METHODS, KEYED_OPS, READ_OPS, Op
from vfs.paths import resolve_path
from vfs.results import Outcome, Rows, Run
from vfs.storage.request_keys import request_key_violation

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.kernel_store.behind import DropReason
    from vfs.kernel_store.store import KernelStore

_log: Final = logging.getLogger(__name__)

LOG_PATHS: Final = 16
"""Maximum number of batch paths retained in ``vfs_calls.paths``."""

LOG_PATHS_CHARS: Final = 2_048
"""Maximum JSON character length retained in ``vfs_calls.paths``."""

_MAX_ERROR_KIND_LENGTH: Final = 64
_MAX_HOST_LENGTH: Final = 255

LossReason = Literal["bound", "never_lands", "refused", "close", "failed"]
"""Why a batch of call-log records was lost, as stored in ``vfs_call_losses.reason``."""

MOUNT_METHODS: Final[frozenset[str]] = frozenset({"add_mount", "remove_mount", "update_mount"})
"""Mount-table management methods recorded in ``vfs_calls``."""

LOGGED_METHODS: Final[frozenset[str]] = frozenset(ALL_OPS) | FRONT_METHODS | MOUNT_METHODS
"""Complete set of kernel coroutine names decorated by :func:`logs_calls`."""

_CHANGED_STATUSES: Final[frozenset[str]] = frozenset({"created", "updated", "deleted", "destroyed"})


class PathShape(NamedTuple):
    """Parameter names carrying single, target, and batch paths for one logged method."""

    one: str | None = None
    target: str | None = None
    batch: str | None = None
    iterable_batch: bool = False


OP_PATHS: Final[dict[Op, PathShape]] = {
    "read": PathShape(one="path", batch="paths"),
    "stat": PathShape(one="path", batch="paths"),
    "ls": PathShape(one="path", batch="paths"),
    "versions": PathShape(one="path", batch="paths"),
    "delete": PathShape(one="path", batch="paths"),
    "restore": PathShape(one="path", batch="paths"),
    "chmod": PathShape(one="path", batch="paths"),
    "traverse": PathShape(one="path", batch="paths"),
    "edit": PathShape(one="path", batch="paths"),
    "write": PathShape(one="path", batch="entries", iterable_batch=True),
    "tree": PathShape(one="path"),
    "mkdir": PathShape(one="path"),
    "destroy": PathShape(one="path"),
    "accept_body": PathShape(one="path"),
    "exec": PathShape(one="path"),
    "grant": PathShape(one="path"),
    "revoke": PathShape(one="path"),
    "grants": PathShape(one="path"),
    "set_posture": PathShape(one="path"),
    "add_member": PathShape(one="path"),
    "remove_member": PathShape(one="path"),
    "move": PathShape(one="src", target="dest", batch="moves", iterable_batch=True),
    "copy": PathShape(one="src", target="dest", batch="copies", iterable_batch=True),
    "mkedge": PathShape(one="source", target="target", batch="edges", iterable_batch=True),
    "rmedge": PathShape(one="source", target="target", batch="edges", iterable_batch=True),
    "glob": PathShape(batch="paths"),
    "grep": PathShape(batch="paths"),
    "search": PathShape(batch="paths"),
}
"""Path parameter shapes for every routed operation in :data:`~vfs.ops.ALL_OPS`."""

CALL_PATHS: Final[dict[str, PathShape]] = {
    **OP_PATHS,
    "cli": PathShape(one="cwd"),
    "add_mount": PathShape(one="path"),
    "remove_mount": PathShape(one="path"),
    "update_mount": PathShape(one="path"),
}
"""Path parameter shapes for every logged method on the kernel."""


class _CallerFields(NamedTuple):
    """Cached call-log attribution fields extracted from one :class:`~vfs.authority.Authority`."""

    actor: str
    actor_kind: str
    provenance: str
    owner_key: str
    source_identity: str | None
    subjects: tuple[str, ...]


class _ObservedIterable:
    """Single-pass lazy wrapper counting and sampling paths as the verb consumes a batch iterable."""

    __slots__ = ("_source", "count", "first_path", "paths")

    def __init__(self, source: Iterable[object]) -> None:
        self._source = source
        self.count = 0
        self.first_path: str | None = None
        self.paths: list[str] = []

    def __iter__(self) -> Iterator[object]:
        for item in self._source:
            self.count += 1
            if self.count <= LOG_PATHS:
                normalized = _normalize_path(_element_path(item))
                if self.count == 1:
                    self.first_path = normalized
                if normalized is not None:
                    self.paths.append(normalized)
            yield item


@dataclass(slots=True)
class _OpenEpisode:
    """One active loss episode for a single reason until a flush confirms its current row count."""

    episode: int
    reason: LossReason
    rows: int
    confirmed_rows: int
    first_started_at: datetime
    last_started_at: datetime


@dataclass(frozen=True, slots=True)
class _SentSnapshot:
    """What the latest flush prepared to write, awaiting confirmation from ``landed``."""

    writer_ended: bool
    closed_running: bool
    episodes: tuple[tuple[LossReason, int, int], ...]


def _host_name() -> str | None:
    """Read the host name clipped to 255 characters, returning ``None`` on error, empty, or NUL bytes."""
    try:
        raw = socket.gethostname()
    except OSError:
        return None
    clean = str.__str__(raw).replace("\x00", "")
    return clean[:_MAX_HOST_LENGTH] if clean else None


@functools.lru_cache(maxsize=1_024)
def _caller_fields(authority: Authority) -> _CallerFields:
    """Extract plain-string caller fields and sorted subject names once per authority."""
    source = authority.source_identity
    return _CallerFields(
        actor=str.__str__(authority.actor.sub),
        actor_kind=str.__str__(authority.actor.kind),
        provenance=str.__str__(authority.provenance),
        owner_key=owner_key(authority),
        source_identity=None if source is None else str.__str__(source),
        subjects=tuple(sorted({str.__str__(name) for name in authority.subject_names})),
    )


def _normalize_path(raw: object) -> str | None:
    """Return the normalized canonical path string for *raw*, or ``None`` when invalid."""
    if not isinstance(raw, str):
        return None
    resolved = resolve_path(str.__str__(raw), mutation=False)
    return None if resolved.path is None else str.__str__(resolved.path)


def _element_path(item: object) -> str | None:
    """Extract the raw path string from one batch element, or ``None`` if unrecognized."""
    if isinstance(item, str):
        return item
    if isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[0], str):
        return item[0]
    for attr in ("path", "src", "source"):
        value = getattr(item, attr, None)
        if isinstance(value, str):
            return value
    return None


def _encode_paths(kept: list[str]) -> str | None:
    """Encode *kept* as compact JSON within :data:`LOG_PATHS_CHARS`, trimming trailing paths."""
    items = list(kept)
    while items:
        encoded = json.dumps(items, separators=(",", ":"), ensure_ascii=False)
        if len(encoded) <= LOG_PATHS_CHARS:
            return encoded
        items.pop()
    return None


def _summarize_paths(verb: str, arguments: Mapping[str, object]) -> tuple[str | None, str | None, int, str | None]:
    """Return ``(path, target, path_count, paths_json)`` from bound arguments for *verb*."""
    shape = CALL_PATHS[verb]
    if shape.batch is not None and (raw_batch := arguments.get(shape.batch)) is not None:
        if isinstance(raw_batch, _ObservedIterable):
            count = raw_batch.count
            if count == 0:
                return (None, None, 0, None)
            if count == 1:
                return (raw_batch.first_path, None, 1, None)
            return (None, None, count, _encode_paths(raw_batch.paths))
        if isinstance(raw_batch, (list, tuple)):
            count = len(raw_batch)
            if count == 0:
                return (None, None, 0, None)
            if count == 1:
                return (_normalize_path(_element_path(raw_batch[0])), None, 1, None)
            kept = [p for item in raw_batch[:LOG_PATHS] if (p := _normalize_path(_element_path(item))) is not None]
            return (None, None, count, _encode_paths(kept))
        return (None, None, 0, None)

    raw_one = arguments.get(shape.one) if shape.one is not None else None
    if verb == "add_mount" and raw_one is None:
        storage = arguments.get("storage")
        storage_name = getattr(storage, "name", None)
        if isinstance(storage_name, str) and storage_name:
            raw_one = storage_name
    raw_target = arguments.get(shape.target) if shape.target is not None else None
    if raw_one is None and raw_target is None:
        return (None, None, 0, None)
    return (_normalize_path(raw_one), _normalize_path(raw_target), 1, None)


def _valid_request_key(verb: str, arguments: Mapping[str, object]) -> str | None:
    """Return the unwrapped request key when *verb* is keyed and the key is valid, else ``None``."""
    if verb not in KEYED_OPS:
        return None
    raw = arguments.get("request_key")
    if not isinstance(raw, str) or request_key_violation(raw) is not None:
        return None
    return str.__str__(raw)


def _validated_client() -> str | None:
    """Return the active MCP client label when lawful under principal-name rules, else ``None``."""
    raw = current_client()
    if not isinstance(raw, str) or not lawful_name(raw):
        return None
    return str.__str__(raw)


def _outcome_fields(
    verb: str,
    outcome_kind: Literal["returned", "raised", "cancelled"],
    answer: object,
) -> tuple[str, str | None, int | None, int | None, int | None]:
    """Return ``(status, error_kind, exit_code, rows, rows_changed)`` for one finished call."""
    if outcome_kind != "returned":
        return (outcome_kind, None, None, None, None)
    if not isinstance(answer, Outcome):
        return ("ok", None, None, None, None)
    status = "ok" if answer.success else "error"
    first_fatal = next((err for err in answer.errors if err.is_fatal), None)
    error_kind = None if first_fatal is None else str.__str__(first_fatal.kind)[:_MAX_ERROR_KIND_LENGTH]
    exit_code = answer.exit_code if isinstance(answer, Run) else None
    if isinstance(answer, Rows):
        rows_count: int | None = len(answer)
        rows_changed: int | None = (
            None
            if verb in READ_OPS
            else sum(1 for row in answer.rows if getattr(row, "status", None) in _CHANGED_STATUSES)
        )
    else:
        rows_count = None
        rows_changed = None
    return (status, error_kind, exit_code, rows_count, rows_changed)


# ---------------------------------------------------------------------------
# Writer and loss accounting
# ---------------------------------------------------------------------------


class CallAccount:
    """Per-writer loss and completeness account updated outside the droppable behind buffer."""

    def __init__(self, *, safe_now: Callable[[], datetime]) -> None:
        self._safe_now = safe_now
        self._writer: str | None = None
        self._started_at: datetime | None = None
        self._host = _host_name()
        self._pid = os.getpid()
        self._active = False
        self._closing = False
        self._writer_confirmed = False
        self._ended_confirmed = False
        self._closing_flushed_with_running = False
        self._running: dict[str, datetime] = {}
        self._waiting: dict[str, datetime] = {}
        self._rows_put = 0
        self._rows_written = 0
        self._rows_dropped = 0
        self._open_episodes: dict[LossReason, _OpenEpisode] = {}
        self._next_episode = 1
        self._last_sent: _SentSnapshot | None = None
        self._last_complete_through: datetime | None = None
        self.failed = 0
        self._warned_account_failure = False

    @property
    def writer(self) -> str:
        """This writer's ULID, lazily minted on first call or inspection."""
        self._ensure_identity()
        assert self._writer is not None
        return self._writer

    @property
    def is_closing(self) -> bool:
        """Whether the behind writer has signalled close."""
        return self._closing

    @property
    def waiting_count(self) -> int:
        """Number of this writer's records currently waiting in the behind buffer or in flight."""
        return len(self._waiting)

    def reset_after_fork(self) -> None:
        """Reset every field in a forked child so it becomes a new writer ignoring parent records."""
        self._writer = None
        self._started_at = None
        self._host = _host_name()
        self._pid = os.getpid()
        self._active = False
        self._closing = False
        self._writer_confirmed = False
        self._ended_confirmed = False
        self._closing_flushed_with_running = False
        self._running.clear()
        self._waiting.clear()
        self._rows_put = 0
        self._rows_written = 0
        self._rows_dropped = 0
        self._open_episodes.clear()
        self._next_episode = 1
        self._last_sent = None
        self._last_complete_through = None
        self.failed = 0
        self._warned_account_failure = False

    def stamp_start(self, now: datetime) -> datetime:
        """Clamp *now* upward to the last sent ``complete_through`` so a backwards clock never breaks the promise."""
        try:
            return self._on_stamp_start(now)
        except Exception:
            self._record_defect()
            return now

    def enter_call(self, call_id: str, started_at: datetime) -> bool:
        """Register an in-flight call and return whether the behind task should wake for the first writer row."""
        try:
            return self._on_enter_call(call_id, started_at)
        except Exception:
            self._record_defect()
            return False

    def put_record(self, call_id: str, started_at: datetime) -> None:
        """Move *call_id* from running to waiting without an intervening await and count it as put."""
        try:
            self._on_put_record(call_id, started_at)
        except Exception:
            self._record_defect()

    def record_failed(self, call_id: str, started_at: datetime) -> None:
        """Record a call whose log record could not be built or buffered under reason ``failed``."""
        try:
            self._on_record_failed(call_id, started_at)
        except Exception:
            self._record_defect()

    def dropped(self, rows: Sequence[Mapping[str, object]], reason: DropReason) -> None:
        """Count dropped records owned by this writer and widen or open the episode for *reason*."""
        try:
            self._on_dropped(rows, reason)
        except Exception:
            self._record_defect()

    def landed(self, rows: Sequence[Mapping[str, object]]) -> None:
        """Count committed records owned by this writer and confirm the last flushed snapshot."""
        try:
            self._on_landed(rows)
        except Exception:
            self._record_defect()

    def owes(self) -> bool:
        """Return whether the account has unconfirmed writer, close, or episode state to flush."""
        try:
            return self._on_owes()
        except Exception:
            self._record_defect()
            return False

    def closing(self) -> None:
        """Mark that the behind writer has begun closing."""
        try:
            self._on_closing()
        except Exception:
            self._record_defect()

    def prepare_flush(self, records: Sequence[Mapping[str, object]]) -> CallFlushSnapshot | None:
        """Build the absolute writer and open-episode rows for one flush transaction."""
        try:
            return self._on_prepare_flush(records)
        except Exception:
            self._record_defect()
            return None

    # -------------------------------------------------------------------
    # Unguarded internal transitions
    # -------------------------------------------------------------------

    def _record_defect(self) -> None:
        self.failed += 1
        if not self._warned_account_failure:
            self._warned_account_failure = True
            _log.error(
                "call log account failed; further call-log account errors are suppressed",
                exc_info=True,
            )

    def _ensure_identity(self, instant: datetime | None = None) -> None:
        if self._writer is None:
            started = instant if instant is not None else self._safe_now()
            self._started_at = started
            self._writer = ulid_at(started)

    def _open_drop(self, reason: LossReason, started_at: datetime) -> None:
        episode = self._open_episodes.get(reason)
        if episode is None:
            self._open_episodes[reason] = _OpenEpisode(
                episode=self._next_episode,
                reason=reason,
                rows=1,
                confirmed_rows=0,
                first_started_at=started_at,
                last_started_at=started_at,
            )
            self._next_episode += 1
            return
        episode.rows += 1
        if started_at < episode.first_started_at:
            episode.first_started_at = started_at
        if started_at > episode.last_started_at:
            episode.last_started_at = started_at

    def _on_stamp_start(self, now: datetime) -> datetime:
        if self._last_complete_through is not None and now < self._last_complete_through:
            return self._last_complete_through
        return now

    def _on_enter_call(self, call_id: str, started_at: datetime) -> bool:
        self._ensure_identity(started_at)
        self._active = True
        self._running[call_id] = started_at
        return not self._writer_confirmed

    def _on_put_record(self, call_id: str, started_at: datetime) -> None:
        self._ensure_identity(started_at)
        self._active = True
        self._waiting[call_id] = started_at
        self._rows_put += 1
        self._running.pop(call_id, None)

    def _on_record_failed(self, call_id: str, started_at: datetime) -> None:
        self._ensure_identity(started_at)
        self._active = True
        self._running.pop(call_id, None)
        if self._waiting.pop(call_id, None) is None:
            self._rows_put += 1
        self._rows_dropped += 1
        self._open_drop("failed", started_at)

    def _on_dropped(self, rows: Sequence[Mapping[str, object]], reason: DropReason) -> None:
        for row in rows:
            cid = row.get("call_id")
            if isinstance(cid, str) and (started := self._waiting.pop(cid, None)) is not None:
                self._rows_dropped += 1
                self._open_drop(reason, started)

    def _on_landed(self, rows: Sequence[Mapping[str, object]]) -> None:
        for row in rows:
            cid = row.get("call_id")
            if isinstance(cid, str) and self._waiting.pop(cid, None) is not None:
                self._rows_written += 1
        sent = self._last_sent
        self._last_sent = None
        if sent is None:
            return
        self._writer_confirmed = True
        if sent.writer_ended:
            self._ended_confirmed = True
        if sent.closed_running:
            self._closing_flushed_with_running = True
        for reason, ep_no, rows_sent in sent.episodes:
            episode = self._open_episodes.get(reason)
            if episode is not None and episode.episode == ep_no:
                episode.confirmed_rows = max(episode.confirmed_rows, rows_sent)
                if episode.rows == episode.confirmed_rows:
                    del self._open_episodes[reason]

    def _on_owes(self) -> bool:
        if not self._active:
            return False
        if not self._writer_confirmed:
            return True
        if self._closing and not self._ended_confirmed and not (self._closing_flushed_with_running and self._running):
            return True
        return any(ep.rows > ep.confirmed_rows for ep in self._open_episodes.values())

    def _on_closing(self) -> None:
        self._closing = True

    def _on_prepare_flush(self, records: Sequence[Mapping[str, object]]) -> CallFlushSnapshot | None:
        self._last_sent = None
        if not self._active:
            return None
        now = self._safe_now()
        self._ensure_identity(now)
        assert self._writer is not None and self._started_at is not None

        batch_ids = {cid for row in records if isinstance((cid := row.get("call_id")), str)}
        own_in_batch = sum(1 for cid in batch_ids if cid in self._waiting)
        effective_now = now if self._last_complete_through is None else max(now, self._last_complete_through)

        earliest = effective_now
        has_other_waiting = False
        for cid, started in self._waiting.items():
            if cid not in batch_ids:
                has_other_waiting = True
                if started < earliest:
                    earliest = started
        for started in self._running.values():
            if started < earliest:
                earliest = started

        if self._last_complete_through is None:
            self._last_complete_through = earliest
        else:
            self._last_complete_through = max(self._last_complete_through, earliest)
        complete_through = self._last_complete_through

        ended_at = complete_through if (self._closing and not has_other_waiting and not self._running) else None
        writer_row: dict[str, object] = {
            "writer": self._writer,
            "host": self._host,
            "pid": self._pid,
            "started_at": self._started_at,
            "written_at": now,
            "complete_through": complete_through,
            "ended_at": ended_at,
            "rows_put": self._rows_put,
            "rows_written": self._rows_written + own_in_batch,
            "rows_dropped": self._rows_dropped,
        }
        ordered_eps = sorted(self._open_episodes.values(), key=lambda ep: ep.episode)
        episode_rows = [
            {
                "writer": self._writer,
                "episode": ep.episode,
                "reason": ep.reason,
                "rows": ep.rows,
                "first_started_at": ep.first_started_at,
                "last_started_at": ep.last_started_at,
                "recorded_at": now,
            }
            for ep in ordered_eps
        ]
        self._last_sent = _SentSnapshot(
            writer_ended=ended_at is not None,
            closed_running=self._closing and not has_other_waiting and bool(self._running),
            episodes=tuple((ep.reason, ep.episode, ep.rows) for ep in ordered_eps),
        )
        return CallFlushSnapshot(writer_row=writer_row, episode_rows=episode_rows)


# ---------------------------------------------------------------------------
# CallLog coordinator
# ---------------------------------------------------------------------------


_LIVE_LOGS: Final[weakref.WeakSet[CallLog]] = weakref.WeakSet()


class CallLog:
    """Per-kernel call-log coordinator registering the calls behind kind and tracking loss accounting."""

    def __init__(self, store: KernelStore) -> None:
        self._store = store
        self._warned_failure = False
        self._account = CallAccount(safe_now=self._safe_now)
        self._kind = calls_kind(self._account)
        self._store.register_behind(self._kind)
        _LIVE_LOGS.add(self)

    @property
    def failed(self) -> int:
        """Count of internal defects caught inside this call log's account."""
        return self._account.failed

    @property
    def writer(self) -> str:
        """This call log's writer ULID."""
        return self._account.writer

    @property
    def is_closed(self) -> bool:
        """Whether close has begun on this call log's store or account."""
        return self._store.is_closing or self._account.is_closing

    @property
    def waiting_count(self) -> int:
        """Number of this writer's call records currently waiting to land."""
        return self._account.waiting_count

    def _after_fork(self) -> None:
        """Reset writer identity, warning state, and account state in a forked child."""
        self._warned_failure = False
        self._account.reset_after_fork()

    def _safe_now(self) -> datetime:
        """Read the store's clock, falling back to UTC wall time with one deduplicated warning on failure."""
        try:
            return self._store.now()
        except Exception:
            if not self._warned_failure:
                self._warned_failure = True
                _log.warning(
                    "call log clock failed; falling back to system clock and suppressing further call-log warnings",
                    exc_info=True,
                )
            return datetime.now(UTC)

    def begin(self, kernel: object, *, request_key: str | None) -> tuple[Call, datetime, Stopwatch]:
        """Mint one :class:`~vfs.call_ids.Call`, clamp ``started_at``, and wake the writer on the first call."""
        started_at = self._account.stamp_start(self._safe_now())
        watch = Stopwatch.start()
        parent = current_call()
        parent_call_id = parent.call_id if parent is not None and parent.kernel is kernel else None
        call = Call(
            call_id=ulid_at(started_at),
            parent_call_id=parent_call_id,
            kernel=kernel,
            session_id=current_session_id(kernel),
            request_key=request_key,
            client=_validated_client(),
        )
        if self._account.enter_call(call.call_id, started_at):
            self._store.wake_behind()
        return (call, started_at, watch)

    def finish(
        self,
        *,
        call: Call,
        started_at: datetime,
        watch: Stopwatch,
        verb: str,
        arguments: Mapping[str, object],
        default_authority: Authority | None,
        outcome_kind: Literal["returned", "raised", "cancelled"],
        answer: object,
    ) -> None:
        """Build the call record and buffer it behind without ever failing the caller."""
        try:
            elapsed_ns = watch.elapsed_ns()
            raw_authority = arguments.get("authority")
            caller = effective_caller(
                raw_authority if isinstance(raw_authority, Authority) else None,
                default_authority,
            )
            who = _caller_fields(caller)
            status, error_kind, exit_code, rows_count, rows_changed = _outcome_fields(verb, outcome_kind, answer)
            mounts_count = len(call.mounts)
            mount_path = next(iter(call.mounts)) if mounts_count == 1 else None
            path_val, target_val, path_count, paths_json = _summarize_paths(verb, arguments)
            record: dict[str, object] = {
                "call_id": call.call_id,
                "parent_call_id": call.parent_call_id,
                "started_at": started_at,
                "elapsed_ns": elapsed_ns,
                "verb": verb,
                "status": status,
                "error_kind": error_kind,
                "exit_code": exit_code,
                "rows": rows_count,
                "rows_changed": rows_changed,
                "actor": who.actor,
                "actor_kind": who.actor_kind,
                "provenance": who.provenance,
                "owner_key": who.owner_key,
                "source_identity": who.source_identity,
                "mount": mount_path,
                "mounts": mounts_count,
                "path": path_val,
                "target": target_val,
                "path_count": path_count,
                "paths": paths_json,
                "session_id": call.session_id,
                "turn_id": call.turn_id,
                "job_id": call.job_id,
                "request_key": call.request_key,
                "client": call.client,
                "arguments": None,
                "line": None,
                "stdout": None,
                "stderr": None,
                "error_message": None,
                "stdout_chars": None,
                "stderr_chars": None,
                "clipped": False,
                "version": None,
                "vid": None,
                SUBJECTS_FIELD: who.subjects,
            }
            self._account.put_record(call.call_id, started_at)
            self._store.put_behind(self._kind, (record,))
        except Exception:
            self._account.record_failed(call.call_id, started_at)
            self._store.count_dropped(1)
            self._store.wake_behind()
            if not self._warned_failure:
                self._warned_failure = True
                _log.warning(
                    "call log failed to record %s; further call-log build failures are suppressed", verb, exc_info=True
                )


def _reset_after_fork() -> None:
    """Reset every live :class:`CallLog` in a forked child to a fresh writer."""
    for call_log in list(_LIVE_LOGS):
        call_log._after_fork()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_after_fork)


def _wrap_method(name: str, method: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap one kernel coroutine in call-id scoping and behind logging."""
    signature = inspect.signature(method)
    shape = CALL_PATHS[name]

    @functools.wraps(method)
    async def logged(self: Any, *args: Any, **kwargs: Any) -> Any:
        call_log: CallLog = self._call_log
        if not self._mounts or call_log.is_closed:
            return await method(self, *args, **kwargs)
        substituted = False
        call_args: tuple[Any, ...] = ()
        call_kwargs: dict[str, Any] = {}
        try:
            bound = signature.bind(self, *args, **kwargs)
        except TypeError:
            arguments: Mapping[str, object] = {}
        else:
            if shape.iterable_batch and shape.batch is not None:
                raw_batch = bound.arguments.get(shape.batch)
                if (
                    raw_batch is not None
                    and not isinstance(raw_batch, (list, tuple, str, bytes, bytearray))
                    and isinstance(raw_batch, Iterable)
                ):
                    bound.arguments[shape.batch] = _ObservedIterable(raw_batch)
                    call_args, call_kwargs = bound.args, bound.kwargs
                    substituted = True
            bound.apply_defaults()
            arguments = bound.arguments

        call, started_at, watch = call_log.begin(
            self,
            request_key=_valid_request_key(name, arguments),
        )
        outcome_kind: Literal["returned", "raised", "cancelled"] = "returned"
        answer: object = None
        try:
            with call_scope(call):
                if substituted:
                    answer = await method(*call_args, **call_kwargs)
                else:
                    answer = await method(self, *args, **kwargs)
        except asyncio.CancelledError:
            outcome_kind = "cancelled"
            raise
        except BaseException:
            outcome_kind = "raised"
            raise
        finally:
            call_log.finish(
                call=call,
                started_at=started_at,
                watch=watch,
                verb=name,
                arguments=arguments,
                default_authority=self._default_authority,
                outcome_kind=outcome_kind,
                answer=answer,
            )
        return answer

    return logged


_Cls = TypeVar("_Cls", bound=type[Any])


def logs_calls(cls: _Cls) -> _Cls:
    """Class decorator wrapping every method in :data:`LOGGED_METHODS` on *cls* with call logging."""
    for name in sorted(LOGGED_METHODS):
        if name not in cls.__dict__:
            msg = f"{cls.__name__} is missing logged method {name!r}"
            raise AttributeError(msg)
        setattr(cls, name, _wrap_method(name, cls.__dict__[name]))
    return cls
