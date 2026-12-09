"""The vfs host of the shell's machine.

:func:`run_line` starts the machine on a line and drives it to its end. Every
request the machine asks becomes one call of a public verb of the router,
with the authority the caller was admitted as. A verb's refusal becomes the
error a Unix tool would see, so ``cat`` prints "No such file or directory"
where the router says ``not_found``, and the refusal itself is kept on the
result as a warning: a builtin's failure is evidence, not the call's failure.
The call fails only when the line could not run to its end as written.

A line is parsed whole before anything runs, so a syntax error, a refused
construct or a spent parse budget fails the call and touches nothing.

Each open of a file is one ``read`` of its whole body, judged as the caller
at that moment, so a second ``cat`` of a file sees an edit or a revoke made in
between. The body is held only while its open reads it, and every chunk of
one open comes from the version that open saw. A directory is listed a page
of :data:`LISTING_PAGE` rows at a time, each page an ``ls`` judged afresh.

Every command word of the shell is a builtin, at no path: a builtin of bash,
a builtin of the shell's library, or one the host resolves. ``type grep``
prints ``grep is a shell builtin`` and ``which grep`` prints nothing.

A builtin the host resolves (:data:`vfs.shell.programs.PROGRAMS`) is asked
of the host at each start: ``grep -r`` and ``find`` are served from the
indexed verbs where their answer is GNU's (:mod:`vfs.shell.served`), and
handed back to the shell's library otherwise; the verbs with no Unix name run
as builtins of their own. Each is called as :mod:`vfs.shell.invocation` says.
A builtin reads its standard input only when it asks to, and one that did not
ask leaves that input for the line's next reader.
"""

from __future__ import annotations

import asyncio
import random
import re
import time
from asyncio import sleep
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple, TypeVar, cast

from vfs.deadline import Deadline
from vfs.native import extension
from vfs.offload import SHELL_WORKERS, call_offloaded, shell_pool
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Run, Severity, classified, kind_family
from vfs.shell import invocation
from vfs.shell.invocation import Invocation, Ran, Reads
from vfs.shell.programs import PROGRAMS
from vfs.shell.unavailable import UNAVAILABLE_PROGRAMS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from vfs.authority import Authority
    from vfs.results import Outcome
    from vfs.shell.invocation import Caller, Router

# Spelled pre-PEP-695: type-parameter syntax is 3.12+, above the floor.
T = TypeVar("T")

SHELL_NAME: Final = "bash"
"""``$0`` of every line, so its errors read as bash's do."""

ENVIRONMENT: Final[tuple[tuple[str, str], ...]] = (
    ("HOME", "/"),
    ("PATH", "/usr/bin:/bin"),
    ("LC_ALL", "C.UTF-8"),
    ("TZ", "UTC"),
)
"""The environment a line starts with."""

LIMITS: Final = frozenset(
    {
        "memory_bytes",
        "loop_iterations",
        "function_depth",
        "nesting",
        "output_bytes",
        "slice",
        "fuel_slice",
        "module_memory_bytes",
        "source_bytes",
        "tokens",
        "depth",
        "pipeline_stages",
        "verb_calls",
    }
)
"""The budgets ``run_line`` takes by name in ``limits``."""

BUDGETS: Final = LIMITS | {"fuel"}
"""The budgets a host sets for every line on its router, by name: :data:`LIMITS` and ``fuel``. One left
unset keeps its default, which the extension reports as ``SHELL_BUDGETS``. ``verb_calls`` counts every
request a line sends but a clock reading and a builtin's next output, and every verb a builtin the host
runs calls, against one count; the call past it is never made, and the line ends 137, ``budget_exhausted``."""

RUNNING_LINES: Final = 4 * SHELL_WORKERS
"""How many lines one router runs at once unless its host says otherwise: four a core. A line spends most of
its life awaiting verbs on the loop, not holding a worker, so more lines than workers is right; the figure is a
starting point, which a counted measurement at the reference deployment replaces."""

HOST_BUDGETS: Final = BUDGETS | {"lines"}
"""The budgets a host sets on its router by name: :data:`BUDGETS`, and ``lines``, how many lines the router
runs at once, :data:`RUNNING_LINES` by default and a count from 1. A line past it waits for its turn, in
arrival order, under its own deadline. No ``cli`` call names ``lines``: one caller's line does not choose
how many others run."""

LOWERABLE: Final = BUDGETS - {"module_memory_bytes"}
"""The budgets a ``cli`` call may lower: a module too small to start fails as a fault, not as a budget."""

BUDGET_STATUS: Final = 137
"""The status of a line a budget ended, as the machine's own budgets end one."""

DEADLINE_STATUS: Final = 124
"""The status of a line its deadline ended, as ``timeout`` exits."""

RAISED: Final = "a line may lower a budget, never raise it: "
"""How the refusal of a ``cli`` call that names a budget above its host's begins."""

DEADLINE_SECONDS: Final = 30.0
"""The wall a line runs under, from its start to its end, the time its verbs take included."""

HOST_NAME: Final = "vfs"
"""What ``hostname`` and ``uname`` print for the host and the system: vfs, never the server's own name."""

PID: Final = 1000
"""``$$`` of every line: the machine is no process, and a fixed value keeps a line a function of its input."""

_KIND_OF: Final[dict[str, str]] = {"directory": "directory"}

READING_BYTES: Final = 128 << 20
"""Bytes of the bodies open files hold at once. Each open of a file is one ``read`` of its whole body,
held until the open reads its end; past this, the body read least recently gives way, since a reader
may stop early, and its open reads it again only at the version it first saw."""

LISTING_PAGE: Final = 1_000
"""Rows one listing request answers with. A directory of more children is listed in pages, each one
``ls`` after the key ``next_after`` gave the last, so the host holds one page at a time, a plain
``ls`` holds one in the machine, and ``ls | head`` stops after the page its reader needed."""

STAT_COLUMNS: Final = frozenset({"path", "kind", "size_bytes", "executable", "updated_at", "can_read", "can_write"})
"""What a ``Stat`` request reads of a row: its kind, size, bit and time, and what the caller may do with it."""

LIST_COLUMNS: Final = frozenset({"path", "kind", "executable", "can_read", "can_write"})
"""What a ``List`` request reads of each child: its name, kind and bit, and what the caller may do with it."""

MICROSECOND: Final = timedelta(microseconds=1)
"""The unit of the time a ``stat`` reply carries, counted from the epoch in UTC, for ``-nt`` and ``-ot``."""

_EPOCH: Final = datetime.fromtimestamp(0, UTC)

_BODY: Final = frozenset({"content", "data", "content_hash"})
"""The columns a read asks for: a bytes body comes back only when ``data`` is named, and the hash
tells two files at one version apart."""

_REPLACING: Final = frozenset({"content", "data", "executable"})
"""The columns a replacing ``cp`` or ``mv`` reads its source with: its body and its bit."""

_HOST_ERROR: Final[dict[str, str]] = {
    ErrorKind.not_found: "not_found",
    ErrorKind.exists: "exists",
    ErrorKind.not_empty: "not_empty",
    ErrorKind.permission_denied: "permission_denied",
    ErrorKind.unauthenticated: "permission_denied",
    ErrorKind.read_only: "permission_denied",
    ErrorKind.unsupported: "unsupported",
    ErrorKind.busy: "busy",
    ErrorKind.unavailable: "io",
}
"""The host error a router refusal reads as, by its kind or else its nearest parent in this table, so
every kind of the ``unavailable`` family reads as ``Input/output error``; ``wrong_kind`` reads by
the kind it names."""

NETWORK_REFUSAL: Final = (
    "network access is not available inside vfs; read a file with cat, or find one with grep or search"
)
"""What a line prints for a network program: vfs knows it and does not run it, so it exits 126."""

REFUSED_PROGRAMS: Final[dict[str, str]] = {"curl": NETWORK_REFUSAL, "wget": NETWORK_REFUSAL}
"""Programs vfs knows and will not run, each with what the line prints; the command exits 126."""

UNKNOWN_PROGRAMS: Final[dict[str, str]] = {
    "git": "command not found; vfs keeps versions itself: stat shows a version, /.vfs/trash holds deleted files",
    "sudo": "command not found; a line runs with its caller's rights and no others",
    "python3": "command not found; vfs runs no interpreter inside a line",
    "python": "command not found; vfs runs no interpreter inside a line",
    "perl": "command not found; sed -i edits a file in place",
    **UNAVAILABLE_PROGRAMS,
}
"""Names vfs never runs, each with a hint at what does the work here; the command exits 127, and the line
keeps one ``unrecognized`` warning naming the program."""

SPELLINGS: Final[dict[str, str]] = {"trav": "traverse"}
"""Short names a line may type for a program vfs runs: the program runs as its own name, and no
verb or operation is named by the short one."""

LINE_FACTS: Final = 100
"""Distinct refusals a line's result keeps; a refusal seen before is kept once, and past this count
the rest are counted in one rollup, so a loop of refusals leaves a bounded result."""

CARET_WINDOW: Final = 80
"""Characters of the source line a syntax error keeps as ``text`` around its place; a longer line
is cut to this many, with the place inside them."""

_FAILURE_KIND: Final[dict[str, ErrorKind]] = {
    "syntax": ErrorKind.syntax,
    "refused": ErrorKind.unsupported,
    "budget": ErrorKind.budget_exhausted,
}

# ---------------------------------------------------------------------------
# Running a line
# ---------------------------------------------------------------------------


LINE_OPS: Final = ("cli",)
"""The ``ops`` of a line's answer: the call that made it, which is no routed op."""

# The turns the running task's lines hold, so a line run from inside one of them takes no second turn.
_HELD: ContextVar[tuple[asyncio.Semaphore, ...]] = ContextVar("vfs.shell.held_turns", default=())


def library_programs() -> list[str]:
    """The library's programs the machine runs itself: every one the host does not resolve."""
    return [name for name in extension().SHELL_PROGRAMS if name not in PROGRAMS]


def refused_line(fact: ResultError) -> Run:
    """The answer of a line that never started, for the one fact that stopped it."""
    return Run(ops=LINE_OPS, errors=[fact], exit_code=2)


async def run_line(
    fs: Router,
    line: str,
    authority: Authority,
    *,
    cwd: str = "/",
    stdin: bytes = b"",
    env: Sequence[tuple[str, str]] = ENVIRONMENT,
    limits: Mapping[str, int] | None = None,
    fuel: int | None = None,
    deadline: Deadline | None = None,
    turns: asyncio.Semaphore | None = None,
) -> Run:
    """Run ``line`` as ``authority`` and return its output, its exit status and its evidence.

    The result carries ``stdout`` and ``stderr`` as text and ``exit_code`` as an int. It fails
    only when the line could not run as written: it does not parse, it holds a refused construct,
    or a budget, the deadline or a cancel ended it. A program that exits non-zero is not a
    failure of the call. ``env`` is the environment the line starts with, and ``limits`` lowers
    or raises the machine's budgets by name, each one of :data:`LIMITS`; an unknown name or a
    value that is no count from 0 to 2**64 fails the call as ``invalid``. ``fuel`` is the
    instructions the line may execute, a count as ``limits`` takes one, and ``deadline`` the
    instant it must end by, ``DEADLINE_SECONDS`` from the call when not given.

    ``turns`` bounds how many lines run at once, as a router's ``lines`` budget does: the line takes
    one before its machine is made and gives it back however it ends. While it waits it holds no
    worker and no machine and sends nothing, and the wait spends its deadline, never its fuel or its
    verb calls. A line run from inside a line that holds the same ``turns`` takes no second one.

    The deadline bounds the whole call: the wait for a turn, the wait for a worker, each slice and
    each verb. A line whose deadline passed before it started runs nothing; past it, no request is dispatched, and
    a verb still awaited is cancelled and settles as its storage settles a cancel. Each ends the
    line ``timeout``, status 124, with what it printed so far. A write that committed before the
    stop stays committed.

    The machine runs inside its WebAssembly module, one slice at a time on the shell's pool
    (:func:`vfs.offload.shell_pool`), so the event loop never waits on it and no verb's hop waits
    behind it. A cancelled call cancels the line: the slice running then
    ends within one tick of the runtime's clock.
    """
    deadline = deadline if deadline is not None else Deadline.after(DEADLINE_SECONDS)
    limits = {} if limits is None else limits
    detail = _unbudgeted(limits, LIMITS)
    if detail is not None:
        return refused_line(classified(ErrorKind.invalid, detail=detail))
    if authority.actor.is_system:
        detail = "a line never runs as the system actor; name the caller's authority"
        return refused_line(classified(ErrorKind.invalid, detail=detail))
    if fuel is not None and not _a_budget(fuel):
        return refused_line(classified(ErrorKind.invalid, detail="fuel is a count from 0 to 2**64 - 1"))
    start = partial(
        extension().ShellMachine,
        line,
        env=[*env, ("PWD", cwd)],
        cwd=cwd,
        name=SHELL_NAME,
        args=[],
        stdin=stdin,
        programs=library_programs(),
        host_programs=[*PROGRAMS, *SPELLINGS],
        pid=PID,
        limits=dict(limits),
        fuel=fuel,
    )
    held = _HELD.get()
    if turns is None or turns in held:
        return await _driven(fs, line, authority, start, limits, deadline)
    try:
        await _within(deadline, turns.acquire)
    except _DeadlinePassedError:
        return _timed_out()
    token = _HELD.set((*held, turns))
    try:
        return await _driven(fs, line, authority, start, limits, deadline)
    finally:
        _HELD.reset(token)
        turns.release()


# ---------------------------------------------------------------------------
# A host's budgets, and a call that lowers them
# ---------------------------------------------------------------------------


def host_budgets(given: Mapping[str, int] | None = None) -> dict[str, int]:
    """Every budget of :data:`HOST_BUDGETS` for one router: ``given`` where it names one, else its default.

    A host may set a budget above or below its default. A name outside :data:`HOST_BUDGETS`, a value that
    is no integer from 0 to 2**64 (a bool is none), or ``lines`` of 0 raises ``ValueError`` naming it.
    """
    given = {} if given is None else given
    detail = _unbudgeted(given, HOST_BUDGETS)
    if detail is not None:
        raise ValueError(detail)
    if given.get("lines") == 0:
        raise ValueError("lines is a count from 1: a router that runs no line would answer every cli call 124")
    return {**dict(extension().SHELL_BUDGETS), "lines": RUNNING_LINES, **given}


class RouterLines(NamedTuple):
    """A router's shell side: every budget by name, and the turns of the lines it runs at once."""

    budgets: dict[str, int]
    turns: asyncio.Semaphore


def router_lines(given: Mapping[str, int] | None = None) -> RouterLines:
    """The budgets :func:`host_budgets` gives for ``given``, and a turn for each of its ``lines``."""
    budgets = host_budgets(given)
    return RouterLines(budgets, asyncio.Semaphore(budgets["lines"]))


async def run_cli(
    fs: Router,
    line: str,
    authority: Authority,
    budgets: Mapping[str, int],
    turns: asyncio.Semaphore | None = None,
    *,
    limits: Mapping[str, int] | None = None,
    cwd: str = "/",
    stdin: bytes = b"",
) -> Run:
    """A ``cli`` call: ``line`` under the host's ``budgets``, each that ``limits`` names lowered to its value.

    ``limits`` may name a budget of :data:`LOWERABLE` at its host's value or below. Any other name, ``lines``
    included, a value that is no count, a ``limits`` that is no mapping, or a value above the host's fails
    the call as ``invalid`` with exit status 2, before the line starts or asks anything. ``turns`` is the
    router's bound on its running lines, as :func:`run_line` takes it.
    """
    limits = {} if limits is None else limits
    detail = _unbudgeted(limits, LOWERABLE)
    if detail is not None:
        return refused_line(classified(ErrorKind.invalid, detail=detail))
    asked = dict(limits)
    raised = sorted(name for name, value in asked.items() if value > budgets[name])
    if raised:
        detail = RAISED + ", ".join(f"{name} {asked[name]} is above {budgets[name]}" for name in raised)
        return refused_line(classified(ErrorKind.invalid, detail=detail))
    chosen = {name: value for name, value in {**budgets, **asked}.items() if name != "lines"}
    fuel = chosen.pop("fuel")
    return await run_line(fs, line, authority, cwd=cwd, stdin=stdin, limits=chosen, fuel=fuel, turns=turns)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _a_budget(value: object) -> bool:
    """Whether ``value`` is a count the machine can hold: a plain integer (no bool, no subclass) under 2**64."""
    return type(value) is int and 0 <= value < 1 << 64


def _unbudgeted(given: object, names: frozenset[str]) -> str | None:
    """What is wrong with ``given``: no mapping, or each name not in ``names`` or whose value is no count;
    ``None`` when nothing is."""
    if not isinstance(given, Mapping):
        return f"the budgets are a mapping of names to counts, not {type(given).__name__}"
    refused = sorted((name for name, value in given.items() if name not in names or not _a_budget(value)), key=str)
    if not refused:
        return None
    return f"no such budget, or no count: {', '.join(map(str, refused))}; the budgets are {', '.join(sorted(names))}"


def budget_sentence(reason: str) -> str:
    """What a line a budget ended prints on standard error, naming the budget and its size: one line in
    the form of the shell's own diagnostics. Empty when ``reason`` is no budget."""
    spent = _Spent.of(reason)
    return "" if spent is None else f"{SHELL_NAME}: {spent.sentence}\n"


class _Spent(NamedTuple):
    """The budget a line's terminal reason names, ``Budget("output", 100)``, by the key a caller passes in
    ``limits``, and its size, ``None`` for a budget no key sets."""

    budget: str
    limit: int | None

    @classmethod
    def of(cls, reason: str) -> _Spent | None:
        matched = _BUDGET_REASON.fullmatch(reason)
        if matched is None:
            return None
        name = _BUDGET_KEYS.get(matched[1], matched[1])
        return cls(name, int(matched[2]) if name in BUDGETS else None)

    @property
    def sentence(self) -> str:
        size = "" if self.limit is None else f" of {self.limit}"
        return f"the line stopped at its {self.budget} budget{size}"

    @property
    def data(self) -> dict[str, object]:
        return {"budget": self.budget} if self.limit is None else self._asdict()


_BUDGET_KEYS: Final[dict[str, str]] = {
    "output": "output_bytes",
    "memory": "memory_bytes",
    "module_memory": "module_memory_bytes",
    "source": "source_bytes",
}
"""The ``limits`` key of each budget the machine names otherwise."""

UNKEYED_BUDGETS: Final = frozenset({"stack", "brace_words", "glob_visits"})
"""Budgets that can end a line and that no ``limits`` key sets: a line they end names them with no size."""

_BUDGET_REASON: Final = re.compile(r'Budget\("(\w+)", (\d+)\)')


def _timed_out() -> Run:
    """The answer of a line its deadline stopped before the machine was made."""
    return Run(ops=LINE_OPS, errors=[_ended("Deadline")], exit_code=DEADLINE_STATUS)


async def _driven(
    fs: Router,
    line: str,
    authority: Authority,
    start: Callable[..., Any],
    limits: Mapping[str, int],
    deadline: Deadline,
) -> Run:
    """Make the machine on a worker of the shell's pool and drive it to its end, under ``deadline``."""
    try:
        machine = await _within(deadline, partial(call_offloaded, shell_pool(), partial(_started, start, deadline)))
    except _DeadlinePassedError:
        return _timed_out()
    except ValueError as error:
        kind, message, fields = error.args
        if kind == "timeout":
            return _timed_out()
        data = _with_caret(line, dict(fields))
        fact = classified(_FAILURE_KIND.get(kind, ErrorKind.internal), detail=message, data=data or None)
        where = f"line {data['line']}: " if "line" in data else ""
        printed = f"{SHELL_NAME}: {where}{message}\n"
        return Run(ops=LINE_OPS, errors=[fact], stdout="", stderr=printed, exit_code=2)
    verb_calls = limits.get("verb_calls", dict(extension().SHELL_BUDGETS)["verb_calls"])
    host = _Host(fs, authority, verb_calls, deadline)
    stdout = bytearray()
    stderr = bytearray()
    statuses: list[tuple[int, ...]] = []
    replies: list[tuple[str, str, object]] = []
    try:
        while True:
            stepped = partial(call_offloaded, shell_pool(), partial(machine.step, replies))
            output, requests, (state, status, reason), ended = await _within(deadline, stepped)
            statuses.extend(tuple(pipeline) for pipeline in ended)
            for stream, chunk in output:
                (stdout if stream == 1 else stderr).extend(chunk)
            replies = await _answered(host, requests, deadline)
            if state != "running":
                break
    except asyncio.CancelledError:
        machine.cancel()
        raise
    except _BudgetSpentError:
        machine.cancel()
        state, status, reason = "ended", BUDGET_STATUS, f'Budget("verb_calls", {verb_calls})'
    except _DeadlinePassedError:
        machine.cancel()
        state, status, reason = "ended", DEADLINE_STATUS, "Deadline"
    errors = list(host.evidence)
    if state == "ended":
        errors.append(_ended(reason or ""))
        stderr.extend(budget_sentence(reason or "").encode())
    return Run(
        ops=LINE_OPS,
        errors=errors,
        stdout=stdout.decode(errors="replace"),
        stderr=stderr.decode(errors="replace"),
        exit_code=status,
        statuses=tuple(statuses),
        fuel_used=machine.fuel_used,
    )


async def _answered(host: _Host, requests: Sequence[Any], deadline: Deadline) -> list[tuple[str, str, object]]:
    """The replies to one step's requests, in request order. The step's waits run together, as the
    stages of a pipeline sleep at once; every other request is answered one after another, in order.
    However the step ends, no wait is left running."""
    answers: dict[int, tuple[str, object]] = {}
    waits = {
        at: asyncio.ensure_future(_within(deadline, partial(host.answer, op, {**args, "key": key})))
        for at, (key, op, args) in enumerate(requests)
        if op == "wait"
    }
    try:
        for at, (key, op, args) in enumerate(requests):
            if at not in waits:
                answers[at] = await _within(deadline, partial(host.answer, op, {**args, "key": key}))
        for at, wait in waits.items():
            answers[at] = await wait
    finally:
        for wait in waits.values():
            wait.cancel()
        await asyncio.gather(*waits.values(), return_exceptions=True)
    return [(key, *answers[at]) for at, (key, _, _) in enumerate(requests)]


def _started(start: Callable[..., T], deadline: Deadline) -> T:
    """Make the machine on a worker, the deadline's time left cut as the worker starts."""
    return start(deadline=deadline.remaining())


async def _within(deadline: Deadline, work: Callable[[], Awaitable[T]]) -> T:
    """Await ``work()`` unless the deadline has passed, and no longer than the time it leaves.

    Past the deadline ``work`` is cancelled and settles before this raises ``_DeadlinePassedError``;
    a ``TimeoutError`` of ``work``'s own passes through as it was raised.
    """
    if deadline.expired():
        raise _DeadlinePassedError
    scope = asyncio.timeout(deadline.remaining())
    try:
        async with scope:
            return await work()
    except TimeoutError:
        if scope.expired():
            raise _DeadlinePassedError from None
        raise


def _ended(reason: str) -> ResultError:
    """The fact for a line a budget, a cancel or a fault ended."""
    spent = _Spent.of(reason)
    if spent is not None:
        return classified(ErrorKind.budget_exhausted, detail=spent.sentence, data=spent.data)
    if reason.startswith("Budget"):
        return classified(ErrorKind.budget_exhausted, detail=reason)
    if reason.startswith("Cancelled"):
        return classified(ErrorKind.cancelled)
    if reason.startswith("Deadline"):
        return classified(ErrorKind.timeout, detail="the line's deadline passed")
    return classified(ErrorKind.internal, detail=reason)


_UNCOUNTED: Final = frozenset({"value", "feed", "wait"})
"""The requests the machine does not count as verb calls, so neither does the host."""


class _Metered:
    """A router whose every verb draws on a line's budget before it is called."""

    def __init__(self, fs: Router, draw: Callable[[], None]) -> None:
        self._fs = fs
        self._draw = draw

    def __getattr__(self, name: str) -> Any:
        verb = getattr(self._fs, name)

        async def drawn(*args: Any, **kwargs: Any) -> Any:
            self._draw()
            return await verb(*args, **kwargs)

        return drawn


class _Seen(NamedTuple):
    """The body an open saw at its first read: its path, its version and the hash of its bytes.
    A version alone does not name a file, since a file moved in, copied in or written new can
    stand at a path at the version another had."""

    path: str
    version: int | None
    content_hash: str | None


class _BudgetSpentError(Exception):
    """The line's verb calls, its programs' included, have reached its budget."""


class _DeadlinePassedError(Exception):
    """The line's deadline passed before a request, a verb or a slice could begin, or while it ran."""


class _Reading(NamedTuple):
    """A program that asked for its standard input: the program, its start, and the bytes fed so far."""

    program: Callable[[Caller, Invocation], Awaitable[Ran | Reads | None]]
    asked: Invocation
    gathered: bytearray


class _Host:
    """One line's answers: each request a public verb called as the line's authority."""

    def __init__(self, fs: Router, authority: Authority, verb_calls: int, deadline: Deadline | None = None) -> None:
        self._fs = fs
        self._authority = authority
        self._deadline = deadline or Deadline.never()
        self._verb_budget = verb_calls
        self._verb_calls = 0
        self._bodies: dict[_Seen, bytes] = {}
        self._held = 0
        self._opens: dict[str, _Seen] = {}
        self._sharers: dict[_Seen, int] = {}
        self._running: dict[str, list[tuple[bytes, bytes, int | None]]] = {}
        self._reading: dict[str, _Reading] = {}
        self._facts: dict[tuple[str, str | None, str], ResultError] = {}
        self._unkept = 0

    @property
    def fs(self) -> Router:
        """The router as a program of the line sees it: each verb it calls draws on the line's budget first."""
        return cast("Router", _Metered(self._fs, self.draw))

    def draw(self) -> None:
        """Count one verb call of the line, or end the line when its deadline has passed or its budget is spent."""
        if self._deadline.expired():
            raise _DeadlinePassedError
        if self._verb_calls >= self._verb_budget:
            raise _BudgetSpentError
        self._verb_calls += 1

    @property
    def authority(self) -> Authority:
        """The authority the line was admitted as."""
        return self._authority

    @property
    def evidence(self) -> list[ResultError]:
        """Each distinct refusal of the line once, as a warning, and a rollup of those past the count."""
        facts = list(self._facts.values())
        if self._unkept:
            message = f"{self._unkept} more refusals inside the line are not kept"
            rollup = {"vfs.rollup": {"count": self._unkept, "sources": []}}
            facts.append(classified(ErrorKind.truncated, detail=message, data=rollup, severity=Severity.warning))
        return facts

    def keep(self, fact: ResultError) -> None:
        """Keep ``fact`` as a warning of the line, once, while fewer than ``LINE_FACTS`` are kept."""
        key = (str(fact.kind), fact.path, fact.message)
        if key in self._facts:
            return
        if len(self._facts) >= LINE_FACTS:
            self._unkept += 1
            return
        self._facts[key] = fact.model_copy(update={"severity": Severity.warning})

    async def answer(self, op: str, args: dict[str, Any]) -> tuple[str, object]:
        """The reply to one request, as the machine reads it."""
        if op not in _UNCOUNTED:
            self.draw()
        if op == "read":
            return await self._read(args["path"], args["open"], args["offset"], args["length"])
        if op == "stat":
            return await self._stat(args["path"])
        if op == "list":
            return await self._list(args["path"], args.get("after"))
        if op == "value":
            return _value(args["name"], self._authority.actor.sub)
        if op == "wait":
            return await self._wait(args["millis"])
        if op == "start":
            return await self._start(args)
        if op == "feed":
            return await self._feed(args)
        return await self._mutate(op, args)

    async def _wait(self, millis: int) -> tuple[str, object]:
        """Wait ``millis`` on the event loop, holding no worker and no machine; a wait that reaches the
        line's deadline stops there and ends the line, so no ``sleep`` outlives its call."""
        seconds = millis / 1000
        left = self._deadline.remaining()
        if left is not None and left <= seconds:
            await sleep(left)
            raise _DeadlinePassedError
        await sleep(seconds)
        return "done", None

    async def _read(self, path: str, opened: str, offset: int, length: int) -> tuple[str, object]:
        """A slice of the body the open named ``opened`` saw. Its first read is a ``read`` of the
        whole body, judged as the caller; a later one reads it again only if it gave way, and
        refuses it if the file has moved to another version since. Opens that saw one version of
        one file share its body."""
        seen = self._opens.get(opened)
        body = None if seen is None else self._bodies.pop(seen, None)
        if body is None:
            result = await self._fs.read(path, columns=_BODY, authority=self._authority)
            refusal = self._refusal(result)
            if refusal is not None:
                self._close(opened)
                return refusal
            row = result.rows[0]
            if seen is not None and (seen.version, seen.content_hash) != (row.version, row.content_hash):
                self._close(opened)
                self.keep(classified(ErrorKind.conflict, Path(path), detail="the file changed while it was open"))
                return "error", "invalid"
            if seen is None:
                seen = _Seen(path, row.version, row.content_hash)
                self._opens[opened] = seen
                self._sharers[seen] = self._sharers.get(seen, 0) + 1
            self._held -= len(self._bodies.pop(seen, b""))
            body = row.data if row.data is not None else (row.content or "").encode()
        else:
            self._held -= len(body)
        end = offset + length
        if end >= len(body):
            self._close(opened)
        if seen in self._sharers:
            self._hold(seen, body)
        return "data", (body[offset:end], end >= len(body))

    def _close(self, opened: str) -> None:
        """Forget the open named ``opened``, and the body it saw once no other open shares it."""
        seen = self._opens.pop(opened, None)
        if seen is None:
            return
        self._sharers[seen] -= 1
        if not self._sharers[seen]:
            del self._sharers[seen]
            self._held -= len(self._bodies.pop(seen, b""))

    def _hold(self, seen: _Seen, body: bytes) -> None:
        """Keep ``body`` for the opens that saw it, last in line. Past ``READING_BYTES`` the bodies
        read least recently give way, never this one; their opens keep the version they saw."""
        self._bodies[seen] = body
        self._held += len(body)
        while self._held > READING_BYTES and len(self._bodies) > 1:
            self._held -= len(self._bodies.pop(next(iter(self._bodies))))

    async def _stat(self, path: str) -> tuple[str, object]:
        result = await self._fs.stat(path, columns=STAT_COLUMNS, authority=self._authority)
        refusal = self._refusal(result, keep=False)
        if refusal is not None:
            return refusal
        row = result.rows[0]
        kind = _KIND_OF.get(row.kind or "", "file")
        facts = (kind, row.size_bytes or 0, row.executable is True, _micros(row.updated_at))
        return "stat", (*facts, row.can_read is True, row.can_write is True)

    async def _list(self, path: str, after: str | None) -> tuple[str, object]:
        """One page of ``path``'s children after the key ``after``, judged as the caller, and the key
        of the next page while more may follow."""
        result = await self._fs.ls(
            path, after=after, limit=LISTING_PAGE, columns=LIST_COLUMNS, authority=self._authority
        )
        refusal = self._refusal(result)
        if refusal is not None:
            return refusal
        entries = [
            (
                str(row.path).rsplit("/", 1)[-1],
                _KIND_OF.get(row.kind or "", "file"),
                row.executable is True,
                row.can_read is True,
                row.can_write is True,
            )
            for row in result.rows
        ]
        return "entries", (entries, None if result.next_after is None else str(result.next_after))

    async def _start(self, args: dict[str, Any]) -> tuple[str, object]:
        """Resolve a program name: vfs's own program, run now, the library's, a refusal, or not found."""
        name = SPELLINGS.get(args["name"], args["name"])
        if name in REFUSED_PROGRAMS:
            self.keep(classified(ErrorKind.unsupported, detail=f"{name}: {REFUSED_PROGRAMS[name]}"))
            return "refused", (126, REFUSED_PROGRAMS[name])
        if name in UNKNOWN_PROGRAMS:
            self.keep(classified(ErrorKind.unrecognized, detail=f"{name}: {UNKNOWN_PROGRAMS[name]}"))
            return "refused", (127, UNKNOWN_PROGRAMS[name])
        program = PROGRAMS.get(name)
        if program is None:
            return "error", "not_found"
        asked = Invocation(list(args["args"]), args["cwd"], bool(args["piped"]), None)
        ran = await program(self, asked)
        if ran is None:
            return "library", None
        if isinstance(ran, Reads):
            # The program asked for its input: the machine feeds it, and the feeds are gathered.
            self._reading[args["key"]] = _Reading(program, asked, bytearray())
            return "started", True
        self._running[args["key"]] = _replies(ran)
        # A program that did not ask reads nothing: its input stays for the line's next reader.
        return "started", False

    async def _feed(self, args: dict[str, Any]) -> tuple[str, object]:
        """The next of a program's writes, in the order it made them, its status on the last.

        A program that asked for its input is fed first: each feed's bytes are gathered, up to the
        bound of a list and one byte, and the program is called again with them at the input's end
        or past the bound. Its first write then ends the feeding, so the machine reads no more.
        """
        key = args["program"]
        reading = self._reading.get(key)
        if reading is not None:
            room = invocation.FILES_FROM_BYTES + 1 - len(reading.gathered)
            reading.gathered.extend(args["data"][:room])
            if not args["eof"] and len(reading.gathered) <= invocation.FILES_FROM_BYTES:
                return "output", (b"", b"", None)
            del self._reading[key]
            ran = await reading.program(self, reading.asked._replace(stdin=bytes(reading.gathered)))
            # A program handed its input has what it asked for, and answers with what it ran.
            assert isinstance(ran, Ran)
            self._running[key] = _replies(ran)
        replies = self._running[key]
        reply = replies.pop(0)
        if not replies:
            del self._running[key]
        return "output", reply

    async def _mutate(self, op: str, args: dict[str, Any]) -> tuple[str, object]:
        fs, who = self._fs, self._authority
        if op == "write":
            body = _body(args["data"])
            mode = args["mode"]
            result = await fs.write(
                path=args["path"], **body, append=mode == "append", if_absent=mode == "create_new", authority=who
            )
        elif op == "touch":
            result = await fs.write(path=args["path"], content="", if_absent=True, authority=who)
            if result.failures and result.failures[0].kind == ErrorKind.exists:
                return "done", None
        elif op == "mkdir":
            result = await fs.mkdir(args["path"], parents=args["parents"], exist_ok=args["parents"], authority=who)
        elif op == "remove":
            result = await fs.delete(args["path"], cascade=args["recursive"], authority=who)
        elif op in ("copy", "move"):
            transfer = fs.copy if op == "copy" else fs.move
            result = await transfer(args["source"], args["target"], authority=who)
            # Only a transfer the machine marked, a file it saw at the target and accepted, replaces.
            if not result.success and result.failures[0].kind == ErrorKind.exists and args.get("replace"):
                return await self._replace(args["source"], args["target"], moving=op == "move")
        elif op == "chmod":
            result = await fs.chmod(args["path"], executable=args["executable"], authority=who)
            # A directory keeps no bit, as on a mount with no permission bits: its operand succeeds.
            first = result.failures[0] if result.failures else None
            if (
                first is not None
                and first.kind == ErrorKind.wrong_kind
                and (first.data or {}).get("kind") == "directory"
            ):
                return "done", None
        else:
            return "error", "unsupported"
        return self._refusal(result) or ("done", None)

    async def _replace(self, source: str, target: str, *, moving: bool) -> tuple[str, object]:
        """A file copied or moved onto a file: its row read and written over the target as the
        caller, as it was read, since the transfer verbs never replace, and for a move the source
        deleted after. The target keeps its bit under ``cp`` and takes the source's under ``mv``, as
        GNU does. The whole body is held in the host once, as a ``cat`` of the file holds it, and is
        not counted against the reading bound; a replacing transfer in the storage would move none."""
        fs, who = self.fs, self._authority
        read = await fs.read(source, columns=_REPLACING, authority=who)
        refusal = self._refusal(read)
        if refusal is not None:
            return refusal
        row = read.rows[0]
        body: dict[str, Any] = {"data": row.data} if row.data is not None else {"content": row.content or ""}
        executable = row.executable is True if moving else None
        written = await fs.write(path=target, **body, executable=executable, authority=who)
        refusal = self._refusal(written)
        if refusal is not None or not moving:
            return refusal or ("done", None)
        return self._refusal(await fs.delete(source, cascade=False, authority=who)) or ("done", None)

    def _refusal(self, result: Outcome, *, keep: bool = True) -> tuple[str, object] | None:
        """The host error for a refused verb, kept as evidence; ``None`` when the verb succeeded."""
        if result.success:
            return None
        fact = result.failures[0]
        if keep:
            self.keep(fact)
        if fact.kind == ErrorKind.wrong_kind:
            named = (fact.data or {}).get("kind")
            return "error", "is_a_directory" if named == "directory" else "not_a_directory"
        return "error", _host_error(fact.kind)


def _host_error(kind: str) -> str:
    """The host error for a refusal of ``kind``: its row, else its nearest parent's, else ``invalid``."""
    value = str(kind_family(kind) or kind)
    while value not in _HOST_ERROR and "." in value:
        value = value.rsplit(".", 1)[0]
    return _HOST_ERROR.get(value, "invalid")


def _with_caret(source: str, fields: dict[str, Any]) -> dict[str, Any]:
    """``fields`` of a start failure, and for one with a place, the ``text`` of its line around the
    place, at most :data:`CARET_WINDOW` characters, and the ``caret``, the place's index in it."""
    offset = fields.get("offset")
    if type(offset) is not int:
        return fields
    encoded = source.encode()
    start = encoded.rfind(b"\n", 0, offset) + 1
    end = encoded.find(b"\n", offset)
    line = encoded[start : len(encoded) if end < 0 else end].decode(errors="replace")
    index = len(encoded[start:offset].decode(errors="replace"))
    first = max(0, min(index - CARET_WINDOW // 2, len(line) - CARET_WINDOW))
    return {**fields, "text": line[first : first + CARET_WINDOW], "caret": index - first}


def _micros(stamp: datetime | None) -> int | None:
    """``stamp`` in microseconds since the epoch; a time stored without a zone is UTC."""
    if stamp is None:
        return None
    return ((stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)) - _EPOCH) // MICROSECOND


def _body(data: bytes) -> dict[str, Any]:
    """A written body as the router takes it: text when it is UTF-8, bytes when not."""
    try:
        return {"content": data.decode()}
    except UnicodeDecodeError:
        return {"data": data}


def _replies(ran: Ran) -> list[tuple[bytes, bytes, int | None]]:
    """A program's writes as the replies to its feeds, in order, its status on the last."""
    replies: list[tuple[bytes, bytes, int | None]] = [
        (chunk, b"", None) if stream == 1 else (b"", chunk, None) for stream, chunk in ran.writes
    ]
    if replies:
        replies[-1] = (*replies[-1][:2], ran.status)
    else:
        replies.append((b"", b"", ran.status))
    return replies


def _value(name: str, user: str = "") -> tuple[str, object]:
    """A value that is not a function of the line: the clock, a random number, or ``user``, the
    principal the line runs as, or ``hostname`` and ``system``, which name vfs. Nothing of the server
    itself (its user, its name, its kernel) is a value."""
    if name == "user":
        return "text", user
    if name in ("hostname", "system"):
        return "text", HOST_NAME
    if name == "time":
        return "text", str(int(time.time()))
    if name == "random":
        return "text", str(random.randrange(32768))
    return "error", "unsupported"
