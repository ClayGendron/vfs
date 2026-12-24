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

A command word is resolved in order: a keyword, a function, a builtin of
bash, a builtin of the shell's library, a builtin the host resolves, and
then a runnable file on ``PATH`` (or at the path directly when the word
holds a slash), started by one call of ``exec``. Every builtin of the
library and of the host is a builtin, listed in ``/bin``: ``type grep``
prints ``grep is a shell builtin`` and ``which grep`` prints ``/bin/grep``;
for a runnable file ``deploy`` on ``PATH``, ``which deploy`` prints its path.

A line asks one rights question of every word vfs ships before its
machine is made, for a named caller as for a caller with no name, and the
machine is handed only the words that caller holds at ``read``; any other
word is, to it, the file at ``/bin/<word>``, answered as a host's tool at
the same rung is.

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
import time
from asyncio import sleep
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, TypeVar, cast

from vfs import decisions
from vfs.authority import home_of
from vfs.deadline import Deadline, clock_millis, current_exec_depth, exec_depth
from vfs.native import extension
from vfs.offload import call_offloaded, shell_pool
from vfs.paths import Path, normalize_path, validate_path
from vfs.results import ErrorKind, ResultError, Run, Severity, classified, refused
from vfs.results.execution import CARET_WINDOW as CARET_WINDOW
from vfs.results.execution import ExecStreams, SavedBlock, failed_status, run_of, with_caret
from vfs.results.render import is_bytes_sourced, render_placeholder
from vfs.shell.budgets import (
    BUDGET_STATUS as BUDGET_STATUS,
)
from vfs.shell.budgets import (
    BUDGETS as BUDGETS,
)
from vfs.shell.budgets import (
    CANCELLED_STATUS as CANCELLED_STATUS,
)
from vfs.shell.budgets import (
    DEADLINE_STATUS as DEADLINE_STATUS,
)
from vfs.shell.budgets import (
    DEFAULT_DEADLINE_MS as DEFAULT_DEADLINE_MS,
)
from vfs.shell.budgets import (
    HOST_BUDGETS as HOST_BUDGETS,
)
from vfs.shell.budgets import (
    LIMITS as LIMITS,
)
from vfs.shell.budgets import (
    LOWERABLE as LOWERABLE,
)
from vfs.shell.budgets import (
    PROGRAM_MEMORY_BYTES as PROGRAM_MEMORY_BYTES,
)
from vfs.shell.budgets import (
    PROGRAM_RUNS as PROGRAM_RUNS,
)
from vfs.shell.budgets import (
    RAISED as RAISED,
)
from vfs.shell.budgets import (
    RUNNING_LINES as RUNNING_LINES,
)
from vfs.shell.budgets import (
    UNKEYED_BUDGETS as UNKEYED_BUDGETS,
)
from vfs.shell.budgets import (
    RouterLines as RouterLines,
)
from vfs.shell.budgets import (
    ShellBudgets as ShellBudgets,
)
from vfs.shell.budgets import (
    budget_sentence as budget_sentence,
)
from vfs.shell.budgets import (
    ended_fact,
    is_budget_count,
    validate_budget_mapping,
)
from vfs.shell.budgets import (
    host_budgets as host_budgets,
)
from vfs.shell.budgets import (
    router_lines as router_lines,
)
from vfs.shell.host_components import (
    LINE_FACTS as LINE_FACTS,
)
from vfs.shell.host_components import (
    LOOKUP_COLUMNS as LOOKUP_COLUMNS,
)
from vfs.shell.host_components import (
    READING_BYTES as READING_BYTES,
)
from vfs.shell.host_components import (
    SPELLINGS as SPELLINGS,
)
from vfs.shell.host_components import (
    CommandLookup,
    ExecRunner,
    OpenFileCache,
    ProgramRunner,
    RefusalLog,
)
from vfs.shell.invocation import is_stat_miss
from vfs.shell.line_turns import line_on_a_turn, runs_inside, take_turn
from vfs.shell.manuals import DOT, DOT_HELD_AT, HOST_MANUALS, HOST_SPELLINGS, SHELL_BRAND
from vfs.shell.programs import PROGRAMS
from vfs.shell.scripts import FirstLine, read_stored_script
from vfs.shell.terminal import (
    TerminalCapture,
    active_capture,
    clear_active_capture,
    restore_active_capture,
)
from vfs.shell.unavailable import (
    NETWORK_REFUSAL as NETWORK_REFUSAL,
)
from vfs.shell.unavailable import (
    REFUSED_PROGRAMS as REFUSED_PROGRAMS,
)
from vfs.shell.unavailable import (
    UNKNOWN_PROGRAMS as UNKNOWN_PROGRAMS,
)
from vfs.steps import Line
from vfs.turns import ShellState

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.results import Outcome
    from vfs.shell.invocation import Router

# Spelled pre-PEP-695: type-parameter syntax is 3.12+, above the floor.
T = TypeVar("T")

SHELL_NAME: Final = "bash"
"""``$0`` of every line, so its errors read as bash's do."""

DEFAULT_PATH: Final = "/bin"
"""Default ``PATH`` for a fresh shell line and for ``command -p``."""

ENVIRONMENT: Final[tuple[tuple[str, str], ...]] = (
    ("PATH", DEFAULT_PATH),
    ("LC_ALL", "C.UTF-8"),
    ("TZ", "UTC"),
)
"""The environment a line starts with, beside the ``HOME`` the host sets for each caller."""

SHELL_ENV_BYTES: Final[int] = extension().SHELL_ENV_BYTES
"""The bytes of exported names and values a session keeps of a line's end; it is the machine's own count."""

HOST_SET: Final[frozenset[str]] = frozenset(extension().SHELL_HOST_SET)
"""The variables the host sets for every line, ``PWD`` and ``TMPDIR``; a session never keeps one."""

START_STATE: Final = ShellState("/", tuple(sorted(ENVIRONMENT)))
"""Where the first line of a session's shell starts: the root, with :data:`ENVIRONMENT`."""

DEADLINE_SECONDS: Final[float] = DEFAULT_DEADLINE_MS / 1000
"""The wall a line runs under, from its start to its end, the time its verbs take included."""

HOST_NAME: Final = "vfs"
"""What ``hostname`` and ``uname`` print for the host and the system: vfs, never the server's own name."""

PID: Final = 1000
"""``$$`` of every line: the machine is no process, and a fixed value keeps a line a function of its input."""

_KIND_OF: Final[dict[str, str]] = {"directory": "directory"}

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


@dataclass(frozen=True, slots=True)
class ActiveLineBudget:
    """The active running line's machine ceilings, fuel ceiling, and wall deadline."""

    limits: Mapping[str, int]
    fuel: int | None
    deadline: Deadline


# The active running line's ceilings and deadline, so a nested script takes the lower of each and the sooner deadline.
_LINE_CEILINGS: ContextVar[ActiveLineBudget | None] = ContextVar("vfs.shell.line_ceilings", default=None)


def active_line_budget() -> ActiveLineBudget | None:
    """The active running line's ceilings and deadline, or ``None`` outside a running line."""
    return _LINE_CEILINGS.get()


def effective_script_source_bytes(lines: RouterLines) -> int:
    """The ``source_bytes`` ceiling for a script: the lower of *lines*'s budget and any active line's."""
    budget = lines.budgets.source_bytes
    if (outer := _LINE_CEILINGS.get()) is not None and "source_bytes" in outer.limits:
        return min(budget, outer.limits["source_bytes"])
    return budget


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
    name: str = SHELL_NAME,
    args: Sequence[str] = (),
) -> Run:
    """Run ``line`` as ``authority`` and return its output, its exit status and its evidence.

    The result carries ``stdout`` and ``stderr`` as text and ``exit_code`` as an int. It fails
    only when the line could not run as written: it does not parse, it holds a refused construct,
    or a budget, the deadline or a cancel ended it. A program that exits non-zero is not a
    failure of the call. ``env`` is the environment the line starts with, and ``limits`` lowers
    or raises the machine's budgets by name, each one of :data:`LIMITS`; an unknown name or a
    value that is no count from 0 to 2**64 fails the call as ``invalid``. ``fuel`` is the
    instructions the line may execute, a count as ``limits`` takes one, and ``deadline`` the
    instant it must end by, ``DEADLINE_SECONDS`` from the call when not given. ``name`` sets
    ``$0`` and the prefix of the shell's diagnostics (``SHELL_NAME`` by default), and ``args``
    sets the positional parameters ``$1`` onward. A script the line runs by ``bash FILE`` nests no
    deeper than ``fs``'s own ``hop_budget()``, as it would under ``cli``. It runs under the shell's default
    budgets, lowered where the line's ``limits``, ``fuel`` or ``deadline`` are lower, since this call is
    given no router's budgets, and it takes no place of ``turns``: it runs inside the line.

    ``turns`` bounds how many lines run at once, as a router's ``lines`` budget does: the line takes
    one before its machine is made and gives it back however it ends. While it waits it holds no
    worker and no machine and sends nothing, and the wait spends its deadline, never its fuel or its
    verb calls. A line run from inside a line that holds the same ``turns`` takes no second one. A line
    that a tool started takes one of ``turns`` or a turn of its own (:mod:`vfs.shell.line_turns`).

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
    run, _writes, _end = await _line_run(
        fs,
        line,
        authority,
        cwd=cwd,
        stdin=stdin,
        env=env,
        limits=limits,
        fuel=fuel,
        deadline=deadline,
        turns=turns,
        name=name,
        args=args,
    )
    return run


# ---------------------------------------------------------------------------
# A host's budgets, and a call that lowers them
# ---------------------------------------------------------------------------


async def run_cli(
    fs: Router,
    line: str,
    authority: Authority,
    lines: RouterLines,
    *,
    limits: Mapping[str, int] | None = None,
    cwd: str = "/",
    stdin: bytes = b"",
    env: Mapping[str, str] | None = None,
) -> Run:
    """A ``cli`` call: ``line`` under the router's budgets, each that ``limits`` names lowered to its value.

    ``limits`` may name a budget of :data:`LOWERABLE` at its host's value or below. Any other name, ``lines``
    included, a value that is no count, a ``limits`` that is no mapping, or a value above the host's fails
    the call as ``invalid`` with exit status 2, before the line starts or asks anything. ``lines`` holds the
    router's budgets and its bound on its running lines, which :func:`run_line` takes as ``turns``. When
    *env* is provided (for ``ctx.cli`` inside a tool), its non-``PWD`` entries overlay :data:`ENVIRONMENT`,
    but for ``HOME``: every line's ``HOME`` is its caller's :term:`home`, whatever the env names.
    """
    start_env: Sequence[tuple[str, str]]
    if env:
        merged = {**dict(ENVIRONMENT), **{k: v for k, v in env.items() if k != "PWD"}}
        start_env = tuple(merged.items())
    else:
        start_env = ENVIRONMENT
    run, _writes, _end = await _cli_run(fs, line, authority, lines, limits=limits, cwd=cwd, stdin=stdin, env=start_env)
    return run


async def run_script_streams(
    fs: Router,
    text: str,
    authority: Authority,
    lines: RouterLines,
    *,
    name: str,
    args: Sequence[str] = (),
    cwd: str = "/",
    stdin: bytes | None = None,
    env: Mapping[str, str] | None = None,
) -> ExecStreams:
    """Run script *text* in a new shell under *name* and *args*, keeping ordered byte writes and an ``exec`` ``Run``.

    Runs through ``_cli_run`` and ``_line_run`` under the lower of *lines*'s budgets and any
    enclosing running line's ceilings, and the sooner of the two deadlines, taking no second
    place of ``lines`` inside a running line. End state is discarded. On a failed run, the
    exit status is read from the first fatal error by the ``exec`` status table.
    """
    run, writes, _end = await _cli_run(
        fs,
        text,
        authority,
        lines,
        limits=None,
        cwd=cwd,
        stdin=b"" if stdin is None else stdin,
        env=_named_environment(env),
        name=name,
        args=args,
        inherit_active=True,
    )
    update: dict[str, Any] = {"ops": ("exec",)}
    if not run.success:
        update["exit_code"] = failed_status(run)
    blocks = tuple(entry for entry in run.saved if isinstance(entry, SavedBlock))
    return ExecStreams(writes, run.model_copy(update=update), saved=blocks)


def start_environment(fs: Router, authority: Authority, env: Mapping[str, str] | None) -> list[tuple[str, str]]:
    """The variables a command that ``exec`` starts for *authority* on *fs* begins with, given *env* or ``None``.

    A script, a shell word and a program begin with the same: :data:`ENVIRONMENT` where *env* is ``None`` and
    otherwise the variables of *env* alone, but that ``HOME`` is the caller's home, or ``/``, whatever *env* says, and
    ``TMPDIR`` the session's folder where *env* names none. ``PWD`` is left out, since the directory is given apart.
    """
    return _callers_environment(_named_environment(env), fs, authority)


async def run_stored_script_streams(
    router: Router,
    path: Path,
    *,
    authority: Authority,
    lines: RouterLines,
    args: Sequence[str] = (),
    cwd: str = "/",
    stdin: bytes | None = None,
    env: Mapping[str, str] | None = None,
) -> ExecStreams | FirstLine:
    """Read, validate, and execute a stored script at *path* through *router*, keeping ordered byte writes.

    A script whose ``#!`` line names another program than the shell is not run: what the line names is the answer.
    """
    source_bytes = effective_script_source_bytes(lines)
    loaded = await read_stored_script(router, path, source_bytes=source_bytes, authority=authority)
    if isinstance(loaded, FirstLine):
        return loaded
    if isinstance(loaded, list):
        return ExecStreams((), run_of(refused("exec", *loaded)))
    return await run_script_streams(
        router,
        loaded,
        authority,
        lines,
        name=str(path),
        args=args,
        cwd=cwd,
        stdin=stdin,
        env=env,
    )


# ---------------------------------------------------------------------------
# A line of a session's shell
# ---------------------------------------------------------------------------


def line_refusal(authority: Authority, lines: RouterLines, limits: Mapping[str, int] | None) -> Run | None:
    """The answer of a ``cli`` call that is refused before anything is read or run, or ``None`` for one that is not.

    It is what :func:`run_cli` answers for a ``limits`` it refuses and for the system actor, so a
    caller that must read something before the line starts asks this first and reads nothing for
    a line that will not run.
    """
    lowered, detail = lines.budgets.lower(limits)
    if lowered is None:
        return refused_line(classified(ErrorKind.invalid, detail=detail or ""))
    if authority.actor.is_system:
        return refused_line(classified(ErrorKind.invalid, detail=_SYSTEM_ACTOR_DETAIL))
    return None


async def run_session_cli(
    fs: Router,
    line: str,
    authority: Authority,
    lines: RouterLines,
    *,
    state: ShellState,
    cwd: str | None = None,
    limits: Mapping[str, int] | None = None,
    stdin: bytes = b"",
) -> tuple[Run, ShellState | None]:
    """A ``cli`` call of a session: ``line`` run from ``state``, and the state its shell ended in.

    The line starts in ``state``'s directory, or in ``cwd`` when one is given, with ``state``'s
    variables as its whole environment beside the two the host sets. The second value is ``None``
    for a line that did not run to its end: one that did not parse, or that a budget, the deadline
    or a cancel ended. Otherwise it is what the session keeps:

    - the directory the line ended in, normalized, when a ``cd`` left the directory the line
      started in and the path is one a storage would take; else ``state``'s own directory;
    - the scalar variables the line had exported at its end, the host's two and ``HOME`` left out.

    ``HOME`` is set for every line from the caller, so a session never keeps one: an ``export HOME=``
    or an ``unset HOME`` lasts the line, and a stored state that names a ``HOME`` has it replaced.

    More than ``SHELL_ENV_BYTES`` of exported names and values are not kept: the state holds the
    new directory with ``state``'s variables, and the run carries one warning of the kind
    ``vfs.budget_exhausted.truncated``.
    """
    start = state.cwd if cwd is None else cwd
    run, _writes, end = await _cli_run(fs, line, authority, lines, limits=limits, cwd=start, stdin=stdin, env=state.env)
    if end is None:
        return run, None
    left, counted, exported = end
    reached = normalize_path(left)
    moved = reached != normalize_path(start) and validate_path(reached)[0]
    directory = reached if moved else state.cwd
    if exported is not None:
        return run, ShellState(directory, tuple(sorted((name, value) for name, value in exported if name != "HOME")))
    detail = (
        f"the line left {counted} bytes of exported variables and a session keeps {SHELL_ENV_BYTES}; "
        "the directory was kept and the variables are as the line found them"
    )
    warning = classified(ErrorKind.truncated, severity=Severity.warning, detail=detail)
    return run.model_copy(update={"errors": [*run.errors, warning]}), ShellState(directory, state.env)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

# What the machine reports of a line that ran to its end: its directory, the bytes counted, the variables kept.
_End = tuple[str, int, list[tuple[str, str]] | None]
_Writes = tuple[tuple[int, bytes], ...]

NOT_UNICODE: Final = "the line, directory, arguments, and environment are Unicode text, and one holds a lone surrogate"
_SYSTEM_ACTOR_DETAIL: Final = "a line never runs as the system actor; name the caller's authority"


async def _cli_run(
    fs: Router,
    line: str,
    authority: Authority,
    lines: RouterLines,
    *,
    limits: Mapping[str, int] | None,
    cwd: str,
    stdin: bytes,
    env: Sequence[tuple[str, str]],
    name: str = SHELL_NAME,
    args: Sequence[str] = (),
    inherit_active: bool = False,
) -> tuple[Run, _Writes, _End | None]:
    """``line`` under the router's budgets as :func:`run_cli` runs it, its writes, and what its end reported."""
    lowered, detail = lines.budgets.lower(limits)
    if lowered is None:
        return refused_line(classified(ErrorKind.invalid, detail=detail or "")), (), None
    run_limits = lowered.to_limits()
    run_fuel = lowered.fuel
    run_deadline = Deadline.after(lowered.deadline_ms / 1000)
    if inherit_active and (outer := _LINE_CEILINGS.get()) is not None:
        run_limits = {k: min(v, outer.limits[k]) if k in outer.limits else v for k, v in run_limits.items()}
        if outer.fuel is not None:
            run_fuel = min(run_fuel, outer.fuel)
        if outer.deadline.at is not None and run_deadline.at is not None and outer.deadline.at < run_deadline.at:
            run_deadline = outer.deadline
    return await _line_run(
        fs,
        line,
        authority,
        cwd=cwd,
        stdin=stdin,
        env=env,
        limits=run_limits,
        fuel=run_fuel,
        deadline=run_deadline,
        turns=lines.turns if lines.bounded else None,
        name=name,
        args=args,
        lines=lines,
    )


async def _line_run(
    fs: Router,
    line: str,
    authority: Authority,
    *,
    cwd: str,
    stdin: bytes,
    env: Sequence[tuple[str, str]],
    limits: Mapping[str, int] | None,
    fuel: int | None,
    deadline: Deadline | None,
    turns: asyncio.Semaphore | None,
    name: str = SHELL_NAME,
    args: Sequence[str] = (),
    lines: RouterLines | None = None,
) -> tuple[Run, _Writes, _End | None]:
    """``line`` as :func:`run_line` runs it, its ordered writes, and what its end reported when it ran to it."""
    deadline = deadline if deadline is not None else Deadline.after(DEADLINE_SECONDS)
    limits = {} if limits is None else limits
    detail = validate_budget_mapping(limits, LIMITS)
    if detail is not None:
        return refused_line(classified(ErrorKind.invalid, detail=detail)), (), None
    if authority.actor.is_system:
        return refused_line(classified(ErrorKind.invalid, detail=_SYSTEM_ACTOR_DETAIL)), (), None
    if fuel is not None and not is_budget_count(fuel):
        return refused_line(classified(ErrorKind.invalid, detail="fuel is a count from 0 to 2**64 - 1")), (), None
    via = Line(text=line, cwd=cwd)

    async def _run_bound() -> tuple[Run, _Writes, _End | None]:
        try:
            words = await _within(deadline, partial(fs._shell_words_held, authority=authority))
        except _DeadlinePassedError:
            return _timed_out(), (), None
        if isinstance(words, list):
            return Run(ops=LINE_OPS, errors=words, exit_code=2), (), None
        start = partial(
            extension().ShellMachine,
            line,
            env=[*_callers_environment(env, fs, authority), ("PWD", cwd)],
            cwd=cwd,
            name=name,
            args=list(args),
            stdin=stdin,
            pid=PID,
            limits=dict(limits),
            fuel=fuel,
            brand=SHELL_BRAND,
            default_path=DEFAULT_PATH,
            refused_programs=sorted(REFUSED_PROGRAMS),
            **_word_tables(words),
        )
        active = ActiveLineBudget(limits=MappingProxyType(dict(limits)), fuel=fuel, deadline=deadline)
        budget_token = _LINE_CEILINGS.set(active)
        try:
            with decisions.in_line(via):
                return await _driven(
                    fs,
                    line,
                    authority,
                    start,
                    limits,
                    deadline,
                    name=name,
                    lines=lines,
                    words=words,
                )
        finally:
            _LINE_CEILINGS.reset(budget_token)

    if turns is None or runs_inside(turns):
        return await _run_bound()
    try:
        turn = await _within(deadline, partial(take_turn, turns))
    except _DeadlinePassedError:
        return _timed_out(), (), None
    try:
        with line_on_a_turn(turns):
            return await _run_bound()
    finally:
        turn.release()


def _word_tables(words: frozenset[str]) -> dict[str, Any]:
    """The shell's tables a machine is handed: only the words its caller holds, *words*.

    A word left out is, to that machine, a file at ``/bin/<word>`` found by the lookup on ``PATH``. A short
    spelling held keeps the manual of the word it spells. Every builtin of bash not held is handed as
    refused, ``.`` beside ``source``; a refused special builtin ends the shell that runs it with 126.
    """
    spelled = {canonical for alias, canonical in HOST_SPELLINGS if alias in words}
    return {
        "programs": [name for name in library_programs() if name in words],
        "host_programs": [name for name in (*PROGRAMS, *SPELLINGS) if name in words],
        "host_manuals": [(name, text) for name, text in HOST_MANUALS if name in words or name in spelled],
        "host_spellings": [(alias, canonical) for alias, canonical in HOST_SPELLINGS if alias in words],
        "refused_builtins": [
            name for name in extension().SHELL_BUILTINS if (DOT_HELD_AT if name == DOT else name) not in words
        ],
    }


def _timed_out() -> Run:
    """The answer of a line its deadline stopped before the machine was made."""
    return Run(ops=LINE_OPS, errors=[ended_fact({"kind": "timeout"})], exit_code=DEADLINE_STATUS)


def _finalize_terminal_capture(
    capture: TerminalCapture,
    span: tuple[str, int, int] | None,
    stdout: bytearray,
) -> None:
    """Verify *span* against *stdout* and populate *capture* for MCP wire projection."""
    if span is None:
        capture.release_candidate()
        return
    open_key, start, end = span
    row = capture.get(open_key)
    if row is None or not is_bytes_sourced(row):
        capture.release_candidate()
        return
    if not (0 <= start <= end == len(stdout)):
        capture.release_candidate()
        return
    expected_len = len(row.data) if row.data is not None else row.size_bytes
    if expected_len is None or (end - start) != expected_len:
        capture.release_candidate()
        return
    if row.data is not None and bytes(stdout[start:end]) != row.data:
        capture.release_candidate()
        return
    prefix = stdout[:start].decode(errors="replace")
    sep = "" if (not prefix or prefix.endswith("\n")) else "\n"
    capture.row = row
    capture.wire_stdout = f"{prefix}{sep}{render_placeholder(row)}\n"
    capture.release_candidate()


async def _driven(
    fs: Router,
    line: str,
    authority: Authority,
    start: Callable[..., Any],
    limits: Mapping[str, int],
    deadline: Deadline,
    *,
    name: str = SHELL_NAME,
    lines: RouterLines | None = None,
    words: frozenset[str] | None = None,
) -> tuple[Run, _Writes, _End | None]:
    """Make the machine on a worker of the shell's pool and drive it to its end, under ``deadline``.

    Returns the ``Run``, the ordered ``(stream, bytes)`` writes, and the machine's end state when done.
    """
    capture = active_capture()
    reset_capture = clear_active_capture()
    try:
        try:
            machine = await _within(deadline, partial(call_offloaded, shell_pool(), partial(_started, start, deadline)))
        except _DeadlinePassedError:
            return _timed_out(), (), None
        except UnicodeError:
            fact = classified(ErrorKind.invalid, detail=NOT_UNICODE)
            printed = f"{name}: {NOT_UNICODE}\n"
            return (
                Run(ops=LINE_OPS, errors=[fact], stdout="", stderr=printed, exit_code=2),
                ((2, printed.encode()),),
                None,
            )
        except ValueError as error:
            kind, message, fields = error.args
            if kind == "timeout":
                return _timed_out(), (), None
            data = with_caret(line, dict(fields))
            fact = classified(_FAILURE_KIND.get(kind, ErrorKind.internal), detail=message, data=data or None)
            where = f"line {data['line']}: " if "line" in data else ""
            printed = f"{name}: {where}{message}\n"
            return (
                Run(ops=LINE_OPS, errors=[fact], stdout="", stderr=printed, exit_code=2),
                ((2, printed.encode()),),
                None,
            )
        verb_calls = limits.get("verb_calls", dict(extension().SHELL_BUDGETS)["verb_calls"])
        host = _Host(fs, authority, verb_calls, deadline, capture=capture, lines=lines, words=words)
        stdout = bytearray()
        stderr = bytearray()
        writes: list[tuple[int, bytes]] = []
        statuses: list[tuple[int, ...]] = []
        replies: list[tuple[str, str, object]] = []
        ended_info: Mapping[str, Any] | None = None
        owed: str | None = None
        try:
            while True:
                stepped = partial(call_offloaded, shell_pool(), partial(machine.step, replies))
                output, requests, (state, status, ended_info), ended = await _within(deadline, stepped)
                statuses.extend(tuple(pipeline) for pipeline in ended)
                for stream, chunk in output:
                    if chunk:
                        writes.append((stream, bytes(chunk)))
                    (stdout if stream == 1 else stderr).extend(chunk)
                # The sentence follows the words of the program that met the refusal, and a silent one owes none.
                if owed is not None and any(chunk for stream, chunk in output if stream != 1):
                    hint_bytes = f"{name}: {owed}\n".encode()
                    stderr.extend(hint_bytes)
                    writes.append((2, hint_bytes))
                    owed = None
                elif ended:
                    owed = None
                replies = await _answered(host, requests, deadline)
                owed = host.take_hint() or owed
                if state != "running":
                    break
        except asyncio.CancelledError:
            machine.cancel()
            raise
        except _BudgetSpentError:
            machine.cancel()
            state, status = "ended", BUDGET_STATUS
            ended_info = {"kind": "budget", "budget": "verb_calls", "limit": verb_calls}
        except _DeadlinePassedError:
            machine.cancel()
            state, status = "ended", DEADLINE_STATUS
            ended_info = {"kind": "timeout"}
        if capture is not None:
            if state == "done":
                _finalize_terminal_capture(capture, machine.terminal_span, stdout)
            else:
                capture.release_candidate()
        errors = list(host.evidence)
        if state == "ended":
            errors.append(ended_fact(ended_info))
            end_bytes = budget_sentence(ended_info, shell_name=name).encode()
            stderr.extend(end_bytes)
            writes.append((2, end_bytes))
        run = Run(
            ops=LINE_OPS,
            errors=errors,
            stdout=stdout.decode(errors="replace"),
            stderr=stderr.decode(errors="replace"),
            exit_code=status,
            statuses=tuple(statuses),
            fuel_used=machine.fuel_used,
            saved=host.saved_blocks,
        )
        return run, tuple(writes), machine.end_state if state == "done" else None
    finally:
        restore_active_capture(reset_capture)


def _named_environment(env: Mapping[str, str] | None) -> Sequence[tuple[str, str]]:
    """The variables ``exec`` was given, less ``PWD``, or :data:`ENVIRONMENT` where it was given none."""
    return ENVIRONMENT if env is None else tuple((name, value) for name, value in env.items() if name != "PWD")


def _callers_environment(env: Sequence[tuple[str, str]], fs: Router, authority: Authority) -> list[tuple[str, str]]:
    """``env`` with the two variables the host sets for each caller, ``HOME`` and ``TMPDIR``."""
    return _with_tmpdir(_with_home(env, fs, authority), authority)


def _with_tmpdir(env: Sequence[tuple[str, str]], authority: Authority) -> list[tuple[str, str]]:
    """``env`` and the folder of the caller's session as ``TMPDIR``, where ``env`` names none of its own."""
    folder = authority.session_folder
    if folder is None or any(name == "TMPDIR" for name, _ in env):
        return list(env)
    return [*env, ("TMPDIR", folder)]


def _with_home(env: Sequence[tuple[str, str]], fs: Router, authority: Authority) -> list[tuple[str, str]]:
    """``env`` with ``HOME`` the caller's home where *fs* keeps homes and the caller has one, else ``/``."""
    home = home_of(authority) if fs.keeps_homes() else None
    return [*((name, value) for name, value in env if name != "HOME"), ("HOME", home or "/")]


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


_UNCOUNTED: Final[frozenset[str]] = frozenset(extension().SHELL_UNCOUNTED_OPS)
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


class _BudgetSpentError(Exception):
    """The line's verb calls, its programs' included, have reached its budget."""


class _DeadlinePassedError(Exception):
    """The line's deadline passed before a request, a verb or a slice could begin, or while it ran."""


class _Host:
    """One line's answers: each request a public verb called as the line's authority."""

    def __init__(
        self,
        fs: Router,
        authority: Authority,
        verb_calls: int,
        deadline: Deadline | None = None,
        *,
        capture: TerminalCapture | None = None,
        lines: RouterLines | None = None,
        words: frozenset[str] | None = None,
    ) -> None:
        self._fs = fs
        self._authority = authority
        self._deadline = deadline or Deadline.never()
        self._verb_budget = verb_calls
        self._verb_calls = 0
        self._lines = lines
        self._log = RefusalLog(limit=LINE_FACTS)
        self._files = OpenFileCache(fs, authority, self._log, max_bytes=READING_BYTES, capture=capture)
        self._programs = ProgramRunner(self._log, words=words)
        self._lookup = CommandLookup(fs, authority, self._log, draw=self.draw)
        self._executor = ExecRunner(fs, authority, self._log, run_interpreter=self._run_interpreter)

    @property
    def _held(self) -> int:
        return self._files.held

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
        return self._log.evidence

    @property
    def saved_blocks(self) -> tuple[SavedBlock, ...]:
        """Binary blocks saved by tool calls inside this line, in command execution order."""
        return self._executor.saved_blocks

    def keep(self, fact: ResultError) -> None:
        """Keep ``fact`` as a warning of the line, once, while fewer than ``LINE_FACTS`` are kept."""
        self._log.keep(fact)

    def take_hint(self) -> str | None:
        """The folder sentence the last step's refusals owe standard error, once."""
        return self._log.take_hint()

    async def answer(self, op: str, args: dict[str, Any]) -> tuple[str, object]:
        """The reply to one request, as the machine reads it."""
        if op not in _UNCOUNTED:
            self.draw()
        if op == "read":
            terminal = bool(args.get("terminal", False))
            return await self._read(args["path"], args["open"], args["offset"], args["length"], terminal=terminal)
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
        if op == "lookup":
            return await self._lookup.lookup(args["candidates"], args.get("command"))
        if op == "execute":
            return await self._executor.execute(args)
        if op == "feed":
            if self._executor.owns(args["program"]):
                return await self._executor.feed(args)
            return await self._programs.feed(self, args)
        if op == "drop":
            self._executor.drop(args["program"])
            self._programs.drop(args["program"])
            return "done", None
        return await self._mutate(op, args)

    async def _start(self, args: dict[str, Any]) -> tuple[str, object]:
        return await self._programs.start(self, args)

    async def _run_interpreter(
        self,
        *,
        path: str,
        words: tuple[str, ...],
        cwd: str,
        env: Mapping[str, str],
        stdin: bytes | None,
        arg0: str | None,
    ) -> ExecStreams:
        """Run ``bash FILE`` or ``sh FILE`` directly at ``read`` alone, with no ``exec`` call."""
        target = Path(path)
        budget = self._fs.hop_budget()
        if current_exec_depth() >= budget:
            detail = f"exec depth exceeded the budget of {budget}"
            return ExecStreams(
                (), run_of(refused("exec", classified(ErrorKind.budget_exhausted, target, detail=detail)))
            )
        # A bare run_line knows no router's budgets or bound: its script runs under the defaults and takes no place.
        effective_lines = self._lines if self._lines is not None else router_lines(bounded=False)
        source_bytes = effective_script_source_bytes(effective_lines)
        loaded = await read_stored_script(
            self._fs,
            target,
            source_bytes=source_bytes,
            authority=self._authority,
            require_executable=False,
            check_shebang=False,
        )
        assert not isinstance(loaded, FirstLine)
        if isinstance(loaded, list):
            return ExecStreams((), run_of(refused("exec", *loaded)))
        with exec_depth():
            return await run_script_streams(
                self._fs,
                loaded,
                self._authority,
                effective_lines,
                name=arg0 or str(target),
                args=words,
                cwd=cwd,
                stdin=stdin,
                env=env,
            )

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

    async def _read(self, path: str, opened: str, offset: int, length: int, *, terminal: bool) -> tuple[str, object]:
        return await self._files.read(path, opened, offset, length, terminal=terminal)

    async def _stat(self, path: str) -> tuple[str, object]:
        result = await self._fs.stat(path, columns=STAT_COLUMNS, authority=self._authority)
        keep = bool(result.failures) and not is_stat_miss(result.failures[0].kind)
        refusal = self._refusal(result, keep=keep)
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
            result = await transfer(args["from"], args["to"], replace=bool(args.get("replace", False)), authority=who)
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

    def _refusal(self, result: Outcome, *, keep: bool = True) -> tuple[str, object] | None:
        return self._log.refusal(result, keep=keep)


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


def _value(name: str, user: str = "") -> tuple[str, object]:
    """A value that is not a function of the line: the clock, a random number, or ``user``, the
    principal the line runs as, or ``hostname`` and ``system``, which name vfs. ``clock`` is the
    clock the line's deadline reads, in milliseconds, with which ``timeout`` measures each call it
    starts. Nothing of the server itself (its user, its name, its kernel) is a value."""
    if name == "user":
        return "text", user
    if name in ("hostname", "system"):
        return "text", HOST_NAME
    if name == "time":
        return "text", str(int(time.time()))
    if name == "clock":
        return "text", str(clock_millis())
    if name == "random":
        return "text", str(random.randrange(32768))
    return "error", "unsupported"
