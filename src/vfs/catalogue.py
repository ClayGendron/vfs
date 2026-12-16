"""The tool catalogue and router-served reads of ``/bin``.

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
from typing import TYPE_CHECKING, Any, Final, Literal

from vfs.chain import judge_in_hand
from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.models import EntryRow, GrepHit
from vfs.models.entry import CALLER_FIELDS
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.ops import GRANT_OPS, VERB_RUNGS, ByteRange, CaseMode, GrepOutputMode, Op, Rung
from vfs.paths import ROOT, ObjectKind, Path
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, compile_verifier, match_texts
from vfs.results import ErrorKind, Graph, ResultError, Rows, Versions, as_answer, classified, refused
from vfs.storage import SupportsRungsAt, TransportError
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.slicing import cut_row
from vfs.tools import CompiledTool, Tool, check_tool_name_available, compile_tool
from vfs.views import BARE_FIELDS, WALL_NARROW_HINT, bare_directory, bare_file

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.mounts import Mount
    from vfs.results import A

# Face and seam addresses of the /bin view head.
BIN_HEAD: Final = Path("/bin")
BIN_SEAM_HEAD: Final = Path("/.vfs/bin")

# Minimum slice width for the first rights question of a paged /bin listing.
CATALOGUE_SLICE: Final = 256

# Read-rung manual metadata fields (never content, data, or stored history fields).
_MANUAL_META_FIELDS: Final[frozenset[str]] = frozenset({"source", "mime_type", "size_bytes", "executable"})

# Guidance on grep wall-time truncation over manuals.
_GREP_WALL_HINT: Final = "narrow the pattern or add globs to match fewer tool manuals"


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
        paths = (*self.paths[:pos], Path._brand(f"/bin/{compiled.name}"), *self.paths[pos:])
        return Catalogue(entries=entries, names=names, paths=paths)

    def with_removed(self, name: str) -> Catalogue:
        """Return a new snapshot without *name*, raising ``ValueError`` when absent."""
        if name not in self.entries:
            msg = f"tool {name!r} is not registered"
            raise ValueError(msg)
        entries = dict(self.entries)
        del entries[name]
        pos = bisect_left(self.names, name)
        names = (*self.names[:pos], *self.names[pos + 1 :])
        paths = (*self.paths[:pos], *self.paths[pos + 1 :])
        return Catalogue(entries=entries, names=names, paths=paths)

    def descriptors(self) -> tuple[Tool, ...]:
        """Return the registered :class:`~vfs.Tool` descriptors in name order."""
        return tuple(self.entries[name].descriptor for name in self.names)


EMPTY_CATALOGUE: Final = Catalogue(entries={}, names=(), paths=())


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
    columns: frozenset[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
    cursor: Cursor | None = None,
) -> A:
    """Answer ``stat``, ``ls``, ``tree``, ``read``, ``versions``, or ``traverse`` at ``/bin`` or beneath it."""
    if op == "traverse":
        return as_answer(await _answer_traverse(mount, (path,), who), answer)

    if path == BIN_HEAD:
        if op == "ls" or op == "tree":
            return as_answer(
                await _list_head(catalogue, mount, op, who, columns=columns, cursor=cursor),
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

    name, first, seam, deeper = _split_bin_target(path)
    rungs = await _ask_rungs(mount, (seam,), who)
    if isinstance(rungs, list):
        return refused(op, *rungs, answer=answer)
    result = _judge_point(
        catalogue,
        op,
        answer,
        name,
        first,
        deeper,
        rungs[seam],
        who,
        columns=columns,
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
    columns: frozenset[str] | None = None,
    byte_range: ByteRange | None = None,
    version: int | None = None,
) -> A:
    """Answer a batched read verb over one or more ``/bin`` paths in one ``rungs_at`` question."""
    if op == "traverse":
        return as_answer(await _answer_traverse(mount, paths, who), answer)

    seam_order: list[Path] = []
    seen: set[Path] = set()
    for target in paths:
        seam = BIN_SEAM_HEAD if target == BIN_HEAD else _split_bin_target(target)[2]
        if seam not in seen and (target != BIN_HEAD or who.is_anonymous or op in ("ls", "tree")):
            seen.add(seam)
            seam_order.append(seam)
        if target == BIN_HEAD and op in ("ls", "tree"):
            for name in catalogue.names:
                tool_seam = _seam_for(name)
                if tool_seam not in seen:
                    seen.add(tool_seam)
                    seam_order.append(tool_seam)

    rungs = await _ask_rungs(mount, seam_order, who)
    if isinstance(rungs, list):
        return refused(op, *rungs, answer=answer)

    rows: list[Any] = []
    errors: list[ResultError] = []
    for target in paths:
        if target == BIN_HEAD:
            need = VERB_RUNGS[op].primary
            if who.is_anonymous and LEVEL_RANK[rungs[BIN_SEAM_HEAD]] < LEVEL_RANK[need]:
                errors.append(classified(ErrorKind.unauthenticated, BIN_HEAD))
            elif op == "stat":
                rows.append(bare_directory(BIN_HEAD))
            elif op in ("ls", "tree"):
                for name in catalogue.names:
                    rung = rungs[_seam_for(name)]
                    if LEVEL_RANK[rung] >= LEVEL_RANK["list"]:
                        rows.append(_tool_row(catalogue.entries[name], rung, op=op, columns=columns))
            else:
                errors.append(classified(ErrorKind.wrong_kind, BIN_HEAD, detail="directory"))
            continue

        name, first, seam, deeper = _split_bin_target(target)
        part = _judge_point(
            catalogue,
            op,
            answer,
            name,
            first,
            deeper,
            rungs[seam],
            who,
            columns=columns,
            byte_range=byte_range,
            version=version,
        )
        assert isinstance(part, Rows), "bin read answers carry rows"
        rows.extend(part.rows)
        errors.extend(part.errors)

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
    pattern: str | None = None,
    case_mode: CaseMode = "sensitive",
    fixed_strings: bool = False,
    word_regexp: bool = False,
    invert_match: bool = False,
    before_context: int = 0,
    after_context: int = 0,
    output_mode: GrepOutputMode = "lines",
    grep_max_count: int | None = None,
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
        assert pattern is not None
        return as_answer(
            await _answer_grep(
                catalogue,
                mount,
                roots,
                who=who,
                pattern=pattern,
                admissions=admissions,
                exclusions=exclusions,
                ext=ext,
                ext_not=ext_not,
                case_mode=case_mode,
                fixed_strings=fixed_strings,
                word_regexp=word_regexp,
                invert_match=invert_match,
                before_context=before_context,
                after_context=after_context,
                output_mode=output_mode,
                max_count=grep_max_count,
                columns=columns,
            ),
            answer,
        )
    # Scoped search over /bin: check storage/anonymous rights and return empty Ranking until ranked tool search lands.
    seam_paths = _unique_seams_for_roots(roots, include_head=who.is_anonymous)
    rungs = await _ask_rungs(mount, seam_paths, who)
    if isinstance(rungs, list):
        return refused(op, *rungs, answer=answer)
    errors: list[ResultError] = []
    if who.is_anonymous:
        for root in roots:
            seam = BIN_SEAM_HEAD if root == BIN_HEAD else _split_bin_target(root)[2]
            report = BIN_HEAD if root == BIN_HEAD else _split_bin_target(root)[1]
            if LEVEL_RANK[rungs[seam]] < LEVEL_RANK["read"]:
                errors.append(classified(ErrorKind.unauthenticated, report))
    return answer(ops=(op,), errors=errors)


# ---------------------------------------------------------------------------
# Internal helpers — rights, listings, glob, grep, and row projection
# ---------------------------------------------------------------------------


async def _ask_rungs(mount: Mount, seam_paths: Sequence[Path], who: Authority) -> dict[Path, Rung] | list[ResultError]:
    """Resolve the caller's rung at each seam path via ``rungs_at``, or return classified errors."""
    storage = mount.storage
    if isinstance(storage, SupportsRungsAt):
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
    if mount.declared_caps & GRANT_OPS:
        detail = "the root storage keeps grants and cannot answer rungs_at"
        return [classified(ErrorKind.unsupported, mount.path, detail=detail)]
    return dict.fromkeys(seam_paths, "read_write")


async def _answer_traverse(mount: Mount, paths: Sequence[Path], who: Authority) -> Graph:
    """Answer ``traverse`` on ``/bin`` paths: empty graph, checking anonymous posture when needed."""
    if who.is_anonymous:
        seam_paths = _unique_seams_for_roots(paths, include_head=True)
        rungs = await _ask_rungs(mount, seam_paths, who)
        if isinstance(rungs, list):
            return refused("traverse", *rungs, answer=Graph)
        need = VERB_RUNGS["traverse"].passing or VERB_RUNGS["traverse"].primary
        errors = [
            classified(ErrorKind.unauthenticated, BIN_HEAD if target == BIN_HEAD else _split_bin_target(target)[1])
            for target in paths
            if LEVEL_RANK[rungs[BIN_SEAM_HEAD if target == BIN_HEAD else _split_bin_target(target)[2]]]
            < LEVEL_RANK[need]
        ]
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

    seams1 = ([BIN_SEAM_HEAD] if who.is_anonymous else []) + [_seam_for(name) for name in slice1]
    rungs1 = await _ask_rungs(mount, seams1, who)
    if isinstance(rungs1, list):
        return refused(op, *rungs1)
    if who.is_anonymous and LEVEL_RANK[rungs1[BIN_SEAM_HEAD]] < LEVEL_RANK["list"]:
        return refused(op, classified(ErrorKind.unauthenticated, BIN_HEAD))

    visible: list[tuple[str, Rung]] = [
        (name, rung) for name in slice1 if LEVEL_RANK[(rung := rungs1[_seam_for(name)])] >= LEVEL_RANK["list"]
    ]
    if limit is not None and len(visible) < limit + 1 and rest:
        rungs2 = await _ask_rungs(mount, [_seam_for(name) for name in rest], who)
        if isinstance(rungs2, list):
            return refused(op, *rungs2)
        visible.extend(
            (name, rung) for name in rest if LEVEL_RANK[(rung := rungs2[_seam_for(name)])] >= LEVEL_RANK["list"]
        )

    has_more = limit is not None and len(visible) > limit
    page_items = visible[:limit] if limit is not None else visible
    rows = tuple(_tool_row(catalogue.entries[name], rung, op=op, columns=columns) for name, rung in page_items)
    next_after = rows[-1].path if has_more else None
    if cursor is not None:
        cursor.keys.append(next_after)
    return Rows[EntryRow](ops=(op,), rows=rows, next_after=next_after)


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
    point_roots = [root for root in roots if root != BIN_HEAD]
    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit

    start = 0 if (not has_head or after is None) else bisect_right(catalogue.paths, after)
    remaining = catalogue.names[start:] if has_head else ()
    if limit is not None and has_head:
        first_count = max(2 * limit, CATALOGUE_SLICE)
        slice1 = remaining[:first_count]
        rest = remaining[first_count:]
    else:
        slice1 = remaining
        rest = ()

    seam_order: list[Path] = []
    seen_seams: set[Path] = set()
    if has_head and who.is_anonymous:
        seen_seams.add(BIN_SEAM_HEAD)
        seam_order.append(BIN_SEAM_HEAD)
    for root in point_roots:
        seam = _split_bin_target(root)[2]
        if seam not in seen_seams:
            seen_seams.add(seam)
            seam_order.append(seam)
    for name in slice1:
        seam = _seam_for(name)
        if seam not in seen_seams:
            seen_seams.add(seam)
            seam_order.append(seam)

    rungs = await _ask_rungs(mount, seam_order, who)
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

    for root in point_roots:
        name, first, seam, deeper = _split_bin_target(root)
        rung = rungs[seam]
        err = _point_root_error(catalogue, "glob", name, first, deeper, rung, who)
        if err is not None:
            errors.append(err)
            continue
        valid_roots.append(first)
        if first not in seen_roots:
            seen_roots.add(first)
            root_rows.append(_tool_row(catalogue.entries[name], rung, op="glob", columns=columns))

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
            _tool_row(catalogue.entries[name], rung, op="glob", columns=columns)
            for name in slice1
            if LEVEL_RANK[(rung := rungs[_seam_for(name)])] >= LEVEL_RANK["list"]
        ]
        if child_rows1:
            kept1, ok = await judge_in_hand(child_gates, child_rows1, deadline)
            completed = completed and ok
            for row in kept1:
                if (kind is None or row.kind == kind) and (after is None or row.path > after):
                    matched.setdefault(row.path, row)

        if limit is not None and len(matched) < limit + 1 and rest and completed:
            rungs2 = await _ask_rungs(mount, [_seam_for(name) for name in rest], who)
            if isinstance(rungs2, list):
                return refused("glob", *rungs2)
            child_rows2 = [
                _tool_row(catalogue.entries[name], rung, op="glob", columns=columns)
                for name in rest
                if LEVEL_RANK[(rung := rungs2[_seam_for(name)])] >= LEVEL_RANK["list"]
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
    if not completed:
        errors.append(wall_truncation(WALL_NARROW_HINT))
    return Rows[EntryRow](ops=("glob",), rows=tuple(rows), errors=errors, next_after=next_after)


async def _answer_grep(
    catalogue: Catalogue,
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    pattern: str,
    admissions: tuple[str, ...],
    exclusions: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    case_mode: CaseMode,
    fixed_strings: bool,
    word_regexp: bool,
    invert_match: bool,
    before_context: int,
    after_context: int,
    output_mode: GrepOutputMode,
    max_count: int | None,
    columns: frozenset[str] | None,
) -> Rows[GrepHit]:
    """Answer scoped ``grep`` over readable tool manuals under ``/bin``, offloading large passes."""
    try:
        verifier = compile_verifier(pattern, fixed_strings=fixed_strings, word_regexp=word_regexp, case_mode=case_mode)
    except PatternError as exc:
        return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))

    has_head = any(root == BIN_HEAD for root in roots)
    point_roots = [root for root in roots if root != BIN_HEAD]
    seam_order: list[Path] = []
    seen_seams: set[Path] = set()
    if has_head and who.is_anonymous:
        seen_seams.add(BIN_SEAM_HEAD)
        seam_order.append(BIN_SEAM_HEAD)
    for root in point_roots:
        seam = _split_bin_target(root)[2]
        if seam not in seen_seams:
            seen_seams.add(seam)
            seam_order.append(seam)
    if has_head:
        for name in catalogue.names:
            seam = _seam_for(name)
            if seam not in seen_seams:
                seen_seams.add(seam)
                seam_order.append(seam)

    rungs = await _ask_rungs(mount, seam_order, who)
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
                rung = rungs[_seam_for(name)]
                if LEVEL_RANK[rung] >= LEVEL_RANK["read"]:
                    candidates[Path._brand(f"/bin/{name}")] = (catalogue.entries[name], rung)

    for root in point_roots:
        name, first, seam, deeper = _split_bin_target(root)
        rung = rungs[seam]
        err = _point_root_error(catalogue, "grep", name, first, deeper, rung, who)
        if err is not None:
            errors.append(err)
            continue
        if LEVEL_RANK[rung] >= LEVEL_RANK["read"]:
            candidates[first] = (catalogue.entries[name], rung)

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
            invert=invert_match,
            before=before_context,
            after=after_context,
            mode=output_mode,
            cap=max_count,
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
                output_mode=output_mode,
                columns=columns,
            )
        )
    return Rows[GrepHit](ops=("grep",), rows=tuple(hits), errors=errors)


def _judge_point(
    catalogue: Catalogue,
    op: Op,
    answer: type[A],
    name: str,
    first: Path,
    deeper: bool,
    rung: Rung,
    who: Authority,
    *,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None,
    version: int | None,
) -> A:
    """Apply Decision 10 and 11 rules for a single target beneath ``/bin``."""
    err = _point_root_error(catalogue, op, name, first, deeper, rung, who)
    if err is not None:
        return refused(op, err, answer=answer)
    entry = catalogue.entries[name]
    if op == "versions":
        return refused("versions", classified(ErrorKind.not_found, first), answer=answer)
    if op == "read":
        if LEVEL_RANK[rung] < LEVEL_RANK["read"]:
            return refused("read", classified(ErrorKind.permission_denied, first), answer=answer)
        if version is not None:
            return refused("read", classified(ErrorKind.not_found, first), answer=answer)
        row = _tool_row(entry, rung, op="read", columns=columns, byte_range=byte_range)
        return as_answer(Rows[EntryRow](ops=("read",), rows=(row,)), answer)
    row = _tool_row(entry, rung, op=op, columns=columns)
    return as_answer(Rows[EntryRow](ops=(op,), rows=(row,)), answer)


def _point_root_error(
    catalogue: Catalogue,
    op: Op,
    name: str,
    first: Path,
    deeper: bool,
    rung: Rung,
    who: Authority,
) -> ResultError | None:
    """Return the point/root refusal error for ``/bin/<name>`` (or deeper), or ``None`` when addressable."""
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[need]:
        return classified(ErrorKind.unauthenticated, first)
    if LEVEL_RANK[rung] < LEVEL_RANK["list"]:
        return classified(ErrorKind.not_found, first)
    if name not in catalogue.entries:
        return classified(ErrorKind.not_found, first)
    if deeper:
        return classified(ErrorKind.wrong_kind, first, detail="file")
    return None


def _tool_row(
    entry: CompiledTool,
    rung: Rung,
    *,
    op: Op,
    columns: frozenset[str] | None,
    byte_range: ByteRange | None = None,
) -> EntryRow:
    """Build the ``EntryRow`` for a tool at *rung*: bare at ``list``, manual facts at ``read`` or above."""
    path = Path._brand(f"/bin/{entry.name}")
    wants_caller = op in ("stat", "ls") and columns is not None and bool(columns & CALLER_FIELDS)
    if LEVEL_RANK[rung] < LEVEL_RANK["read"]:
        fields: dict[str, Any] = {"path": path, "kind": "file"}
        populated = set(BARE_FIELDS)
        if wants_caller:
            fields["can_read"] = False
            fields["can_write"] = False
            populated |= CALLER_FIELDS
        fields["populated"] = frozenset(populated)
        return EntryRow.model_validate(fields)

    available: dict[str, Any] = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(entry.manual_bytes),
        "executable": LEVEL_RANK[rung] >= LEVEL_RANK["contribute"],
    }
    fields = {"path": path, "kind": "file"}
    populated = set(BARE_FIELDS)
    if columns is None:
        fields.update(available)
        populated |= _MANUAL_META_FIELDS
        if op == "read":
            fields["content"] = entry.manual
            populated.add("content")
    else:
        for field_name, value in available.items():
            if field_name in columns:
                fields[field_name] = value
                populated.add(field_name)
        if "content" in columns:
            fields["content"] = entry.manual
            populated.add("content")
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
    columns: frozenset[str] | None,
) -> GrepHit:
    """Build one ``GrepHit`` row for a matched tool manual."""
    path = Path._brand(f"/bin/{entry.name}")
    available: dict[str, Any] = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(entry.manual_bytes),
        "executable": LEVEL_RANK[rung] >= LEVEL_RANK["contribute"],
    }
    fields: dict[str, Any] = {"path": path, "kind": "file"}
    populated = set(BARE_FIELDS)
    if columns is None:
        fields.update(available)
        populated |= _MANUAL_META_FIELDS
    else:
        for field_name, value in available.items():
            if field_name in columns:
                fields[field_name] = value
                populated.add(field_name)
        if output_mode == "lines" and "content" in columns:
            fields["content"] = entry.manual
            populated.add("content")
    if lines is not None:
        fields["lines"] = lines
        populated.add("lines")
    if count is not None:
        fields["count"] = count
        populated.add("count")
    fields["populated"] = frozenset(populated)
    return GrepHit.model_validate(fields)


def _seam_for(name: str) -> Path:
    """Seam address ``/.vfs/bin/<name>`` for a validated tool name."""
    return Path._brand(f"/.vfs/bin/{name}")


def _split_bin_target(path: Path) -> tuple[str, Path, Path, bool]:
    """Return ``(tool_name, /bin/<name>, /.vfs/bin/<name>, is_deeper)`` for a path beneath ``/bin``."""
    parts = path.split("/")[1:]
    assert len(parts) >= 2 and parts[0] == "bin"
    name = parts[1]
    return name, Path._brand(f"/bin/{name}"), _seam_for(name), len(parts) > 2


def _unique_seams_for_roots(roots: Sequence[Path], *, include_head: bool) -> list[Path]:
    """Distinct seam paths corresponding to *roots*, preserving first-seen order."""
    seams: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        if root == BIN_HEAD:
            if not include_head:
                continue
            seam = BIN_SEAM_HEAD
        else:
            seam = _split_bin_target(root)[2]
        if seam not in seen:
            seen.add(seam)
            seams.append(seam)
    return seams
