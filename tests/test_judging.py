"""Unit tests for ``vfs.judging``: sequential evaluation, fail-closed errors, timeouts, and cancellation."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from vfs import Authority, Decision, EditStep, Principal, Step, policy
from vfs import deadline as deadline_module
from vfs import judging as judging_module
from vfs.result_errors import ErrorKind
from vfs.steps import build


def _sample_step() -> Step:
    return build("edit", {"path": "/a.md", "old": "x", "new": "y"}, authority=Authority.of(Principal("alice")))


async def test_every_policy_is_asked_in_the_order_added() -> None:
    order: list[int] = []

    @policy
    async def p1(step: Step) -> Decision:
        order.append(1)
        return Decision.allow()

    @policy
    async def p2(step: Step) -> Decision:
        order.append(2)
        return Decision.deny("second says no")

    @policy
    async def p3(step: EditStep) -> Decision:
        order.append(3)
        return Decision.deny("third says no")

    @policy
    async def p4(step: Step) -> Decision:
        order.append(4)
        return Decision.allow()

    step = _sample_step()
    verdict = await judging_module.judge(step, [p1, p2, p3, p4])
    assert order == [1, 2, 3, 4]
    assert verdict.asked == ("p1", "p2", "p3", "p4")
    assert [(r.policy, r.reason, r.failed) for r in verdict.refusals] == [
        ("p2", "second says no", None),
        ("p3", "third says no", None),
    ]
    refusal = judging_module.policy_refusal("edit", step, verdict)
    assert len(refusal.errors) == 2
    assert all(e.kind is ErrorKind.policy_denied for e in refusal.errors)


async def test_a_policy_that_raises_refuses(caplog: pytest.LogCaptureFixture) -> None:
    @policy
    async def explodes(step: Step) -> Decision:
        raise RuntimeError("secret stack detail")

    step = _sample_step()
    with caplog.at_level(logging.ERROR, logger="vfs.decisions"):
        verdict = await judging_module.judge(step, [explodes])
    assert len(verdict.refusals) == 1
    assert verdict.refusals[0].failed == "raised"
    ans = judging_module.policy_refusal("edit", step, verdict)
    assert "secret stack detail" not in ans.errors[0].message
    assert "the policy explodes failed, so the step was refused" in ans.errors[0].message
    assert ans.errors[0].data == {"policy": "explodes", "failed": "raised"}
    assert any(r.levelno == logging.ERROR and "explodes" in r.message for r in caplog.records)


async def test_a_policy_that_builds_a_wrong_decision_refuses() -> None:
    @policy
    async def bad_deny(step: Step) -> Decision:
        return Decision.deny("   ")

    verdict = await judging_module.judge(_sample_step(), [bad_deny])
    assert len(verdict.refusals) == 1
    assert verdict.refusals[0].failed == "raised"


async def test_a_policy_that_raises_its_own_timeout_error_has_raised(caplog: pytest.LogCaptureFixture) -> None:
    @policy
    async def raises_timeout(step: Step) -> Decision:
        raise TimeoutError("upstream rpc")

    with caplog.at_level(logging.ERROR, logger="vfs.decisions"):
        verdict = await judging_module.judge(_sample_step(), [raises_timeout])
    assert len(verdict.refusals) == 1
    assert verdict.refusals[0].failed == "raised"
    assert any(r.levelno == logging.ERROR for r in caplog.records)


async def test_a_policy_that_raises_its_own_cancellation_has_raised(caplog: pytest.LogCaptureFixture) -> None:
    @policy
    async def raises_cancel(step: Step) -> Decision:
        raise asyncio.CancelledError("self-cancelled")

    with caplog.at_level(logging.ERROR, logger="vfs.decisions"):
        verdict = await judging_module.judge(_sample_step(), [raises_cancel])
    assert len(verdict.refusals) == 1
    assert verdict.refusals[0].failed == "raised"
    assert any(r.levelno == logging.ERROR for r in caplog.records)


async def test_a_policy_that_returns_no_decision_refuses(caplog: pytest.LogCaptureFixture) -> None:
    class SubDecision(Decision):
        pass

    bad_values: list[Any] = [None, True, "ok", {}, SubDecision(allowed=True)]
    step = _sample_step()
    for idx, value in enumerate(bad_values):
        caplog.clear()

        def _make_bad(name: str, retval: Any) -> Any:
            @policy(name=name)
            async def bad_ret(s: Step) -> Any:
                return retval

            return bad_ret

        guard = _make_bad(f"bad_return_{idx}", value)

        with caplog.at_level(logging.WARNING, logger="vfs.decisions"):
            verdict = await judging_module.judge(step, [guard])
        assert len(verdict.refusals) == 1
        assert verdict.refusals[0].failed == "returned"
        ans = judging_module.policy_refusal("edit", step, verdict)
        assert ans.errors[0].data == {"policy": f"bad_return_{idx}", "failed": "returned"}
        assert f"the policy bad_return_{idx} returned no decision, so the step was refused" in ans.errors[0].message
        assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


async def test_a_policy_past_its_timeout_refuses(caplog: pytest.LogCaptureFixture) -> None:
    @policy(timeout=0.02)
    async def hangs(step: Step) -> Decision:
        await asyncio.sleep(5.0)
        return Decision.allow()

    step = _sample_step()
    with caplog.at_level(logging.WARNING, logger="vfs.decisions"):
        verdict = await judging_module.judge(step, [hangs])
    assert len(verdict.refusals) == 1
    assert verdict.refusals[0].failed == "timeout"
    ans = judging_module.policy_refusal("edit", step, verdict)
    assert ans.errors[0].data == {"policy": "hangs", "failed": "timeout"}
    assert "the policy hangs did not decide within 0.02 seconds, so the step was refused" in ans.errors[0].message
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


async def test_a_policy_that_holds_the_loop_past_its_timeout_refuses(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    now = [100.0]
    monkeypatch.setattr(deadline_module, "monotonic", lambda: now[0])

    @policy(name="loop_hog", timeout=1.0)
    async def loop_hog(step: Step) -> Decision:
        now[0] += 5.0
        return Decision.allow()

    step = _sample_step()
    with caplog.at_level(logging.WARNING, logger="vfs.decisions"):
        v1 = await judging_module.judge(step, [loop_hog])
    assert v1.refusals[0].failed == "timeout"
    first_warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(first_warnings) == 2

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="vfs.decisions"):
        v2 = await judging_module.judge(step, [loop_hog])
    assert v2.refusals[0].failed == "timeout"
    second_warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(second_warnings) == 1


async def test_the_loop_hold_warning_is_given_once_per_policy_object_not_per_name(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    now = [100.0]
    monkeypatch.setattr(deadline_module, "monotonic", lambda: now[0])

    async def hog(step: Step) -> Decision:
        now[0] += 5.0
        return Decision.allow()

    first, second = (policy(name="same_name_hog", timeout=1.0)(hog) for _ in range(2))
    held_warnings: list[int] = []
    for item in (first, first, second):
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.decisions"):
            await judging_module.judge(_sample_step(), [item])
        held_warnings.append(sum("held the event loop" in r.getMessage() for r in caplog.records))
    assert held_warnings == [1, 0, 1]


async def test_each_policy_failure_is_one_record_of_the_decisions_logger_written_from_judging(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Breaks if a failure's record changes its logger, its level, its message, or the place it names."""
    now = [100.0]
    monkeypatch.setattr(deadline_module, "monotonic", lambda: now[0])

    @policy
    async def explodes(step: Step) -> Decision:
        msg = "boom"
        raise RuntimeError(msg)

    @policy
    async def cancels(step: Step) -> Decision:
        raise asyncio.CancelledError

    @policy
    async def shrugs(step: Step) -> Any:
        return None

    @policy(timeout=0.02)
    async def hangs(step: Step) -> Decision:
        await asyncio.sleep(5.0)
        return Decision.allow()

    @policy(timeout=1.0)
    async def hogs(step: Step) -> Decision:
        now[0] += 5.0
        return Decision.allow()

    with caplog.at_level(logging.WARNING):
        verdict = await judging_module.judge(_sample_step(), [explodes, cancels, shrugs, hangs, hogs])
    assert [refusal.failed for refusal in verdict.refusals] == ["raised", "raised", "returned", "timeout", "timeout"]
    assert [(r.name, r.levelname, r.getMessage()) for r in caplog.records] == [
        ("vfs.decisions", "ERROR", "policy explodes raised on edit"),
        ("vfs.decisions", "ERROR", "policy cancels raised CancelledError on edit"),
        ("vfs.decisions", "WARNING", "policy shrugs returned NoneType instead of Decision on edit"),
        ("vfs.decisions", "WARNING", "policy hangs timed out on edit after 0.02 seconds"),
        ("vfs.decisions", "WARNING", "policy hogs held the event loop past its 1.0 second timeout on edit"),
        ("vfs.decisions", "WARNING", "policy hogs timed out on edit after 1.0 seconds"),
    ]
    assert {r.module for r in caplog.records} == {"judging"}
    raised = [r.exc_info[0] for r in caplog.records if r.exc_info]
    assert raised == [RuntimeError, asyncio.CancelledError]


async def test_a_policy_that_swallows_its_timeout_refuses(caplog: pytest.LogCaptureFixture) -> None:
    @policy(timeout=0.02)
    async def swallows_cancel(step: Step) -> Decision:
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            return Decision.allow()
        return Decision.allow()

    with caplog.at_level(logging.WARNING, logger="vfs.decisions"):
        verdict = await judging_module.judge(_sample_step(), [swallows_cancel])
    assert len(verdict.refusals) == 1
    assert verdict.refusals[0].failed == "timeout"
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


async def test_a_cancel_reaches_the_caller() -> None:
    entered = asyncio.Event()

    @policy
    async def waits(step: Step) -> Decision:
        entered.set()
        await asyncio.sleep(10.0)
        return Decision.allow()

    task = asyncio.create_task(judging_module.judge(_sample_step(), [waits]))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_keyboard_interrupt_reaches_the_caller() -> None:
    @policy
    async def interrupts(step: Step) -> Decision:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        await judging_module.judge(_sample_step(), [interrupts])
