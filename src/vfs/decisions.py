"""Host policies, decisions, registry, and call-scoped execution context.

A host marks an ``async def`` function with :func:`policy` and passes the
resulting :class:`Policy` to :class:`~vfs.AsyncVirtualFileSystem` or
:class:`~vfs.VirtualFileSystem`. Each matching policy receives a typed
:class:`~vfs.Step` and returns a :class:`Decision` allowing or denying the
step before any storage acts.
"""

from __future__ import annotations

import inspect
import logging
import math
import types
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Union, get_args, get_origin, get_type_hints, overload

from vfs.steps import STEPS, AddMemberStep, Line, RemoveMemberStep, Step

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Iterable, Mapping

    from vfs.ops import Op

# Each policy's failure is logged here, through log_policy_failure, by the judging that runs it.
_log: Final = logging.getLogger(__name__)

POLICY_TIMEOUT_SECONDS: Final[float] = 10.0
"""Default per-policy invocation timeout in seconds."""

_MEMBERSHIP_STEPS: Final[frozenset[type[Step]]] = frozenset({AddMemberStep, RemoveMemberStep})
_ALL_STEP_TYPES: Final[frozenset[type[Step]]] = frozenset(STEPS.values())


@dataclass(frozen=True, slots=True)
class Decision:
    """The verdict returned by a :class:`Policy`: allow, or deny with a reason."""

    allowed: bool
    reason: str | None = None

    def __post_init__(self) -> None:
        if type(self.allowed) is not bool:
            msg = f"Decision.allowed must be a bool, got {type(self.allowed).__name__}"
            raise TypeError(msg)
        if self.allowed:
            if self.reason is not None:
                raise ValueError("Decision.allow() takes no reason")
        else:
            if not isinstance(self.reason, str):
                msg = f"Decision.deny() requires a string reason, got {type(self.reason).__name__}"
                raise TypeError(msg)
            if not self.reason.strip():
                raise ValueError("Decision.deny() requires a non-blank reason")

    @classmethod
    def allow(cls) -> Decision:
        """Allow the step to proceed."""
        return cls(allowed=True)

    @classmethod
    def deny(cls, reason: str) -> Decision:
        """Refuse the step with a caller-visible *reason*."""
        return cls(allowed=False, reason=reason)


@dataclass(slots=True)
class _Once:
    """A flag whose :meth:`first` answers true on its first call and false on every later one."""

    given: bool = False

    def first(self) -> bool:
        """Whether this is the first call; every call after it answers false."""
        if self.given:
            return False
        self.given = True
        return True


@dataclass(frozen=True, slots=True)
class Policy:
    """A validated host policy function registered on a file system.

    Created with the :func:`policy` decorator or constructed directly. Calling
    ``await p(step)`` invokes ``p.function(step)`` directly for standalone tests.
    """

    function: Callable[[Any], Awaitable[Decision]]
    name: str
    timeout: float = POLICY_TIMEOUT_SECONDS
    covers: frozenset[type[Step]] = field(default=frozenset(), compare=False)
    # Whether this policy was found holding the event loop past its timeout; judging warns of it once.
    _held_loop: _Once = field(default_factory=_Once, init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        label = self.name if isinstance(self.name, str) and self.name.strip() else repr(self.function)
        derived = _validate_function(self.function, label)
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("policy name must be a non-blank string")
        if (
            isinstance(self.timeout, bool)
            or not isinstance(self.timeout, (int, float))
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ValueError(f"policy timeout must be a finite positive number, got {self.timeout!r}")
        if isinstance(self.covers, frozenset) and not self.covers:
            object.__setattr__(self, "covers", derived)
        else:
            _validate_covers(self.covers, self.name)
            if self.covers != derived:
                msg = f"policy {self.name} covers does not match its step annotation"
                raise TypeError(msg)

    async def __call__(self, step: Step) -> Decision:
        """Invoke the wrapped policy function directly on *step*."""
        return await self.function(step)


@overload
def policy(function: Callable[[Any], Awaitable[Decision]], /) -> Policy: ...


@overload
def policy(
    *, name: str | None = None, timeout: float = POLICY_TIMEOUT_SECONDS
) -> Callable[[Callable[[Any], Awaitable[Decision]]], Policy]: ...


def policy(
    function: Callable[[Any], Awaitable[Decision]] | None = None,
    *,
    name: str | None = None,
    timeout: float = POLICY_TIMEOUT_SECONDS,
) -> Policy | Callable[[Callable[[Any], Awaitable[Decision]]], Policy]:
    """Mark an ``async def`` function as a VFS :class:`Policy`.

    May be used bare (``@policy``) or with options (``@policy(name="...", timeout=30.0)``).
    The single parameter's type annotation selects which :class:`~vfs.Step` classes
    the policy is asked about.
    """

    def wrap(fn: Callable[[Any], Awaitable[Decision]]) -> Policy:
        policy_name = getattr(fn, "__name__", "") if name is None else name
        return Policy(function=fn, name=policy_name, timeout=timeout)

    if function is not None:
        return wrap(function)
    return wrap


# ---------------------------------------------------------------------------
# Immutable policy registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PolicySet:
    """Immutable ordered registry of policies with O(1) lookup by step class."""

    items: tuple[Policy, ...] = ()
    by_step: Mapping[type[Step], tuple[Policy, ...]] = field(default_factory=lambda: types.MappingProxyType({}))

    @classmethod
    def from_policies(cls, policies: Iterable[Policy]) -> PolicySet:
        """Build a validated :class:`PolicySet` preserving insertion order and deduplicating equal entries."""
        ordered: list[Policy] = []
        by_name: dict[str, Policy] = {}
        for item in policies:
            if not isinstance(item, Policy):
                raise TypeError("a policy is a function marked with @policy")
            _validate_covers(item.covers, item.name)
            existing = by_name.get(item.name)
            if existing is not None:
                if existing == item:
                    continue
                msg = f"a policy named {item.name!r} is already registered"
                raise ValueError(msg)
            by_name[item.name] = item
            ordered.append(item)
        return cls._index(tuple(ordered))

    @classmethod
    def _index(cls, items: tuple[Policy, ...]) -> PolicySet:
        buckets: dict[type[Step], list[Policy]] = {}
        for item in items:
            for step_type in item.covers:
                buckets.setdefault(step_type, []).append(item)
        return cls(items=items, by_step=types.MappingProxyType({k: tuple(v) for k, v in buckets.items()}))

    def with_added(self, item: Policy) -> PolicySet:
        """Return a new :class:`PolicySet` with *item* appended (or unchanged if equal already present)."""
        return PolicySet.from_policies((*self.items, item))

    def with_removed(self, item: Policy) -> PolicySet:
        """Return a new :class:`PolicySet` without *item*, raising ``ValueError`` if absent."""
        if not isinstance(item, Policy):
            raise TypeError("a policy is a function marked with @policy")
        remaining = tuple(existing for existing in self.items if existing != item)
        if len(remaining) == len(self.items):
            msg = f"policy {item.name!r} is not registered"
            raise ValueError(msg)
        return PolicySet._index(remaining)

    def for_op(self, op: Op) -> tuple[Policy, ...]:
        """Policies covering *op*'s step class, in registration order."""
        return self.by_step.get(STEPS[op], ())


# ---------------------------------------------------------------------------
# The record of a policy's failure
# ---------------------------------------------------------------------------


def log_policy_failure(message: str, *args: object, raised: bool = False) -> None:
    """Record that a policy failed closed, on this module's logger, as written from the caller's line.

    Every failure of a host's policy is one record of ``vfs.decisions``, whichever module finds it,
    so a host filters one logger. *message* and *args* are the logging format and its values. A
    failure is a ``WARNING``; with *raised*, it is an ``ERROR`` carrying the traceback of the
    exception being handled.
    """
    if raised:
        _log.exception(message, *args, stacklevel=2)
    else:
        _log.warning(message, *args, stacklevel=2)


# ---------------------------------------------------------------------------
# Call-scoped execution context (internal — not exported from vfs)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CallContext:
    """Per-task execution marks read by the kernel's admission seam."""

    via: Line | None = None
    consulting: frozenset[object] = frozenset()
    inner: frozenset[object] = frozenset()


_EMPTY_CTX: Final = CallContext()
_CTX: ContextVar[CallContext] = ContextVar("vfs.decisions.context", default=_EMPTY_CTX)


def current_context() -> CallContext:
    """Return the active :class:`CallContext` for this task."""
    return _CTX.get()


@contextmanager
def in_line(line: Line) -> Generator[None]:
    """Mark steps invoked inside this block as originating from shell *line*."""
    ctx = _CTX.get()
    token = _CTX.set(CallContext(via=line, consulting=ctx.consulting, inner=ctx.inner))
    try:
        yield
    finally:
        _CTX.reset(token)


@contextmanager
def within(fs: object) -> Generator[None]:
    """Skip policy re-asking for inner kernel calls made on *fs* inside this block."""
    ctx = _CTX.get()
    token = _CTX.set(CallContext(via=ctx.via, consulting=ctx.consulting, inner=ctx.inner | {fs}))
    try:
        yield
    finally:
        _CTX.reset(token)


@contextmanager
def consulting(fs: object) -> Generator[None]:
    """Mark *fs* as currently consulting a policy so non-system re-entry is refused."""
    ctx = _CTX.get()
    token = _CTX.set(CallContext(via=ctx.via, consulting=ctx.consulting | {fs}, inner=ctx.inner))
    try:
        yield
    finally:
        _CTX.reset(token)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _validate_covers(covers: object, name: str) -> None:
    """Refuse a policy whose covered step set is invalid, empty, or contains only membership steps."""
    if not isinstance(covers, frozenset) or not covers.issubset(_ALL_STEP_TYPES):
        msg = f"policy {name} covers must be a frozenset of concrete Step subclasses"
        raise TypeError(msg)
    if not covers or covers <= _MEMBERSHIP_STEPS:
        msg = (
            f"the policy {name} is typed for no step VFS shows a policy, so it would never be asked; "
            "type it with Step, Mutation or a class such as EditStep"
        )
        raise TypeError(msg)


def _validate_function(function: object, name: str) -> frozenset[type[Step]]:
    """Validate a policy coroutine function and derive the concrete step classes it covers."""
    if not inspect.iscoroutinefunction(function):
        msg = f"policy {name} must be an async function"
        raise TypeError(msg)
    sig = inspect.signature(function)
    params = list(sig.parameters.values())
    positional = [
        p for p in params if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_var_pos = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params)
    has_req_kw = any(p.kind is inspect.Parameter.KEYWORD_ONLY and p.default is inspect.Parameter.empty for p in params)
    if len(positional) != 1 or has_var_pos or has_req_kw:
        msg = f"policy {name} must accept exactly one positional step argument"
        raise TypeError(msg)
    step_param = positional[0]
    if step_param.annotation is inspect.Parameter.empty:
        msg = f"policy {name} must annotate its step parameter with Step, Mutation, or step classes"
        raise TypeError(msg)
    try:
        hints = get_type_hints(function)
    except Exception as exc:
        msg = f"policy {name} has an unresolvable step annotation: {exc}"
        raise TypeError(msg) from exc
    annotation = hints.get(step_param.name)
    origin = get_origin(annotation)
    arms = get_args(annotation) if origin in (Union, types.UnionType) else (annotation,)
    step_arms: list[type[Step]] = []
    for arm in arms:
        if not (isinstance(arm, type) and issubclass(arm, Step)):
            msg = f"policy {name} step annotation must be Step, a Step subclass, or a union of them; got {annotation!r}"
            raise TypeError(msg)
        step_arms.append(arm)
    covers = frozenset(cls for cls in STEPS.values() if any(issubclass(cls, arm) for arm in step_arms))
    _validate_covers(covers, name)
    return covers
