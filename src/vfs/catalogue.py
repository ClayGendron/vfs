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
import contextvars
import functools
import inspect
import json
import threading
import traceback
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, is_dataclass
from dataclasses import field as dataclass_field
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
from vfs.chain import judge_in_hand
from vfs.deadline import (
    WALL_TIME_BUDGET,
    Deadline,
    current_exec_depth,
    current_read_budget,
    current_row_ceiling,
    exec_depth,
)
from vfs.listing import gather_settled
from vfs.manual_search import (
    SEARCH_WALL_HINT,
    HeadSearch,
    IndexCell,
    ManualFacts,
    ManualVectors,
    manual_facts,
    rank_manuals,
    term_index,
)
from vfs.models import EntryRow, GrepHit
from vfs.models.entry import CALLER_FIELDS
from vfs.models.version import measure_text
from vfs.offload import (
    MEASURE_OFFLOAD_ITEMS,
    ToolPlaces,
    call_offloaded,
    forwarded_tool_place,
    held_tool_place,
    offload_pool,
    run_in_tool_thread,
    wall_truncation,
)
from vfs.ops import VERB_RUNGS, ByteRange, GrepOutputMode, Op, Rung
from vfs.paths import ObjectKind, Path, seam_address, view_name
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, compile_verifier, match_texts
from vfs.results import (
    ErrorKind,
    Graph,
    Outcome,
    Ranking,
    ResultError,
    Rows,
    Run,
    Severity,
    Versions,
    as_answer,
    classified,
    refused,
)
from vfs.results.execution import ExecStreams, run_of, writes_from_run
from vfs.shell.manuals import manual as shell_word_manual
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.protocol import StoredTool, ToolText
from vfs.storage.slicing import cut_row
from vfs.tool_context import build_tool_context
from vfs.tool_input import (
    TOOL_CHECK_OFFLOAD_BYTES,
    TOOL_CHECK_OFFLOAD_VALUES,
    TOOL_INPUT_BYTES,
    TOOL_OUTPUT_BYTES,
    ArgumentIssue,
    bind_refusal_run,
    input_budget_run,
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
    BARE_FIELDS,
    WALL_NARROW_HINT,
    GrepViewOptions,
    answer_view_batch,
    answer_view_fanout,
    answer_view_read,
    ask_rungs,
    bare_directory,
    bare_file,
    dedup_seams,
    read_budget_warning,
    root_rights_mode,
    row_ceiling_warning,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Coroutine, Iterable, Mapping, Sequence
    from typing import TypeAlias

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.listing import PathFilters
    from vfs.mcp_servers.snapshot import ServerSnapshot
    from vfs.mounts import Mount
    from vfs.offload import PlaceBorrow
    from vfs.results import A
    from vfs.tool_context import ToolContextLifecycle, VerbHost
    from vfs.tool_input import ReadFile, StatFile

    AnonCheck: TypeAlias = Callable[[Sequence[Path]], Coroutine[Any, Any, list[ResultError] | None]]
    ExecAdmit: TypeAlias = Callable[[Mapping[str, object]], Coroutine[Any, Any, Run | None]]
    WordRun: TypeAlias = Callable[
        ["ShippedWord", tuple[str, ...], bytes | None, Path, Mapping[str, str] | None],
        Coroutine[Any, Any, ExecStreams],
    ]

# Face and seam addresses of the /bin view head.
BIN_HEAD: Final = Path("/bin")
BIN_SEAM_HEAD: Final = seam_address(BIN_HEAD)

# Minimum slice width for the first rights question of a paged /bin listing.
CATALOGUE_SLICE: Final = 256

_tools_log: Final = TOOLS_LOGGER

# Read-rung manual metadata fields (never content, data, or stored history fields).
_MANUAL_META_FIELDS: Final[frozenset[str]] = frozenset({"source", "mime_type", "size_bytes", "executable"})

# Guidance on grep wall-time truncation over manuals.
_GREP_WALL_HINT: Final = "narrow the pattern or add globs to match fewer tool manuals"

# Return kinds an async tool's conversion writes in a bounded number of characters, counted as one value each.
_FIXED_SIZE_RETURNS: Final = (date, time, timedelta, UUID)


class _BinTarget(NamedTuple):
    """Parsed address beneath ``/bin`` with its tool name, face path, seam path, and depth flag."""

    name: str
    face: Path
    seam: Path
    deeper: bool


# ---------------------------------------------------------------------------
# Immutable catalogue snapshot
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShippedWord:
    """A command word vfs ships in ``/bin``: its name, its face and seam addresses, and its manual.

    It is listed and read as a host's tool is, and ``exec`` of its path runs the shell's own word. Every
    caller but the system holds the rung the root storage answers at its seam, as for a host's tool.
    """

    name: str
    face: Path
    seam: Path
    manual: str
    manual_bytes: bytes
    facts: ManualFacts
    content_hash: str


@dataclass(frozen=True, slots=True)
class Catalogue:
    """Immutable snapshot of the entries of ``/bin``, the words vfs ships and the host's tools, ordered by path."""

    entries: Mapping[str, CompiledTool | ShippedWord]
    names: tuple[str, ...]
    paths: tuple[Path, ...]
    tool_names: tuple[str, ...] = ()
    search_index: IndexCell = dataclass_field(default_factory=IndexCell, compare=False, repr=False)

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
    """The catalogue of a file system no host added a tool to: every word vfs ships, read from the shell's tables."""
    entries: dict[str, CompiledTool | ShippedWord] = {}
    for name in shipped_words():
        face = Path(f"/bin/{name}")
        text = shell_word_manual(name) or ""
        encoded = text.encode("utf-8")
        digest = measure_text(text).content_hash
        entries[name] = ShippedWord(name, face, seam_address(face), text, encoded, manual_facts(text), digest)
    names = tuple(entries)
    paths = tuple(entries[name].face for name in names)
    return Catalogue(entries=MappingProxyType(entries), names=names, paths=paths)


class StartPlan(NamedTuple):
    """What a start writes, and the paths its warning names: unmarked files it writes over, directories it skips."""

    texts: tuple[ToolText, ...]
    over_scripts: tuple[str, ...]
    directories: tuple[str, ...]


def differing(catalogue: Catalogue, stored: Mapping[str, StoredTool]) -> StartPlan:
    """The entries of *catalogue* that differ from what *stored* holds at their paths, in path order.

    An entry differs where no live row stands at its path, or where the row's hash, executable bit
    or mark is not the entry's. A directory at an entry's path is skipped and named; an unmarked
    file there is written over and named. A stored path the catalogue does not hold is left.
    """
    texts: list[ToolText] = []
    over_scripts: list[str] = []
    directories: list[str] = []
    for name in catalogue.names:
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


def catalogue_pending(catalogue: Catalogue) -> dict[str, str]:
    """Every region text, the texts a manual's vector is made from, of *catalogue*'s manuals, by its key."""
    return {entry.facts.key: entry.facts.region for entry in catalogue.entries.values()}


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
                errors.append(row_ceiling_warning("glob", cap))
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
        check = await tool_rungs(mount, (BIN_SEAM_HEAD,) if who.is_anonymous else (), who)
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
    rungs = await tool_rungs(mount, (parsed.seam,), who)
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
                if who.is_anonymous or (op in ("ls", "tree") and catalogue.tool_names):
                    yield BIN_SEAM_HEAD
                if op in ("ls", "tree"):
                    for name in catalogue.names:
                        yield catalogue.entries[name].seam
            else:
                yield _split_bin_target(target).seam

    rungs = await tool_rungs(mount, dedup_seams(_batch_seams()), who)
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
                    errors.append(read_budget_warning(budget.limit))
                    break
            if row_cap is not None and len(rows) >= row_cap:
                row_capped = True
                break
            rows.append(row)

    if row_capped and row_cap is not None:
        errors.append(row_ceiling_warning(op, row_cap))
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
    """Answer a scoped ``glob`` or ``grep`` aimed at ``/bin`` or beneath it; :func:`answer_bin_search` ranks."""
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
    assert op == "grep" and grep_options is not None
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


async def answer_bin_search(
    catalogue: Catalogue,
    mount: Mount,
    roots: Sequence[Path],
    *,
    above: bool,
    who: Authority,
    filters: PathFilters,
    search: HeadSearch,
    vectors: ManualVectors | None,
) -> Ranking:
    """Rank the manuals of ``/bin`` the caller may read, for a search rooted at *roots* or, where *above*, above.

    The search's filters are judged at each entry's whole path first, and an entry they leave out is asked
    nothing. Then one ``rungs_at`` asks the caller's rung at every entry left and at each named root; a
    named caller holds every shipped word and is asked nothing for one. An entry below ``read`` is no
    document of the ranking. A question that fails or raises answers its errors.
    """
    admissions, exclusions, ext, ext_not, _fold = filters
    head_named = BIN_HEAD in roots
    point_targets = [_split_bin_target(root) for root in roots if root != BIN_HEAD]
    chosen = list(catalogue.names) if above or head_named else []
    chosen.extend(target.name for target in point_targets if target.name in catalogue.entries and not target.deeper)
    chosen = list(dict.fromkeys(chosen))
    errors: list[ResultError] = []
    if chosen and (admissions or exclusions or ext or ext_not):
        gates = compile_gates(admissions or ("**",), exclusions, ext=ext, ext_not=ext_not)
        bare = [bare_file(catalogue.entries[name].face) for name in chosen]
        kept, completed = await judge_in_hand(gates, bare, Deadline.after(WALL_TIME_BUDGET))
        if not completed:
            errors.append(wall_truncation(SEARCH_WALL_HINT))
        names_kept = {row.path.name for row in kept}
        chosen = [name for name in chosen if name in names_kept]
    seams = [
        *([BIN_SEAM_HEAD] if head_named and who.is_anonymous else []),
        *(target.seam for target in point_targets),
        *(catalogue.entries[name].seam for name in chosen),
    ]
    try:
        rungs = await tool_rungs(mount, dedup_seams(seams), who)
    except Exception as exc:
        rungs = [
            classified(ErrorKind.unavailable, BIN_HEAD, detail=f"the rights question failed: {type(exc).__name__}")
        ]
    if isinstance(rungs, list):
        return refused("search", *rungs, answer=Ranking)
    if head_named and who.is_anonymous and LEVEL_RANK[rungs[BIN_SEAM_HEAD]] < LEVEL_RANK["read"]:
        errors.append(classified(ErrorKind.unauthenticated, BIN_HEAD))
        if not above:
            chosen = [target.name for target in point_targets if target.name in chosen]
    for target in point_targets:
        if (err := _point_root_error(catalogue, "search", target, rungs[target.seam], who)) is not None:
            errors.append(err)
            chosen = [name for name in chosen if name != target.name or above or head_named]
    index = await term_index(catalogue.search_index, partial(_catalogue_manuals, catalogue))
    readable = {
        index.positions[entry.face]: LEVEL_RANK[rung] >= LEVEL_RANK[VERB_RUNGS["exec"].primary]
        for name in chosen
        if LEVEL_RANK[rung := rungs[(entry := catalogue.entries[name]).seam]] >= LEVEL_RANK["read"]
    }
    if vectors is not None:
        vectors.keep_for(index)
    return await rank_manuals(
        index, readable, search, vectors=vectors, pending=partial(catalogue_pending, catalogue), errors=errors
    )


# ---------------------------------------------------------------------------
# Tool execution through exec /bin/<name>
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ToolExecRuntime:
    """Kernel-owned execution runtime passed into :func:`answer_bin_exec`."""

    fs: VerbHost
    places: ToolPlaces
    left_tasks: LeftToolTasks
    default_deadline_ms: int
    hop_budget: int
    has_exec_policy: Callable[[], bool]
    admit_exec: ExecAdmit
    stat_file: StatFile
    read_file: ReadFile
    run_word: WordRun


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
    places: ToolPlaces | None = None,
    default_deadline_ms: int = 30_000,
) -> bool:
    """Prove mask and ``read`` at ``/bin/<name>`` first and return whether *words* accept connected stdin."""
    if full == BIN_HEAD or "exec" in mount.deny_ops:
        return False
    parsed = _split_bin_target(full)
    if parsed.deeper:
        return False
    rungs = await tool_rungs(mount, (parsed.seam,), who)
    if isinstance(rungs, list):
        return False
    if LEVEL_RANK[rungs[parsed.seam]] < LEVEL_RANK[VERB_RUNGS["exec"].primary]:
        return False
    entry = catalogue.entries.get(parsed.name)
    if entry is None:
        return False
    if isinstance(entry, ShippedWord):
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
    catalogue: Catalogue,
    mount: Mount,
    full: Path,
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
    """Execute a registered host tool or a word vfs ships at ``/bin/<name>`` (or print its manual on ``--help``)."""
    parsed = _split_bin_target(full)
    is_help = bool(words) and words[0] == "--help" and arguments is None
    required_rung = VERB_RUNGS["exec"].primary

    rungs = await tool_rungs(mount, (parsed.seam,), who)
    if isinstance(rungs, list):
        return _streams_of(run_of(refused("exec", *rungs)))
    rung = rungs[parsed.seam]
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[required_rung]:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.unauthenticated, parsed.face))))
    if LEVEL_RANK[rung] < LEVEL_RANK["list"] or parsed.name not in catalogue.entries:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.not_found, parsed.face))))
    if parsed.deeper:
        return _streams_of(run_of(refused("exec", classified(ErrorKind.wrong_kind, parsed.face, detail="file"))))
    if LEVEL_RANK[rung] < LEVEL_RANK[required_rung]:
        detail = f"requires {required_rung}"
        return _streams_of(run_of(refused("exec", classified(ErrorKind.permission_denied, parsed.face, detail=detail))))

    found = catalogue.entries[parsed.name]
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
                bind_refusal_run(parsed.face, entry.binding.format_refusal("standard input was not read"))
            )
        if runtime.has_exec_policy():
            help_call = {
                **call_template,
                "path": str(parsed.face),
                "args": ("--help",),
                "arguments": None,
                "stdin": None,
            }
            if (denied := await runtime.admit_exec(help_call)) is not None:
                return _streams_of(run_of(denied))
        return _streams_of(Run(ops=("exec",), stdout=entry.manual, stderr="", exit_code=0))

    if current_exec_depth() >= runtime.hop_budget:
        detail = f"{entry.name}: exec depth exceeds {runtime.hop_budget}"
        return _streams_of(run_of(refused("exec", classified(ErrorKind.budget_exhausted, parsed.face, detail=detail))))

    with exec_depth():
        tool_deadline = entry.descriptor.deadline
        timeout_seconds = tool_deadline if tool_deadline is not None else runtime.default_deadline_ms / 1000.0
        prepared = await prepare_call_input(
            entry.binding,
            parsed.face,
            words=words,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            input_budget=TOOL_INPUT_BYTES,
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
            offload_check = text_bytes >= TOOL_CHECK_OFFLOAD_BYTES
        else:
            assert checked_arguments is not None
            walk = walk_arguments(
                checked_arguments, value_cap=TOOL_CHECK_OFFLOAD_VALUES, char_cap=TOOL_CHECK_OFFLOAD_BYTES
            )
            if walk == "offload":
                offload_check = True
            elif walk is not None:
                return _streams_of(
                    _invalid_arguments_run(entry.name, parsed.face, (walk,), option_labels=option_labels)
                )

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
            if deadline is None:
                deadline = Deadline.after(timeout_seconds)
            try:
                checked = await run_in_tool_thread(
                    runtime.places, _check_work, deadline, logger=_tools_log, name=entry.name
                )
            except TimeoutError as exc:
                return _streams_of(timeout_run(entry.name, parsed.face, exc))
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
                "path": str(parsed.face),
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
                with forwarded_tool_place(runtime.places) as place_hop:
                    call_ctx = contextvars.copy_context()
            else:
                with held_tool_place(runtime.places) as place_borrow:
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
                try:
                    plain_out = await run_in_tool_thread(
                        runtime.places,
                        partial(_run_plain_body, entry, parsed.face, body_kwargs, on_plain_done),
                        deadline,
                        logger=_tools_log,
                        on_drop=_drop_plain_outcome,
                        lends=place_borrow,
                        name=entry.name,
                    )
                except TimeoutError as exc:
                    return _streams_of(timeout_run(entry.name, parsed.face, exc))
                finally:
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

            return await _run_async_and_convert(
                entry,
                parsed.face,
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
        groups.append([(entry.seam, entry.face) for entry in tools])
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
    """The words vfs ships that *who* holds at ``read`` on *mount*, by one rights question of them all.

    Every caller, named or not, is asked one ``rungs_at`` of every shipped path, each word judged at its
    own path, and a question that fails answers its errors. A root that keeps no grants asks nothing.
    """
    shipped = shipped_catalogue()
    words = [shipped.entries[name] for name in shipped.names]
    rungs = await tool_rungs(mount, [word.seam for word in words], who)
    if isinstance(rungs, list):
        return rungs
    need = LEVEL_RANK[VERB_RUNGS["exec"].primary]
    return frozenset(word.name for word in words if LEVEL_RANK[rungs[word.seam]] >= need)


async def tool_rungs(mount: Mount, seam_paths: Sequence[Path], who: Authority) -> dict[Path, Rung] | list[ResultError]:
    """The rung *who* holds at each seam path on the root *mount*, via ``rungs_at``, or classified errors.

    Every caller is asked of every path, a word vfs ships judged as a host's tool is.
    """
    return await ask_rungs(mount.storage, mount.path, mount.declared_caps, seam_paths, who)


def tool_stat_row(catalogue: Catalogue, seam: Path, rung: Rung, columns: Collection[str] | None) -> EntryRow | None:
    """The row ``stat`` answers for the tool at *seam* by *rung*; ``None`` where no tool stands there or it is hidden.

    At ``read`` or above it is the manual's row, with the *columns* named; at ``list`` it is a bare row.
    """
    entry = catalogue.entries.get(seam.rsplit("/", 1)[-1])
    if entry is None or entry.seam != seam or LEVEL_RANK[rung] < LEVEL_RANK["list"]:
        return None
    return _tool_row(entry, rung, op="stat", columns=columns)


# ---------------------------------------------------------------------------
# Internal helpers — rights, listings, glob, grep, row projection, and exec
# ---------------------------------------------------------------------------


def _root_rights_mode(mount: Mount) -> Literal["rungs_at", "no_grants", "unreadable_grants"]:
    """Classify *mount* for tool rights: queryable via ``rungs_at``, grantless, or opaque grants."""
    return root_rights_mode(mount.storage, mount.declared_caps)


async def _answer_traverse(mount: Mount, paths: Sequence[Path], who: Authority) -> Graph:
    """Answer ``traverse`` on ``/bin`` paths: empty graph, checking storage capability and anonymous posture."""
    seam_paths = (
        dedup_seams(BIN_SEAM_HEAD if target == BIN_HEAD else _split_bin_target(target).seam for target in paths)
        if who.is_anonymous
        else ()
    )
    rungs = await tool_rungs(mount, seam_paths, who)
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
    need_head = who.is_anonymous or bool(catalogue.tool_names)
    seams1 = ([BIN_SEAM_HEAD] if need_head else []) + [catalogue.entries[name].seam for name in slice1]
    rungs1 = await tool_rungs(mount, seams1, who)
    if isinstance(rungs1, list):
        return refused(op, *rungs1)
    if who.is_anonymous and LEVEL_RANK[rungs1[BIN_SEAM_HEAD]] < LEVEL_RANK["list"]:
        return refused(op, classified(ErrorKind.unauthenticated, BIN_HEAD))

    visible: list[tuple[CompiledTool | ShippedWord, Rung]] = [
        (entry, rung)
        for name in slice1
        if LEVEL_RANK[(rung := rungs1[(entry := catalogue.entries[name]).seam])] >= LEVEL_RANK["list"]
    ]
    if limit is not None and len(visible) < limit + 1 and rest:
        rungs2 = await tool_rungs(mount, [catalogue.entries[name].seam for name in rest], who)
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
            errors.append(row_ceiling_warning(op, cap))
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
        if has_head and (who.is_anonymous or bool(catalogue.tool_names)):
            yield BIN_SEAM_HEAD
        for target in point_targets:
            yield target.seam
        for name in slice1:
            yield catalogue.entries[name].seam

    rungs = await tool_rungs(mount, dedup_seams(_glob_seams()), who)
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
            rungs2 = await tool_rungs(mount, [catalogue.entries[name].seam for name in rest], who)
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
            errors.append(row_ceiling_warning("glob", cap))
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

    rungs = await tool_rungs(mount, dedup_seams(_grep_seams()), who)
    if isinstance(rungs, list):
        return refused("grep", *rungs)

    errors: list[ResultError] = []
    candidates: dict[Path, tuple[CompiledTool | ShippedWord, Rung]] = {}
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
    entry: CompiledTool | ShippedWord,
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
        "executable": LEVEL_RANK[rung] >= LEVEL_RANK[VERB_RUNGS["exec"].primary],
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
    entry: CompiledTool | ShippedWord,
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
    entry: CompiledTool | ShippedWord,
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


def _catalogue_manuals(catalogue: Catalogue) -> tuple[tuple[Path, ...], tuple[ManualFacts, ...]]:
    """The paths of every entry of *catalogue* and their manuals' facts, in path order."""
    return catalogue.paths, tuple(catalogue.entries[name].facts for name in catalogue.names)


def _split_bin_target(path: Path) -> _BinTarget:
    """Parse a path beneath ``/bin`` into its name, face path, seam path, and deeper flag."""
    parts = path.split("/")[1:]
    assert len(parts) >= 2 and parts[0] == "bin"
    name = parts[1]
    face = Path(f"/bin/{name}")
    return _BinTarget(name=name, face=face, seam=seam_address(face), deeper=len(parts) > 2)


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
    """Print a shipped word's manual on ``--help``, or run the word with *words* in one machine, after the policies."""
    if arguments is not None:
        detail = "a shell word takes words"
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
            bad = walk_arguments(arguments, value_cap=None, char_cap=None)
            if isinstance(bad, ArgumentIssue):
                return _invalid_arguments_run(entry.name, face, (bad,), option_labels=option_labels)
        try:
            checked_text = json.dumps(arguments, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
            text_bytes = len(checked_text.encode("utf-8"))
        except (ValueError, RecursionError, UnicodeEncodeError):
            return _invalid_arguments_run(entry.name, face, (ArgumentIssue((), "json_invalid"),))
        if text_bytes > TOOL_INPUT_BYTES:
            return input_budget_run(entry.name, face, TOOL_INPUT_BYTES)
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
                issue = walk_arguments(loose, value_cap=None, char_cap=None)
                if isinstance(issue, ArgumentIssue):
                    return _invalid_arguments_run(entry.name, face, (issue,))

    try:
        validated = entry.input_model.model_validate_json(checked_text, strict=True)
    except ValidationError as exc:
        issues = tuple(
            ArgumentIssue(err["loc"], err["type"])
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
        return _CheckFailed(_format_safe_traceback())
    except BaseException:
        return _CheckFailed(_format_safe_traceback())

    kwargs = {field_name: getattr(validated, field_name) for field_name in validated.model_fields_set}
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
        return _BodyOutcome(converted=_tool_error_run(entry.name, face, str(exc)))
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
            return _BodyOutcome(converted=_tool_error_run(entry.name, face, str(exc)))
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


def _invalid_arguments_run(
    tool_name: str,
    face: Path,
    issues: Sequence[ArgumentIssue],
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


def _tool_error_run(tool_name: str, face: Path, message: str) -> _ConvertedRun:
    """Build a status-1 ``Run`` for a tool's domain ``ToolError`` bounded by ``TOOL_OUTPUT_BYTES``."""
    stderr = message if message.endswith("\n") else f"{message}\n"
    try:
        stderr_bytes = stderr.encode("utf-8")
    except UnicodeEncodeError:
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
