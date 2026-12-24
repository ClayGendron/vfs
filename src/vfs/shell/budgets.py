"""Shell budgets, validation, lowering, and structured terminal-reason formatting.

All machine and runtime budget defaults come from the compiled extension
(:data:`vfs._native.SHELL_BUDGETS`); this module adds the router's ``lines``
concurrency budget and the two budgets of the programs it runs, and exposes a typed
:class:`ShellBudgets` record alongside the mapping-based edge helpers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, Final, NamedTuple

from vfs.native import extension
from vfs.offload import SHELL_WORKERS, ProgramThreads, ToolPlaces
from vfs.results import ErrorKind, ResultError, classified

BUDGETS: Final[frozenset[str]] = frozenset(name for name, _ in extension().SHELL_BUDGETS)
"""The budgets a host sets for every line on its router, by name: :data:`LIMITS` and ``fuel``. One left
unset keeps its default, which the extension reports as ``SHELL_BUDGETS``. ``verb_calls`` counts every
request a line sends but a clock reading and a builtin's next output, and every verb a builtin the host
runs calls, against one count; the call past it is never made, and the line ends 137, ``budget_exhausted``."""

LIMITS: Final[frozenset[str]] = BUDGETS - {"fuel"}
"""The budgets ``run_line`` takes by name in ``limits``."""

RUNNING_LINES: Final = 4 * SHELL_WORKERS
"""How many lines one router runs at once unless its host says otherwise: four a core. A line spends most of
its life awaiting verbs on the loop, not holding a worker, so more lines than workers is right; the figure is a
starting point, which a counted measurement at the reference deployment replaces."""

DEFAULT_DEADLINE_MS: Final[int] = 30_000
"""The default wall-time ceiling for one shell line in milliseconds, its verbs and queue wait included."""

PROGRAM_MEMORY_BYTES: Final = 512 << 20
"""The memory one run of a program may hold unless its host says otherwise. A Python run starts from an image of
237 MiB, so the figure is apart from the shell's own ``module_memory_bytes``."""

LARGEST_PROGRAM_MEMORY: Final = 4 << 30
"""The most memory a program can address, which its host may not set ``program_memory_bytes`` above."""

PROGRAM_RUNS: Final = 4
"""How many programs one file system runs at once unless its host says otherwise. A run holds memory of the host's
for as long as it lasts, and a Python run at its limit 512 MiB, so the count follows memory and not cores. Each has
a thread of its own too, so that no run's step waits behind another's."""

HOST_BUDGETS: Final[frozenset[str]] = BUDGETS | {"lines", "deadline_ms", "program_memory_bytes", "program_runs"}
"""The budgets a host sets on its router by name. They are :data:`BUDGETS` and four more:

- ``lines``, how many lines the router runs at once: :data:`RUNNING_LINES` by default, a count from 1.
- ``deadline_ms``, the wall-time ceiling in milliseconds: :data:`DEFAULT_DEADLINE_MS` by default, a count from 1.
- ``program_memory_bytes``, the memory of one run of a program: :data:`PROGRAM_MEMORY_BYTES` by default, from 1 to
  4 GiB.
- ``program_runs``, how many programs the router runs at once: :data:`PROGRAM_RUNS` by default, a count from 1.

A line past ``lines`` waits for its turn, in arrival order, under its own deadline, and a program past
``program_runs`` for its place. A plain tool and a line each have one turn more for the lines of the tools beneath
them (:mod:`vfs.shell.line_turns`). No ``cli`` call names ``lines`` or either budget of programs: one caller's line
does not choose how many others run, nor how much memory the host gives a program."""

LOWERABLE: Final[frozenset[str]] = (BUDGETS - {"module_memory_bytes"}) | {"deadline_ms"}
"""The budgets a ``cli`` call may lower: every host budget except ``lines``, ``module_memory_bytes``,
``program_memory_bytes`` and ``program_runs``."""

BUDGET_STATUS: Final[int] = extension().SHELL_BUDGET_STATUS
"""The status of a line a budget ended, as the machine's own budgets end one."""

DEADLINE_STATUS: Final[int] = extension().SHELL_DEADLINE_STATUS
"""The status of a line its deadline ended, as ``timeout`` exits."""

CANCELLED_STATUS: Final[int] = extension().SHELL_CANCELLED_STATUS
"""The status of a line a cancel ended."""

RAISED: Final = "a line may lower a budget, never raise it: "
"""How the refusal of a ``cli`` call that names a budget above its host's begins."""

UNKEYED_BUDGETS: Final[frozenset[str]] = frozenset({"stack", "brace_words", "glob_visits"})
"""Budgets that can end a line and that no ``limits`` key sets: a line they end names them with no size."""


class ShellBudgets(NamedTuple):
    """Typed, immutable budget set for a router's shell execution."""

    memory_bytes: int
    loop_iterations: int
    function_depth: int
    nesting: int
    slice: int
    output_bytes: int
    verb_calls: int
    source_bytes: int
    tokens: int
    depth: int
    pipeline_stages: int
    fuel_slice: int
    module_memory_bytes: int
    fuel: int
    lines: int
    deadline_ms: int
    program_memory_bytes: int
    program_runs: int

    @classmethod
    def from_mapping(cls, given: Mapping[str, int] | None = None) -> ShellBudgets:
        """Build a validated :class:`ShellBudgets` from ``given`` overlaid on engine defaults."""
        given = {} if given is None else given
        detail = validate_budget_mapping(given, HOST_BUDGETS)
        if detail is not None:
            raise ValueError(detail)
        if given.get("lines") == 0:
            raise ValueError("lines is a count from 1: a router that runs no line would answer every cli call 124")
        if given.get("deadline_ms") == 0:
            raise ValueError("deadline_ms is a count from 1: a zero deadline ends every cli call 124")
        if given.get("program_runs") == 0:
            raise ValueError("program_runs is a count from 1: with no place no program would ever run")
        if not 1 <= given.get("program_memory_bytes", PROGRAM_MEMORY_BYTES) <= LARGEST_PROGRAM_MEMORY:
            raise ValueError(
                f"program_memory_bytes is from 1 to {LARGEST_PROGRAM_MEMORY}, the most a program addresses"
            )
        merged = {
            **dict(extension().SHELL_BUDGETS),
            "lines": RUNNING_LINES,
            "deadline_ms": DEFAULT_DEADLINE_MS,
            "program_memory_bytes": PROGRAM_MEMORY_BYTES,
            "program_runs": PROGRAM_RUNS,
            **given,
        }
        return cls(**merged)

    def to_limits(self) -> dict[str, int]:
        """Machine and module limits passed to ``ShellMachine``: the budgets of :data:`LIMITS` and no other."""
        return {name: value for name, value in self._asdict().items() if name in LIMITS}

    def lower(self, asked: Mapping[str, int] | None) -> tuple[ShellBudgets | None, str | None]:
        """Lower budgets by ``asked``; return ``(lowered, None)`` or ``(None, refusal_detail)``."""
        given = {} if asked is None else asked
        detail = validate_budget_mapping(given, LOWERABLE)
        if detail is not None:
            return None, detail
        if given.get("deadline_ms") == 0:
            return None, "deadline_ms is a count from 1: a zero deadline ends every cli call 124"
        current = self._asdict()
        requested = dict(given)
        raised = sorted(name for name, value in requested.items() if value > current[name])
        if raised:
            detail = RAISED + ", ".join(f"{name} {requested[name]} is above {current[name]}" for name in raised)
            return None, detail
        return ShellBudgets(**{**current, **requested}), None


class RouterLines:
    """A router's typed budgets, and what counts its running lines and its running programs, each made at first use.

    ``bounded=False`` gives budgets that share no bound: their lines take no place of ``lines``. ``run_places``
    counts ``program_runs``: a run holds one beside the turn of the line that started it, since a turn bounds
    waiting and a place bounds memory. ``run_threads`` are the threads of the runs that hold one.
    """

    def __init__(self, budgets: ShellBudgets, *, bounded: bool = True) -> None:
        self.budgets = budgets
        self.bounded = bounded
        self._turns: asyncio.Semaphore | None = None
        self._run_places: ToolPlaces | None = None
        self.run_threads = ProgramThreads(budgets.program_runs)

    @property
    def turns(self) -> asyncio.Semaphore:
        """Concurrency semaphore for lines on this router, created on first use."""
        if self._turns is None:
            self._turns = asyncio.Semaphore(self.budgets.lines)
        return self._turns

    @property
    def run_places(self) -> ToolPlaces:
        """The places of the programs this router runs at once, created on first use."""
        if self._run_places is None:
            self._run_places = ToolPlaces(self.budgets.program_runs)
        return self._run_places


def is_budget_count(value: object) -> bool:
    """Whether ``value`` is a count the machine can hold: a plain integer (no bool, no subclass) under 2**64."""
    return type(value) is int and 0 <= value < 1 << 64


def validate_budget_mapping(given: object, names: frozenset[str]) -> str | None:
    """What is wrong with ``given``: no mapping, or each name not in ``names`` or whose value is no count;
    ``None`` when nothing is."""
    if not isinstance(given, Mapping):
        return f"the budgets are a mapping of names to counts, not {type(given).__name__}"
    refused = sorted(
        (name for name, value in given.items() if name not in names or not is_budget_count(value)), key=str
    )
    if not refused:
        return None
    return f"no such budget, or no count: {', '.join(map(str, refused))}; the budgets are {', '.join(sorted(names))}"


def host_budgets(given: Mapping[str, int] | None = None) -> dict[str, int]:
    """Every budget of :data:`HOST_BUDGETS` for one router: ``given`` where it names one, else its default.

    A host may set a budget above or below its default. A name outside :data:`HOST_BUDGETS`, a value that
    is no integer from 0 to 2**64 (a bool is none), or one outside what its own budget allows raises
    ``ValueError`` naming it.
    """
    return ShellBudgets.from_mapping(given)._asdict()


def router_lines(given: Mapping[str, int] | None = None, *, bounded: bool = True) -> RouterLines:
    """The budgets :class:`ShellBudgets` gives for ``given``, and a lazy turn semaphore for its ``lines``,
    or none when not ``bounded``."""
    return RouterLines(ShellBudgets.from_mapping(given), bounded=bounded)


def _budget_parts(ended: Mapping[str, Any] | None) -> tuple[str, int | None] | None:
    """Extract ``(budget, limit_or_none)`` from a structured ended dict of kind ``budget``."""
    if not isinstance(ended, Mapping) or ended.get("kind") != "budget":
        return None
    budget = ended.get("budget")
    if not isinstance(budget, str) or not budget:
        return None
    raw_limit = ended.get("limit")
    limit = raw_limit if budget in BUDGETS and type(raw_limit) is int else None
    return budget, limit


def budget_sentence(ended: Mapping[str, Any] | None, *, shell_name: str = "bash") -> str:
    """What a line a budget ended prints on standard error, naming the budget and its size: one line in
    the form of the shell's own diagnostics. Empty when ``ended`` is no budget."""
    parts = _budget_parts(ended)
    if parts is None:
        return ""
    budget, limit = parts
    size = "" if limit is None else f" of {limit}"
    return f"{shell_name}: the line stopped at its {budget} budget{size}\n"


def ended_fact(ended: Mapping[str, Any] | None) -> ResultError:
    """The fact for a line a budget, a cancel, a timeout, or a fault ended."""
    if not isinstance(ended, Mapping):
        return classified(ErrorKind.internal, detail="")
    kind = ended.get("kind")
    if kind == "budget":
        parts = _budget_parts(ended)
        if parts is None:
            return classified(ErrorKind.budget_exhausted, detail=str(ended.get("message", "")))
        budget, limit = parts
        size = "" if limit is None else f" of {limit}"
        sentence = f"the line stopped at its {budget} budget{size}"
        data: dict[str, object] = {"budget": budget} if limit is None else {"budget": budget, "limit": limit}
        return classified(ErrorKind.budget_exhausted, detail=sentence, data=data)
    if kind == "cancelled":
        return classified(ErrorKind.cancelled)
    if kind == "timeout":
        return classified(ErrorKind.timeout, detail="the line's deadline passed")
    return classified(ErrorKind.internal, detail=str(ended.get("message", "")))
