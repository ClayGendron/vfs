"""Policy evaluation engine: run matching policies sequentially, fail closed, and mint refusals."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, overload

from vfs.deadline import Deadline
from vfs.decisions import Decision
from vfs.decisions import log as _log
from vfs.result_errors import ErrorKind
from vfs.results import A, Outcome, ResultError, classified
from vfs.results import refused as results_refused

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.decisions import Policy
    from vfs.ops import Op
    from vfs.steps import Step

PolicyFailure = Literal["raised", "returned", "timeout"]
"""How a policy failed closed: it raised, returned something other than a ``Decision``, or ran past its timeout."""

# Track policy names that have already logged the event-loop-hold warning once per process.
_HELD_LOOP_WARNED: set[str] = set()


@dataclass(frozen=True, slots=True)
class Refusal:
    """One policy's denial or fail-closed error on a step."""

    policy: str
    reason: str | None = None
    failed: PolicyFailure | None = None
    timeout: float | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    """The aggregated outcome of asking a sequence of policies about one step."""

    refusals: tuple[Refusal, ...] = ()
    asked: tuple[str, ...] = ()


async def judge(step: Step, policies: Sequence[Policy]) -> Verdict:
    """Ask every policy in *policies* sequentially about *step* and collect all refusals.

    Every policy runs in order even after an earlier denial or failure so the
    caller receives every reason at once. Any exception, non-``Decision`` return,
    or timeout fails closed under :class:`Refusal`. Caller cancellation and
    non-``Exception`` ``BaseException`` propagate untouched.
    """
    refusals: list[Refusal] = []
    asked: list[str] = []
    task = asyncio.current_task()
    for item in policies:
        asked.append(item.name)
        deadline = Deadline.after(item.timeout)
        try:
            async with asyncio.timeout(item.timeout) as scope:
                result = await item(step)
        except TimeoutError:
            refusals.append(_timed_out(item, step) if scope.expired() else _raised(item, step))
            continue
        except asyncio.CancelledError:
            if task is not None and task.cancelling() > 0:
                raise
            refusals.append(_raised(item, step, "CancelledError"))
            continue
        except Exception:
            refusals.append(_raised(item, step))
            continue

        if scope.expired():
            refusals.append(_timed_out(item, step))
            continue
        if deadline.expired():
            if item.name not in _HELD_LOOP_WARNED:
                _HELD_LOOP_WARNED.add(item.name)
                _log.warning(
                    "policy %s held the event loop past its %s second timeout on %s",
                    item.name,
                    item.timeout,
                    step.verb,
                )
            refusals.append(_timed_out(item, step))
            continue
        if type(result) is not Decision:
            _log.warning("policy %s returned %s instead of Decision on %s", item.name, type(result).__name__, step.verb)
            refusals.append(Refusal(policy=item.name, failed="returned"))
            continue
        if not result.allowed:
            refusals.append(Refusal(policy=item.name, reason=result.reason))
    return Verdict(refusals=tuple(refusals), asked=tuple(asked))


@overload
def refused(op: Op, step: Step, verdict: Verdict, *, answer: type[A]) -> A: ...


@overload
def refused(op: Op, step: Step, verdict: Verdict, *, answer: None = None) -> Outcome: ...


def refused(op: Op, step: Step, verdict: Verdict, *, answer: type[A] | None = None) -> Any:
    """Build *op*'s typed refusal carrying one ``ErrorKind.policy_denied`` error per refusal in *verdict*."""
    count = len(step.paths)
    path = step.paths[0] if count == 1 else None
    errors: list[ResultError] = []
    for item in verdict.refusals:
        data: dict[str, Any] = {"policy": item.policy}
        if item.failed is not None:
            data["failed"] = item.failed
        if count > 1:
            data["paths"] = count
        errors.append(classified(ErrorKind.policy_denied, path, detail=_detail_of(item), data=data))
    if answer is not None:
        return results_refused(op, *errors, answer=answer)
    return results_refused(op, *errors)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _raised(item: Policy, step: Step, what: str = "") -> Refusal:
    """Log the exception the policy raised on *step* and fail it closed."""
    _log.exception("policy %s raised %son %s", item.name, f"{what} " if what else "", step.verb)
    return Refusal(policy=item.name, failed="raised")


def _timed_out(item: Policy, step: Step) -> Refusal:
    """Log that the policy ran past its timeout on *step* and fail it closed."""
    _log.warning("policy %s timed out on %s after %s seconds", item.name, step.verb, item.timeout)
    return Refusal(policy=item.name, failed="timeout", timeout=item.timeout)


def _detail_of(item: Refusal) -> str:
    """Format the caller-facing detail text for one policy refusal or fail-closed error."""
    if item.failed == "raised":
        return f"the policy {item.policy} failed, so the step was refused"
    if item.failed == "returned":
        return f"the policy {item.policy} returned no decision, so the step was refused"
    if item.failed == "timeout":
        return f"the policy {item.policy} did not decide within {item.timeout} seconds, so the step was refused"
    return f"{item.reason} (policy {item.policy})"
