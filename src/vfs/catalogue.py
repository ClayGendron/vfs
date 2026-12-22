"""The tool catalogue, what a start writes beneath ``/bin``, and the run of a tool's entry by ``exec``.

A :class:`Catalogue` is one immutable snapshot of the tools registered on a
file system, swapped under a lock on ``add_tool`` / ``remove_tool`` so in-flight
callers see a coherent set. ``/bin`` is a directory of the root storage: every
read of it is the storage's, and :func:`differing` names the entries a start
writes there. ``exec`` of a marked entry is judged by the kernel, by the
caller's ``stat`` of its path, and then runs here by the entry's name.

This module is not public.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import inspect
import json
import threading
import traceback
from bisect import bisect_left
from dataclasses import dataclass, is_dataclass
from dataclasses import fields as dataclass_fields
from datetime import date, time, timedelta
from enum import Enum
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple
from uuid import UUID

import pydantic_core
from pydantic import BaseModel, ValidationError

from vfs.call_ids import current_session
from vfs.deadline import (
    Deadline,
    current_exec_depth,
    exec_depth,
    no_reply_ceilings,
)
from vfs.models.version import measure_text
from vfs.offload import (
    ToolPlaces,
    forwarded_tool_place,
    held_tool_place,
    run_in_tool_thread,
)
from vfs.ops import VERB_RUNGS, Rung
from vfs.paths import Path
from vfs.programs.store import shared_wasiverse
from vfs.results import (
    ErrorKind,
    Outcome,
    ResultError,
    Run,
    Severity,
    classified,
    refused,
)
from vfs.results.execution import ExecStreams, run_of, writes_from_run
from vfs.shell.line_turns import tool_call
from vfs.shell.manuals import manual as shell_word_manual
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.protocol import StoredTool, ToolText
from vfs.tool_context import build_tool_context
from vfs.tool_input import (
    TOOL_CHECK_BYTES,
    TOOL_CHECK_OFFLOAD_BYTES,
    TOOL_CHECK_OFFLOAD_VALUES,
    TOOL_INPUT_BYTES,
    TOOL_OUTPUT_BYTES,
    ArgumentIssue,
    bind_refusal_run,
    check_budget_run,
    input_budget_run,
    json_text_is_over_check_budget,
    prepare_call_input,
    timeout_run,
    walk_arguments,
    words_take_stdin_checked,
)
from vfs.tools import (
    TOOLS_LOGGER,
    CompiledTool,
    Tool,
    ToolError,
    check_tool_name_available,
    compile_tool,
    shipped_words,
)
from vfs.views import (
    ask_rungs,
    root_rights_mode,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Mapping, Sequence
    from typing import TypeAlias

    from vfs.authority import Authority
    from vfs.mcp_servers.snapshot import ServerSnapshot
    from vfs.mounts import Mount
    from vfs.offload import PlaceBorrow
    from vfs.tool_context import ToolContextLifecycle, VerbHost
    from vfs.tool_input import ReadFile, StatFile

    AnonCheck: TypeAlias = Callable[[Sequence[Path]], Coroutine[Any, Any, list[ResultError] | None]]
    ExecAdmit: TypeAlias = Callable[[Mapping[str, object]], Coroutine[Any, Any, Run | None]]
    WordRun: TypeAlias = Callable[
        ["ShippedWord", tuple[str, ...], bytes | None, Path, Mapping[str, str] | None],
        Coroutine[Any, Any, ExecStreams],
    ]

# The directory of the root storage that holds every tool's entry.
BIN_HEAD: Final = Path("/bin")

_tools_log: Final = TOOLS_LOGGER

# Return kinds an async tool's conversion writes in a bounded number of characters, counted as one value each.
_FIXED_SIZE_RETURNS: Final = (date, time, timedelta, UUID)

# The errors of a refused object given a line each; the rest are counted.
_ISSUES_SHOWN: Final = 20

# Pydantic writes out every error of an object or none, so past this many only their number is given.
_ISSUES_READ: Final = 10_000

# The most characters of an error's place, of each key in it, and of its type, that a line of a refusal holds.
_ISSUE_TEXT_CHARS: Final = 200


# ---------------------------------------------------------------------------
# Immutable catalogue snapshot
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShippedWord:
    """A command word vfs ships in ``/bin``: its name, its path, and its manual and the manual's hash.

    A start writes its manual at its path as a tool's entry, and ``exec`` of that entry runs the shell's
    own word, or the wasiverse program that ``program`` names. Every caller but the system holds the rung
    the root storage answers at its path.
    """

    name: str
    face: Path
    manual: str
    content_hash: str
    program: str | None = None


@dataclass(frozen=True, slots=True)
class Catalogue:
    """Immutable snapshot of the entries of ``/bin``, the words vfs ships and the host's tools, ordered by path."""

    entries: Mapping[str, CompiledTool | ShippedWord]
    names: tuple[str, ...]
    paths: tuple[Path, ...]
    tool_names: tuple[str, ...] = ()

    def with_added(self, descriptor: Tool) -> Catalogue:
        """Return a new snapshot with *descriptor* validated, compiled, and added."""
        if not isinstance(descriptor, Tool):
            msg = f"add_tool expects a Tool created with @tool, got {type(descriptor).__name__}"
            raise TypeError(msg)
        check_tool_name_available(descriptor.name, self.tool_names)
        compiled = compile_tool(descriptor)
        entries = dict(self.entries)
        entries[compiled.name] = compiled
        pos = bisect_left(self.names, compiled.name)
        names = (*self.names[:pos], compiled.name, *self.names[pos:])
        paths = (*self.paths[:pos], compiled.face, *self.paths[pos:])
        tool_pos = bisect_left(self.tool_names, compiled.name)
        tool_names = (*self.tool_names[:tool_pos], compiled.name, *self.tool_names[tool_pos:])
        return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths, tool_names=tool_names)

    def with_removed(self, name: str) -> Catalogue:
        """Return a new snapshot without *name*; ``TypeError``/``ValueError`` when invalid, shipped, or absent."""
        if not isinstance(name, str):
            msg = f"remove_tool expects a tool name str, got {type(name).__name__}"
            raise TypeError(msg)
        if isinstance(self.entries.get(name), ShippedWord):
            msg = f"{name!r} is shipped with vfs"
            raise ValueError(msg)
        if name not in self.entries:
            msg = f"tool {name!r} is not registered"
            raise ValueError(msg)
        entries = dict(self.entries)
        del entries[name]
        pos = bisect_left(self.names, name)
        names = (*self.names[:pos], *self.names[pos + 1 :])
        paths = (*self.paths[:pos], *self.paths[pos + 1 :])
        tool_names = tuple(tool_name for tool_name in self.tool_names if tool_name != name)
        return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths, tool_names=tool_names)

    def with_programs(self, words: Mapping[str, str]) -> Catalogue:
        """Return a new snapshot with an entry for each word of *words*, which gives each its wasiverse program."""
        entries = {**self.entries, **{word: _program_word(word, program) for word, program in words.items()}}
        names = tuple(sorted(entries))
        paths = tuple(entries[name].face for name in names)
        return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths, tool_names=self.tool_names)

    def tool(self, name: str) -> CompiledTool:
        """Return the host's tool registered under *name*, one of :attr:`tool_names`."""
        entry = self.entries[name]
        assert isinstance(entry, CompiledTool)
        return entry

    def descriptors(self) -> tuple[Tool, ...]:
        """Return the registered :class:`~vfs.Tool` descriptors in name order, no word vfs ships among them."""
        return tuple(self.tool(name).descriptor for name in self.tool_names)


@functools.cache
def shipped_catalogue() -> Catalogue:
    """The words the shell itself runs, read from its tables: what ``/bin`` holds before any program or tool."""
    entries: dict[str, CompiledTool | ShippedWord] = {}
    for name in shipped_words():
        face = Path(f"/bin/{name}")
        text = shell_word_manual(name) or ""
        entries[name] = ShippedWord(name, face, text, measure_text(text).content_hash)
    names = tuple(entries)
    paths = tuple(entries[name].face for name in names)
    return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths)


@functools.cache
def _program_word(word: str, program: str) -> ShippedWord:
    """The entry of *word*, which *program* runs, with the manual wasiverse ships, made once a process."""
    text = shared_wasiverse().manual(word)
    return ShippedWord(word, Path(f"/bin/{word}"), text, measure_text(text).content_hash, program)


class StartPlan(NamedTuple):
    """What a start writes, and the paths its warning names: unmarked files it writes over, directories it skips."""

    texts: tuple[ToolText, ...]
    over_scripts: tuple[str, ...]
    directories: tuple[str, ...]


def differing(
    catalogue: Catalogue, stored: Mapping[str, StoredTool], leaving: frozenset[str] = frozenset()
) -> StartPlan:
    """The entries of *catalogue* that differ from what *stored* holds at their paths, in path order.

    An entry differs where no live row stands at its path, or where the row's hash, executable bit
    or mark is not the entry's. A directory at an entry's path is skipped and named; an unmarked
    file there is written over and named. A stored path the catalogue does not hold is left, and so is
    every name in *leaving*, the names a removal is taking out.
    """
    texts: list[ToolText] = []
    over_scripts: list[str] = []
    directories: list[str] = []
    for name in catalogue.names:
        if name in leaving:
            continue
        entry = catalogue.entries[name]
        path = str(entry.face)
        row = stored.get(path)
        if row is not None and row.kind == "directory":
            directories.append(path)
            continue
        if row is not None and row.tool and row.executable and row.content_hash == entry.content_hash:
            continue
        if row is not None and not row.tool:
            over_scripts.append(path)
        texts.append(ToolText(path, entry.manual))
    return StartPlan(tuple(texts), tuple(over_scripts), tuple(directories))


# ---------------------------------------------------------------------------
# Tool execution through exec /bin/<name>
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ToolExecRuntime:
    """Kernel-owned execution runtime passed into :func:`answer_bin_exec`.

    ``places`` bounds the plain functions that run at once, and ``turns`` the lines, a tool's own among them.
    ``closed_run`` answers the refusal of a closed file system, or ``None`` while it is open. It is asked
    just before a tool's body is entered, since a close may land while the call waits for a place.
    """

    fs: VerbHost
    places: ToolPlaces
    turns: asyncio.Semaphore
    left_tasks: LeftToolTasks
    default_deadline_ms: int
    hop_budget: int
    has_exec_policy: Callable[[], bool]
    admit_exec: ExecAdmit
    stat_file: StatFile
    read_file: ReadFile
    run_word: WordRun
    closed_run: Callable[[], Run | None]


class LeftToolTasks:
    """Tasks left running past a tool deadline so they are kept alive, logged on finish, and cancelled on close."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: set[asyncio.Task[Any]] = set()

    def track(self, task: asyncio.Task[Any], tool_name: str) -> None:
        """Hold *task* until it finishes, logging any late result or error at ``DEBUG`` on ``vfs.tools``."""
        with self._lock:
            self._tasks.add(task)

        def _finish(done: asyncio.Task[Any]) -> None:
            with self._lock:
                self._tasks.discard(done)
            if done.cancelled():
                _tools_log.debug("left tool task %s finished cancelled", tool_name)
                return
            if (exc := done.exception()) is not None:
                _tools_log.debug("left tool task %s raised %s after deadline", tool_name, type(exc).__name__)
                return
            result = done.result()
            if isinstance(result, _BodyOutcome) and (result.failed_tb is not None or result.reraise_kb is not None):
                _tools_log.debug("left tool task %s failed after deadline", tool_name)
                return
            _tools_log.debug("left tool task %s returned after deadline", tool_name)

        task.add_done_callback(_finish)

    def cancel_all(self) -> None:
        """Cancel every tracked left task once more across live loops without awaiting any of them."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        with self._lock:
            tasks = list(self._tasks)
        for task in tasks:
            task_loop = task.get_loop()
            if task_loop.is_closed():
                with self._lock:
                    self._tasks.discard(task)
                continue
            if task_loop is running:
                task.cancel()
            else:
                try:
                    task_loop.call_soon_threadsafe(task.cancel)
                except RuntimeError:  # pragma: no cover - loop closed between is_closed() and call_soon_threadsafe
                    with self._lock:
                        self._tasks.discard(task)


async def answer_bin_takes_stdin(
    entry: CompiledTool | ShippedWord | None,
    words: Sequence[str],
    *,
    places: ToolPlaces | None = None,
    default_deadline_ms: int = 30_000,
) -> bool:
    """Whether ``exec`` of *entry*, the selection the kernel made beneath ``/bin``, gathers connected stdin.

    A stored script (``None``) and a word vfs ships gather it; a host's tool answers by its schema.
    """
    if not isinstance(entry, CompiledTool):
        return True
    return await words_take_stdin_checked(
        entry.binding,
        words,
        input_budget=TOOL_INPUT_BYTES,
        offload_bytes=TOOL_CHECK_OFFLOAD_BYTES,
        offload_values=TOOL_CHECK_OFFLOAD_VALUES,
        places=places,
        default_deadline_ms=default_deadline_ms,
        logger=_tools_log,
    )


async def answer_bin_exec(
    found: CompiledTool | ShippedWord,
    *,
    who: Authority,
    words: Sequence[str],
    arguments: dict[str, Any] | None,
    stdin: bytes | None,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    call_template: Mapping[str, object],
    runtime: ToolExecRuntime,
) -> ExecStreams:
    """Run a host's tool or a word vfs ships, the marked entry the kernel selected (or print its manual on ``--help``).

    The kernel has judged the caller by its ``stat`` of the entry's path and read the entry's mark.
    """
    is_help = bool(words) and words[0] == "--help" and arguments is None
    if isinstance(found, ShippedWord):
        return await _exec_shipped(
            found,
            words=tuple(words),
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            is_help=is_help,
            call_template=call_template,
            runtime=runtime,
        )
    entry = found

    if is_help:
        if stdin is not None:
            return _streams_of(
                bind_refusal_run(found.face, entry.binding.format_refusal("standard input was not read"))
            )
        if runtime.has_exec_policy():
            help_call = {
                **call_template,
                "path": str(found.face),
                "args": ("--help",),
                "arguments": None,
                "stdin": None,
            }
            if (denied := await runtime.admit_exec(help_call)) is not None:
                return _streams_of(run_of(denied))
        return _streams_of(Run(ops=("exec",), stdout=entry.manual, stderr="", exit_code=0))

    if current_exec_depth() >= runtime.hop_budget:
        detail = f"{entry.name}: exec depth exceeds {runtime.hop_budget}"
        return _streams_of(run_of(refused("exec", classified(ErrorKind.budget_exhausted, found.face, detail=detail))))

    with exec_depth(), tool_call(runtime.turns, holds_place=not entry.descriptor.is_async) as own_turn:
        tool_deadline = entry.descriptor.deadline
        timeout_seconds = tool_deadline if tool_deadline is not None else runtime.default_deadline_ms / 1000.0
        prepared = await prepare_call_input(
            entry.binding,
            found.face,
            words=words,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            input_budget=TOOL_INPUT_BYTES,
            check_budget=TOOL_CHECK_BYTES,
            offload_bytes=TOOL_CHECK_OFFLOAD_BYTES,
            offload_values=TOOL_CHECK_OFFLOAD_VALUES,
            timeout_seconds=timeout_seconds,
            places=runtime.places,
            logger=_tools_log,
            stat_file=runtime.stat_file,
            read_file=runtime.read_file,
        )
        if isinstance(prepared, Run):
            return _streams_of(prepared)

        mode: Literal["arguments", "json_text"] = prepared.mode
        checked_arguments = prepared.arguments
        raw_text = prepared.raw_text
        option_labels = prepared.option_labels
        deadline = prepared.deadline

        offload_check = False
        if mode == "json_text":
            # prepare_call_input already refused a lone surrogate and text over the input budget.
            text_bytes = len(raw_text.encode("utf-8"))
            offload_check = text_bytes >= TOOL_CHECK_OFFLOAD_BYTES or raw_text.count(",") >= TOOL_CHECK_OFFLOAD_VALUES
        else:
            assert checked_arguments is not None
            walk = walk_arguments(
                checked_arguments,
                value_cap=TOOL_CHECK_OFFLOAD_VALUES,
                char_cap=TOOL_CHECK_OFFLOAD_BYTES,
                check_budget=TOOL_CHECK_BYTES,
            )
            if walk == "offload":
                offload_check = True
            elif walk is not None:
                return _streams_of(_walk_refusal_run(entry.name, found.face, walk, option_labels=option_labels))

        want_step_obj = runtime.has_exec_policy()

        def _check_work() -> _CheckedArgs | _CheckFailed | Run:
            return _check_and_prepare(
                entry,
                found.face,
                mode=mode,
                arguments=checked_arguments,
                raw_text=raw_text,
                walk_full=offload_check and mode == "arguments",
                build_step_object=want_step_obj,
                option_labels=option_labels,
            )

        if offload_check:
            if deadline is None:
                deadline = Deadline.after(timeout_seconds)
            try:
                checked = await run_in_tool_thread(
                    runtime.places, _check_work, deadline, logger=_tools_log, name=entry.name
                )
            except TimeoutError as exc:
                return _streams_of(timeout_run(entry.name, found.face, exc))
        else:
            checked = _check_work()
        if isinstance(checked, Run):
            return _streams_of(checked)
        if isinstance(checked, _CheckFailed):
            _tools_log.error("tool %s validator failed:\n%s", entry.name, checked.failed_tb)
            return _streams_of(_tool_failed_run(entry.name))

        if runtime.has_exec_policy():
            step_arguments = checked.step_arguments
            if step_arguments is None:
                step_arguments = pydantic_core.from_json(checked.checked_text, allow_inf_nan=False)
            policy_call = {
                **call_template,
                "path": str(found.face),
                "args": (),
                "arguments": step_arguments,
                "stdin": None,
            }
            if (denied := await runtime.admit_exec(policy_call)) is not None:
                return _streams_of(run_of(denied))

        if deadline is None:
            deadline = Deadline.after(timeout_seconds)

        lifecycle: ToolContextLifecycle | None = None
        place_borrow: PlaceBorrow | None = None
        place_hop: PlaceBorrow | None = None
        body_kwargs = checked.kwargs
        if entry.context_param is not None:
            if entry.descriptor.is_async:
                with no_reply_ceilings(), forwarded_tool_place(runtime.places) as place_hop:
                    call_ctx = contextvars.copy_context()
            else:
                with no_reply_ceilings(), held_tool_place(runtime.places) as place_borrow:
                    call_ctx = contextvars.copy_context()
            ctx_obj, lifecycle = build_tool_context(
                fs=runtime.fs,
                authority=who,
                cwd=cwd,
                env=env,
                session=current_session(runtime.fs),
                is_async=entry.descriptor.is_async,
                loop=asyncio.get_running_loop(),
                call_context=call_ctx,
            )
            body_kwargs = {**checked.kwargs, entry.context_param: ctx_obj}

        try:
            body_awaitable: Any = None
            if not entry.descriptor.is_async:
                on_plain_done = lifecycle.end_soon if lifecycle is not None else None

                def _enter_plain_body() -> _BodyOutcome:
                    if (closed := runtime.closed_run()) is not None:
                        return _BodyOutcome(converted=_ConvertedRun(closed))
                    return _run_plain_body(entry, found.face, body_kwargs, on_plain_done)

                try:
                    plain_out = await run_in_tool_thread(
                        runtime.places,
                        _enter_plain_body,
                        deadline,
                        logger=_tools_log,
                        on_drop=_drop_plain_outcome,
                        lends=place_borrow,
                        name=entry.name,
                    )
                except TimeoutError as exc:
                    return _streams_of(timeout_run(entry.name, found.face, exc))
                finally:
                    own_turn.ended = True
                    if place_borrow is not None:
                        place_borrow.revoke()
                if plain_out.failed_tb is not None:
                    _tools_log.error("tool %s failed:\n%s", entry.name, plain_out.failed_tb)
                    return _streams_of(_tool_failed_run(entry.name))
                if plain_out.converted is not None:
                    if plain_out.converted.failed_tb is not None:
                        _tools_log.error(
                            "tool %s return conversion failed:\n%s", entry.name, plain_out.converted.failed_tb
                        )
                    return _converted_to_streams(plain_out.converted)
                body_awaitable = plain_out.awaitable
            elif (closed := runtime.closed_run()) is not None:
                return _streams_of(closed)

            return await _run_async_and_convert(
                entry,
                found.face,
                body_kwargs,
                awaitable=body_awaitable,
                deadline=deadline,
                places=runtime.places,
                left_tasks=runtime.left_tasks,
                on_body_done=lifecycle.end if lifecycle is not None else None,
            )
        finally:
            if place_hop is not None:
                place_hop.revoke()
            if lifecycle is not None:
                lifecycle.end()


async def callable_by(
    catalogue: Catalogue,
    mount: Mount,
    authority: Authority,
    *,
    mcp_snapshots: Sequence[ServerSnapshot] = (),
) -> tuple[Path, ...]:
    """Return face paths of registered and connected-server tools *authority* may call, in sorted order.

    Applies the root storage rights rule: a storage supporting ``rungs_at`` is asked once for registered
    tools and once more for connected-server tools (when each set is non-empty), a storage declaring no
    grant verbs allows every caller to call every tool with no ``rungs_at`` call, and a storage declaring
    grants without ``rungs_at`` allows nobody to call any tool. The question goes through the same
    owner every ``/bin`` verb asks, so an answer it refuses (no rungs, or a path left out or given no
    rung) is the same refusal here. Raises ``RuntimeError`` carrying that refusal's message when
    ``rungs_at`` raises or the answer is refused.
    """
    mcp_tools = sorted(
        (snap.tools[name] for snap in mcp_snapshots for name in snap.tool_names),
        key=lambda entry: entry.face,
    )
    if not catalogue.tool_names and not mcp_tools:
        return ()
    tools = [catalogue.tool(name) for name in catalogue.tool_names]
    mode = _root_rights_mode(mount)
    if mode == "unreadable_grants":
        return ()
    if mode == "no_grants" or authority.is_system:
        return (*(entry.face for entry in tools), *(entry.face for entry in mcp_tools))
    who_label = "a caller with no name" if authority.is_anonymous else "the caller"
    need = LEVEL_RANK[VERB_RUNGS["exec"].primary]
    callable_paths: list[Path] = []
    groups: list[list[tuple[Path, Path]]] = []
    if tools:
        groups.append([(entry.face, entry.face) for entry in tools])
    if mcp_tools:
        groups.append([(entry.seam, entry.face) for entry in mcp_tools])
    failed = f"failed to inspect the tools {who_label} could call on mount {mount.path}"
    for pairs in groups:
        try:
            rungs = await tool_rungs(mount, [seam for seam, _face in pairs], authority)
        except Exception as exc:
            raise RuntimeError(f"{failed}: {exc}") from exc
        if isinstance(rungs, list):
            raise RuntimeError(f"{failed}: {'; '.join(error.message for error in rungs)}")
        callable_paths.extend(face for seam, face in pairs if LEVEL_RANK[rungs[seam]] >= need)
    return tuple(callable_paths)


async def words_held(mount: Mount, who: Authority) -> frozenset[str] | list[ResultError]:
    """The shell's own words that *who* holds at ``read`` on *mount*, by one rights question of them all.

    Every caller, named or not, is asked one ``rungs_at`` of every shipped path, each word judged at its
    own path, and a question that fails answers its errors. A root that keeps no grants asks nothing.
    """
    shipped = shipped_catalogue()
    words = [shipped.entries[name] for name in shipped.names]
    rungs = await tool_rungs(mount, [word.face for word in words], who)
    if isinstance(rungs, list):
        return rungs
    need = LEVEL_RANK[VERB_RUNGS["exec"].primary]
    return frozenset(word.name for word in words if LEVEL_RANK[rungs[word.face]] >= need)


async def tool_rungs(mount: Mount, paths: Sequence[Path], who: Authority) -> dict[Path, Rung] | list[ResultError]:
    """The rung *who* holds at each path on the root *mount*, via ``rungs_at``, or classified errors.

    A tool of ``/bin`` is asked at its own path and a connected server's at its seam address. Every caller
    is asked of every path, a word vfs ships judged as a host's tool is.
    """
    return await ask_rungs(mount.storage, mount.path, mount.declared_caps, paths, who)


# ---------------------------------------------------------------------------
# Internal helpers — rights and exec
# ---------------------------------------------------------------------------


def _root_rights_mode(mount: Mount) -> Literal["rungs_at", "no_grants", "unreadable_grants"]:
    """Classify *mount* for tool rights: queryable via ``rungs_at``, grantless, or opaque grants."""
    return root_rights_mode(mount.storage, mount.declared_caps)


async def _exec_shipped(
    word: ShippedWord,
    *,
    words: tuple[str, ...],
    arguments: dict[str, Any] | None,
    stdin: bytes | None,
    cwd: Path,
    env: Mapping[str, str] | None,
    is_help: bool,
    call_template: Mapping[str, object],
    runtime: ToolExecRuntime,
) -> ExecStreams:
    """Print a shipped word's manual on ``--help``, or run the word with *words*, after the policies."""
    if arguments is not None:
        detail = "a shell word takes words" if word.program is None else "a program takes words"
        error = classified(ErrorKind.invalid, word.face, detail=detail)
        printed = f"{word.name}: {detail}\n"
        return _streams_of(Run(ops=("exec",), errors=[error], stdout="", stderr=printed, exit_code=2))
    if runtime.has_exec_policy():
        policy_call = {**call_template, "path": str(word.face), "args": words, "arguments": None}
        if (denied := await runtime.admit_exec(policy_call)) is not None:
            return _streams_of(run_of(denied))
    if is_help:
        return _streams_of(Run(ops=("exec",), stdout=word.manual, stderr="", exit_code=0))
    return await runtime.run_word(word, words, stdin, cwd, env)


class _CheckedArgs(NamedTuple):
    """Validated keyword arguments, optional isolated step object, and checked JSON text."""

    kwargs: dict[str, Any]
    step_arguments: dict[str, Any] | None
    checked_text: str


class _CheckFailed(NamedTuple):
    """Unexpected validator exception traceback deferred to the caller's loop for logging."""

    failed_tb: str


class _ConvertedRun(NamedTuple):
    """Normalized ``Run`` plus exact byte writes and optional deferred traceback."""

    run: Run
    failed_tb: str | None = None
    writes: tuple[tuple[int, bytes], ...] | None = None


def _streams_of(run: Run) -> ExecStreams:
    """Wrap *run* into ``ExecStreams`` by encoding its text streams as UTF-8."""
    return ExecStreams(writes_from_run(run), run)


def _converted_to_streams(converted: _ConvertedRun) -> ExecStreams:
    """Turn a converted tool return into ``ExecStreams``, keeping raw bytes when captured."""
    writes = writes_from_run(converted.run) if converted.writes is None else converted.writes
    return ExecStreams(writes, converted.run)


class _BodyOutcome(NamedTuple):
    """Result returned by a plain tool thread or async tool wrapper before final conversion."""

    converted: _ConvertedRun | None = None
    awaitable: Any = None
    value: Any = None
    failed_tb: str | None = None
    reraise_kb: KeyboardInterrupt | None = None


def _check_and_prepare(
    entry: CompiledTool,
    face: Path,
    *,
    mode: Literal["arguments", "json_text"],
    arguments: dict[str, Any] | None,
    raw_text: str,
    walk_full: bool,
    build_step_object: bool,
    option_labels: Mapping[str, str] | None = None,
) -> _CheckedArgs | _CheckFailed | Run:
    """Serialize ``arguments=`` if needed, strictly validate JSON against the tool's model, and build step object."""
    parsed_json_obj: Any = None
    if mode == "arguments":
        assert arguments is not None
        if walk_full:
            bad = walk_arguments(arguments, value_cap=None, char_cap=None, check_budget=TOOL_CHECK_BYTES)
            if isinstance(bad, ArgumentIssue):
                return _walk_refusal_run(entry.name, face, bad, option_labels=option_labels)
        try:
            checked_text = json.dumps(arguments, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
            text_bytes = len(checked_text.encode("utf-8"))
        except (ValueError, RecursionError, UnicodeEncodeError):
            return _invalid_arguments_run(entry.name, face, (ArgumentIssue((), "json_invalid"),))
        if text_bytes > TOOL_INPUT_BYTES:
            return input_budget_run(entry.name, face, TOOL_INPUT_BYTES)
    else:
        checked_text = raw_text
        if json_text_is_over_check_budget(checked_text, TOOL_CHECK_BYTES):
            return check_budget_run(entry.name, face, TOOL_CHECK_BYTES)
        try:
            parsed_json_obj = pydantic_core.from_json(checked_text, allow_inf_nan=False)
        except ValueError:
            try:
                loose = pydantic_core.from_json(checked_text, allow_inf_nan=True)
            except ValueError:
                loose = None
            if isinstance(loose, dict):
                issue = walk_arguments(loose, value_cap=None, char_cap=None)
                if isinstance(issue, ArgumentIssue):
                    return _invalid_arguments_run(entry.name, face, (issue,))
        else:
            over = walk_arguments(parsed_json_obj, value_cap=None, char_cap=None, check_budget=TOOL_CHECK_BYTES)
            if isinstance(over, ArgumentIssue):
                return _walk_refusal_run(entry.name, face, over)

    try:
        validated = entry.input_model.model_validate_json(checked_text, strict=True)
    except ValidationError as exc:
        total = exc.error_count()
        listed = (
            exc.errors(include_url=False, include_context=False, include_input=False) if total <= _ISSUES_READ else []
        )
        issues = tuple(ArgumentIssue(err["loc"], err["type"]) for err in listed[:_ISSUES_SHOWN])
        return _invalid_arguments_run(
            entry.name, face, issues, option_labels=option_labels, unlisted=total - len(issues)
        )
    except ToolError as exc:
        converted = _tool_error_run(entry.name, face, exc)
        if converted.failed_tb is not None:
            return _CheckFailed(converted.failed_tb)
        return converted.run
    except KeyboardInterrupt:
        if threading.current_thread() is threading.main_thread():
            raise
        return _CheckFailed(_format_safe_traceback())
    except BaseException:
        return _CheckFailed(_format_safe_traceback())

    handed = validated.model_fields_set | entry.field_defaults
    kwargs = {field_name: getattr(validated, field_name) for field_name in handed}
    if not build_step_object:
        step_obj = None
    elif isinstance(parsed_json_obj, dict):
        step_obj = parsed_json_obj
    else:
        step_obj = pydantic_core.from_json(checked_text, allow_inf_nan=False)
    return _CheckedArgs(kwargs=kwargs, step_arguments=step_obj, checked_text=checked_text)


def _run_plain_body(
    entry: CompiledTool,
    face: Path,
    kwargs: Mapping[str, Any],
    on_plain_done: Callable[[], None] | None = None,
) -> _BodyOutcome:
    """Invoke a plain tool function on its own thread and convert non-awaitable returns right there."""
    is_awaitable = False
    try:
        returned = entry.descriptor.function(**kwargs)
        is_awaitable = inspect.isawaitable(returned)
    except ToolError as exc:
        return _BodyOutcome(converted=_tool_error_run(entry.name, face, exc))
    except BaseException:
        return _BodyOutcome(failed_tb=_format_safe_traceback())
    finally:
        if not is_awaitable and on_plain_done is not None:
            on_plain_done()
    if is_awaitable:
        return _BodyOutcome(awaitable=returned)
    return _BodyOutcome(converted=_convert_return_to_run(entry.name, face, returned))


def _drop_plain_outcome(outcome: _BodyOutcome) -> None:
    """Close any unawaited coroutine returned by a plain tool after its deadline or loop close."""
    if inspect.iscoroutine(outcome.awaitable):
        outcome.awaitable.close()


async def _run_async_and_convert(
    entry: CompiledTool,
    face: Path,
    kwargs: Mapping[str, Any],
    *,
    awaitable: Any,
    deadline: Deadline,
    places: ToolPlaces,
    left_tasks: LeftToolTasks,
    on_body_done: Callable[[], None] | None = None,
) -> ExecStreams:
    """Await an async tool body (or returned awaitable) under *deadline* and convert its return value.

    The await happens once. A coroutine that the awaited body itself returns is closed unawaited, and the
    call answers `tool failed` because a coroutine is not a value conversion can write.
    """
    remaining = deadline.remaining()
    if remaining is not None and remaining <= 0:
        if inspect.iscoroutine(awaitable):
            awaitable.close()
        return _streams_of(timeout_run(entry.name, face))

    async def _run_coro() -> _BodyOutcome:
        try:
            target = awaitable if awaitable is not None else entry.descriptor.function(**kwargs)
            value = await target
        except asyncio.CancelledError:
            raise
        except KeyboardInterrupt as exc:
            if threading.current_thread() is threading.main_thread():
                return _BodyOutcome(reraise_kb=exc)
            return _BodyOutcome(failed_tb=_format_safe_traceback())
        except ToolError as exc:
            return _BodyOutcome(converted=_tool_error_run(entry.name, face, exc))
        except BaseException:
            return _BodyOutcome(failed_tb=_format_safe_traceback())
        if inspect.iscoroutine(value):  # awaited once only: closed here, its conversion then answers `tool failed`
            value.close()
        return _BodyOutcome(value=value)

    task = asyncio.create_task(_run_coro())
    try:
        try:
            _done, pending = await asyncio.wait({task}, timeout=remaining)
        except asyncio.CancelledError:
            left_tasks.track(task, entry.name)
            task.cancel()
            raise
    finally:
        if on_body_done is not None:
            on_body_done()
    if task in pending:
        left_tasks.track(task, entry.name)
        task.cancel()
        return _streams_of(timeout_run(entry.name, face))
    if task.cancelled():
        _tools_log.error("tool %s failed: body raised CancelledError", entry.name)
        return _streams_of(_tool_failed_run(entry.name))

    async_out = task.result()
    if async_out.reraise_kb is not None:
        raise async_out.reraise_kb
    if async_out.failed_tb is not None:
        _tools_log.error("tool %s failed:\n%s", entry.name, async_out.failed_tb)
        return _streams_of(_tool_failed_run(entry.name))
    if async_out.converted is not None:
        if async_out.converted.failed_tb is not None:
            _tools_log.error("tool %s return conversion failed:\n%s", entry.name, async_out.converted.failed_tb)
        return _converted_to_streams(async_out.converted)

    value = async_out.value
    if value is None or isinstance(value, (str, bytes, bytearray, memoryview)):
        converted = _convert_return_to_run(entry.name, face, value)
    elif _needs_conversion_offload(value, value_cap=TOOL_CHECK_OFFLOAD_VALUES, char_cap=TOOL_CHECK_OFFLOAD_BYTES):
        try:
            converted = await run_in_tool_thread(
                places,
                partial(_convert_return_to_run, entry.name, face, value),
                deadline,
                logger=_tools_log,
                name=entry.name,
            )
        except TimeoutError:  # the body already ran, so a conversion with no place never says it did not start
            return _streams_of(timeout_run(entry.name, face))
    else:
        converted = _convert_return_to_run(entry.name, face, value)
    if converted.failed_tb is not None:
        _tools_log.error("tool %s return conversion failed:\n%s", entry.name, converted.failed_tb)
    return _converted_to_streams(converted)


def _needs_conversion_offload(value: Any, *, value_cap: int, char_cap: int) -> bool:
    """Whether an async tool's return is converted off the loop: it reaches a cap, or it cannot be read.

    Reading a field runs host code, which may raise. Such a return is sent off the loop with the large ones,
    since the conversion reads it again inside its own handler and answers what a plain tool's return would.
    """
    try:
        return _reaches_a_cap(value, value_cap=value_cap, char_cap=char_cap)
    except Exception:
        return True


def _reaches_a_cap(value: Any, *, value_cap: int, char_cap: int) -> bool:
    """Count values and string/bytes lengths in an async tool's return to decide whether to convert off-loop.

    The walk enters a dict, a list, a tuple, a set, a frozenset, a model's fields and a dataclass's fields, takes
    an enum member's value, and counts a number, a date, a time, a duration and a UUID as one value each. Any other
    object cannot be sized without writing it, so it is sent off the loop unentered. A container met again is counted
    again, as the conversion writes it again, and a cycle so reaches the cap. The walk stops at the first of
    ``value_cap`` values and ``char_cap`` characters, so its own work on the loop is bounded whatever the return.
    """
    values = 0
    chars = 0
    stack: list[Any] = [value]
    while stack:
        obj = stack.pop()
        values += 1
        if values >= value_cap:
            return True
        if obj is None or isinstance(obj, (bool, int, float)):
            continue
        if isinstance(obj, str):
            chars += len(obj)
            if chars >= char_cap:
                return True
            continue
        if isinstance(obj, (bytes, bytearray, memoryview)):
            chars += len(obj)
            if chars >= char_cap:
                return True
            continue
        if isinstance(obj, dict):
            if values + len(obj) >= value_cap:
                return True
            for k, v in obj.items():
                stack.append(k)
                stack.append(v)
        elif isinstance(obj, (list, tuple, set, frozenset)):
            if values + len(obj) >= value_cap:
                return True
            stack.extend(obj)
        elif isinstance(obj, BaseModel):
            stack.extend(getattr(obj, field_name) for field_name in type(obj).model_fields)
        elif is_dataclass(obj) and not isinstance(obj, type):
            names = [field.name for field in dataclass_fields(obj)]
            if values + len(names) >= value_cap:
                return True
            stack.extend(getattr(obj, name) for name in names)
        elif isinstance(obj, Enum):
            stack.append(obj.value)
        elif not isinstance(obj, _FIXED_SIZE_RETURNS):
            return True
    return False


def _convert_return_to_run(tool_name: str, face: Path, value: Any) -> _ConvertedRun:
    """Convert any tool return value to a normalized ``Run`` within ``TOOL_OUTPUT_BYTES`` without logging."""
    warnings: list[ResultError] = []
    exit_code = 0
    stdout_bytes = b""
    stderr_bytes = b""

    try:
        if value is None:
            pass
        elif isinstance(value, str):
            stdout_bytes = value.encode("utf-8")
        elif isinstance(value, (bytes, bytearray, memoryview)):
            stdout_bytes = bytes(value)
        elif isinstance(value, Run):
            stdout_bytes = value.stdout.encode("utf-8")
            stderr_bytes = value.stderr.encode("utf-8")
            # A failure whose status the tool left unset is no success; one it set, 0 too, is the tool's own word.
            unset = not value.success and "exit_code" not in value.model_fields_set
            exit_code = 1 if unset else value.exit_code
            warnings = [
                err.model_copy(update={"severity": Severity.warning}) if err.is_fatal else err for err in value.errors
            ]
        elif isinstance(value, Outcome):
            text = value.to_str()
            warnings = [
                err.model_copy(update={"severity": Severity.warning}) if err.is_fatal else err for err in value.errors
            ]
            if value.success:
                stdout_bytes = text.encode("utf-8")
            else:
                stderr_bytes = text.encode("utf-8")
                exit_code = 1
        else:
            plain = pydantic_core.to_jsonable_python(value, bytes_mode="base64")
            text = json.dumps(plain, separators=(",", ":"), allow_nan=False, ensure_ascii=False) + "\n"
            stdout_bytes = text.encode("utf-8")
    except BaseException:
        return _ConvertedRun(_tool_failed_run(tool_name), failed_tb=_format_safe_traceback())

    if len(stdout_bytes) + len(stderr_bytes) > TOOL_OUTPUT_BYTES:
        detail = f"{tool_name}: tool ran, but its output exceeded {TOOL_OUTPUT_BYTES} bytes and was dropped"
        return _ConvertedRun(run_of(refused("exec", classified(ErrorKind.budget_exhausted, face, detail=detail))))

    writes: list[tuple[int, bytes]] = []
    if stdout_bytes:
        writes.append((1, stdout_bytes))
    if stderr_bytes:
        writes.append((2, stderr_bytes))
    return _ConvertedRun(
        Run(
            ops=("exec",),
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            exit_code=exit_code,
            errors=warnings,
        ),
        writes=tuple(writes),
    )


def _walk_refusal_run(
    tool_name: str, face: Path, issue: ArgumentIssue, *, option_labels: Mapping[str, str] | None = None
) -> Run:
    """Build the refusal of arguments the walk before the check found wrong, or too large to check."""
    if issue.err_type == "check_budget":
        return check_budget_run(tool_name, face, TOOL_CHECK_BYTES)
    return _invalid_arguments_run(tool_name, face, (issue,), option_labels=option_labels)


def _invalid_arguments_run(
    tool_name: str,
    face: Path,
    issues: Sequence[ArgumentIssue],
    *,
    option_labels: Mapping[str, str] | None = None,
    unlisted: int = 0,
) -> Run:
    """Build a status-2 ``Run`` naming only the tool, each argument path (and option on word calls), and error type.

    The last line counts the *unlisted* errors. A path is made of the caller's own keys, so a long one is cut.
    """
    lines: list[str] = []
    for issue in issues:
        loc_str = _shortened(".".join(_shortened(str(part)) for part in issue.loc))
        opt = option_labels.get(issue.loc[0]) if option_labels and issue.loc and isinstance(issue.loc[0], str) else None
        err_type = _shortened(issue.err_type)
        if loc_str and opt is not None:
            lines.append(f"{tool_name}: {loc_str} ({opt}): {err_type}")
        elif loc_str:
            lines.append(f"{tool_name}: {loc_str}: {err_type}")
        else:
            lines.append(f"{tool_name}: {err_type}")
    if unlisted:
        lines.append(
            f"{tool_name}: and {unlisted} more" if lines else f"{tool_name}: {unlisted} errors, too many to list"
        )
    stderr = "\n".join(lines) + "\n"
    detail = "; ".join(lines)
    return Run(
        ops=("exec",),
        errors=[classified(ErrorKind.invalid, face, detail=detail)],
        stdout="",
        stderr=stderr,
        exit_code=2,
    )


def _shortened(text: str) -> str:
    """Return *text* whole when it is short, else its two ends around an ellipsis, so a last index still shows."""
    if len(text) <= _ISSUE_TEXT_CHARS:
        return text
    tail = _ISSUE_TEXT_CHARS // 4
    return f"{text[: _ISSUE_TEXT_CHARS - tail - 1]}…{text[-tail:]}"


def _tool_error_run(tool_name: str, face: Path, error: ToolError) -> _ConvertedRun:
    """Build a status-1 ``Run`` for a tool's domain ``ToolError`` bounded by ``TOOL_OUTPUT_BYTES``.

    The words are host code's: an error whose text cannot be read, or written as UTF-8, is a failed tool.
    """
    try:
        message = str(error)
        stderr = message if message.endswith("\n") else f"{message}\n"
        stderr_bytes = stderr.encode("utf-8")
    except Exception:
        return _ConvertedRun(_tool_failed_run(tool_name), failed_tb=_format_safe_traceback())
    if len(stderr_bytes) > TOOL_OUTPUT_BYTES:
        detail = f"{tool_name}: tool ran, but its output exceeded {TOOL_OUTPUT_BYTES} bytes and was dropped"
        return _ConvertedRun(run_of(refused("exec", classified(ErrorKind.budget_exhausted, face, detail=detail))))
    return _ConvertedRun(Run(ops=("exec",), stdout="", stderr=stderr, exit_code=1))


def _tool_failed_run(tool_name: str) -> Run:
    """Build a status-1 ``Run`` for an unexpected tool failure without revealing internals."""
    return Run(ops=("exec",), stdout="", stderr=f"{tool_name}: tool failed\n", exit_code=1)


def _format_safe_traceback() -> str:
    """Format the current traceback with lone surrogates escaped so UTF-8 log handlers never fail."""
    return traceback.format_exc().encode("utf-8", errors="backslashreplace").decode("utf-8")
