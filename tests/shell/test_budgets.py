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

    from vfs.results import Run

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


def spent(result: Run) -> None:
    """``result`` is a line the verb budget ended, as every other spent budget ends one."""
    assert result.success is False
    assert result.exit_code == 137
    assert result.stdout == ""
    assert result.errors[-1].kind == ErrorKind.budget_exhausted
    assert "verb_calls" in (result.errors[-1].message or "")


def refused_as_invalid(result: Run, *names: str) -> None:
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
    assert not hasattr(host_module, "VERB_CALL_BUDGET")
    assert dict(extension().SHELL_BUDGETS)["verb_calls"] == 10_000
    assert set(dict(extension().SHELL_BUDGETS)) == host_module.BUDGETS
    assert host_module.LIMITS | {"fuel"} == host_module.BUDGETS


# ---------------------------------------------------------------------------
# A host sets the budgets of its lines
# ---------------------------------------------------------------------------


async def test_a_host_budget_applies_to_every_line_on_the_router(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 5})
    first = await fs.cli(touches(100), authority=ADA)
    second = await (await fs.session(authority=ADA)).cli(touches(100))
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


async def _every_face_holds(cli: Callable[[str, dict[str, int] | None], Awaitable[Run]], sent: list[str]) -> None:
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
    session = await AsyncVirtualFileSystem(shell_budgets={"verb_calls": 8}).session(authority=ADA)
    await _every_face_holds(lambda line, limits: session.cli(line, limits=limits), sent)


def _sync_face_holds(cli: Callable[[str, dict[str, int] | None], Run], sent: list[str]) -> None:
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
        session = fs.session(authority=ADA)
        _sync_face_holds(lambda line, limits: session.cli(line, limits=limits), sent)


# ---------------------------------------------------------------------------
# A program the host runs draws on the line's one budget
# ---------------------------------------------------------------------------

VERBS = ("stat", "glob", "grep", "read", "ls", "write", "mkdir", "delete", "copy", "move", "search")


@pytest.fixture
def verb_calls(monkeypatch: pytest.MonkeyPatch) -> Callable[[AsyncVirtualFileSystem], list[str]]:
    """Every call of a verb of a router, by name, in order, once the router is spied on."""

    def spy_on(fs: AsyncVirtualFileSystem) -> list[str]:
        seen: list[str] = []
        for verb in VERBS:
            original = getattr(fs, verb)

            async def counting(*args: Any, _verb: str = verb, _original: Any = original, **kwargs: Any) -> Any:
                seen.append(_verb)
                return await _original(*args, **kwargs)

            monkeypatch.setattr(fs, verb, counting)
        return seen

    return spy_on


def operands(program: str, n: int) -> str:
    """A line that runs ``program`` once with ``n`` operands where it says ``OPERANDS``, then says it is done."""
    spread = program.replace("OPERANDS", '"${a[@]}"')
    return f"a=(); for i in {{1..{n}}}; do a+=(/a); done; {spread}; echo done"


async def _seeded(budgets: dict[str, int]) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(shell_budgets=budgets)
    assert (await fs.write(path="/a", content="alpha\n", authority=ADA)).success
    return fs


async def test_a_host_program_makes_no_verb_call_past_the_line_budget(
    verb_calls: Callable[[AsyncVirtualFileSystem], list[str]],
) -> None:
    fs = await _seeded({"verb_calls": 10})
    seen = verb_calls(fs)
    result = await fs.cli(operands("find OPERANDS -name zz", 2_000), authority=ADA)
    spent(result)
    assert len(seen) == 9, "the start of the program counts one, its verb calls the other nine"


async def test_a_grep_of_many_operands_is_two_verb_calls_and_stays_under_the_budget(
    verb_calls: Callable[[AsyncVirtualFileSystem], list[str]],
) -> None:
    fs = await _seeded({"verb_calls": 10})
    seen = verb_calls(fs)
    result = await fs.cli(operands("grep -r zzz OPERANDS", 2_000), authority=ADA)
    assert (result.success, result.stdout) == (True, "done\n")
    assert seen == ["stat", "grep"]


async def test_a_host_program_under_the_budget_answers_as_before(
    verb_calls: Callable[[AsyncVirtualFileSystem], list[str]],
) -> None:
    line = "find /a /a /a -name a; grep -r alpha /a /a; echo done"
    free = await (await _seeded({})).cli(line, authority=ADA)
    fs = await _seeded({"verb_calls": 10})
    seen = verb_calls(fs)
    bounded = await fs.cli(line, authority=ADA)
    assert (bounded.success, bounded.exit_code, bounded.stdout) == (True, 0, free.stdout)
    assert bounded.stdout.endswith("done\n")
    assert len(seen) <= 8


async def test_the_line_and_its_programs_draw_on_one_counter(
    verb_calls: Callable[[AsyncVirtualFileSystem], list[str]],
) -> None:
    fs = await _seeded({"verb_calls": 6})
    seen = verb_calls(fs)
    result = await fs.cli("touch /x1; touch /x2; find /a /a /a -name zz; touch /x3; echo done", authority=ADA)
    spent(result)
    assert seen == ["write", "write", "stat", "stat", "stat"]
    assert (await fs.stat("/x3", authority=ADA)).success is False


async def test_a_feed_is_no_verb_call(sent: list[str]) -> None:
    fs = await _seeded({"verb_calls": 2})
    result = await fs.cli("find /a -name a", authority=ADA)
    assert (result.success, result.exit_code, result.stdout) == (True, 0, "/a\n")
    assert sent == ["start", "feed"]


# ---------------------------------------------------------------------------
# Every bad shape of a budget is refused
# ---------------------------------------------------------------------------


class Sneaky(int):
    """An integer that says it is never greater than anything."""

    def __gt__(self, other: object) -> bool:
        return False


async def test_an_int_subclass_is_no_budget(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 5})
    refused_as_invalid(await fs.cli(touches(20), limits={"verb_calls": Sneaky(10**6)}, authority=ADA), "verb_calls")
    assert sent == []
    with pytest.raises(ValueError, match="verb_calls"):
        AsyncVirtualFileSystem(shell_budgets={"verb_calls": Sneaky(10)})


@pytest.mark.parametrize("budgets", [{1: 2, "x": 3}, "ab", 5, [("verb_calls", 1)], "", 0, [], False])
def test_a_host_budget_of_any_bad_shape_is_a_value_error(budgets: Any) -> None:
    with pytest.raises(ValueError, match="budget"):
        AsyncVirtualFileSystem(shell_budgets=budgets)


@pytest.mark.parametrize("asked", [{1: 2, "x": 3}, "ab", 5, [("verb_calls", 1)], "", 0, [], False])
async def test_a_cli_limits_of_any_bad_shape_is_refused_as_invalid(sent: list[str], asked: Any) -> None:
    refused_as_invalid(await AsyncVirtualFileSystem().cli("echo hi", limits=asked, authority=ADA))
    assert sent == []


async def test_a_cli_call_may_not_name_the_module_memory(sent: list[str]) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"module_memory_bytes": 64 << 20})
    result = await fs.cli("echo hi", limits={"module_memory_bytes": 0}, authority=ADA)
    refused_as_invalid(result, "module_memory_bytes")
    assert sent == []
    assert (await fs.cli("echo hi", authority=ADA)).stdout == "hi\n"


@pytest.mark.parametrize(("name", "status"), [("fuel", 2), ("tokens", 2), ("memory_bytes", 2), ("output_bytes", 137)])
async def test_a_budget_lowered_to_nothing_fails_as_the_docstring_says(name: str, status: int) -> None:
    result = await AsyncVirtualFileSystem().cli("echo hi", limits={name: 0}, authority=ADA)
    assert (result.success, result.exit_code) == (False, status)
    assert [error.kind for error in result.errors] == [ErrorKind.budget_exhausted]


def test_shell_budgets_is_typed_and_router_lines_defers_semaphore_creation() -> None:
    budgets = host_module.ShellBudgets.from_mapping({"verb_calls": 42, "lines": 3})
    assert budgets.verb_calls == 42
    assert budgets.lines == 3
    lowered, detail = budgets.lower({"verb_calls": 10})
    assert detail is None
    assert lowered is not None
    assert lowered.verb_calls == 10
    assert "lines" not in lowered.to_limits()
    assert "fuel" not in lowered.to_limits()
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 3})
    assert fs._lines._turns is None
    assert fs._lines.turns is fs._lines.turns


async def test_deadline_ms_host_budget_and_lowering(monkeypatch: pytest.MonkeyPatch, sent: list[str]) -> None:
    defaults = host_module.ShellBudgets.from_mapping()
    assert defaults.deadline_ms == host_module.DEFAULT_DEADLINE_MS == 30_000
    assert "deadline_ms" in host_module.HOST_BUDGETS
    assert "deadline_ms" in host_module.LOWERABLE
    assert "deadline_ms" not in host_module.LIMITS
    assert "deadline_ms" not in defaults.to_limits()

    custom = host_module.ShellBudgets.from_mapping({"deadline_ms": 7_500})
    assert custom.deadline_ms == 7_500
    assert "deadline_ms" not in custom.to_limits()

    bad_values: tuple[Any, ...] = (0, -1, True, False, 1.5, "1000")
    for bad in bad_values:
        with pytest.raises(ValueError, match="deadline_ms"):
            host_module.ShellBudgets.from_mapping({"deadline_ms": bad})

    lowered, detail = custom.lower({"deadline_ms": 2_500})
    assert detail is None and lowered is not None and lowered.deadline_ms == 2_500
    assert "deadline_ms" not in lowered.to_limits()

    refused_zero, detail_zero = custom.lower({"deadline_ms": 0})
    assert refused_zero is None and detail_zero is not None and "deadline_ms" in detail_zero

    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 7_500})
    assert fs.shell_deadline_ms() == 7_500
    over = await fs.cli("echo hi", limits={"deadline_ms": 7_501}, authority=ADA)
    refused_as_invalid(over, "deadline_ms 7501 is above 7500")
    assert sent == []

    zero_call = await fs.cli("echo hi", limits={"deadline_ms": 0}, authority=ADA)
    refused_as_invalid(zero_call, "deadline_ms")
    assert sent == []

    captured_seconds: list[float] = []
    captured_deadlines: list[Any] = []
    orig_after = host_module.Deadline.after

    def spy_after(cls: Any, seconds: float) -> Any:
        captured_seconds.append(seconds)
        return orig_after(seconds)

    async def stub_run_line(*_args: Any, **kwargs: Any) -> tuple[Run, tuple[tuple[int, bytes], ...], None]:
        captured_deadlines.append(kwargs.get("deadline"))
        return host_module.Run(ops=("cli",), stdout="ok\n", stderr="", exit_code=0), (), None

    monkeypatch.setattr(host_module.Deadline, "after", classmethod(spy_after))
    monkeypatch.setattr(host_module, "_line_run", stub_run_line)
    ok = await fs.cli("echo ok", limits={"deadline_ms": 4_000}, authority=ADA)
    assert ok.success and ok.stdout == "ok\n"
    assert captured_seconds == [4.0]
    assert len(captured_deadlines) == 1 and captured_deadlines[0] is not None


# ---------------------------------------------------------------------------
# The budgets of the programs a file system runs
# ---------------------------------------------------------------------------

PROGRAM_BUDGETS = {"program_memory_bytes", "program_runs"}


async def test_the_program_budgets_are_the_hosts_alone(sent: list[str]) -> None:
    defaults = host_module.ShellBudgets.from_mapping()
    assert defaults.program_memory_bytes == host_module.PROGRAM_MEMORY_BYTES == 512 << 20
    assert defaults.program_runs == host_module.PROGRAM_RUNS == 4
    assert host_module.HOST_BUDGETS >= PROGRAM_BUDGETS
    assert not host_module.LOWERABLE & PROGRAM_BUDGETS
    fs = AsyncVirtualFileSystem(shell_budgets={"program_memory_bytes": 4 << 30, "program_runs": 9})
    for name in sorted(PROGRAM_BUDGETS):
        refused_as_invalid(await fs.cli("echo hi", limits={name: 1}, authority=ADA), name)
    assert sent == []
    assert (fs._lines.budgets.program_memory_bytes, fs._lines.run_places.limit) == (4 << 30, 9)
    assert fs._lines.run_places is fs._lines.run_places


@pytest.mark.parametrize("given", [0, (4 << 30) + 1, -1, True])
def test_a_program_memory_of_nothing_or_past_4_gib_is_refused_at_construction(given: Any) -> None:
    with pytest.raises(ValueError, match="program_memory_bytes"):
        AsyncVirtualFileSystem(shell_budgets={"program_memory_bytes": given})
    with pytest.raises(ValueError, match="program_memory_bytes"):
        VirtualFileSystem(shell_budgets={"program_memory_bytes": given})


@pytest.mark.parametrize("given", [0, -1, True])
def test_a_program_runs_of_nothing_is_refused_at_construction(given: Any) -> None:
    with pytest.raises(ValueError, match="program_runs"):
        AsyncVirtualFileSystem(shell_budgets={"program_runs": given})
    with pytest.raises(ValueError, match="program_runs"):
        VirtualFileSystem(shell_budgets={"program_runs": given})


def test_the_shells_machine_is_handed_no_program_budget() -> None:
    assert not host_module.LIMITS & PROGRAM_BUDGETS
    assert not host_module.ShellBudgets.from_mapping().to_limits().keys() & PROGRAM_BUDGETS
