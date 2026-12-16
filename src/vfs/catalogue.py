"""The tool catalogue, router-served reads of ``/bin``, and multi-view dispatch coordination.

A :class:`Catalogue` is one immutable snapshot of the tools registered on a
file system, swapped under a lock on ``add_tool`` / ``remove_tool`` so in-flight
readers see a coherent set. Every read verb targeting ``/bin`` or a path beneath
it passes outer gating and policies in ``vfs.base`` first, then delegates here.
Rights are proven via ``rungs_at`` on the root storage at the seam addresses
``/.vfs/bin`` and ``/.vfs/bin/<name>`` before any row is shaped, pattern-matched,
counted, or paged.

This module is not public.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

from vfs.chain import judge_in_hand
from vfs.deadline import WALL_TIME_BUDGET, Deadline, ReadBudget, current_read_budget, current_row_ceiling
from vfs.listing import gather_settled
from vfs.models import EntryRow, GrepHit
from vfs.models.entry import CALLER_FIELDS
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.ops import GRANT_OPS, VERB_RUNGS, ByteRange, CaseMode, GrepOutputMode, Op, Rung
from vfs.paths import ROOT, ObjectKind, Path, seam_address, view_name
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, compile_verifier, match_texts
from vfs.results import ErrorKind, Graph, ResultError, Rows, Severity, Versions, as_answer, classified, refused
from vfs.storage import SupportsRungsAt, TransportError
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.slicing import cut_row
from vfs.tools import CompiledTool, Tool, check_tool_name_available, compile_tool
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
    from collections.abc import Callable, Collection, Coroutine, Iterable, Mapping, Sequence
    from typing import TypeAlias

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.listing import PathFilters
    from vfs.mounts import Mount
    from vfs.results import A

    AnonCheck: TypeAlias = Callable[[Sequence[Path]], Coroutine[Any, Any, list[ResultError] | None]]

# Face and seam addresses of the /bin view head.
BIN_HEAD: Final = Path("/bin")
BIN_SEAM_HEAD: Final = seam_address(BIN_HEAD)

# Minimum slice width for the first rights question of a paged /bin listing.
CATALOGUE_SLICE: Final = 256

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
# Internal helpers — rights, listings, glob, grep, and row projection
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
