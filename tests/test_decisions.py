"""Unit tests for ``vfs.decisions``: ``@policy``, ``Policy``, ``Decision``, ``PolicySet``, and ``CallContext``."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from types import MappingProxyType
from typing import Annotated, Any

import pytest

from vfs import (
    AddMemberStep,
    AsyncVirtualFileSystem,
    Authority,
    ChmodStep,
    Decision,
    DeleteStep,
    EditStep,
    ExecStep,
    Line,
    MoveStep,
    Mutation,
    Policy,
    Principal,
    RemoveMemberStep,
    Step,
    policy,
)
from vfs import decisions as decisions_module
from vfs.ops import ALL_OPS, WRITE_GATED_OPS
from vfs.steps import build


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class _HostEditSub(EditStep):
    pass


def _bad_policy_functions() -> list[Any]:
    def not_async(step: Step) -> Decision:
        return Decision.allow()

    async def zero_args() -> Decision:
        return Decision.allow()

    async def two_args(step: Step, other: int) -> Decision:
        return Decision.allow()

    async def unannotated(step: Any) -> Decision:
        return Decision.allow()

    unannotated.__annotations__.pop("step", None)

    async def wrong_type(step: int) -> Decision:
        return Decision.allow()

    async def unresolvable(step: Any) -> Decision:
        return Decision.allow()

    unresolvable.__annotations__["step"] = "NonExistentTypeName"

    async def host_subclass(step: _HostEditSub) -> Decision:
        return Decision.allow()

    async def membership_only(step: AddMemberStep | RemoveMemberStep) -> Decision:
        return Decision.allow()

    return [not_async, zero_args, two_args, unannotated, wrong_type, unresolvable, host_subclass, membership_only]


def test_policy_refuses_a_wrong_function() -> None:
    for bad in _bad_policy_functions():
        with pytest.raises(TypeError):
            policy(bad)

    async def host_subclass(step: _HostEditSub) -> Decision:
        return Decision.allow()

    async def membership_only(step: AddMemberStep | RemoveMemberStep) -> Decision:
        return Decision.allow()

    for empty_or_member in (host_subclass, membership_only):
        with pytest.raises(TypeError, match="never be asked"):
            policy(empty_or_member)

    non_callable: Any = 123
    with pytest.raises(TypeError, match="async function"):
        policy(non_callable)


def test_a_policy_built_directly_meets_the_same_checks() -> None:
    for bad in _bad_policy_functions():
        with pytest.raises(TypeError):
            Policy(function=bad, name="p")

    async def good_fn(step: EditStep) -> Decision:
        return Decision.allow()

    explicit = Policy(function=good_fn, name="explicit", covers=frozenset({EditStep}))
    assert explicit.covers == frozenset({EditStep})

    # H1: invalid, abstract, mutable, or mismatched explicit covers are rejected.
    bad_covers: list[Any] = [
        frozenset({Mutation}),
        frozenset({Step}),
        frozenset({DeleteStep}),
        {EditStep},
        frozenset({int}),
    ]
    for covers in bad_covers:
        with pytest.raises(TypeError):
            Policy(function=good_fn, name="bad", covers=covers)

    # L3: Annotated step types unwrap cleanly, and PolicySet.by_step is immutable.
    @policy
    async def annotated_fn(step: Annotated[EditStep, "doc"]) -> Decision:
        return Decision.allow()

    assert annotated_fn.covers == frozenset({EditStep})
    reg = decisions_module.PolicySet.from_policies([annotated_fn])
    assert isinstance(reg.by_step, MappingProxyType)
    assert isinstance(decisions_module.PolicySet().by_step, MappingProxyType)


def test_policy_refuses_a_wrong_keyword() -> None:
    async def ok(step: Step) -> Decision:
        return Decision.allow()

    for bad_name in ("", "   "):
        with pytest.raises(ValueError):
            policy(name=bad_name)(ok)

    bad_timeouts: list[Any] = [0, -1, -0.5, True, False, float("nan"), float("inf"), float("-inf"), "10"]
    for bad_timeout in bad_timeouts:
        with pytest.raises(ValueError):
            policy(timeout=bad_timeout)(ok)


async def test_the_annotation_sets_what_a_policy_covers() -> None:
    @policy
    async def all_steps(step: Step) -> Decision:
        return Decision.allow()

    @policy
    async def mutations(step: Mutation) -> Decision:
        return Decision.allow()

    @policy
    async def del_or_move(step: DeleteStep | MoveStep) -> Decision:
        return Decision.allow()

    @policy
    async def mut_or_exec(step: Mutation | ExecStep) -> Decision:
        return Decision.allow()

    @policy
    async def member_or_edit(step: AddMemberStep | EditStep) -> Decision:
        return Decision.allow()

    assert len(all_steps.covers) == len(ALL_OPS)
    assert len(mutations.covers) == len(WRITE_GATED_OPS)
    assert ChmodStep in mutations.covers
    assert del_or_move.covers == frozenset({DeleteStep, MoveStep})
    assert len(mut_or_exec.covers) == len(WRITE_GATED_OPS) + 1
    assert ExecStep in mut_or_exec.covers
    assert member_or_edit.covers == frozenset({AddMemberStep, EditStep})

    # Direct invocation for standalone testing.
    step = build("edit", {"path": "/a.md", "old": "a", "new": "b"}, authority=Authority.of(Principal("alice")))
    assert await member_or_edit(step) == Decision.allow()


def test_a_decision_has_two_shapes() -> None:
    assert Decision.allow() == Decision(allowed=True, reason=None)
    assert Decision.deny("frozen") == Decision(allowed=False, reason="frozen")

    for bad_reason in ("", "   ", "\n\t"):
        with pytest.raises(ValueError):
            Decision.deny(bad_reason)
    with pytest.raises(ValueError):
        Decision(allowed=True, reason="r")

    bad_any: Any = None
    with pytest.raises(TypeError):
        Decision.deny(bad_any)
    bad_str: Any = "no"
    with pytest.raises(TypeError):
        Decision(allowed=bad_str)
    bad_int: Any = 1
    with pytest.raises(TypeError):
        Decision(allowed=bad_int)
    with pytest.raises(TypeError):
        Decision(allowed=False)


def test_the_registry_keeps_its_order() -> None:
    @policy
    async def first(step: Step) -> Decision:
        return Decision.allow()

    @policy
    async def second(step: Mutation) -> Decision:
        return Decision.allow()

    @policy
    async def third(step: EditStep) -> Decision:
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[first, second])
    fs.add_policy(third)
    assert fs.policies() == (first, second, third)
    fs.remove_policy(second)
    assert fs.policies() == (first, third)


def test_adding_a_policy_twice_is_one_policy() -> None:
    @policy
    async def once(step: Step) -> Decision:
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[once, once])
    assert fs.policies() == (once,)
    fs.add_policy(once)
    assert fs.policies() == (once,)


def test_two_policies_with_one_name_are_refused() -> None:
    @policy(name="dup")
    async def p1(step: Step) -> Decision:
        return Decision.allow()

    @policy(name="dup")
    async def p2(step: Step) -> Decision:
        return Decision.allow()

    with pytest.raises(ValueError, match="dup"):
        AsyncVirtualFileSystem(policies=[p1, p2])

    fs = AsyncVirtualFileSystem(policies=[p1])
    with pytest.raises(ValueError, match="dup"):
        fs.add_policy(p2)


def test_removing_a_policy_that_is_absent_raises() -> None:
    @policy
    async def ghost(step: Step) -> Decision:
        return Decision.allow()

    fs = AsyncVirtualFileSystem()
    with pytest.raises(ValueError, match="ghost"):
        fs.remove_policy(ghost)
    not_a_policy: Any = "not-a-policy"
    with pytest.raises(TypeError, match="@policy"):
        fs.remove_policy(not_a_policy)


def test_an_unmarked_function_is_refused() -> None:
    async def plain(step: Step) -> Decision:
        return Decision.allow()

    plain_any: Any = plain
    with pytest.raises(TypeError, match="@policy"):
        AsyncVirtualFileSystem(policies=[plain_any])
    fs = AsyncVirtualFileSystem()
    with pytest.raises(TypeError, match="@policy"):
        fs.add_policy(plain_any)


def test_a_policy_whose_covers_was_emptied_is_refused_when_added() -> None:
    @policy
    async def guard(step: EditStep) -> Decision:
        return Decision.allow()

    @policy
    async def guard_member(step: EditStep) -> Decision:
        return Decision.allow()

    @policy
    async def guard_abstract(step: EditStep) -> Decision:
        return Decision.allow()

    object.__setattr__(guard, "covers", frozenset())
    object.__setattr__(guard_member, "covers", frozenset({AddMemberStep}))
    object.__setattr__(guard_abstract, "covers", frozenset({Mutation}))

    for tampered in (guard, guard_member):
        with pytest.raises(TypeError, match="never be asked"):
            AsyncVirtualFileSystem(policies=[tampered])
        fs = AsyncVirtualFileSystem()
        with pytest.raises(TypeError, match="never be asked"):
            fs.add_policy(tampered)

    with pytest.raises(TypeError, match="concrete Step subclasses"):
        AsyncVirtualFileSystem(policies=[guard_abstract])
    fs_abs = AsyncVirtualFileSystem()
    with pytest.raises(TypeError, match="concrete Step subclasses"):
        fs_abs.add_policy(guard_abstract)


def test_two_threads_that_add_both_land() -> None:
    fs: Any = AsyncVirtualFileSystem()
    real_lock = fs._policy_lock
    acquisitions = 0

    class CountingLock:
        def __enter__(self) -> None:
            nonlocal acquisitions
            real_lock.acquire()
            acquisitions += 1

        def __exit__(self, *args: object) -> None:
            real_lock.release()

    fs._policy_lock = CountingLock()

    def make_policy(tag: str) -> Policy:
        @policy(name=tag)
        async def _fn(step: Step) -> Decision:
            return Decision.allow()

        return _fn

    def worker(prefix: str) -> None:
        for i in range(100):
            fs.add_policy(make_policy(f"{prefix}_{i}"))

    t1 = threading.Thread(target=worker, args=("a",))
    t2 = threading.Thread(target=worker, args=("b",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(fs.policies()) == 200
    assert acquisitions == 200


def test_the_context_marks_reset_when_their_body_raises() -> None:
    sentinel = object()
    line = Line(text="rm /a", cwd="/")

    with pytest.raises(RuntimeError), decisions_module.in_line(line):
        assert decisions_module.current_context().via == line
        raise RuntimeError("boom")
    assert decisions_module.current_context().via is None

    with pytest.raises(RuntimeError), decisions_module.within(sentinel):
        assert sentinel in decisions_module.current_context().inner
        raise RuntimeError("boom")
    assert sentinel not in decisions_module.current_context().inner

    with pytest.raises(RuntimeError), decisions_module.consulting(sentinel):
        assert sentinel in decisions_module.current_context().consulting
        raise RuntimeError("boom")
    assert sentinel not in decisions_module.current_context().consulting


def test_a_policy_failure_is_logged_on_the_decisions_logger_from_where_it_was_found(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Breaks if the record leaves this module's logger, or names the logging function as its place."""
    with caplog.at_level(logging.WARNING):
        decisions_module.log_policy_failure("policy %s timed out on %s", "slow", "edit")
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            decisions_module.log_policy_failure("policy %s raised on %s", "bad", "edit", raised=True)
    warned, errored = caplog.records
    assert (warned.name, warned.levelname, warned.getMessage()) == (
        "vfs.decisions",
        "WARNING",
        "policy slow timed out on edit",
    )
    assert (errored.name, errored.levelname, errored.getMessage()) == (
        "vfs.decisions",
        "ERROR",
        "policy bad raised on edit",
    )
    assert warned.exc_info is None
    assert isinstance(errored.exc_info, tuple) and errored.exc_info[0] is RuntimeError
    this_test = "test_a_policy_failure_is_logged_on_the_decisions_logger_from_where_it_was_found"
    assert {warned.funcName, errored.funcName} == {this_test}
