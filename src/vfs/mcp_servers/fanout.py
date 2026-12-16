"""Scoped ``glob``, ``grep``, and ``search`` fanout beneath ``/mcp``.

Every fanout read proves directory and leaf rights in at most two ``rungs_at``
questions per call, evaluates per-root anonymous blocks independently across
sibling roots, and never touches live ``resources/read`` during ``grep``.

This module is not public.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from vfs import deadline as vfs_deadline
from vfs.chain import judge_in_hand
from vfs.mcp_servers.directory import (
    MCP_HEAD,
    MCP_SEAM_HEAD,
    LeafRef,
    RungsRefusalError,
    ask_mcp_rungs,
    dir_visible,
    find_leaf,
    leaf_ask_seam,
    leaf_row,
    manual_text_and_bytes,
    parse_mcp_path,
    project_fields,
    stale_warning,
    subdir_leaves,
    subdir_visible,
)
from vfs.mcp_servers.snapshot import SERVER_SUBDIRS, ServerSnapshot
from vfs.models import EntryRow, GrepHit
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool, wall_truncation
from vfs.ops import VERB_RUNGS, GrepOutputMode, Op, Rung
from vfs.paths import ObjectKind, Path, seam_address
from vfs.pattern_matching import PatternError, ScopeChannel, compile_gates, compile_verifier, match_texts
from vfs.results import ErrorKind, ResultError, Rows, as_answer, classified, refused
from vfs.storage.grants import LEVEL_RANK
from vfs.views import (
    BARE_FIELDS,
    WALL_NARROW_HINT,
    GrepViewOptions,
    bare_directory,
    dedup_seams,
    row_ceiling_warning,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.authority import Authority
    from vfs.cursor import Cursor
    from vfs.mcp_servers.owner import ServerSource
    from vfs.mounts import Mount
    from vfs.results import A

# Guidance on grep wall-time truncation over server manuals and indexes.
_GREP_WALL_HINT: Final = "narrow the pattern or add globs to match fewer server manuals"
_LIST_RANK: Final = LEVEL_RANK["list"]
_READ_RANK: Final = LEVEL_RANK["read"]


# ---------------------------------------------------------------------------
# Entry point: scoped glob, grep, and search beneath /mcp
# ---------------------------------------------------------------------------


async def answer_mcp_fanout(
    servers: Mapping[str, ServerSource],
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
    """Answer a scoped ``glob``, ``grep``, or ``search`` aimed at ``/mcp`` or beneath it."""
    try:
        if op == "glob":
            return as_answer(
                await _answer_glob(
                    servers,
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
                    servers,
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
        # Scoped search over /mcp returns an empty Ranking after root checks until ranked tool search lands.
        errors = await _validate_search_roots(servers, mount, roots, who)
        return answer(ops=(op,), errors=errors)
    except RungsRefusalError as exc:
        return refused(op, *exc.errors, answer=answer)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _RootHead:
    """Validated ``/mcp`` fanout root."""


@dataclass(frozen=True, slots=True)
class _RootServer:
    """Validated ``/mcp/<server>`` fanout root."""

    owner: ServerSource
    snap: ServerSnapshot


@dataclass(frozen=True, slots=True)
class _RootSubdir:
    """Validated ``/mcp/<server>/<subdir>`` fanout root."""

    owner: ServerSource
    snap: ServerSnapshot
    subdir: str


@dataclass(frozen=True, slots=True)
class _RootLeaf:
    """Validated leaf fanout root beneath ``/mcp``."""

    owner: ServerSource
    snap: ServerSnapshot
    leaf: LeafRef
    rung: Rung


def _record_cursor(cursor: Cursor | None, key: Path | None) -> None:
    if cursor is not None:
        cursor.keys.append(key)


def _missing_root_error(root: Path, rung: Rung, who: Authority, op: Op) -> ResultError:
    need = VERB_RUNGS[op].primary
    if who.is_anonymous and LEVEL_RANK[rung] < LEVEL_RANK[need]:
        return classified(ErrorKind.unauthenticated, root)
    return classified(ErrorKind.not_found, root)


def _classify_fanout_root(
    root: Path,
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    rungs: Mapping[Path, Rung],
    who: Authority,
    op: Op,
) -> _RootHead | _RootServer | _RootSubdir | _RootLeaf | ResultError:
    """Validate and classify one fanout root beneath ``/mcp`` against pre-fetched *rungs*."""
    need = LEVEL_RANK[VERB_RUNGS[op].primary]
    if root == MCP_HEAD:
        if who.is_anonymous and LEVEL_RANK[rungs[MCP_SEAM_HEAD]] < need:
            return classified(ErrorKind.unauthenticated, MCP_HEAD)
        return _RootHead()

    parsed = parse_mcp_path(root)
    pair = snaps.get(parsed.server)
    if pair is None:
        ask = leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(root)
        return _missing_root_error(root, rungs[ask], who, op)
    owner, snap = pair
    if parsed.level == "server":
        if who.is_anonymous and LEVEL_RANK[rungs[snap.server_seam]] < need:
            return classified(ErrorKind.unauthenticated, root)
        if not dir_visible(snap, rungs, who):
            return classified(ErrorKind.not_found, root)
        return _RootServer(owner, snap)
    if parsed.level == "subdir":
        if parsed.subdir not in SERVER_SUBDIRS:
            return _missing_root_error(root, rungs[seam_address(root)], who, op)
        sub_seam = snap.subdir_seam(parsed.subdir)
        if who.is_anonymous and LEVEL_RANK[rungs[sub_seam]] < need:
            return classified(ErrorKind.unauthenticated, root)
        if not subdir_visible(snap, parsed.subdir, rungs, who):
            return classified(ErrorKind.not_found, root)
        return _RootSubdir(owner, snap, parsed.subdir)

    leaf = find_leaf(snap, parsed.subdir, parsed.leaf)
    rung = rungs[leaf_ask_seam(parsed)]
    if who.is_anonymous and LEVEL_RANK[rung] < need:
        return classified(ErrorKind.unauthenticated, root)
    if LEVEL_RANK[rung] < _LIST_RANK or leaf is None:
        return classified(ErrorKind.not_found, root)
    if parsed.deeper:
        return classified(ErrorKind.wrong_kind, leaf.face, detail="file")
    return _RootLeaf(owner, snap, leaf, rung)


async def _collect_fanout_rungs(
    snaps: Mapping[str, tuple[ServerSource, ServerSnapshot]],
    mount: Mount,
    roots: Sequence[Path],
    *,
    who: Authority,
    op: Op,
) -> dict[Path, Rung]:
    """Prove all directory and leaf rights across *roots* in at most two ``rungs_at`` questions."""
    seams1: list[Path] = []
    for root in roots:
        if root == MCP_HEAD:
            if op == "search":
                if who.is_anonymous:
                    seams1.append(MCP_SEAM_HEAD)
                continue
            if who.is_anonymous or snaps:
                seams1.append(MCP_SEAM_HEAD)
            for _owner, snap in snaps.values():
                seams1.extend(snap.dir_seams())
            continue
        parsed = parse_mcp_path(root)
        pair = snaps.get(parsed.server)
        if pair is None:
            seams1.append(leaf_ask_seam(parsed) if parsed.level == "leaf" else seam_address(root))
            continue
        _owner, snap = pair
        if parsed.level == "server":
            if op == "search" and who.is_anonymous:
                seams1.append(snap.server_seam)
            else:
                seams1.extend(snap.dir_seams())
        elif parsed.level == "subdir":
            if parsed.subdir in SERVER_SUBDIRS:
                seams1.append(snap.subdir_seam(parsed.subdir))
            else:
                seams1.append(seam_address(root))
        else:
            seams1.append(leaf_ask_seam(parsed))

    rungs1 = await ask_mcp_rungs(mount, dedup_seams(seams1), who)
    rungs_all = dict(rungs1)

    need = LEVEL_RANK[VERB_RUNGS[op].primary]
    seams2: list[Path] = []
    for root in roots:
        if root == MCP_HEAD:
            if op == "search":
                continue
            if who.is_anonymous:
                if LEVEL_RANK[rungs1[MCP_SEAM_HEAD]] < need:
                    continue
                for _owner, snap in snaps.values():
                    if LEVEL_RANK[rungs1[snap.server_seam]] < need:
                        continue
                    for sub in SERVER_SUBDIRS:
                        if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] >= need:
                            seams2.extend(snap.subdir_leaf_seams(sub))
            else:
                for _owner, snap in snaps.values():
                    seams2.extend(snap.all_leaf_seams)
            continue

        parsed = parse_mcp_path(root)
        pair = snaps.get(parsed.server)
        if pair is None:
            continue
        _owner, snap = pair
        if parsed.level == "server":
            if who.is_anonymous:
                if op == "search" or LEVEL_RANK[rungs1[snap.server_seam]] < need:
                    continue
                for sub in SERVER_SUBDIRS:
                    if LEVEL_RANK[rungs1[snap.subdir_seam(sub)]] >= need:
                        seams2.extend(snap.subdir_leaf_seams(sub))
            elif op == "search":
                if not any(LEVEL_RANK[rungs1[s]] >= _LIST_RANK for s in snap.dir_seams()):
                    seams2.extend(snap.all_leaf_seams)
            else:
                seams2.extend(snap.all_leaf_seams)
        elif parsed.level == "subdir" and parsed.subdir in SERVER_SUBDIRS:
            sub_seam = snap.subdir_seam(parsed.subdir)
            if who.is_anonymous:
                if op == "search" or LEVEL_RANK[rungs1[sub_seam]] < need:
                    continue
                seams2.extend(snap.subdir_leaf_seams(parsed.subdir))
            elif op == "search":
                if LEVEL_RANK[rungs1[sub_seam]] < _LIST_RANK:
                    seams2.extend(snap.subdir_leaf_seams(parsed.subdir))
            else:
                seams2.extend(snap.subdir_leaf_seams(parsed.subdir))

    remaining = [s for s in dedup_seams(seams2) if s not in rungs_all]
    if remaining:
        rungs_all.update(await ask_mcp_rungs(mount, remaining, who))
    return rungs_all


async def _answer_glob(
    servers: Mapping[str, ServerSource],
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
    snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {
        name: (owner, owner.snapshot) for name, owner in sorted(servers.items())
    }
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="glob")

    errors: list[ResultError] = []
    valid_roots: list[Path] = []
    root_rows: list[tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = []
    child_rows: list[tuple[ServerSource, ServerSnapshot, EntryRow]] = []
    seen_roots: set[Path] = set()
    seen_children: set[Path] = set()

    for root in roots:
        target = _classify_fanout_root(root, snaps, rungs, who, "glob")
        if isinstance(target, ResultError):
            errors.append(target)
            continue
        if isinstance(target, _RootHead):
            valid_roots.append(MCP_HEAD)
            if MCP_HEAD not in seen_roots:
                seen_roots.add(MCP_HEAD)
                root_rows.append((None, None, bare_directory(MCP_HEAD)))
            for owner, snap in snaps.values():
                _append_server_descendants(
                    owner, snap, rungs, who, columns, seen_children, child_rows, include_server=True
                )
        elif isinstance(target, _RootServer):
            valid_roots.append(target.snap.server_dir)
            if target.snap.server_dir not in seen_roots:
                seen_roots.add(target.snap.server_dir)
                root_rows.append((target.owner, target.snap, bare_directory(target.snap.server_dir)))
            _append_server_descendants(
                target.owner, target.snap, rungs, who, columns, seen_children, child_rows, include_server=False
            )
        elif isinstance(target, _RootSubdir):
            sub_dir = target.snap.subdir_dir(target.subdir)
            valid_roots.append(sub_dir)
            if sub_dir not in seen_roots:
                seen_roots.add(sub_dir)
                root_rows.append((target.owner, target.snap, bare_directory(sub_dir)))
            for leaf in subdir_leaves(target.snap, target.subdir):
                rung = rungs.get(leaf.seam, "none")
                if LEVEL_RANK[rung] >= _LIST_RANK and leaf.face not in seen_children:
                    seen_children.add(leaf.face)
                    child_rows.append((target.owner, target.snap, leaf_row(leaf, rung, op="glob", columns=columns)))
        else:
            valid_roots.append(target.leaf.face)
            if target.leaf.face not in seen_roots:
                seen_roots.add(target.leaf.face)
                root_rows.append(
                    (target.owner, target.snap, leaf_row(target.leaf, target.rung, op="glob", columns=columns))
                )

    if not valid_roots:
        _record_cursor(cursor, None)
        return Rows[EntryRow](ops=("glob",), errors=errors)

    after = None if cursor is None else cursor.after
    limit = None if cursor is None else cursor.limit
    deadline = vfs_deadline.Deadline.after(vfs_deadline.WALL_TIME_BUDGET)
    matched: dict[Path, tuple[ServerSource | None, ServerSnapshot | None, EntryRow]] = {}
    completed = True
    name_arms = tuple(arm for arm in admissions if "/" not in arm)
    if name_arms and root_rows:
        root_gates = compile_gates(name_arms, exclusions, ext=ext, ext_not=ext_not, fold=fold)
        by_path = {row.path: (o, s, row) for o, s, row in root_rows}
        kept_roots, ok = await judge_in_hand(root_gates, [r for _o, _s, r in root_rows], deadline)
        completed = completed and ok
        for row in kept_roots:
            if (kind is None or row.kind == kind) and (after is None or row.path > after):
                matched[row.path] = by_path[row.path]
    if child_rows:
        scope = ScopeChannel(roots=tuple(valid_roots), arms=admissions, arms_not=exclusions)
        child_gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope, fold=fold)
        by_path = {row.path: (o, s, row) for o, s, row in child_rows}
        kept_children, ok = await judge_in_hand(child_gates, [r for _o, _s, r in child_rows], deadline)
        completed = completed and ok
        for row in kept_children:
            if (kind is None or row.kind == kind) and (after is None or row.path > after):
                matched.setdefault(row.path, by_path[row.path])

    ordered = [matched[p] for p in sorted(matched)]
    next_after: Path | None = None
    if cursor is not None:
        if limit is not None and len(ordered) > limit:
            ordered = ordered[:limit]
            next_after = ordered[-1][2].path
        cursor.keys.append(next_after)
    elif max_count is not None:
        ordered = ordered[:max_count]
    else:
        cap = vfs_deadline.current_row_ceiling()
        if cap is not None and len(ordered) > cap:
            ordered = ordered[:cap]
            errors.append(row_ceiling_warning("glob", cap))
    if not completed:
        errors.append(wall_truncation(WALL_NARROW_HINT))

    seen_servers: set[str] = set()
    rows: list[EntryRow] = []
    for owner, snap, row in ordered:
        rows.append(row)
        if owner is not None and snap is not None and snap.server not in seen_servers:
            seen_servers.add(snap.server)
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(stale_warning(snap))
    return Rows[EntryRow](ops=("glob",), rows=tuple(rows), errors=errors, next_after=next_after)


async def _answer_grep(
    servers: Mapping[str, ServerSource],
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
    try:
        verifier = compile_verifier(
            options.pattern,
            fixed_strings=options.fixed_strings,
            word_regexp=options.word_regexp,
            case_mode=options.case_mode,
        )
    except PatternError as exc:
        return refused("grep", classified(ErrorKind.invalid, detail=str(exc)))

    snaps: dict[str, tuple[ServerSource, ServerSnapshot]] = {
        name: (owner, owner.snapshot) for name, owner in sorted(servers.items())
    }
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="grep")

    errors: list[ResultError] = []
    candidates: dict[Path, tuple[ServerSource, LeafRef, Rung]] = {}
    dir_roots: list[Path] = []

    for root in roots:
        target = _classify_fanout_root(root, snaps, rungs, who, "grep")
        if isinstance(target, ResultError):
            errors.append(target)
            continue
        if isinstance(target, _RootHead):
            dir_roots.append(MCP_HEAD)
            for owner, snap in snaps.values():
                _collect_grep_leaves(owner, snap, rungs, who, candidates)
        elif isinstance(target, _RootServer):
            dir_roots.append(target.snap.server_dir)
            _collect_grep_leaves(target.owner, target.snap, rungs, who, candidates)
        elif isinstance(target, _RootSubdir):
            dir_roots.append(target.snap.subdir_dir(target.subdir))
            _collect_grep_leaves(target.owner, target.snap, rungs, who, candidates, only_subdir=target.subdir)
        elif target.leaf.kind != "resource" and LEVEL_RANK[target.rung] >= _READ_RANK:
            candidates[target.leaf.face] = (target.owner, target.leaf, target.rung)

    if not candidates:
        return Rows[GrepHit](ops=("grep",), errors=errors)

    deadline = vfs_deadline.Deadline.after(vfs_deadline.WALL_TIME_BUDGET)
    ordered_paths = sorted(candidates)
    if admissions or exclusions or ext or ext_not:
        probe_rows = [
            EntryRow.model_validate({"path": p, "kind": "file", "populated": BARE_FIELDS}) for p in ordered_paths
        ]
        if dir_roots:
            scope = ScopeChannel(roots=tuple(dir_roots), arms=admissions or ("**",), arms_not=exclusions)
            gates = compile_gates((), (), ext=ext, ext_not=ext_not, scope=scope)
        else:
            gates = compile_gates(admissions or ("**",), exclusions, ext=ext, ext_not=ext_not)
        kept, ok = await judge_in_hand(gates, probe_rows, deadline)
        if not ok:
            errors.append(wall_truncation(_GREP_WALL_HINT))
        ordered_paths = [row.path for row in kept]
        if not ordered_paths:
            return Rows[GrepHit](ops=("grep",), errors=errors)

    texts = [(path, manual_text_and_bytes(candidates[path][1])[0]) for path in ordered_paths]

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
    seen_servers: set[str] = set()
    for path, verdict in zip(ordered_paths, verdicts, strict=True):
        if verdict is None:
            continue
        owner, leaf, rung = candidates[path]
        hits.append(
            _grep_hit(
                leaf,
                rung,
                lines=tuple(verdict.lines) if verdict.lines is not None else None,
                count=verdict.count,
                output_mode=options.output_mode,
                columns=columns,
            )
        )
        if leaf.snapshot.server not in seen_servers:
            seen_servers.add(leaf.snapshot.server)
            owner.maybe_refresh()
            if owner.is_stale:
                errors.append(stale_warning(leaf.snapshot))

    return Rows[GrepHit](ops=("grep",), rows=tuple(hits), errors=errors)


async def _validate_search_roots(
    servers: Mapping[str, ServerSource],
    mount: Mount,
    roots: Sequence[Path],
    who: Authority,
) -> list[ResultError]:
    snaps = {name: (owner, owner.snapshot) for name, owner in sorted(servers.items())}
    rungs = await _collect_fanout_rungs(snaps, mount, roots, who=who, op="search")
    errors: list[ResultError] = []
    for root in roots:
        target = _classify_fanout_root(root, snaps, rungs, who, "search")
        if isinstance(target, ResultError):
            errors.append(target)
    return errors


def _append_server_descendants(
    owner: ServerSource,
    snap: ServerSnapshot,
    rungs: Mapping[Path, Rung],
    who: Authority,
    columns: frozenset[str] | None,
    seen: set[Path],
    out: list[tuple[ServerSource, ServerSnapshot, EntryRow]],
    *,
    include_server: bool,
) -> None:
    if not dir_visible(snap, rungs, who):
        return
    if include_server and snap.server_dir not in seen:
        seen.add(snap.server_dir)
        out.append((owner, snap, bare_directory(snap.server_dir)))
    for sub in SERVER_SUBDIRS:
        if not subdir_visible(snap, sub, rungs, who):
            continue
        sub_dir = snap.subdir_dir(sub)
        if sub_dir not in seen:
            seen.add(sub_dir)
            out.append((owner, snap, bare_directory(sub_dir)))
        for leaf in subdir_leaves(snap, sub):
            rung = rungs.get(leaf.seam, "none")
            if LEVEL_RANK[rung] >= _LIST_RANK and leaf.face not in seen:
                seen.add(leaf.face)
                out.append((owner, snap, leaf_row(leaf, rung, op="glob", columns=columns)))


def _collect_grep_leaves(
    owner: ServerSource,
    snap: ServerSnapshot,
    rungs: Mapping[Path, Rung],
    who: Authority,
    out: dict[Path, tuple[ServerSource, LeafRef, Rung]],
    *,
    only_subdir: str | None = None,
) -> None:
    if only_subdir is None and who.is_anonymous and LEVEL_RANK[rungs.get(snap.server_seam, "none")] < _READ_RANK:
        return
    subdirs = (only_subdir,) if only_subdir is not None else SERVER_SUBDIRS
    for sub in subdirs:
        if who.is_anonymous and LEVEL_RANK[rungs.get(snap.subdir_seam(sub), "none")] < _READ_RANK:
            continue
        for leaf in subdir_leaves(snap, sub):
            if leaf.kind == "resource":
                continue
            rung = rungs.get(leaf.seam, "none")
            if LEVEL_RANK[rung] >= _READ_RANK:
                out[leaf.face] = (owner, leaf, rung)


def _grep_hit(
    leaf: LeafRef,
    rung: Rung,
    *,
    lines: tuple[Any, ...] | None,
    count: int | None,
    output_mode: GrepOutputMode,
    columns: frozenset[str] | None,
) -> GrepHit:
    text, text_bytes = manual_text_and_bytes(leaf)
    available = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": len(text_bytes),
        "executable": leaf.kind == "tool" and LEVEL_RANK[rung] >= LEVEL_RANK["contribute"],
    }
    fields, populated = project_fields(leaf.face, available, columns)
    if columns is not None and "content" in columns and output_mode == "lines":
        fields["content"] = text
        populated.add("content")
    if lines is not None:
        fields["lines"] = lines
        populated.add("lines")
    if count is not None:
        fields["count"] = count
        populated.add("count")
    fields["populated"] = frozenset(populated)
    return GrepHit.model_validate(fields)
