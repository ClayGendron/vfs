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
from collections.abc import Iterable, Iterator, Mapping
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
from vfs.kernel_store.calls import CALLS, SUBJECTS_FIELD
from vfs.ops import ALL_OPS, FRONT_METHODS, KEYED_OPS, READ_OPS, Op
from vfs.paths import resolve_path
from vfs.results import Outcome, Rows, Run
from vfs.storage.request_keys import request_key_violation

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.kernel_store.store import KernelStore

_log: Final = logging.getLogger(__name__)

LOG_PATHS: Final = 16
"""Maximum number of batch paths retained in ``vfs_calls.paths``."""

LOG_PATHS_CHARS: Final = 2_048
"""Maximum JSON character length retained in ``vfs_calls.paths``."""

_MAX_ERROR_KIND_LENGTH: Final = 64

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


class CallLog:
    """Per-kernel call-log coordinator registering :data:`~vfs.kernel_store.calls.CALLS` and buffering rows."""

    def __init__(self, store: KernelStore) -> None:
        self._store = store
        self._store.register_behind(CALLS)
        self._warned_failure = False

    def begin(self, kernel: object, *, request_key: str | None) -> tuple[Call, datetime, Stopwatch]:
        """Mint one :class:`~vfs.call_ids.Call`, read ``started_at``, and start a :class:`~vfs.deadline.Stopwatch`."""
        try:
            started_at = self._store.now()
        except Exception:
            if not self._warned_failure:
                self._warned_failure = True
                _log.warning(
                    "call log clock failed; falling back to system clock and suppressing further call-log warnings",
                    exc_info=True,
                )
            started_at = datetime.now(UTC)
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
            self._store.put_behind(CALLS, (record,))
        except Exception:
            self._store.count_dropped(1)
            if not self._warned_failure:
                self._warned_failure = True
                _log.warning(
                    "call log failed to record %s; further call-log build failures are suppressed", verb, exc_info=True
                )


def _wrap_method(name: str, method: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap one kernel coroutine in call-id scoping and behind logging."""
    signature = inspect.signature(method)
    shape = CALL_PATHS[name]

    @functools.wraps(method)
    async def logged(self: Any, *args: Any, **kwargs: Any) -> Any:
        call_log: CallLog = self._call_log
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
