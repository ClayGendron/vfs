"""A line's budgets: the machine counts the verb calls it asks for and ends the line at its budget, a host
sets the budgets of every line on its router at construction, and a ``cli`` call may lower one and never
raise it. Each pin counts the requests the machine sent, never seconds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem, VirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.native import extension
from vfs.results import ErrorKind
from vfs.shell import host as host_module
from vfs.shell import run_line

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.shell.host import LineResult

ADA = Authority.of(Principal("ada"))


def touches(n: int) -> str:
    """A line that asks for ``n`` verb calls, one ``touch`` each, then says it is done."""
    return f"i=0; while (( i < {n} )); do i=$((i+1)); touch /f$i; done; echo done"


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every request the machine sent its host, by op, in order."""
    seen: list[str] = []
    original = host_module._Host.answer

    async def counting(self: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
        seen.append(op)
        return await original(self, op, args)

    monkeypatch.setattr(host_module._Host, "answer", counting)
    return seen


def spent(result: LineResult) -> None:
    """``result`` is a line the verb budget ended, as every other spent budget ends one."""
    assert result.success is False
    assert result.exit_code == 137
    assert result.stdout == ""
    assert result.errors[-1].kind == ErrorKind.budget_exhausted
    assert "verb_calls" in (result.errors[-1].message or "")


def refused_as_invalid(result: LineResult, *names: str) -> None:
    assert result.success is False
    assert result.exit_code == 2
    assert [error.kind for error in result.errors] == [ErrorKind.invalid]
    for name in names:
        assert name in (result.errors[0].message or "")


# ---------------------------------------------------------------------------
# The machine counts the verb calls
# ---------------------------------------------------------------------------


async def test_a_loop_of_verb_calls_ends_at_exactly_the_budget(sent: list[str]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), touches(200), ADA, limits={"verb_calls": 50})
    spent(result)
    assert sent == ["touch"] * 50


async def test_a_line_one_call_under_the_budget_completes(sent: list[str]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), touches(49), ADA, limits={"verb_calls": 50})
    assert result.success is True, result.error_message
    assert (result.exit_code, result.stdout) == (0, "done\n")
    assert sent == ["touch"] * 49


async def test_a_line_at_exactly_the_budget_completes(sent: list[str]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), touches(50), ADA, limits={"verb_calls": 50})
    assert (result.success, result.exit_code) == (True, 0)
    assert len(sent) == 50


async def test_a_value_is_no_verb_call(sent: list[str]) -> None:
    result = await run_line(
        AsyncVirtualFileSystem(),
        "for i in 1 2 3; do printf '%(%s)T' -1 > /dev/null; done; echo ok",
        ADA,
        limits={"verb_calls": 0},
    )
    assert (result.success, result.stdout) == (True, "ok\n")
    assert sent == ["value"] * 3


def test_the_verb_budget_is_one_named_default_the_machine_shares() -> None:
    assert host_module.VERB_CALL_BUDGET == 10_000
    assert dict(extension().SHELL_BUDGETS)["verb_calls"] == host_module.VERB_CALL_BUDGET
    assert set(dict(extension().SHELL_BUDGETS)) == host_module.BUDGETS
    assert host_module.LIMITS | {"fuel"} == host_module.BUDGETS


# ---------------------------------------------------------------------------
# A host sets the budgets of its lines
# ---------------------------------------------------------------------------


async def test_a_host_budget_applies_to_every_line_on_the_router(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 5})
    first = await fs.cli(touches(100), authority=ADA)
    second = await fs.open_session(ADA).cli(touches(100))
    spent(first)
    spent(second)
    assert len(sent) == 10


async def test_a_host_fuel_budget_applies_to_every_line(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"fuel": 10**7, "loop_iterations": 1 << 40})
    result = await fs.cli("while :; do :; done", authority=ADA)
    assert result.exit_code == 137
    assert result.errors[-1].kind == ErrorKind.budget_exhausted
    assert "fuel" in (result.errors[-1].message or "")
    assert sent == []


async def test_a_host_may_raise_a_budget_over_its_default(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 20_000})
    result = await fs.cli(touches(10), limits={"verb_calls": 15_000}, authority=ADA)
    assert (result.success, result.stdout) == (True, "done\n")
    assert len(sent) == 10


@pytest.mark.parametrize(
    ("budgets", "named"),
    [
        ({"nope": 1}, "nope"),
        ({"verb_calls": -1}, "verb_calls"),
        ({"verb_calls": True}, "verb_calls"),
        ({"fuel": 1 << 64}, "fuel"),
        ({"fuel": "many"}, "fuel"),
    ],
)
def test_a_host_budget_that_is_no_budget_is_refused_at_construction(budgets: dict[str, Any], named: str) -> None:
    with pytest.raises(ValueError, match=named):
        AsyncVirtualFileSystem(shell_budgets=budgets)
    with pytest.raises(ValueError, match=named):
        VirtualFileSystem(shell_budgets=budgets)


# ---------------------------------------------------------------------------
# A cli call may lower a budget and never raise one
# ---------------------------------------------------------------------------


async def test_a_cli_call_may_lower_a_budget(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 50})
    result = await fs.cli(touches(100), limits={"verb_calls": 3}, authority=ADA)
    spent(result)
    assert sent == ["touch"] * 3


async def test_a_cli_call_may_name_the_host_value_itself(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 4})
    result = await fs.cli(touches(4), limits={"verb_calls": 4}, authority=ADA)
    assert (result.success, result.stdout) == (True, "done\n")
    assert len(sent) == 4


async def test_a_cli_call_that_raises_a_host_budget_is_invalid_and_sends_nothing(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 5})
    result = await fs.cli(touches(3), limits={"verb_calls": 6}, authority=ADA)
    refused_as_invalid(result, "verb_calls 6 is above 5")
    assert sent == []
    assert (await fs.stat("/f1", authority=ADA)).success is False


async def test_a_cli_call_that_raises_a_default_budget_is_invalid(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem()
    over = {"fuel": 20_000_000_001, "slice": 10_001, "verb_calls": 10_000}
    result = await fs.cli("echo hi", limits=over, authority=ADA)
    refused_as_invalid(result, "fuel 20000000001 is above 20000000000", "slice 10001 is above 10000")
    assert "verb_calls" not in (result.errors[0].message or "")
    assert sent == []


@pytest.mark.parametrize("asked", [{"nope": 1}, {"verb_calls": -1}, {"verb_calls": False}, {"fuel": 1.5}])
async def test_a_cli_call_that_names_no_budget_is_invalid(sent: list[str], asked: dict[str, Any]) -> None:
    result = await AsyncVirtualFileSystem().cli("echo hi", limits=asked, authority=ADA)
    refused_as_invalid(result, *asked)
    assert sent == []


async def test_a_lowered_fuel_takes_effect(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"loop_iterations": 1 << 40})
    result = await fs.cli("while :; do :; done", limits={"fuel": 10**7}, authority=ADA)
    assert result.exit_code == 137
    assert "fuel" in (result.errors[-1].message or "")


# ---------------------------------------------------------------------------
# Every face of cli
# ---------------------------------------------------------------------------


async def _every_face_holds(
    cli: Callable[[str, dict[str, int] | None], Awaitable[LineResult]], sent: list[str]
) -> None:
    spent(await cli(touches(100), {"verb_calls": 2}))
    assert len(sent) == 2
    refused_as_invalid(await cli(touches(1), {"verb_calls": 9}), "verb_calls")
    assert len(sent) == 2
    spent(await cli(touches(100), None))
    assert len(sent) == 10


async def test_the_router_lowers_a_budget_and_refuses_a_raise(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 8})
    await _every_face_holds(lambda line, limits: fs.cli(line, limits=limits, authority=ADA), sent)


async def test_the_session_lowers_a_budget_and_refuses_a_raise(sent: list[str]) -> None:
    session = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 8}).open_session(ADA)
    await _every_face_holds(lambda line, limits: session.cli(line, limits=limits), sent)


def _sync_face_holds(cli: Callable[[str, dict[str, int] | None], LineResult], sent: list[str]) -> None:
    spent(cli(touches(100), {"verb_calls": 2}))
    assert len(sent) == 2
    refused_as_invalid(cli(touches(1), {"verb_calls": 9}), "verb_calls")
    assert len(sent) == 2
    spent(cli(touches(100), None))
    assert len(sent) == 10


def test_the_sync_facade_lowers_a_budget_and_refuses_a_raise(sent: list[str]) -> None:
    with VirtualFileSystem(shell_budgets={"verb_calls": 8}) as fs:
        _sync_face_holds(lambda line, limits: fs.cli(line, limits=limits, authority=ADA), sent)


def test_the_sync_session_lowers_a_budget_and_refuses_a_raise(sent: list[str]) -> None:
    with VirtualFileSystem(shell_budgets={"verb_calls": 8}) as fs:
        session = fs.open_session(ADA)
        _sync_face_holds(lambda line, limits: session.cli(line, limits=limits), sent)
