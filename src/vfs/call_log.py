"""Per-call logging for the kernel, writing one ``vfs_calls`` row behind each verb, shell line, and mount change.

Every routed op in :data:`~vfs.ops.ALL_OPS`, ``cli`` in :data:`~vfs.ops.FRONT_METHODS`,
and the three mount-table mutations in :data:`MOUNT_METHODS` enters through :func:`logs_calls`.
Each call mints a ULID in :mod:`vfs.call_ids`, times its duration with :class:`~vfs.deadline.Stopwatch`,
summarizes its caller, mounts, paths, and outcome, and buffers one record on the kernel store via
``put_behind``. No statement is sent for the call's row before the call returns, and any logging failure is counted as
dropped without altering the call's answer, exception, or cancellation. When ``log=False``, each
call still mints a ULID and binds ``current_call()`` without timing, summarizing, registering a
behind kind or destroyer, or opening the kernel store.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import logging
import math
import os
import socket
import weakref
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence, Sized
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import islice
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol, TypeVar, assert_never, cast

from vfs.authority import Authority, effective_caller, lawful_name, owner_key
from vfs.call_ids import (
    Call,
    call_scope,
    current_call,
    current_client,
    current_session,
    ulid_at,
)
from vfs.deadline import Stopwatch
from vfs.kernel_store.behind import FLUSH_ROWS
from vfs.kernel_store.calls import (
    SUBJECTS_FIELD,
    CallFlushSnapshot,
    call_writers_destroyer,
    calls_destroyer,
    calls_kind,
    storable,
)
from vfs.kernel_store.claims import claims_destroyer
from vfs.models import EntryRow
from vfs.models.kernel_rows import MAX_ERROR_KIND_LENGTH, MAX_LABEL_LENGTH
from vfs.ops import ALL_OPS, FRONT_METHODS, KEYED_OPS, LOGGED_TEXT, READ_OPS, Op
from vfs.params import PARAMS, ParamKind
from vfs.paths import resolve_path
from vfs.permissions import PermissionMap
from vfs.result_errors import ENGINE_ERROR_KEY, ErrorKind, ResultError, kind_family
from vfs.results import Outcome, Rows, Run
from vfs.results.execution import ExecStreams
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import request_key_violation
from vfs.vid import is_vid

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.kernel_store.behind import BehindKind, DropReason
    from vfs.kernel_store.store import KernelStore


# ---------------------------------------------------------------------------
# Options and path shapes
# ---------------------------------------------------------------------------

_log: Final = logging.getLogger(__name__)

LOG_PATHS: Final = 16
"""Maximum number of batch paths retained in ``vfs_calls.paths``."""

LOG_PATHS_CHARS: Final = 2_048
"""Maximum JSON character length retained in ``vfs_calls.paths``."""

LOG_TEXT_CHARS: Final = 8_192
"""Maximum character length retained in each text column of ``vfs_calls``."""

LOG_LIFETIME: Final = timedelta(days=365)
"""Default minimum lifetime of call-log rows before ``destroy`` removes them."""


def validate_log_options(
    *,
    log: object,
    log_text: object,
    log_lifetime: object,
) -> tuple[bool, bool, timedelta | None]:
    """Validate ``log``, ``log_text``, and ``log_lifetime`` constructor options before any I/O."""
    if not isinstance(log, bool):
        msg = f"log must be a bool, got {type(log).__name__}"
        raise TypeError(msg)
    if not isinstance(log_text, bool):
        msg = f"log_text must be a bool, got {type(log_text).__name__}"
        raise TypeError(msg)
    if log_lifetime is not None:
        if not isinstance(log_lifetime, timedelta):
            msg = f"log_lifetime must be a timedelta or None, got {type(log_lifetime).__name__}"
            raise TypeError(msg)
        if log_lifetime <= timedelta(0):
            msg = f"log_lifetime must be greater than zero, got {log_lifetime!r}"
            raise ValueError(msg)
    return (log, log_text if log else False, log_lifetime)


LossReason = Literal["bound", "never_lands", "refused", "close", "failed"]
"""Why a batch of call-log records was lost, as stored in ``vfs_call_losses.reason``."""

MOUNT_METHODS: Final[frozenset[str]] = frozenset({"add_mount", "remove_mount", "update_mount"})
"""Mount-table management methods recorded in ``vfs_calls``."""

LOGGED_METHODS: Final[frozenset[str]] = frozenset(ALL_OPS) | FRONT_METHODS | MOUNT_METHODS
"""Complete set of kernel coroutine names decorated by :func:`logs_calls`."""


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
        self._last_sent = None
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
    """Per-kernel coordinator registering call logging and destroyers, or minting ids only when ``log=False``."""

    def __init__(
        self,
        store: KernelStore,
        *,
        log: bool = True,
        log_text: bool = True,
        log_lifetime: timedelta | None = LOG_LIFETIME,
    ) -> None:
        self._store = store
        self._enabled = log
        self._log_text = log_text if log else False
        self._lifetime = log_lifetime
        self._warned_failure = False
        self._account: CallAccount | None = None
        self._kind: BehindKind | None = None
        if self._enabled:
            account = CallAccount(safe_now=self._safe_now)
            kind = calls_kind(account)
            self._account = account
            self._kind = kind
            self._store.register_behind(kind)
            if self._lifetime is not None:
                self._store.register_destroyer("calls", calls_destroyer(self._lifetime))
                self._store.register_destroyer("call_writers", call_writers_destroyer(self._lifetime))
            _LIVE_LOGS.add(self)
        if self._lifetime is not None:
            self._store.register_destroyer("call_claims", claims_destroyer(self._lifetime))

    @property
    def enabled(self) -> bool:
        """Whether this kernel writes call-log rows."""
        return self._enabled

    @property
    def failed(self) -> int:
        """Count of internal defects caught inside this call log's account."""
        return 0 if self._account is None else self._account.failed

    @property
    def writer(self) -> str:
        """This call log's writer ULID."""
        if self._account is None:
            msg = "call log is disabled"
            raise RuntimeError(msg)
        return self._account.writer

    @property
    def is_closed(self) -> bool:
        """Whether close has begun on this call log's store or account."""
        return self._store.is_closing or (self._account is not None and self._account.is_closing)

    @property
    def waiting_count(self) -> int:
        """Number of this writer's call records currently waiting to land."""
        return 0 if self._account is None else self._account.waiting_count

    def _after_fork(self) -> None:
        """Reset writer identity, warning state, and account state in a forked child."""
        self._warned_failure = False
        assert self._account is not None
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

    def begin_id_only(self, kernel: object) -> Call:
        """Mint one :class:`~vfs.call_ids.Call` when logging is off without opening the store or building a row."""
        started_at = self._safe_now()
        parent = current_call()
        parent_call_id = parent.call_id if parent is not None and parent.kernel is kernel else None
        return Call(call_id=ulid_at(started_at), parent_call_id=parent_call_id, kernel=kernel)

    def begin(self, kernel: object, *, request_key: str | None) -> tuple[Call, datetime, Stopwatch]:
        """Mint one :class:`~vfs.call_ids.Call`, clamp ``started_at``, and wake the writer on the first call."""
        assert self._account is not None
        started_at = self._account.stamp_start(self._safe_now())
        watch = Stopwatch.start()
        parent = current_call()
        parent_call_id = parent.call_id if parent is not None and parent.kernel is kernel else None
        call = Call(
            call_id=ulid_at(started_at),
            parent_call_id=parent_call_id,
            kernel=kernel,
            request_key=request_key,
            client=_validated_client(),
        )
        label = current_session(kernel)
        if label is not None:
            call.session_owner_id, call.session_id, call.turn_id, call.turn_number = label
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
        defaults: Mapping[str, object],
        default_authority: Authority | None,
        outcome_kind: Literal["returned", "raised", "cancelled"],
        answer: object,
    ) -> None:
        """Build the call record and buffer it behind without ever failing the caller."""
        assert self._account is not None and self._kind is not None
        try:
            elapsed_ns = watch.elapsed_ns()
            raw_authority = arguments.get("authority")
            caller = effective_caller(
                raw_authority if isinstance(raw_authority, Authority) else None,
                default_authority,
            )
            logged_answer = answer.run if outcome_kind == "returned" and isinstance(answer, ExecStreams) else answer
            who = _caller_fields(caller)
            outcome = _outcome_fields(verb, outcome_kind, logged_answer)
            mounts_count = len(call.mounts)
            mount_path = next(iter(call.mounts)) if mounts_count == 1 else None
            path_val, target_val, path_count, paths_json = _summarize_paths(verb, arguments)

            stdout_chars: int | None = None
            stderr_chars: int | None = None
            raw_stdout: str | None = None
            raw_stderr: str | None = None
            if outcome_kind == "returned" and isinstance(logged_answer, Run):
                raw_stdout = str.__str__(logged_answer.stdout)
                raw_stderr = str.__str__(logged_answer.stderr)
                stdout_chars = len(raw_stdout)
                stderr_chars = len(raw_stderr)

            arguments_json: str | None = None
            line_text: str | None = None
            stdout_text: str | None = None
            stderr_text: str | None = None
            error_msg: str | None = None
            clipped = False

            if not self._log_text:
                clipped = False
            elif self._account.waiting_count >= _SHED_WAITING:
                clipped = True
            else:
                arguments_json, args_clipped = _encode_arguments(verb, arguments, defaults)
                clipped = args_clipped
                if verb == "cli":
                    raw_line = arguments.get("line")
                    if isinstance(raw_line, str):
                        line_text, line_clipped = _clip_text(raw_line)
                        clipped = clipped or line_clipped
                if raw_stdout is not None:
                    stdout_text, out_clipped = _clip_text(raw_stdout)
                    clipped = clipped or out_clipped
                if raw_stderr is not None:
                    stderr_text, err_clipped = _clip_text(raw_stderr)
                    clipped = clipped or err_clipped
                error_msg, msg_clipped = _extract_error_message(verb, outcome_kind, logged_answer, outcome.first_fatal)
                clipped = clipped or msg_clipped

            record: dict[str, object] = {
                "call_id": call.call_id,
                "parent_call_id": call.parent_call_id,
                "started_at": started_at,
                "elapsed_ns": elapsed_ns,
                "verb": verb,
                "status": outcome.status,
                "error_kind": outcome.error_kind,
                "exit_code": outcome.exit_code,
                "rows": outcome.rows,
                "rows_changed": outcome.rows_changed,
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
                "session_owner_id": call.session_owner_id,
                "session_id": call.session_id,
                "turn_id": call.turn_id,
                "turn_number": call.turn_number,
                "job_id": call.job_id,
                "request_key": call.request_key,
                "client": call.client,
                "arguments": arguments_json,
                "line": line_text,
                "stdout": stdout_text,
                "stderr": stderr_text,
                "error_message": error_msg,
                "stdout_chars": stdout_chars,
                "stderr_chars": stderr_chars,
                "clipped": clipped,
                "version": outcome.version,
                "vid": outcome.vid,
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


# ---------------------------------------------------------------------------
# Method decoration
# ---------------------------------------------------------------------------

_Cls = TypeVar("_Cls", bound=type[Any])
_Method = TypeVar("_Method", bound="Callable[..., Any]")


def logs_calls(cls: _Cls) -> _Cls:
    """Class decorator wrapping every method in :data:`LOGGED_METHODS` on *cls* with call logging."""
    for name in sorted(LOGGED_METHODS):
        if name not in cls.__dict__:
            msg = f"{cls.__name__} is missing logged method {name!r}"
            raise AttributeError(msg)
        setattr(cls, name, _wrap_method(name, cls.__dict__[name]))
    return cls


def logged_as(name: str) -> Callable[[_Method], _Method]:
    """Decorate a private kernel coroutine so each call of it is logged as the public method *name*.

    The coroutine takes the arguments of *name* by the same names, since
    the log reads a call's paths and text by name.
    """

    def decorate(method: _Method) -> _Method:
        return cast("_Method", _wrap_method(name, method))

    return decorate


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_MIN_CUT_CHARS: Final = 64
_MAX_INT_BITS: Final = 1_024
_INT32_MIN: Final = -(2**31)
_INT32_MAX: Final = 2**31 - 1
_SHED_WAITING: Final = FLUSH_ROWS
_UNAVAILABLE_PREFIX: Final = f"{ErrorKind.unavailable.value}."
_EDIT_MULTI_MATCH_MARKER: Final = "\n\nMatch at line "
_EMPTY_NAMES: Final[frozenset[str]] = frozenset()
_OMIT: Final = object()

_CHANGED_STATUSES: Final[frozenset[str]] = frozenset({"created", "updated", "deleted", "destroyed"})

_OP_PARAM_KINDS: Final[dict[Op, dict[str, ParamKind]]] = {
    op: {spec.name: spec.kind for spec in specs} for op, specs in PARAMS.items()
}
_OP_PATH_COLS: Final[dict[Op, frozenset[str]]] = {
    op: frozenset(name for name in (shape.one, shape.target, shape.batch) if name is not None)
    for op, shape in OP_PATHS.items()
}
_NON_OP_OMIT: Final[dict[str, frozenset[str]]] = {
    "cli": frozenset({"line", "cwd", "authority", "router"}),
    "add_mount": frozenset({"path", "authority"}),
    "remove_mount": frozenset({"path", "authority"}),
    "update_mount": frozenset({"path", "authority"}),
}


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


class _ObservedMapping(Mapping[object, object]):
    """Single-pass wrapper recording the first ``LOG_PATHS`` entries as ``exec`` reads a custom mapping."""

    __slots__ = ("_source", "first", "observed")

    def __init__(self, source: Mapping[object, object]) -> None:
        self._source = source
        self.first: list[tuple[object, object]] = []
        self.observed = False

    def __getitem__(self, key: object) -> object:
        self.observed = True
        value = self._source[key]
        if len(self.first) < LOG_PATHS:
            self.first.append((key, value))
        return value

    def __iter__(self) -> Iterator[object]:
        self.observed = True
        return iter(self._source)

    def __len__(self) -> int:
        return len(self._source)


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
    return clean[:MAX_LABEL_LENGTH] if clean else None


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
        subjects=authority.subject_names,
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


class _CutState:
    """Mutable per-pass flag recording whether any string or key was cut to fit."""

    __slots__ = ("cut",)

    def __init__(self) -> None:
        self.cut = False


class _OutcomeSummary(NamedTuple):
    """Extracted outcome fields, single-entry version/vid, and first fatal error for one call."""

    status: str
    error_kind: str | None
    exit_code: int | None
    rows: int | None
    rows_changed: int | None
    version: int | None
    vid: str | None
    first_fatal: ResultError | None


def _clip_text(raw: str) -> tuple[str, bool]:
    """Cut *raw* to :data:`LOG_TEXT_CHARS`, make it storable, and return ``(text, was_clipped)``."""
    plain = str.__str__(raw)
    if len(plain) > LOG_TEXT_CHARS:
        return (storable(plain[:LOG_TEXT_CHARS]), True)
    return (storable(plain), False)


def _cut_text(raw: str, limit: int, state: _CutState) -> object:
    """Encode *raw* as storable text up to *limit* characters, marking *state* when cut."""
    plain = str.__str__(raw)
    if len(plain) <= limit:
        return storable(plain)
    state.cut = True
    return {"cut": storable(plain[:limit]), "chars": len(plain)}


def _type_tag(item: object, limit: int, state: _CutState) -> dict[str, object]:
    """Encode an opaque or malformed value as its bounded type name."""
    return {"type": _cut_text(type(item).__name__, limit, state)}


def _safe_len(item: Sized) -> int | None:
    """Return ``len(item)``, or ``None`` if ``__len__`` overflows or raises."""
    try:
        return len(item)
    except Exception:
        return None


def _size_only(item: object, limit: int, state: _CutState) -> dict[str, object]:
    """Encode a body, binary value, or environment value strictly by its size."""
    if isinstance(item, memoryview):
        return {"bytes": item.nbytes}
    if isinstance(item, bytes):
        return {"bytes": bytes.__len__(item)}
    if isinstance(item, bytearray):
        return {"bytes": bytearray.__len__(item)}
    if isinstance(item, str):
        return {"chars": str.__len__(item)}
    return _type_tag(item, limit, state)


def _cut_key(key: object, limit: int, state: _CutState) -> object:
    """Encode a mapping key without leaking bytes or invoking untrusted ``__str__``."""
    if isinstance(key, str):
        return _cut_text(key, limit, state)
    if isinstance(key, (bytes, bytearray, memoryview)):
        return _size_only(key, limit, state)
    return _type_tag(key, limit, state)


def _encode_int(item: int) -> object:
    """Unwrap an integer, bounding huge values so ``json.dumps`` never hits digit caps."""
    value = int.__int__(item)
    bits = value.bit_length()
    if bits > _MAX_INT_BITS:
        return {"type": "int", "bits": bits}
    return value


def _encode_permission_map(item: PermissionMap, limit: int, state: _CutState) -> dict[str, object]:
    """Encode a :class:`~vfs.permissions.PermissionMap` bounded to :data:`LOG_PATHS` overrides."""
    return {
        "default": _cut_text(item.default, limit, state),
        "overrides": {
            "length": len(item.overrides),
            "first": [
                [_cut_text(prefix, limit, state), _cut_text(perm, limit, state)]
                for prefix, perm in islice(item.overrides, LOG_PATHS)
            ],
        },
    }


def _take_collection(item: Collection[object], length: int) -> Sequence[object]:
    """Take at most :data:`LOG_PATHS` items from *item* without walking past 16 elements."""
    if type(item) in (set, frozenset) and length <= LOG_PATHS:
        taken = list(item)
        if all(isinstance(el, str) for el in taken):
            return sorted(str.__str__(el) for el in taken)
        return taken
    return list(islice(item, LOG_PATHS))


def _encode_str_collection(item: object, limit: int, state: _CutState) -> dict[str, object]:
    """Encode a sized collection of strings as its length and up to :data:`LOG_PATHS` elements."""
    if isinstance(item, Collection) and not isinstance(item, (str, bytes, bytearray, memoryview, Mapping)):
        length = _safe_len(item)
        if length is None:
            return _type_tag(item, limit, state)
        taken = _take_collection(item, length)
        return {
            "length": length,
            "first": [
                _cut_text(el, limit, state) if isinstance(el, str) else _type_tag(el, limit, state) for el in taken
            ],
        }
    return _type_tag(item, limit, state)


def _encode_edit(item: object, limit: int, state: _CutState) -> dict[str, object]:
    """Encode one :class:`~vfs.storage.replace.EditOperation` with ``old`` and ``new`` as sizes."""
    if isinstance(item, EditOperation):
        return {
            "old": _size_only(item.old, limit, state),
            "new": _size_only(item.new, limit, state),
            "replace_all": (
                bool(item.replace_all)
                if isinstance(item.replace_all, bool)
                else _type_tag(item.replace_all, limit, state)
            ),
        }
    return _type_tag(item, limit, state)


def _encode_tool_value(item: object, limit: int, state: _CutState, *, depth: int) -> object:
    """Encode a tool's argument value as given, one collection level inside the top object."""
    if item is None:
        return None
    if isinstance(item, bool):
        return bool(item)
    if isinstance(item, int):
        return _encode_int(item)
    if isinstance(item, float):
        unwrapped = float.__float__(item)
        return unwrapped if math.isfinite(unwrapped) else str(unwrapped)
    if isinstance(item, str):
        return _cut_text(item, limit, state)
    if isinstance(item, (bytes, bytearray, memoryview)):
        return _size_only(item, limit, state)
    if isinstance(item, Mapping):
        length = _safe_len(item)
        if length is None:
            return _type_tag(item, limit, state)
        if depth >= 2:
            return {"type": _cut_text(type(item).__name__, limit, state), "length": length}
        pairs = [
            [_cut_key(k, limit, state), _encode_tool_value(v, limit, state, depth=depth + 1)]
            for k, v in islice(item.items(), LOG_PATHS)
        ]
        return {"length": length, "first": pairs}
    if isinstance(item, Collection):
        length = _safe_len(item)
        if length is None:
            return _type_tag(item, limit, state)
        if depth >= 2:
            return {"type": _cut_text(type(item).__name__, limit, state), "length": length}
        taken = _take_collection(item, length)
        return {"length": length, "first": [_encode_tool_value(v, limit, state, depth=depth + 1) for v in taken]}
    return _type_tag(item, limit, state)


def _encode_param(
    op: Op,
    name: str,
    kind: ParamKind,
    item: object,
    path_cols: frozenset[str],
    limit: int,
    state: _CutState,
) -> object:
    """Encode one parameter of routed *op* by its :data:`~vfs.params.ParamKind`."""
    match kind:
        case "path":
            if name in path_cols:
                return _OMIT
            return _cut_text(item, limit, state) if isinstance(item, str) else _type_tag(item, limit, state)
        case "path_seq" | "entries" | "pairs" | "edges" | "authority" | "request_key":
            return _OMIT
        case "bool":
            return bool(item) if isinstance(item, bool) else _type_tag(item, limit, state)
        case "int":
            return (
                _encode_int(item)
                if isinstance(item, int) and not isinstance(item, bool)
                else _type_tag(item, limit, state)
            )
        case "vid" | "version_key":
            return _cut_text(item, limit, state) if isinstance(item, str) else _type_tag(item, limit, state)
        case "range":
            if isinstance(item, (tuple, list)) and _safe_len(item) == 2:
                start, length = item
                if (
                    isinstance(start, int)
                    and not isinstance(start, bool)
                    and isinstance(length, int)
                    and not isinstance(length, bool)
                ):
                    return [_encode_int(start), _encode_int(length)]
            return _type_tag(item, limit, state)
        case "str":
            if name in LOGGED_TEXT.get(op, _EMPTY_NAMES):
                return _cut_text(item, limit, state) if isinstance(item, str) else _type_tag(item, limit, state)
            return _size_only(item, limit, state)
        case "bytes":
            return _size_only(item, limit, state)
        case "str_seq":
            if name in path_cols:
                return _OMIT
            return _encode_str_collection(item, limit, state)
        case "str_set":
            return _encode_str_collection(item, limit, state)
        case "vids":
            if isinstance(item, Mapping):
                length = _safe_len(item)
                if length is None:
                    return _type_tag(item, limit, state)
                pairs = [
                    [
                        _cut_key(k, limit, state),
                        _cut_text(v, limit, state) if isinstance(v, str) else _type_tag(v, limit, state),
                    ]
                    for k, v in islice(item.items(), LOG_PATHS)
                ]
                return {"length": length, "first": pairs}
            return _type_tag(item, limit, state)
        case "str_map":
            if isinstance(item, Mapping):
                length = _safe_len(item)
                if length is None:
                    raw = item._source if isinstance(item, _ObservedMapping) else item
                    return _type_tag(raw, limit, state)
                sample = (
                    item.first
                    if isinstance(item, _ObservedMapping) and item.observed
                    else islice(item.items(), LOG_PATHS)
                )
                pairs = [[_cut_key(k, limit, state), _size_only(v, limit, state)] for k, v in sample]
                return {"length": length, "first": pairs}
            return _type_tag(item, limit, state)
        case "edits":
            if isinstance(item, Collection) and not isinstance(item, (str, bytes, bytearray, memoryview, Mapping)):
                length = _safe_len(item)
                if length is None:
                    return _type_tag(item, limit, state)
                return {"length": length, "first": [_encode_edit(e, limit, state) for e in islice(item, LOG_PATHS)]}
            return _type_tag(item, limit, state)
        case "dict":
            return _encode_tool_value(item, limit, state, depth=0)
        case _:
            assert_never(kind)


def _encode_non_op(name: str, item: object, limit: int, state: _CutState) -> object:
    """Encode one non-column argument for ``cli`` or a mount-table mutation."""
    if name == "stdin":
        return _size_only(item, limit, state)
    if name == "limits":
        return _encode_tool_value(item, limit, state, depth=0)
    if name == "storage":
        return _cut_text(type(item).__name__, limit, state)
    if name in ("parents", "no_overlay", "owned", "refresh_caps"):
        return bool(item) if isinstance(item, bool) else _type_tag(item, limit, state)
    if name == "posture":
        return _cut_text(item, limit, state) if isinstance(item, str) else _type_tag(item, limit, state)
    if name == "permissions":
        if isinstance(item, str):
            return _cut_text(item, limit, state)
        if isinstance(item, PermissionMap):
            return _encode_permission_map(item, limit, state)
        return _type_tag(item, limit, state)
    if name == "deny_ops":
        return _encode_str_collection(item, limit, state)
    return _OMIT


def _dump_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _encode_arguments(
    verb: str,
    arguments: Mapping[str, object],
    defaults: Mapping[str, object],
) -> tuple[str | None, bool]:
    """Encode non-default arguments of *verb* as bounded compact JSON and return ``(json_or_none, clipped)``."""
    op_kinds = _OP_PARAM_KINDS.get(verb)
    non_op_omit = _NON_OP_OMIT.get(verb)
    if op_kinds is None and non_op_omit is None:
        return (None, False)

    selected: list[tuple[str, object]] = []
    for name, item in arguments.items():
        if name == "self" or item is None:
            continue
        if name in defaults:
            default = defaults[name]
            if type(item) is type(default) and item == default:
                continue
        if op_kinds is not None:
            if name not in op_kinds:
                continue
        elif non_op_omit is not None and name in non_op_omit:
            continue
        selected.append((name, item))

    if not selected:
        return (None, False)

    path_cols = _OP_PATH_COLS.get(verb, _EMPTY_NAMES)
    limit = LOG_TEXT_CHARS
    while True:
        state = _CutState()
        out: dict[str, object] = {}
        for name, item in selected:
            if op_kinds is not None:
                encoded = _encode_param(
                    verb,  # ty: ignore[invalid-argument-type]
                    name,
                    op_kinds[name],
                    item,
                    path_cols,
                    limit,
                    state,
                )
            else:
                encoded = _encode_non_op(name, item, limit, state)
            if encoded is not _OMIT:
                out[name] = encoded
        if not out:
            return (None, False)
        made = _dump_json(out)
        if len(made) <= LOG_TEXT_CHARS or limit <= _MIN_CUT_CHARS:
            break
        limit //= 2

    omitted: set[str] = set()
    while len(made) > LOG_TEXT_CHARS:
        remaining = [k for k in out if k not in omitted]
        if not remaining:
            return (None, True)
        longest_key = remaining[0]
        longest_len = len(_dump_json(out[longest_key]))
        for key in remaining[1:]:
            key_len = len(_dump_json(out[key]))
            if key_len > longest_len:
                longest_key = key
                longest_len = key_len
        out[longest_key] = {"omitted_chars": longest_len}
        omitted.add(longest_key)
        state.cut = True
        made = _dump_json(out)

    return (made, state.cut)


def _extract_error_message(
    verb: str,
    outcome_kind: Literal["returned", "raised", "cancelled"],
    answer: object,
    first_fatal: ResultError | None,
) -> tuple[str | None, bool]:
    """Return ``(error_message, clipped)`` keeping only core non-engine messages and raised class names."""
    if outcome_kind == "raised" and isinstance(answer, BaseException):
        return _clip_text(type(answer).__name__)
    if outcome_kind != "returned" or first_fatal is None:
        return (None, False)
    family = kind_family(str.__str__(first_fatal.kind))
    if family is None:
        return (None, False)
    if (
        family in (ErrorKind.internal, ErrorKind.unsupported)
        or family is ErrorKind.unavailable
        or family.value.startswith(_UNAVAILABLE_PREFIX)
    ):
        return (None, False)
    if isinstance(first_fatal.data, Mapping) and ENGINE_ERROR_KEY in first_fatal.data:
        return (None, False)
    raw_msg = str.__str__(first_fatal.message)
    if verb == "edit" and family is ErrorKind.invalid and _EDIT_MULTI_MATCH_MARKER in raw_msg:
        raw_msg = raw_msg.partition(_EDIT_MULTI_MATCH_MARKER)[0]
    return _clip_text(raw_msg)


def _outcome_fields(
    verb: str,
    outcome_kind: Literal["returned", "raised", "cancelled"],
    answer: object,
) -> _OutcomeSummary:
    """Return the extracted outcome summary for one finished call."""
    if outcome_kind != "returned":
        return _OutcomeSummary(outcome_kind, None, None, None, None, None, None, None)
    if not isinstance(answer, Outcome):
        return _OutcomeSummary("ok", None, None, None, None, None, None, None)
    status = "ok" if answer.success else "error"
    first_fatal = next((err for err in answer.errors if err.is_fatal), None)
    error_kind = None if first_fatal is None else storable(str.__str__(first_fatal.kind)[:MAX_ERROR_KIND_LENGTH])
    exit_code = answer.exit_code if isinstance(answer, Run) else None
    rows_count: int | None = None
    rows_changed: int | None = None
    version: int | None = None
    vid: str | None = None
    if isinstance(answer, Rows):
        rows_count = len(answer)
        if verb not in READ_OPS:
            changed = 0
            only_changed: object = None
            for row in answer.rows:
                if getattr(row, "status", None) in _CHANGED_STATUSES:
                    changed += 1
                    if changed == 1:
                        only_changed = row
            rows_changed = changed
            if changed == 1 and isinstance(only_changed, EntryRow):
                raw_ver = only_changed.version
                if isinstance(raw_ver, int) and not isinstance(raw_ver, bool):
                    unwrapped_ver = int.__int__(raw_ver)
                    if _INT32_MIN <= unwrapped_ver <= _INT32_MAX:
                        version = unwrapped_ver
                raw_vid = only_changed.vid
                if raw_vid is not None and is_vid(raw_vid):
                    vid = str.__str__(raw_vid)
    return _OutcomeSummary(status, error_kind, exit_code, rows_count, rows_changed, version, vid, first_fatal)


class _LoggedKernel(Protocol):
    """Minimal kernel surface read by the :func:`logs_calls` method wrapper."""

    _call_log: CallLog
    _mounts: Mapping[Any, Any]
    _default_authority: Authority | None


def _reset_after_fork() -> None:
    """Reset every live :class:`CallLog` in a forked child to a fresh writer."""
    for call_log in list(_LIVE_LOGS):
        call_log._after_fork()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_after_fork)


def _wrap_method(name: str, method: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap one kernel coroutine in call-id scoping and behind logging."""
    signature = inspect.signature(method)
    defaults: dict[str, object] = {
        param_name: param.default
        for param_name, param in signature.parameters.items()
        if param.default is not inspect.Parameter.empty
    }
    shape = CALL_PATHS[name]

    @functools.wraps(method)
    async def logged(self: _LoggedKernel, *args: Any, **kwargs: Any) -> Any:
        call_log: CallLog = self._call_log
        if not self._mounts or call_log.is_closed:
            return await method(self, *args, **kwargs)
        if not call_log.enabled:
            call = call_log.begin_id_only(self)
            with call_scope(call):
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
            elif name == "exec":
                # exec reads a custom Mapping once before gating; sample its first entries during that pass.
                raw_env = bound.arguments.get("env")
                if isinstance(raw_env, Mapping) and not isinstance(raw_env, dict):
                    bound.arguments["env"] = _ObservedMapping(raw_env)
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
        except BaseException as exc:
            outcome_kind = "raised"
            answer = exc
            raise
        finally:
            call_log.finish(
                call=call,
                started_at=started_at,
                watch=watch,
                verb=name,
                arguments=arguments,
                defaults=defaults,
                default_authority=self._default_authority,
                outcome_kind=outcome_kind,
                answer=answer,
            )
        return answer

    return logged
