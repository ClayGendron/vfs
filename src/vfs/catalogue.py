"""The tool catalogue, router-served reads and execution under ``/bin``, and multi-view dispatch coordination.

A :class:`Catalogue` is one immutable snapshot of the tools registered on a
file system, swapped under a lock on ``add_tool`` / ``remove_tool`` so in-flight
callers see a coherent set. Every read verb and ``exec`` targeting ``/bin`` or
a path beneath it passes outer gating and policies in ``vfs.base`` first, then
delegates here. Rights are proven via ``rungs_at`` on the root storage at the
seam addresses ``/.vfs/bin`` and ``/.vfs/bin/<name>`` before any row is shaped,
pattern-matched, counted, paged, checked, or executed.

This module is not public.
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
import math
import threading
import traceback
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from functools import partial
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

import pydantic_core
from pydantic import BaseModel, ValidationError

from vfs.binding import (
    BindJson,
    BindRefusal,
    BoundWords,
    FileReadRequest,
    PropertyBinding,
    bind_words,
    words_take_stdin,
)
from vfs.chain import judge_in_hand
from vfs.deadline import WALL_TIME_BUDGET, Deadline, ReadBudget, current_read_budget, current_row_ceiling
from vfs.listing import gather_settled
from vfs.models import EntryRow, GrepHit
from vfs.models.entry import CALLER_FIELDS
from vfs.offload import (
    MEASURE_OFFLOAD_ITEMS,
    ToolPlaces,
    call_offloaded,
    offload_pool,
    run_in_tool_thread,
    wall_truncation,
)
from vfs.ops import GRANT_OPS, VERB_RUNGS, ByteRange, CaseMode, GrepOutputMode, Op, Rung
from vfs.paths import ROOT, ObjectKind, Path, seam_address, view_name
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, compile_verifier, match_texts
from vfs.results import (
    ErrorKind,
    Graph,
    Outcome,
    ResultError,
    Rows,
    Run,
    Severity,
    Versions,
    as_answer,
    classified,
    refused,
)
from vfs.results.execution import run_of
from vfs.shell.budgets import ShellBudgets
from vfs.shell.invocation import absolute as absolute_from_cwd
from vfs.storage import SupportsRungsAt, TransportError
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.slicing import cut_row
from vfs.tools import TOOLS_LOGGER, CompiledTool, Tool, ToolError, check_tool_name_available, compile_tool
from vfs.views import (
    BARE_FIELDS,
    WALL_NARROW_HINT,
    answer_view_batch,
    answer_view_fanout,
    answer_view_read,
    bare_directory,
    bare_file,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Coroutine, Iterable, Iterator, Mapping, Sequence
    from typing import TypeAlias

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.listing import PathFilters
    from vfs.mounts import Mount
    from vfs.results import A

    AnonCheck: TypeAlias = Callable[[Sequence[Path]], Coroutine[Any, Any, list[ResultError] | None]]
    ExecAdmit: TypeAlias = Callable[[Mapping[str, object]], Coroutine[Any, Any, Run | None]]
    StatFile: TypeAlias = Callable[[str], Coroutine[Any, Any, Rows[EntryRow]]]
    ReadFile: TypeAlias = Callable[[str, ByteRange, frozenset[str]], Coroutine[Any, Any, Rows[EntryRow]]]

# Face and seam addresses of the /bin view head.
BIN_HEAD: Final = Path("/bin")
BIN_SEAM_HEAD: Final = seam_address(BIN_HEAD)

# Minimum slice width for the first rights question of a paged /bin listing.
CATALOGUE_SLICE: Final = 256

# Rung required to invoke a registered tool through exec.
TOOL_CALL_RUNG: Final[Rung] = "contribute"

# Input and output byte ceilings for tool calls, read from the shell budget owner.
_DEFAULT_SHELL_BUDGETS: Final[ShellBudgets] = ShellBudgets.from_mapping()
TOOL_INPUT_BYTES: Final[int] = _DEFAULT_SHELL_BUDGETS.memory_bytes
TOOL_OUTPUT_BYTES: Final[int] = _DEFAULT_SHELL_BUDGETS.output_bytes

# Offload thresholds for checking tool arguments and converting async tool returns off the event loop.
TOOL_CHECK_OFFLOAD_BYTES: Final[int] = 262_144
TOOL_CHECK_OFFLOAD_VALUES: Final[int] = 4_096

_tools_log: Final = TOOLS_LOGGER

# Read-rung manual metadata fields (never content, data, or stored history fields).
_MANUAL_META_FIELDS: Final[frozenset[str]] = frozenset({"source", "mime_type", "size_bytes", "executable"})

# Guidance on grep wall-time truncation over manuals.
_GREP_WALL_HINT: Final = "narrow the pattern or add globs to match fewer tool manuals"


class _BinTarget(NamedTuple):
    """Parsed address beneath ``/bin`` with its tool name, face path, seam path, and depth flag."""

    name: str
    face: Path
    seam: Path
    deeper: bool


@dataclass(frozen=True, slots=True)
class GrepViewOptions:
    """Typed grep options forwarded from the router to a router-served view."""

    pattern: str
    case_mode: CaseMode = "sensitive"
    fixed_strings: bool = False
    word_regexp: bool = False
    invert_match: bool = False
    before_context: int = 0
    after_context: int = 0
    output_mode: GrepOutputMode = "lines"
    max_count: int | None = None


# ---------------------------------------------------------------------------
# Immutable catalogue snapshot
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Catalogue:
    """Immutable snapshot of registered tools, indexed by name and ordered by path."""

    entries: Mapping[str, CompiledTool]
    names: tuple[str, ...]
    paths: tuple[Path, ...]

    def with_added(self, descriptor: Tool) -> Catalogue:
        """Return a new snapshot with *descriptor* validated, compiled, and added."""
        if not isinstance(descriptor, Tool):
            msg = f"add_tool expects a Tool created with @tool, got {type(descriptor).__name__}"
            raise TypeError(msg)
        check_tool_name_available(descriptor.name, self.entries)
        compiled = compile_tool(descriptor)
        entries = dict(self.entries)
        entries[compiled.name] = compiled
        pos = bisect_left(self.names, compiled.name)
        names = (*self.names[:pos], compiled.name, *self.names[pos:])
        paths = (*self.paths[:pos], compiled.face, *self.paths[pos:])
        return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths)

    def with_removed(self, name: str) -> Catalogue:
        """Return a new snapshot without *name*, raising ``TypeError``/``ValueError`` when invalid or absent."""
        if not isinstance(name, str):
            msg = f"remove_tool expects a tool name str, got {type(name).__name__}"
            raise TypeError(msg)
        if name not in self.entries:
            msg = f"tool {name!r} is not registered"
            raise ValueError(msg)
        entries = dict(self.entries)
        del entries[name]
        pos = bisect_left(self.names, name)
        names = (*self.names[:pos], *self.names[pos + 1 :])
        paths = (*self.paths[:pos], *self.paths[pos + 1 :])
        return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths)

    def descriptors(self) -> tuple[Tool, ...]:
        """Return the registered :class:`~vfs.Tool` descriptors in name order."""
        return tuple(self.entries[name].descriptor for name in self.names)


EMPTY_CATALOGUE: Final = Catalogue(entries=MappingProxyType({}), names=(), paths=())


# ---------------------------------------------------------------------------
# Multi-view dispatch coordinators (partition /bin from static root views)
# ---------------------------------------------------------------------------


async def dispatch_view_single(
    catalogue: Catalogue,
    mount: Mount,
    op: Op,
    answer: type[A],
    full: Path,
    *,
    who: Authority,
    columns: Collection[str] | None,
    byte_range: ByteRange | None,
    version: int | None,
    cursor: Cursor | None,
    anonymous_refusal: AnonCheck,
) -> A:
    """Route a single-path read verb to ``/bin`` (via *catalogue*) or a static root view."""
    if view_name(full) == "bin":
        return await answer_bin_read(
            catalogue,
            mount,
            op,
            answer,
            full,
            who=who,
            columns=columns,
            byte_range=byte_range,
            version=version,
            cursor=cursor,
        )
    if (barred := await anonymous_refusal((full,))) is not None:
        return refused(op, *barred, answer=answer)
    cols = frozenset(columns) if columns is not None else None
    return answer_view_read(op, answer, full, columns=cols, byte_range=byte_range, version=version)


async def dispatch_view_batch(
    catalogue: Catalogue,
    mount: Mount,
    op: Op,
    answer: type[A],
    paths: Sequence[Path],
    *,
    who: Authority,
    columns: Collection[str] | None,
    byte_range: ByteRange | None,
    version: int | None,
    anonymous_refusal: AnonCheck,
) -> A:
    """Route a batched read verb across ``/bin`` and static root views in first-seen order."""
    bin_paths = [p for p in paths if view_name(p) == "bin"]
    other_paths = [p for p in paths if view_name(p) != "bin"]
    cols = frozenset(columns) if columns is not None else None

    async def _bin_part() -> A:
        return await answer_bin_batch(
            catalogue,
            mount,
            op,
            answer,
            bin_paths,
            who=who,
            columns=cols,
            byte_range=byte_range,
            version=version,
        )

    async def _other_part() -> A:
        if (barred := await anonymous_refusal(other_paths)) is not None:
            return refused(op, *barred, answer=answer)
        return answer_view_batch(op, answer, other_paths, columns=cols, byte_range=byte_range, version=version)

    if not bin_paths:
        return await _other_part()
    if not other_paths:
        return await _bin_part()
    ordered = (_bin_part(), _other_part()) if view_name(paths[0]) == "bin" else (_other_part(), _bin_part())
    parts = await gather_settled(ordered)
    return answer.merge(parts, op=op)


async def dispatch_view_fanout(
    catalogue: Catalogue,
    mount: Mount,
    op: Op,
    answer: type[A],
    roots: Sequence[Path],
    *,
    who: Authority,
    filters: PathFilters,
    kind: ObjectKind | None,
    max_count: int | None,
    cursor: Cursor | None,
    columns: Collection[str] | None,
    grep_options: GrepViewOptions | None,
    anonymous_refusal: AnonCheck,
) -> A:
    """Route a scoped ``glob``, ``grep``, or ``search`` across ``/bin`` and static root views."""
    admissions, exclusions, ext, ext_not, fold = filters
    bin_roots = [root for root in roots if view_name(root) == "bin"]
    other_roots = [root for root in roots if view_name(root) != "bin"]
    cols = frozenset(columns) if columns is not None else None

    async def _run_bin() -> A:
        return await answer_bin_fanout(
            catalogue,
            mount,
            op,
            answer,
            bin_roots,
            who=who,
            admissions=admissions,
            exclusions=exclusions,
            ext=ext,
            ext_not=ext_not,
            fold=fold,
            kind=kind,
            max_count=max_count,
            cursor=cursor,
            columns=cols,
            grep_options=grep_options,
        )

    async def _run_other() -> A:
        if (barred := await anonymous_refusal(other_roots)) is not None:
            return refused(op, *barred, answer=answer)
        return await answer_view_fanout(
            op,
            answer,
            other_roots,
            admissions=admissions,
            exclusions=exclusions,
            ext=ext,
            ext_not=ext_not,
            fold=fold,
            kind=kind,
            max_count=max_count,
        )

    if not bin_roots:
        return await _run_other()
    if not other_roots:
        return await _run_bin()
    ordered = (_run_bin(), _run_other()) if view_name(roots[0]) == "bin" else (_run_other(), _run_bin())
    parts = await gather_settled(ordered)
    merged = answer.merge(parts, op=op)
    if op == "glob" and cursor is None and isinstance(merged, Rows):
        sorted_rows = sorted(merged.rows, key=lambda row: row.path)
        errors = list(merged.errors)
        if max_count is not None:
            sorted_rows = sorted_rows[:max_count]
        elif (cap := current_row_ceiling()) is not None and len(sorted_rows) > cap:
            sorted_rows = sorted_rows[:cap]
            if not any(err.kind is ErrorKind.truncated for err in errors):
                errors.append(_row_ceiling_warning("glob", cap))
        return merged.model_copy(update={"rows": tuple(sorted_rows), "errors": errors})
    return merged


# ---------------------------------------------------------------------------
# Single, batch, and fanout read dispatch for /bin
# ---------------------------------------------------------------------------


async def answer_bin_read(
    catalogue: Catalogue,
    mount: Mount,
    op: Op,
    answer: type[A],
    path: Path,
    *,
    who: Authority,
    columns: Collection[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
    cursor: Cursor | None = None,
) -> A:
    """Answer ``stat``, ``ls``, ``tree``, ``read``, ``versions``, or ``traverse`` at ``/bin`` or beneath it."""
    cols = frozenset(columns) if columns is not None else None
    if op == "traverse":
        return as_answer(await _answer_traverse(mount, (path,), who), answer)

    if path == BIN_HEAD:
        if op == "ls" or op == "tree":
            return as_answer(
                await _list_head(catalogue, mount, op, who, columns=cols, cursor=cursor),
                answer,
            )
        check = await _ask_rungs(mount, (BIN_SEAM_HEAD,) if who.is_anonymous else (), who)
        if isinstance(check, list):
            return refused(op, *check, answer=answer)
        need = VERB_RUNGS[op].primary
        if who.is_anonymous and LEVEL_RANK[check[BIN_SEAM_HEAD]] < LEVEL_RANK[need]:
            return refused(op, classified(ErrorKind.unauthenticated, BIN_HEAD), answer=answer)
        if op == "stat":
            return as_answer(Rows[EntryRow](ops=("stat",), rows=(bare_directory(BIN_HEAD),)), answer)
        err = classified(ErrorKind.wrong_kind, BIN_HEAD, detail="directory")
        return refused("versions", err, answer=answer) if op == "versions" else refused(op, err, answer=answer)

    parsed = _split_bin_target(path)
    rungs = await _ask_rungs(mount, (parsed.seam,), who)
    if isinstance(rungs, list):
        return refused(op, *rungs, answer=answer)
    result = _judge_point(
        catalogue,
        op,
        answer,
        parsed,
        rungs[parsed.seam],
        who,
        columns=cols,
        byte_range=byte_range,
        version=version,
    )
    if cursor is not None and op in ("ls", "tree"):
        cursor.keys.append(None)
    return result


async def answer_bin_batch(
    catalogue: Catalogue,
    mount: Mount,
    op: Op,
    answer: type[A],
    paths: Sequence[Path],
    *,
    who: Authority,
    columns: Collection[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
) -> A:
    """Answer a batched read verb over one or more ``/bin`` paths in one ``rungs_at`` question."""
    cols = frozenset(columns) if columns is not None else None
    if op == "traverse":
        return as_answer(await _answer_traverse(mount, paths, who), answer)

    def _batch_seams() -> Iterable[Path]:
        for target in paths:
            if target == BIN_HEAD:
                if who.is_anonymous or op in ("ls", "tree"):
                    yield BIN_SEAM_HEAD
                if op in ("ls", "tree"):
                    for name in catalogue.names:
                        yield catalogue.entries[name].seam
            else:
                yield _split_bin_target(target).seam

    rungs = await _ask_rungs(mount, _dedup_seams(_batch_seams()), who)
    if isinstance(rungs, list):
        return refused(op, *rungs, answer=answer)

    budget = current_read_budget() if op == "read" else None
    row_cap = current_row_ceiling() if op in ("ls", "tree") else None
    rows: list[Any] = []
    errors: list[ResultError] = []
    row_capped = False

    for target in paths:
        if budget is not None and budget.truncated:
            break
        if row_capped:
            break
        if target == BIN_HEAD:
            need = VERB_RUNGS[op].primary
            if who.is_anonymous and LEVEL_RANK[rungs[BIN_SEAM_HEAD]] < LEVEL_RANK[need]:
                errors.append(classified(ErrorKind.unauthenticated, BIN_HEAD))
            elif op == "stat":
                rows.append(bare_directory(BIN_HEAD))
            elif op in ("ls", "tree"):
                for name in catalogue.names:
                    entry = catalogue.entries[name]
                    rung = rungs[entry.seam]
                    if LEVEL_RANK[rung] >= LEVEL_RANK["list"]:
                        if row_cap is not None and len(rows) >= row_cap:
                            row_capped = True
                            break
                        rows.append(_tool_row(entry, rung, op=op, columns=cols))
            else:
                errors.append(classified(ErrorKind.wrong_kind, BIN_HEAD, detail="directory"))
            continue

        parsed = _split_bin_target(target)
        part = _judge_point(
            catalogue,
            op,
            answer,
            parsed,
            rungs[parsed.seam],
            who,
            columns=cols,
            byte_range=byte_range,
            version=version,
        )
        assert isinstance(part, Rows), "bin read answers carry rows"
        errors.extend(part.errors)
        for row in part.rows:
            if budget is not None:
                size = len(row.content.encode("utf-8")) if row.content is not None else 0
                if not budget.charge(size):
                    errors.append(_read_budget_warning(budget))
                    break
            if row_cap is not None and len(rows) >= row_cap:
                row_capped = True
                break
            rows.append(row)

    if row_capped and row_cap is not None:
        errors.append(_row_ceiling_warning(op, row_cap))
    if issubclass(answer, Versions):
        return as_answer(Versions(ops=(op,), rows=tuple(rows), errors=errors), answer)
    return as_answer(Rows[EntryRow](ops=(op,), rows=tuple(rows), errors=errors), answer)


async def answer_bin_fanout(
    catalogue: Catalogue,
    mount: Mount,
    op: Op,
    answer: type[A],
    roots: Sequence[Path],
    *,
    who: Authority,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    fold: bool,
    kind: ObjectKind | None = None,
    max_count: int | None = None,
    cursor: Cursor | None = None,
    columns: frozenset[str] | None = None,
    grep_options: GrepViewOptions | None = None,
) -> A:
    """Answer a scoped ``glob``, ``grep``, or ``search`` aimed at ``/bin`` or beneath it."""
    if op == "glob":
        return as_answer(
            await _answer_glob(
                catalogue,
                mount,
                roots,
                who=who,
                admissions=admissions,
                exclusions=exclusions,
                ext=ext,
                ext_not=ext_not,
                fold=fold,
                kind=kind,
                max_count=max_count,
                cursor=cursor,
                columns=columns,
            ),
            answer,
        )
    if op == "grep":
        assert grep_options is not None
        return as_answer(
            await _answer_grep(
                catalogue,
                mount,
                roots,
                who=who,
                options=grep_options,
                admissions=admissions,
                exclusions=exclusions,
                ext=ext,
                ext_not=ext_not,
                columns=columns,
            ),
            answer,
        )
    # Scoped search over /bin: validate head/point rights and return empty Ranking until ranked tool search lands.
    seams = _dedup_seams(
        BIN_SEAM_HEAD if root == BIN_HEAD else _split_bin_target(root).seam
        for root in roots
        if root != BIN_HEAD or who.is_anonymous
    )
    rungs = await _ask_rungs(mount, seams, who)
    if isinstance(rungs, list):
        return refused(op, *rungs, answer=answer)
    errors: list[ResultError] = []
    for root in roots:
        if root == BIN_HEAD:
            if who.is_anonymous and LEVEL_RANK[rungs[BIN_SEAM_HEAD]] < LEVEL_RANK["read"]:
                errors.append(classified(ErrorKind.unauthenticated, BIN_HEAD))
            continue
        parsed = _split_bin_target(root)
        err = _point_root_error(catalogue, "search", parsed, rungs[parsed.seam], who)
        if err is not None:
            errors.append(err)
    return answer(ops=(op,), errors=errors)


# ---------------------------------------------------------------------------
# Tool execution through exec /bin/<name>
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ToolExecRuntime:
    """Kernel-owned execution runtime passed into :func:`answer_bin_exec`."""

    places: ToolPlaces
    left_tasks: LeftToolTasks
    default_deadline_ms: int
    has_exec_policy: Callable[[], bool]
    admit_exec: ExecAdmit
    stat_file: StatFile
    read_file: ReadFile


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
    catalogue: Catalogue,
    mount: Mount,
    full: Path,
    *,
    who: Authority,
    words: Sequence[str],
) -> bool:
    """Prove ``contribute`` at ``/bin/<name>`` first and return whether *words* accept connected stdin."""
    parsed = _split_bin_target(full)
    if parsed.deeper:
        return False
    rungs = await _ask_rungs(mount, (parsed.seam,), who)
    if isinstance(rungs, list):
        return False
    if LEVEL_RANK[rungs[parsed.seam]] < LEVEL_RANK[TOOL_CALL_RUNG]:
        return False
    entry = catalogue.entries.get(parsed.name)
    if entry is None:
        return False
    return words_take_stdin(entry.binding, words)


async def answer_bin_exec(
    catalogue: Catalogue,
    mount: Mount,
    full: Path,
    *,
    who: Authority,
    words: Sequence[str],
    arguments: dict[str, Any] | None,
    stdin: bytes | None,
    cwd: Path,
    call_template: Mapping[str, object],
    runtime: ToolExecRuntime,
) -> Run:
    """Execute a registered host tool at ``/bin/<name>`` (or print its manual on ``--help``)."""
    parsed = _split_bin_target(full)
    is_help = bool(words) and words[0] == "--help" and arguments is None
    required_rung: Rung = "read" if is_help else TOOL_CALL_RUNG

    rungs = await _ask_rungs(mount, (parsed.seam,), who)
    if isinstance(rungs, list):
        return run_of(refused("exec", *rungs))
    rung = rungs[parsed.seam]
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[required_rung]:
        return run_of(refused("exec", classified(ErrorKind.unauthenticated, parsed.face)))
    if LEVEL_RANK[rung] < LEVEL_RANK["list"] or parsed.name not in catalogue.entries:
        return run_of(refused("exec", classified(ErrorKind.not_found, parsed.face)))
    if parsed.deeper:
        return run_of(refused("exec", classified(ErrorKind.wrong_kind, parsed.face, detail="file")))
    if LEVEL_RANK[rung] < LEVEL_RANK[required_rung]:
        detail = f"requires {required_rung}"
        return run_of(refused("exec", classified(ErrorKind.permission_denied, parsed.face, detail=detail)))

    entry = catalogue.entries[parsed.name]

    if is_help:
        if stdin is not None:
            return _bind_refusal_run(parsed.face, entry.binding.format_refusal("standard input was not read"))
        if runtime.has_exec_policy():
            help_call = {
                **call_template,
                "path": str(parsed.face),
                "args": ("--help",),
                "arguments": None,
                "stdin": None,
            }
            if (denied := await runtime.admit_exec(help_call)) is not None:
                return run_of(denied)
        return Run(ops=("exec",), stdout=entry.manual, stderr="", exit_code=0)

    mode: Literal["arguments", "json_text", "empty"]
    checked_arguments: dict[str, Any] | None = None
    raw_text = ""
    option_labels: Mapping[str, str] | None = None

    if arguments is not None:
        if stdin is not None:
            return _bind_refusal_run(parsed.face, entry.binding.format_refusal("standard input was not read"))
        mode = "arguments"
        checked_arguments = arguments
    else:
        is_json_text_word = len(words) == 2 and words[0] == "--json" and words[1] != "-"
        words_bytes = _total_words_bytes((words[1],) if is_json_text_word else words)
        if words_bytes is None:
            return _invalid_arguments_run(entry.name, parsed.face, (_ArgumentIssue((), "json_invalid"),))
        if words_bytes > TOOL_INPUT_BYTES:
            return _input_budget_run(entry.name, parsed.face)

        bound = bind_words(entry.binding, words, stdin_connected=stdin is not None)
        if isinstance(bound, BindRefusal):
            return _bind_refusal_run(parsed.face, bound)
        if isinstance(bound, BindJson):
            if bound.from_stdin:
                assert stdin is not None
                if len(stdin) > TOOL_INPUT_BYTES:
                    return _input_budget_run(entry.name, parsed.face)
                try:
                    raw_text = stdin.decode("utf-8")
                except UnicodeDecodeError:
                    return _bind_refusal_run(
                        parsed.face, entry.binding.format_refusal("--json - input is not valid UTF-8")
                    )
                mode = "json_text"
            else:
                mode = "json_text"
                raw_text = bound.text
        else:
            assert isinstance(bound, BoundWords)
            total_brought = words_bytes
            if bound.stdin_target is not None:
                assert stdin is not None
                stdin_bound = _bind_stdin_value(entry, parsed.face, bound.stdin_target, stdin, total_brought)
                if isinstance(stdin_bound, Run):
                    return stdin_bound
                stdin_val, total_brought = stdin_bound
                bound.values[bound.stdin_target.name] = stdin_val
            for req in bound.file_reads:
                file_bound = await _read_at_path(entry, parsed.face, req, cwd, total_brought, runtime)
                if isinstance(file_bound, Run):
                    return file_bound
                file_val, total_brought = file_bound
                bound.values[req.prop_name] = file_val
            mode = "arguments"
            checked_arguments = bound.values
            option_labels = entry.binding.option_labels

    offload_check = False
    if mode == "json_text":
        try:
            text_bytes = len(raw_text.encode("utf-8"))
        except UnicodeEncodeError:  # pragma: no cover - UTF-8 words checked before bind_words
            return _invalid_arguments_run(entry.name, parsed.face, (_ArgumentIssue((), "json_invalid"),))
        if text_bytes > TOOL_INPUT_BYTES:  # pragma: no cover - checked before bind_words and for stdin
            return _input_budget_run(entry.name, parsed.face)
        offload_check = text_bytes >= TOOL_CHECK_OFFLOAD_BYTES
    elif mode == "arguments":
        assert checked_arguments is not None
        walk = _walk_arguments(
            checked_arguments, value_cap=TOOL_CHECK_OFFLOAD_VALUES, char_cap=TOOL_CHECK_OFFLOAD_BYTES
        )
        if walk == "offload":
            offload_check = True
        elif walk is not None:
            return _invalid_arguments_run(entry.name, parsed.face, (walk,), option_labels=option_labels)

    tool_deadline = entry.descriptor.deadline
    timeout_seconds = tool_deadline if tool_deadline is not None else runtime.default_deadline_ms / 1000.0
    deadline: Deadline | None = None
    want_step_obj = runtime.has_exec_policy()

    def _check_work() -> _CheckedArgs | _CheckFailed | Run:
        return _check_and_prepare(
            entry,
            parsed.face,
            mode=mode,
            arguments=checked_arguments,
            raw_text=raw_text,
            walk_full=offload_check and mode == "arguments",
            build_step_object=want_step_obj,
            option_labels=option_labels,
        )

    if offload_check:
        deadline = Deadline.after(timeout_seconds)
        try:
            checked = await run_in_tool_thread(runtime.places, _check_work, deadline, logger=_tools_log)
        except TimeoutError:
            return _timeout_run(entry.name, parsed.face)
    else:
        checked = _check_work()
    if isinstance(checked, Run):
        return checked
    if isinstance(checked, _CheckFailed):
        _tools_log.error("tool %s validator failed:\n%s", entry.name, checked.failed_tb)
        return _tool_failed_run(entry.name)

    if runtime.has_exec_policy():
        step_arguments = checked.step_arguments
        if step_arguments is None:
            step_arguments = pydantic_core.from_json(checked.checked_text, allow_inf_nan=False)
        policy_call = {
            **call_template,
            "path": str(parsed.face),
            "args": (),
            "arguments": step_arguments,
            "stdin": None,
        }
        if (denied := await runtime.admit_exec(policy_call)) is not None:
            return run_of(denied)

    if deadline is None:
        deadline = Deadline.after(timeout_seconds)

    body_awaitable: Any = None
    if not entry.descriptor.is_async:
        try:
            plain_out = await run_in_tool_thread(
                runtime.places,
                partial(_run_plain_body, entry, parsed.face, checked.kwargs),
                deadline,
                logger=_tools_log,
                on_drop=_drop_plain_outcome,
            )
        except TimeoutError:
            return _timeout_run(entry.name, parsed.face)
        if plain_out.failed_tb is not None:
            _tools_log.error("tool %s failed:\n%s", entry.name, plain_out.failed_tb)
            return _tool_failed_run(entry.name)
        if plain_out.converted is not None:
            if plain_out.converted.failed_tb is not None:
                _tools_log.error("tool %s return conversion failed:\n%s", entry.name, plain_out.converted.failed_tb)
            return plain_out.converted.run
        body_awaitable = plain_out.awaitable

    return await _run_async_and_convert(
        entry,
        parsed.face,
        checked.kwargs,
        awaitable=body_awaitable,
        deadline=deadline,
        places=runtime.places,
        left_tasks=runtime.left_tasks,
    )


# ---------------------------------------------------------------------------
# Internal helpers — rights, listings, glob, grep, row projection, and exec
# ---------------------------------------------------------------------------


async def _ask_rungs(mount: Mount, seam_paths: Sequence[Path], who: Authority) -> dict[Path, Rung] | list[ResultError]:
    """Resolve the caller's rung at each seam path via ``rungs_at``, or return classified errors."""
    storage = mount.storage
    if not isinstance(storage, SupportsRungsAt):
        if mount.declared_caps & GRANT_OPS:
            detail = "the root storage keeps grants and cannot answer rungs_at"
            return [classified(ErrorKind.unsupported, mount.path, detail=detail)]
        return dict.fromkeys(seam_paths, "read_write")
    if who.is_system:
        return dict.fromkeys(seam_paths, "read_write")
    if not seam_paths:
        return {}
    try:
        answered = await storage.rungs_at(paths=seam_paths, authority=who)
    except TransportError as exc:
        return [classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")]
    if not answered.success or answered.rungs is None:
        rebased = answered.with_mount(mount.path)
        return list(rebased.errors) or [classified(ErrorKind.unavailable, ROOT, detail="rungs_at failed")]
    return answered.rungs


async def _answer_traverse(mount: Mount, paths: Sequence[Path], who: Authority) -> Graph:
    """Answer ``traverse`` on ``/bin`` paths: empty graph, checking storage capability and anonymous posture."""
    seam_paths = (
        _dedup_seams(BIN_SEAM_HEAD if target == BIN_HEAD else _split_bin_target(target).seam for target in paths)
        if who.is_anonymous
        else ()
    )
    rungs = await _ask_rungs(mount, seam_paths, who)
    if isinstance(rungs, list):
        return refused("traverse", *rungs, answer=Graph)
    if who.is_anonymous:
        need = VERB_RUNGS["traverse"].passing or VERB_RUNGS["traverse"].primary
        errors: list[ResultError] = []
        for target in paths:
            if target == BIN_HEAD:
                seam, report = BIN_SEAM_HEAD, BIN_HEAD
            else:
                parsed = _split_bin_target(target)
                seam, report = parsed.seam, parsed.face
            if LEVEL_RANK[rungs[seam]] < LEVEL_RANK[need]:
                errors.append(classified(ErrorKind.unauthenticated, report))
        if errors:
            return refused("traverse", *errors, answer=Graph)
    return Graph(ops=("traverse",))


async def _list_head(
    catalogue: Catalogue,
    mount: Mount,
    op: Literal["ls", "tree"],
    who: Authority,
    *,
    columns: frozenset[str] | None,
    cursor: Cursor | None,
) -> Rows[EntryRow]:
    """List ``/bin`` for ``ls`` or ``tree`` using at most two ``rungs_at`` questions per page."""
    start = 0 if cursor is None or cursor.after is None else bisect_right(catalogue.paths, cursor.after)
    remaining = catalogue.names[start:]
    limit = None if cursor is None else cursor.limit
    if limit is not None:
        first_count = max(2 * limit, CATALOGUE_SLICE)
        slice1, rest = remaining[:first_count], remaining[first_count:]
    else:
        slice1, rest = remaining, ()

    # Ask /.vfs/bin whenever tools exist so seeking past the last visible tool asks the same question.
    need_head = who.is_anonymous or bool(catalogue.names)
    seams1 = ([BIN_SEAM_HEAD] if need_head else []) + [catalogue.entries[name].seam for name in slice1]
    rungs1 = await _ask_rungs(mount, seams1, who)
    if isinstance(rungs1, list):
        return refused(op, *rungs1)
    if who.is_anonymous and LEVEL_RANK[rungs1[BIN_SEAM_HEAD]] < LEVEL_RANK["list"]:
        return refused(op, classified(ErrorKind.unauthenticated, BIN_HEAD))

    visible: list[tuple[CompiledTool, Rung]] = [
        (entry, rung)
        for name in slice1
        if LEVEL_RANK[(rung := rungs1[(entry := catalogue.entries[name]).seam])] >= LEVEL_RANK["list"]
    ]
    if limit is not None and len(visible) < limit + 1 and rest:
        rungs2 = await _ask_rungs(mount, [catalogue.entries[name].seam for name in rest], who)
        if isinstance(rungs2, list):
            return refused(op, *rungs2)
        visible.extend(
            (entry, rung)
            for name in rest
            if LEVEL_RANK[(rung := rungs2[(entry := catalogue.entries[name]).seam])] >= LEVEL_RANK["list"]
        )

    errors: list[ResultError] = []
    has_more = limit is not None and len(visible) > limit
    if limit is not None:
        page_items = visible[:limit]
    else:
        cap = current_row_ceiling()
        if cap is not None and len(visible) > cap:
            page_items = visible[:cap]
            errors.append(_row_ceiling_warning(op, cap))
        else:
            page_items = visible
    rows = tuple(_tool_row(entry, rung, op=op, columns=columns) for entry, rung in page_items)
    next_after = rows[-1].path if has_more else None
    if cursor is not None:
        cursor.keys.append(next_after)
    return Rows[EntryRow](ops=(op,), rows=rows, errors=errors, next_after=next_after)


async def _answer_glob(
    catalogue: Catalogue,
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    fold: bool,
    kind: ObjectKind | None,
    max_count: int | None,
    cursor: Cursor | None,
    columns: frozenset[str] | None,
) -> Rows[EntryRow]:
    """Answer scoped ``glob`` over ``/bin`` and/or ``/bin/<name>``, proving rights before matching."""
    has_head = any(root == BIN_HEAD for root in roots)
    point_targets = [_split_bin_target(root) for root in roots if root != BIN_HEAD]
    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit

    start = 0 if (not has_head or after is None) else bisect_right(catalogue.paths, after)
    remaining = catalogue.names[start:] if has_head else ()
    if limit is not None and has_head:
        first_count = max(2 * limit, CATALOGUE_SLICE)
        slice1, rest = remaining[:first_count], remaining[first_count:]
    else:
        slice1, rest = remaining, ()

    def _glob_seams() -> Iterable[Path]:
        if has_head and (who.is_anonymous or bool(catalogue.names)):
            yield BIN_SEAM_HEAD
        for target in point_targets:
            yield target.seam
        for name in slice1:
            yield catalogue.entries[name].seam

    rungs = await _ask_rungs(mount, _dedup_seams(_glob_seams()), who)
    if isinstance(rungs, list):
        return refused("glob", *rungs)

    errors: list[ResultError] = []
    valid_roots: list[Path] = []
    root_rows: list[EntryRow] = []
    seen_roots: set[Path] = set()
    head_admitted = False
    if has_head:
        if who.is_anonymous and LEVEL_RANK[rungs[BIN_SEAM_HEAD]] < LEVEL_RANK["list"]:
            errors.append(classified(ErrorKind.unauthenticated, BIN_HEAD))
        else:
            head_admitted = True
            valid_roots.append(BIN_HEAD)
            seen_roots.add(BIN_HEAD)
            root_rows.append(bare_directory(BIN_HEAD))

    for target in point_targets:
        rung = rungs[target.seam]
        err = _point_root_error(catalogue, "glob", target, rung, who)
        if err is not None:
            errors.append(err)
            continue
        valid_roots.append(target.face)
        if target.face not in seen_roots:
            seen_roots.add(target.face)
            root_rows.append(_tool_row(catalogue.entries[target.name], rung, op="glob", columns=columns))

    if not valid_roots:
        if cursor is not None:
            cursor.keys.append(None)
        return Rows[EntryRow](ops=("glob",), errors=errors)

    deadline = Deadline.after(WALL_TIME_BUDGET)
    matched: dict[Path, EntryRow] = {}
    completed = True
    name_arms = tuple(arm for arm in admissions if "/" not in arm)
    if name_arms and root_rows:
        root_gates = compile_gates(name_arms, exclusions, ext=ext, ext_not=ext_not, fold=fold)
        kept_roots, ok = await judge_in_hand(root_gates, root_rows, deadline)
        completed = completed and ok
        for row in kept_roots:
            if (kind is None or row.kind == kind) and (after is None or row.path > after):
                matched[row.path] = row

    if head_admitted and slice1:
        scope = ScopeChannel(roots=(BIN_HEAD,), arms=admissions, arms_not=exclusions)
        child_gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope, fold=fold)
        child_rows1 = [
            _tool_row(entry, rung, op="glob", columns=columns)
            for name in slice1
            if LEVEL_RANK[(rung := rungs[(entry := catalogue.entries[name]).seam])] >= LEVEL_RANK["list"]
        ]
        if child_rows1:
            kept1, ok = await judge_in_hand(child_gates, child_rows1, deadline)
            completed = completed and ok
            for row in kept1:
                if (kind is None or row.kind == kind) and (after is None or row.path > after):
                    matched.setdefault(row.path, row)

        # Count only matches sorting at or before slice1's tail so later point roots cannot skip rest.
        slice1_end = catalogue.entries[slice1[-1]].face
        before_rest = sum(1 for matched_path in matched if matched_path <= slice1_end)
        if limit is not None and before_rest < limit + 1 and rest and completed:
            rungs2 = await _ask_rungs(mount, [catalogue.entries[name].seam for name in rest], who)
            if isinstance(rungs2, list):
                return refused("glob", *rungs2)
            child_rows2 = [
                _tool_row(entry, rung, op="glob", columns=columns)
                for name in rest
                if LEVEL_RANK[(rung := rungs2[(entry := catalogue.entries[name]).seam])] >= LEVEL_RANK["list"]
            ]
            if child_rows2:
                kept2, ok = await judge_in_hand(child_gates, child_rows2, deadline)
                completed = completed and ok
                for row in kept2:
                    if (kind is None or row.kind == kind) and (after is None or row.path > after):
                        matched.setdefault(row.path, row)

    rows = sorted(matched.values(), key=lambda row: row.path)
    next_after: Path | None = None
    if cursor is not None:
        if limit is not None and len(rows) > limit:
            rows = rows[:limit]
            next_after = rows[-1].path
        cursor.keys.append(next_after)
    elif max_count is not None:
        rows = rows[:max_count]
    else:
        cap = current_row_ceiling()
        if cap is not None and len(rows) > cap:
            rows = rows[:cap]
            errors.append(_row_ceiling_warning("glob", cap))
    if not completed:
        errors.append(wall_truncation(WALL_NARROW_HINT))
    return Rows[EntryRow](ops=("glob",), rows=tuple(rows), errors=errors, next_after=next_after)


async def _answer_grep(
    catalogue: Catalogue,
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    options: GrepViewOptions,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    columns: frozenset[str] | None,
) -> Rows[GrepHit]:
    """Answer scoped ``grep`` over readable tool manuals under ``/bin``, offloading large passes."""
    try:
        verifier = compile_verifier(
            options.pattern,
            fixed_strings=options.fixed_strings,
            word_regexp=options.word_regexp,
            case_mode=options.case_mode,
        )
    except PatternError as exc:
        return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))

    has_head = any(root == BIN_HEAD for root in roots)
    point_targets = [_split_bin_target(root) for root in roots if root != BIN_HEAD]

    def _grep_seams() -> Iterable[Path]:
        if has_head and who.is_anonymous:
            yield BIN_SEAM_HEAD
        for target in point_targets:
            yield target.seam
        if has_head:
            for name in catalogue.names:
                yield catalogue.entries[name].seam

    rungs = await _ask_rungs(mount, _dedup_seams(_grep_seams()), who)
    if isinstance(rungs, list):
        return refused("grep", *rungs)

    errors: list[ResultError] = []
    candidates: dict[Path, tuple[CompiledTool, Rung]] = {}
    head_admitted = False
    if has_head:
        if who.is_anonymous and LEVEL_RANK[rungs[BIN_SEAM_HEAD]] < LEVEL_RANK["read"]:
            errors.append(classified(ErrorKind.unauthenticated, BIN_HEAD))
        else:
            head_admitted = True
            for name in catalogue.names:
                entry = catalogue.entries[name]
                rung = rungs[entry.seam]
                if LEVEL_RANK[rung] >= LEVEL_RANK["read"]:
                    candidates[entry.face] = (entry, rung)

    for target in point_targets:
        rung = rungs[target.seam]
        err = _point_root_error(catalogue, "grep", target, rung, who)
        if err is not None:
            errors.append(err)
            continue
        if LEVEL_RANK[rung] >= LEVEL_RANK["read"]:
            entry = catalogue.entries[target.name]
            candidates[entry.face] = (entry, rung)

    if not candidates:
        return Rows[GrepHit](ops=("grep",), errors=errors)

    deadline = Deadline.after(WALL_TIME_BUDGET)
    ordered_paths = sorted(candidates)
    if admissions or exclusions or ext or ext_not:
        probe_rows = [bare_file(path) for path in ordered_paths]
        if head_admitted:
            scope = ScopeChannel(roots=(BIN_HEAD,), arms=admissions or ("**",), arms_not=exclusions)
            gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope)
        else:
            gates = compile_gates(admissions or ("**",), exclusions, ext=ext, ext_not=ext_not)
        kept, ok = await judge_in_hand(gates, probe_rows, deadline)
        if not ok:
            errors.append(wall_truncation(_GREP_WALL_HINT))
        ordered_paths = [row.path for row in kept]
        if not ordered_paths:
            return Rows[GrepHit](ops=("grep",), errors=errors)

    texts = [(path, candidates[path][0].manual) for path in ordered_paths]

    def _run_match() -> tuple[list[Any], bool]:
        return match_texts(
            texts,
            verifier,
            invert=options.invert_match,
            before=options.before_context,
            after=options.after_context,
            mode=options.output_mode,
            cap=options.max_count,
            budget=deadline.remaining(),
        )

    if len(texts) >= MEASURE_OFFLOAD_ITEMS:
        verdicts, completed = await call_offloaded(offload_pool(), _run_match)
    else:
        verdicts, completed = _run_match()

    if not completed:
        errors.append(wall_truncation(_GREP_WALL_HINT))

    hits: list[GrepHit] = []
    for path, verdict in zip(ordered_paths, verdicts, strict=True):
        if verdict is None:
            continue
        entry, rung = candidates[path]
        hits.append(
            _grep_hit(
                entry,
                rung,
                lines=tuple(verdict.lines) if verdict.lines is not None else None,
                count=verdict.count,
                output_mode=options.output_mode,
                columns=columns,
            )
        )
    return Rows[GrepHit](ops=("grep",), rows=tuple(hits), errors=errors)


def _judge_point(
    catalogue: Catalogue,
    op: Op,
    answer: type[A],
    target: _BinTarget,
    rung: Rung,
    who: Authority,
    *,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
    version: int | None,
) -> A:
    """Enforce visibility, non-leakage, and rung rules for one path beneath ``/bin``."""
    err = _point_root_error(catalogue, op, target, rung, who)
    if err is not None:
        return refused(op, err, answer=answer)
    entry = catalogue.entries[target.name]
    if op == "versions":
        return refused("versions", classified(ErrorKind.not_found, target.face), answer=answer)
    if op == "read":
        if LEVEL_RANK[rung] < LEVEL_RANK["read"]:
            return refused("read", classified(ErrorKind.permission_denied, target.face), answer=answer)
        if version is not None:
            return refused("read", classified(ErrorKind.not_found, target.face), answer=answer)
        row = _tool_row(entry, rung, op="read", columns=columns, byte_range=byte_range)
        return as_answer(Rows[EntryRow](ops=("read",), rows=(row,)), answer)
    row = _tool_row(entry, rung, op=op, columns=columns)
    return as_answer(Rows[EntryRow](ops=(op,), rows=(row,)), answer)


def _point_root_error(
    catalogue: Catalogue,
    op: Op,
    target: _BinTarget,
    rung: Rung,
    who: Authority,
) -> ResultError | None:
    """Return the point/root refusal error for ``/bin/<name>`` (or deeper), or ``None`` when addressable."""
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[need]:
        return classified(ErrorKind.unauthenticated, target.face)
    if LEVEL_RANK[rung] < LEVEL_RANK["list"]:
        return classified(ErrorKind.not_found, target.face)
    if target.name not in catalogue.entries:
        return classified(ErrorKind.not_found, target.face)
    if target.deeper:
        return classified(ErrorKind.wrong_kind, target.face, detail="file")
    return None


def _manual_fields(
    entry: CompiledTool,
    rung: Rung,
    columns: Collection[str] | None,
    *,
    default_content: bool,
    allow_content: bool,
) -> tuple[dict[str, Any], set[str]]:
    """Build projected manual metadata (and optional content) fields for a readable tool row."""
    cols = frozenset(columns) if columns is not None else None
    available: dict[str, Any] = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(entry.manual_bytes),
        "executable": LEVEL_RANK[rung] >= LEVEL_RANK["contribute"],
    }
    fields: dict[str, Any] = {"path": entry.face, "kind": "file"}
    populated = set(BARE_FIELDS)
    if cols is None:
        fields.update(available)
        populated |= _MANUAL_META_FIELDS
        if default_content:
            fields["content"] = entry.manual
            populated.add("content")
    else:
        for field_name, value in available.items():
            if field_name in cols:
                fields[field_name] = value
                populated.add(field_name)
        if allow_content and "content" in cols:
            fields["content"] = entry.manual
            populated.add("content")
    return fields, populated


def _tool_row(
    entry: CompiledTool,
    rung: Rung,
    *,
    op: Op,
    columns: Collection[str] | None,
    byte_range: ByteRange | None = None,
) -> EntryRow:
    """Build the ``EntryRow`` for a tool at *rung*: bare at ``list``, manual facts at ``read`` or above."""
    cols = frozenset(columns) if columns is not None else None
    wants_caller = op in ("stat", "ls") and cols is not None and bool(cols & CALLER_FIELDS)
    if LEVEL_RANK[rung] < LEVEL_RANK["read"]:
        fields: dict[str, Any] = {"path": entry.face, "kind": "file"}
        populated = set(BARE_FIELDS)
        if wants_caller:
            fields["can_read"] = False
            fields["can_write"] = False
            populated |= CALLER_FIELDS
        fields["populated"] = frozenset(populated)
        return EntryRow.model_validate(fields)

    fields, populated = _manual_fields(entry, rung, cols, default_content=op == "read", allow_content=True)
    if wants_caller:
        fields["can_read"] = True
        fields["can_write"] = False
        populated |= CALLER_FIELDS
    fields["populated"] = frozenset(populated)
    row = EntryRow.model_validate(fields)
    if op == "read" and byte_range is not None:
        row = cut_row(row, byte_range, account=False, verified=False)
    return row


def _grep_hit(
    entry: CompiledTool,
    rung: Rung,
    *,
    lines: tuple[Any, ...] | None,
    count: int | None,
    output_mode: GrepOutputMode,
    columns: Collection[str] | None,
) -> GrepHit:
    """Build one ``GrepHit`` row for a matched tool manual."""
    fields, populated = _manual_fields(
        entry, rung, columns, default_content=False, allow_content=output_mode == "lines"
    )
    if lines is not None:
        fields["lines"] = lines
        populated.add("lines")
    if count is not None:
        fields["count"] = count
        populated.add("count")
    fields["populated"] = frozenset(populated)
    return GrepHit.model_validate(fields)


def _split_bin_target(path: Path) -> _BinTarget:
    """Parse a path beneath ``/bin`` into its name, face path, seam path, and deeper flag."""
    parts = path.split("/")[1:]
    assert len(parts) >= 2 and parts[0] == "bin"
    name = parts[1]
    face = Path(f"/bin/{name}")
    return _BinTarget(name=name, face=face, seam=seam_address(face), deeper=len(parts) > 2)


def _dedup_seams(seams: Iterable[Path]) -> list[Path]:
    """Return distinct seam paths preserving first-seen order."""
    ordered: list[Path] = []
    seen: set[Path] = set()
    for seam in seams:
        if seam not in seen:
            seen.add(seam)
            ordered.append(seam)
    return ordered


def _read_budget_warning(budget: ReadBudget) -> ResultError:
    """Truncation warning matching the router's wire read-byte ceiling message."""
    detail = (
        f"batch read reached the {budget.limit}-byte wire ceiling; "
        "read remaining paths in smaller batches or with range"
    )
    return classified(ErrorKind.truncated, severity=Severity.warning, detail=detail, data={"read_bytes": budget.limit})


def _row_ceiling_warning(op: Op, cap: int) -> ResultError:
    """Truncation warning matching the database listing row ceiling message."""
    return classified(
        ErrorKind.truncated,
        severity=Severity.warning,
        detail=f"{op} reached the {cap}-row ceiling; narrow the path",
    )


class _ArgumentIssue(NamedTuple):
    """One argument validation failure naming only its path and error type (never any value)."""

    loc: tuple[str | int, ...]
    err_type: str


class _CheckedArgs(NamedTuple):
    """Validated keyword arguments, optional isolated step object, and checked JSON text."""

    kwargs: dict[str, Any]
    step_arguments: dict[str, Any] | None
    checked_text: str


class _CheckFailed(NamedTuple):
    """Unexpected validator exception traceback deferred to the caller's loop for logging."""

    failed_tb: str


class _ConvertedRun(NamedTuple):
    """Normalized ``Run`` plus optional traceback deferred to the caller's loop for logging."""

    run: Run
    failed_tb: str | None = None


class _BodyOutcome(NamedTuple):
    """Result returned by a plain tool thread or async tool wrapper before final conversion."""

    converted: _ConvertedRun | None = None
    awaitable: Any = None
    value: Any = None
    failed_tb: str | None = None
    reraise_kb: KeyboardInterrupt | None = None


class _WalkFrame(NamedTuple):
    """One active container iterator on the iterative walk stack."""

    obj_id: int
    entries: Iterator[tuple[Any, Any]]
    is_dict: bool


def _walk_arguments(
    root: Mapping[str, Any],
    *,
    value_cap: int | None,
    char_cap: int | None,
) -> Literal["offload"] | _ArgumentIssue | None:
    """Walk *root* iteratively: reject bad keys/values/non-finite floats/cycles, or request offload at caps."""
    active: set[int] = set()
    values = 0
    chars = 0
    path: list[str | int] = []
    frames: list[_WalkFrame] = []

    def _enter(obj: Any) -> Literal["offload", "pushed"] | _ArgumentIssue | None:
        nonlocal values, chars
        values += 1
        if value_cap is not None and values >= value_cap:
            return "offload"
        if obj is None or isinstance(obj, (bool, int)):
            return None
        if isinstance(obj, float):
            if not math.isfinite(obj):
                return _ArgumentIssue(tuple(path), "finite_number")
            return None
        if isinstance(obj, str):
            chars += len(obj)
            if char_cap is not None and chars >= char_cap:
                return "offload"
            return None
        if isinstance(obj, dict):
            if value_cap is not None and values + len(obj) >= value_cap:
                return "offload"
            obj_id = id(obj)
            if obj_id in active:
                return _ArgumentIssue(tuple(path), "circular_reference")
            active.add(obj_id)
            frames.append(_WalkFrame(obj_id, iter(obj.items()), is_dict=True))
            return "pushed"
        if isinstance(obj, list):
            if value_cap is not None and values + len(obj) >= value_cap:
                return "offload"
            obj_id = id(obj)
            if obj_id in active:
                return _ArgumentIssue(tuple(path), "circular_reference")
            active.add(obj_id)
            frames.append(_WalkFrame(obj_id, iter(enumerate(obj)), is_dict=False))
            return "pushed"
        return _ArgumentIssue(tuple(path), "value_type")

    first = _enter(root)
    if first != "pushed":
        return first
    while frames:
        frame = frames[-1]
        try:
            key, val = next(frame.entries)
        except StopIteration:
            frames.pop()
            active.discard(frame.obj_id)
            if path:
                path.pop()
            continue
        if frame.is_dict:
            if not isinstance(key, str):
                return _ArgumentIssue(tuple(path), "key_type")
            chars += len(key)
            if char_cap is not None and chars >= char_cap:
                return "offload"
        path.append(key)
        step = _enter(val)
        if step == "pushed":
            continue
        if step is not None:
            return step
        path.pop()
    return None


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
            bad = _walk_arguments(arguments, value_cap=None, char_cap=None)
            if isinstance(bad, _ArgumentIssue):
                return _invalid_arguments_run(entry.name, face, (bad,), option_labels=option_labels)
        try:
            checked_text = json.dumps(arguments, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
            text_bytes = len(checked_text.encode("utf-8"))
        except (ValueError, RecursionError, UnicodeEncodeError):
            return _invalid_arguments_run(entry.name, face, (_ArgumentIssue((), "json_invalid"),))
        if text_bytes > TOOL_INPUT_BYTES:
            return _input_budget_run(entry.name, face)
    else:
        checked_text = raw_text
        try:
            parsed_json_obj = pydantic_core.from_json(checked_text, allow_inf_nan=False)
        except ValueError:
            try:
                loose = pydantic_core.from_json(checked_text, allow_inf_nan=True)
            except ValueError:
                loose = None
            if isinstance(loose, dict):
                issue = _walk_arguments(loose, value_cap=None, char_cap=None)
                if isinstance(issue, _ArgumentIssue):
                    return _invalid_arguments_run(entry.name, face, (issue,))

    try:
        validated = entry.input_model.model_validate_json(checked_text, strict=True)
    except ValidationError as exc:
        issues = tuple(
            _ArgumentIssue(err["loc"], err["type"])
            for err in exc.errors(include_url=False, include_context=False, include_input=False)
        )
        return _invalid_arguments_run(entry.name, face, issues, option_labels=option_labels)
    except ToolError as exc:
        converted = _tool_error_run(entry.name, face, str(exc))
        if converted.failed_tb is not None:
            return _CheckFailed(converted.failed_tb)
        return converted.run
    except KeyboardInterrupt:
        if threading.current_thread() is threading.main_thread():
            raise
        return _CheckFailed(traceback.format_exc())
    except BaseException:
        return _CheckFailed(traceback.format_exc())

    kwargs = {field_name: getattr(validated, field_name) for field_name in validated.model_fields_set}
    if not build_step_object:
        step_obj = None
    elif isinstance(parsed_json_obj, dict):
        step_obj = parsed_json_obj
    else:
        step_obj = pydantic_core.from_json(checked_text, allow_inf_nan=False)
    return _CheckedArgs(kwargs=kwargs, step_arguments=step_obj, checked_text=checked_text)


def _run_plain_body(entry: CompiledTool, face: Path, kwargs: Mapping[str, Any]) -> _BodyOutcome:
    """Invoke a plain tool function on its own thread and convert non-awaitable returns right there."""
    try:
        returned = entry.descriptor.function(**kwargs)
    except ToolError as exc:
        return _BodyOutcome(converted=_tool_error_run(entry.name, face, str(exc)))
    except BaseException:
        return _BodyOutcome(failed_tb=traceback.format_exc())
    if inspect.isawaitable(returned):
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
) -> Run:
    """Await an async tool body (or returned awaitable) under *deadline* and convert its return value."""
    remaining = deadline.remaining()
    if remaining is not None and remaining <= 0:
        if inspect.iscoroutine(awaitable):
            awaitable.close()
        return _timeout_run(entry.name, face)

    async def _run_coro() -> _BodyOutcome:
        try:
            target = awaitable if awaitable is not None else entry.descriptor.function(**kwargs)
            value = await target
        except asyncio.CancelledError:
            raise
        except KeyboardInterrupt as exc:
            if threading.current_thread() is threading.main_thread():
                return _BodyOutcome(reraise_kb=exc)
            return _BodyOutcome(failed_tb=traceback.format_exc())
        except ToolError as exc:
            return _BodyOutcome(converted=_tool_error_run(entry.name, face, str(exc)))
        except BaseException:
            return _BodyOutcome(failed_tb=traceback.format_exc())
        return _BodyOutcome(value=value)

    task = asyncio.create_task(_run_coro())
    try:
        _done, pending = await asyncio.wait({task}, timeout=remaining)
    except asyncio.CancelledError:
        left_tasks.track(task, entry.name)
        task.cancel()
        raise
    if task in pending:
        left_tasks.track(task, entry.name)
        task.cancel()
        return _timeout_run(entry.name, face)
    if task.cancelled():
        _tools_log.error("tool %s failed: body raised CancelledError", entry.name)
        return _tool_failed_run(entry.name)

    async_out = task.result()
    if async_out.reraise_kb is not None:
        raise async_out.reraise_kb
    if async_out.failed_tb is not None:
        _tools_log.error("tool %s failed:\n%s", entry.name, async_out.failed_tb)
        return _tool_failed_run(entry.name)
    if async_out.converted is not None:
        if async_out.converted.failed_tb is not None:
            _tools_log.error("tool %s return conversion failed:\n%s", entry.name, async_out.converted.failed_tb)
        return async_out.converted.run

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
            )
        except TimeoutError:
            return _timeout_run(entry.name, face)
    else:
        converted = _convert_return_to_run(entry.name, face, value)
    if converted.failed_tb is not None:
        _tools_log.error("tool %s return conversion failed:\n%s", entry.name, converted.failed_tb)
    return converted.run


def _needs_conversion_offload(value: Any, *, value_cap: int, char_cap: int) -> bool:
    """Count values and string/bytes lengths in an async tool's return to decide whether to convert off-loop."""
    values = 0
    chars = 0
    seen: set[int] = set()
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
        obj_id = id(obj)
        if obj_id in seen:
            continue
        seen.add(obj_id)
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
            exit_code = value.exit_code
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
        return _ConvertedRun(_tool_failed_run(tool_name), failed_tb=traceback.format_exc())

    if len(stdout_bytes) + len(stderr_bytes) > TOOL_OUTPUT_BYTES:
        detail = f"{tool_name}: tool ran, but its output exceeded {TOOL_OUTPUT_BYTES} bytes and was dropped"
        return _ConvertedRun(run_of(refused("exec", classified(ErrorKind.budget_exhausted, face, detail=detail))))

    return _ConvertedRun(
        Run(
            ops=("exec",),
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            exit_code=exit_code,
            errors=warnings,
        )
    )


def _invalid_arguments_run(
    tool_name: str,
    face: Path,
    issues: Sequence[_ArgumentIssue],
    *,
    option_labels: Mapping[str, str] | None = None,
) -> Run:
    """Build a status-2 ``Run`` naming only the tool, each argument path (and option on word calls), and error type."""
    lines: list[str] = []
    for issue in issues:
        loc_str = ".".join(str(part) for part in issue.loc)
        opt = option_labels.get(issue.loc[0]) if option_labels and issue.loc and isinstance(issue.loc[0], str) else None
        if loc_str and opt is not None:
            lines.append(f"{tool_name}: {loc_str} ({opt}): {issue.err_type}")
        elif loc_str:
            lines.append(f"{tool_name}: {loc_str}: {issue.err_type}")
        else:
            lines.append(f"{tool_name}: {issue.err_type}")
    stderr = "\n".join(lines) + "\n"
    detail = "; ".join(lines)
    return Run(
        ops=("exec",),
        errors=[classified(ErrorKind.invalid, face, detail=detail)],
        stdout="",
        stderr=stderr,
        exit_code=2,
    )


def _total_words_bytes(words: Sequence[str]) -> int | None:
    """Return total UTF-8 byte length of *words*, or ``None`` if any word contains a lone surrogate."""
    total = 0
    for word in words:
        try:
            total += len(word.encode("utf-8"))
        except UnicodeEncodeError:
            return None
    return total


def _input_budget_run(tool_name: str, face: Path) -> Run:
    """Build a status-137 ``Run`` refusing a call whose input exceeded ``TOOL_INPUT_BYTES``."""
    detail = f"{tool_name}: input exceeds {TOOL_INPUT_BYTES} bytes"
    return run_of(refused("exec", classified(ErrorKind.budget_exhausted, face, detail=detail)))


def _bind_refusal_run(face: Path, refusal: BindRefusal) -> Run:
    """Convert a pure :class:`BindRefusal` into a status-2 ``vfs.invalid`` ``Run``."""
    return Run(
        ops=("exec",),
        errors=[classified(ErrorKind.invalid, face, detail=refusal.reason)],
        stdout="",
        stderr=refusal.stderr,
        exit_code=2,
    )


def _bind_stdin_value(
    entry: CompiledTool,
    face: Path,
    target: PropertyBinding,
    stdin: bytes,
    total_brought: int,
) -> tuple[Any, int] | Run:
    """Decode connected *stdin* bytes for *target* while enforcing ``TOOL_INPUT_BYTES``."""
    kind = target.stdin_kind
    assert kind is not None
    label = target.display_option or target.name

    if kind == "base64":
        encoded_len = ((len(stdin) + 2) // 3) * 4
        if total_brought + encoded_len > TOOL_INPUT_BYTES:
            return _input_budget_run(entry.name, face)
        return base64.b64encode(stdin).decode("ascii"), total_brought + encoded_len

    if total_brought + len(stdin) > TOOL_INPUT_BYTES:
        return _input_budget_run(entry.name, face)
    try:
        text = stdin.decode("utf-8")
    except UnicodeDecodeError:
        return _bind_refusal_run(face, entry.binding.format_refusal(f"standard input for {label} is not valid UTF-8"))

    new_total = total_brought + len(stdin)
    if kind == "string":
        return text, new_total
    if stdin == b"":
        return ([] if kind == "array" else {}), new_total
    try:
        parsed = pydantic_core.from_json(text, allow_inf_nan=False)
    except ValueError:
        return _bind_refusal_run(face, entry.binding.format_refusal(f"standard input for {label} is not valid JSON"))
    if kind == "array" and not isinstance(parsed, list):
        return _bind_refusal_run(face, entry.binding.format_refusal(f"standard input for {label} expects a JSON array"))
    if kind == "object" and not isinstance(parsed, dict):
        return _bind_refusal_run(
            face, entry.binding.format_refusal(f"standard input for {label} expects a JSON object")
        )
    return parsed, new_total


async def _read_at_path(
    entry: CompiledTool,
    face: Path,
    req: FileReadRequest,
    cwd: Path,
    total_brought: int,
    runtime: ToolExecRuntime,
) -> tuple[str, int] | Run:
    """Resolve one ``@path`` via public ``stat`` and bounded ranged ``read`` as the caller."""
    target_path = absolute_from_cwd(str(cwd), req.raw_path)
    stat_res = await runtime.stat_file(target_path)
    if not stat_res.success or not stat_res.rows:
        return _refused_file_run(entry.name, req.option_label, stat_res)

    stat_row = stat_res.rows[0]
    left = TOOL_INPUT_BYTES - total_brought
    raw_limit = (left // 4) * 3 if req.as_base64 else left
    if stat_row.size_bytes is not None and stat_row.size_bytes > raw_limit:
        return _input_budget_run(entry.name, face)

    col = "data" if stat_row.source == "bytes" else "content"
    read_res = await runtime.read_file(target_path, ByteRange(0, raw_limit + 1), frozenset({col}))
    if not read_res.success or not read_res.rows:
        return _refused_file_run(entry.name, req.option_label, read_res)

    read_row = read_res.rows[0]
    if col == "content" and read_row.content is not None:
        raw_bytes = read_row.content.encode("utf-8")
        text_val: str | None = read_row.content
    elif col == "data" and read_row.data is not None:
        raw_bytes = read_row.data
        text_val = None
    elif read_res.errors:
        return _refused_file_run(entry.name, req.option_label, read_res)
    else:
        return Run(
            ops=("exec",),
            errors=[classified(ErrorKind.unavailable, face, detail="file body unavailable after stat")],
            stdout="",
            stderr=f"{entry.name}: {req.option_label}: file body unavailable after stat\n",
            exit_code=1,
        )

    if len(raw_bytes) > raw_limit:
        return _input_budget_run(entry.name, face)

    if req.as_base64:
        encoded = base64.b64encode(raw_bytes).decode("ascii")
        return encoded, total_brought + len(encoded)
    if text_val is not None:
        return text_val, total_brought + len(raw_bytes)
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return _bind_refusal_run(
            face, entry.binding.format_refusal(f"option {req.option_label} file is not valid UTF-8")
        )
    return decoded, total_brought + len(raw_bytes)


def _refused_file_run(tool_name: str, option_label: str, answer: Rows[EntryRow]) -> Run:
    """Propagate a refused ``stat``/``read`` error on ``@path`` with exit status 1 and original errors."""
    errors = list(answer.errors) or [classified(ErrorKind.unavailable, detail="file read failed")]
    first_msg = errors[0].message
    return Run(
        ops=("exec",),
        errors=errors,
        stdout="",
        stderr=f"{tool_name}: {option_label}: {first_msg}\n",
        exit_code=1,
    )


def _timeout_run(tool_name: str, face: Path) -> Run:
    """Build a status-124 timeout ``Run`` stating that the tool may still be running."""
    detail = f"{tool_name}: deadline passed; the tool may still be running"
    return run_of(refused("exec", classified(ErrorKind.timeout, face, detail=detail)))


def _tool_error_run(tool_name: str, face: Path, message: str) -> _ConvertedRun:
    """Build a status-1 ``Run`` for a tool's domain ``ToolError`` bounded by ``TOOL_OUTPUT_BYTES``."""
    stderr = message if message.endswith("\n") else f"{message}\n"
    try:
        stderr_bytes = stderr.encode("utf-8")
    except UnicodeEncodeError:
        return _ConvertedRun(_tool_failed_run(tool_name), failed_tb=traceback.format_exc())
    if len(stderr_bytes) > TOOL_OUTPUT_BYTES:
        detail = f"{tool_name}: tool ran, but its output exceeded {TOOL_OUTPUT_BYTES} bytes and was dropped"
        return _ConvertedRun(run_of(refused("exec", classified(ErrorKind.budget_exhausted, face, detail=detail))))
    return _ConvertedRun(Run(ops=("exec",), stdout="", stderr=stderr, exit_code=1))


def _tool_failed_run(tool_name: str) -> Run:
    """Build a status-1 ``Run`` for an unexpected tool failure without revealing internals."""
    return Run(ops=("exec",), stdout="", stderr=f"{tool_name}: tool failed\n", exit_code=1)
